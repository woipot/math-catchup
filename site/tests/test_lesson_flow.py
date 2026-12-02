"""Workflow tests use a tiny catalog: independent of methodologist renumbering."""
import io
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select, text

from app import main, services
from app.content import Item, Task, Lesson
from app.db import Base, engine, Session, User, Schedule, DayLog, PaperMark, Review, Attempt, Photo, Warmup
from app.security import hash_password
from .conftest import login_as


@pytest.fixture
def lesson(monkeypatch,tmp_path):
    folder=tmp_path/'2026-12_Test'; folder.mkdir()
    source=folder/'Неделя_8_содержание.md'
    days={}
    for n in (3,9):
        did=f'2026-12-w8-d{n}'
        def task(number,warmup=False):
            tid=f'{did}-t{number}'
            return Task(tid,number,'Вычисли','Вычисли',[
                Item(tid+'-iа','а','6 · 7',expected=['42'],key='PRIVATE_CANARY',topic='Умножение'),
                Item(tid+'-iб','б','8 · 9',expected=['72'],key='OTHER_PRIVATE_KEY',topic='Умножение')],warmup=warmup)
        warm=task(4,True); work=task(17); repeat=task(99)
        d=Lesson(did,'2026-12',8,n,'Тестовая тема','2026-12-03',[
            {'title':'Разминка ≈ 5 мин','blocks':[{'kind':'task','task':warm}]},
            {'title':'Новая тема ≈ 20 мин','blocks':[{'kind':'rule','label':'Правило','text':'Считай по частям.'},{'kind':'task','task':work}]},
            {'title':'Повторение ≈ 10 мин','blocks':[{'kind':'task','task':repeat}]}], 'SECRET_TUTOR_NOTE',str(source))
        days[did]=d
    tasks={t.id:(d,t) for d in days.values() for t in d.tasks}
    items={i.id:(d,t,i) for d,t in tasks.values() for i in t.items}
    monkeypatch.setattr(main,'catalog',lambda:days)
    monkeypatch.setattr(main,'lookup',lambda:(days,tasks,items))
    monkeypatch.setattr(services,'catalog',lambda:days)
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with Session.begin() as db:
        tutor=User(id=1,login='tutor',name='Репетитор',role='tutor',password=hash_password('test-password-123'))
        db.add(tutor);db.flush()
        for uid,name in ((2,'student'),(3,'other')):
            db.add(User(id=uid,login=name,name=name,role='student',tutor_id=1,password=hash_password('test-password-123')))
            db.flush()
            for schedule in services.schedule_for(db,uid).values(): schedule.access='open'
    day=next(iter(days.values()))
    with TestClient(main.app) as client:
        yield NS(client=client,day=day,work=day.tasks[1],warm=day.tasks[0],days=days,items=items)


def choose(ctx,token,mode='paper'):
    c=ctx.client;did=ctx.day.id
    assert c.post(f'/day/{did}/skip-warmup',data={'csrf':token},follow_redirects=False).status_code==303
    return c.post(f'/day/{did}/mode',data={'csrf':token,'mode':mode},follow_redirects=False)


@pytest.mark.parametrize('on,number', [('2026-11-30',3),('2026-12-05',3),('2026-12-09',9),('2026-12-10',9)])
def test_today_selects_nearest_open_lesson(lesson,monkeypatch,on,number):
    monkeypatch.setattr(main,'today',lambda:date.fromisoformat(on))
    monkeypatch.setattr(services,'today',lambda:date.fromisoformat(on))
    with Session.begin() as db:
        for row in db.scalars(select(Schedule).where(Schedule.user_id==2)):
            row.date=f'2026-12-{lesson.days[row.day_id].number:02}'
    login_as(lesson.client)
    response=lesson.client.get('/today')
    assert response.context['chosen']['day'].number==number


def image_bytes():
    out=io.BytesIO();Image.new('RGB',(1800,900),'white').save(out,'PNG');return out.getvalue()


def photo(ctx,token,count=1):
    return ctx.client.post(f'/api/day/{ctx.day.id}/photos',headers={'X-CSRF-Token':token},files=[('photos',('sheet.png',image_bytes(),'image/png'))]*count)


def submit(ctx,token):
    return ctx.client.post(f'/day/{ctx.day.id}/submit',data={'csrf':token,'feeling':'нормально','minutes':'45','reflection':'Не понял обратное действие'},follow_redirects=False)


def test_mode_requires_warmup_or_explicit_skip_and_survives_reload(lesson):
    c=lesson.client;token=login_as(c);did=lesson.day.id
    response=c.post(f'/day/{did}/mode',data={'csrf':token,'mode':'paper'})
    assert response.status_code==409
    assert 'data-lesson-step="warmup"' in c.get(f'/day/{did}?step=lesson').text
    assert choose(lesson,token).status_code==303
    html=c.get(f'/day/{did}').text
    assert 'data-lesson-step="lesson"' in html and 'Решаю на бумаге' in html
    assert 'class="answer-form"' not in html
    with Session() as db:
        log=db.scalar(select(DayLog));assert log.mode=='paper' and log.warmup_skipped and log.lesson_started


def test_completed_trainer_unlocks_mode_without_skip(lesson):
    c=lesson.client;token=login_as(c);tid=lesson.warm.id;h={'X-CSRF-Token':token}
    assert c.post(f'/api/trainer/{tid}/start',headers=h).status_code==200
    for item in lesson.warm.items:
        assert c.post('/api/item/'+item.id,headers=h,json={'values':item.expected}).status_code==200
    assert c.post(f'/api/trainer/{tid}/finish',headers=h).status_code==200
    assert 'data-lesson-step="mode"' in c.get('/day/'+lesson.day.id).text
    assert c.post(f'/day/{lesson.day.id}/mode',data={'csrf':token,'mode':'paper'},follow_redirects=False).status_code==303
    with Session() as db: assert db.scalar(select(DayLog)).warmup_skipped is None


def test_switch_preserves_attempts_photos_and_hides_other_blocks(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token,'site');item=lesson.work.items[0]
    h={'X-CSRF-Token':token}
    assert c.post('/api/item/'+item.id,headers=h,json={'values':['42']}).json()['correct']==1
    assert photo(lesson,token).status_code==200
    c.post(f'/day/{lesson.day.id}/mode',data={'csrf':token,'mode':'paper'})
    assert c.post('/api/item/'+lesson.work.items[1].id,headers=h,json={'values':['72']}).status_code==409
    c.post(f'/day/{lesson.day.id}/mode',data={'csrf':token,'mode':'site'})
    html=c.get('/day/'+lesson.day.id).text
    assert 'value="42"' in html and 'id="'+lesson.day.tasks[-1].id+'"' not in html
    assert 'id="'+lesson.day.tasks[-1].id+'"' in c.get(f'/day/{lesson.day.id}?step=lesson&block=1').text
    with Session() as db:
        assert len(list(db.scalars(select(Attempt))))==1
        assert len(list(db.scalars(select(Photo))))==1


def test_paper_submission_requires_photo_and_stays_paper(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token)
    assert submit(lesson,token).status_code==422
    assert 'disabled>Сдать день' in c.get(f'/day/{lesson.day.id}?step=submit').text
    assert photo(lesson,token).status_code==200
    assert submit(lesson,token).status_code==303
    assert c.post(f'/day/{lesson.day.id}/mode',data={'csrf':token,'mode':'site'}).status_code==409
    with Session() as db:
        log=db.scalar(select(DayLog));assert log.mode=='paper' and log.submitted and log.minutes==45
        assert not list(db.scalars(select(Attempt)))


def test_calendar_shows_first_attempt_accuracy_after_submission(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token,'site')
    first,second=lesson.work.items
    headers={'X-CSRF-Token':token}
    for item,values,correct in [(first,['0'],0),(first,first.expected,1),(second,second.expected,1)]:
        response=c.post('/api/item/'+item.id,headers=headers,json={'values':values})
        assert response.json()['correct']==correct
    assert 'cal-score' not in c.get('/today?month=2026-12').text
    assert submit(lesson,token).status_code==303
    for path in ('/today','/tutor/student/2'):
        if path.startswith('/tutor'):
            c.cookies.clear();login_as(c,'tutor')
        html=c.get(path+'?month=2026-12').text
        assert 'class="cal-score has-errors">50&nbsp;%</strong>' in html
        assert '<small>45 мин</small>' in html


def test_day_photos_max_ten_compressed_and_owned(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token)
    assert photo(lesson,token,10).status_code==200
    assert photo(lesson,token).status_code==422
    assert c.post('/api/photo/'+lesson.work.id,headers={'X-CSRF-Token':token},files=[('photos',('sheet.png',image_bytes(),'image/png'))]).status_code==422
    with Session() as db: pid=db.scalar(select(Photo.id))
    response=c.get(f'/photo/{pid}');assert Image.open(io.BytesIO(response.content)).width==1600
    c.cookies.clear();login_as(c,'other');assert c.get(f'/photo/{pid}').status_code==404


def test_day_pdf_auth_access_missing_and_no_answer_filename(lesson):
    from app.lesson import day_pdf
    c=lesson.client;did=lesson.day.id
    assert c.get(f'/day/{did}/pdf').status_code==401
    login_as(c)
    assert 'PDF ещё не готов' in c.get('/day/'+did).text
    assert c.get(f'/day/{did}/pdf').status_code==404
    folder=Path(lesson.day.source).parent/'Дни';folder.mkdir()
    path=folder/f'Н{lesson.day.week}_Д{lesson.day.number}.pdf';path.write_bytes(b'%PDF-1.4\nstudent only\n')
    assert day_pdf(lesson.day)==path
    assert c.get(f'/day/{did}/pdf').content==path.read_bytes()
    with Session.begin() as db: db.scalar(select(Schedule).where(Schedule.user_id==2,Schedule.day_id==did)).access='closed'
    assert c.get(f'/day/{did}/pdf').status_code==403
    assert c.get(f'/day/{did}/pdf?filename=Неделя_8_ответы.pdf').status_code==403
    c.cookies.clear();login_as(c,'tutor');assert c.get(f'/day/{did}/pdf').status_code==403


def test_marks_queue_all_items_once_and_feed_accuracy_and_feedback(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token);photo(lesson,token);submit(lesson,token)
    assert 'Ждёт оценки' in c.get('/today?month=2026-12').text
    path=f'/tutor/student/2/paper/{lesson.work.id}'
    assert c.post(path,data={'csrf':token,'result':'wrong'}).status_code==403
    c.cookies.clear();token=login_as(c,'tutor')
    assert lesson.day.id in c.get('/tutor').text
    calendar='/tutor/student/2?month=2026-12'
    for _ in range(2):
        assert c.post(path,data={'csrf':token,'result':'wrong','comment':'Проверь обратным действием'},follow_redirects=False).status_code==303
    with Session() as db:
        assert len(list(db.scalars(select(PaperMark))))==1
        reviews=list(db.scalars(select(Review)));assert {r.item_id for r in reviews}=={i.id for i in lesson.work.items}
        stats=services.progress(db,2,'2026-12')
        assert stats['sources']['Бумага, проверка репетитора']=={'correct':0,'total':2}
    assert 'class="cal-score has-errors">0&nbsp;%</strong>' in c.get(calendar).text
    assert c.post(path,data={'csrf':token,'result':'partial','comment':'Уже лучше'},follow_redirects=False).status_code==303
    assert 'class="cal-score has-errors">50&nbsp;%</strong>' in c.get(calendar).text
    with Session() as db: assert services.progress(db,2,'2026-12')['sources']['Бумага, проверка репетитора']=={'correct':1,'total':2}
    c.cookies.clear();login_as(c)
    html=c.get('/day/'+lesson.day.id).text
    assert 'Уже лучше' in html and 'Частично' in html
    assert 'PRIVATE_CANARY' not in html and 'OTHER_PRIVATE_KEY' not in html and 'SECRET_TUTOR_NOTE' not in html
    reviews=c.get('/reviews').text
    assert 'Запланированные повторения' in reviews
    for item in lesson.work.items:
        assert f'data-review-item="{item.id}"' in reviews
    for item in lesson.day.tasks[-1].items:
        assert f'data-review-item="{item.id}"' not in reviews
    assert 'PRIVATE_CANARY' not in reviews and 'OTHER_PRIVATE_KEY' not in reviews
    c.cookies.clear();login_as(c,'other')
    assert 'data-review-item=' not in c.get('/reviews').text


def test_mark_ownership_and_pending_until_every_task_marked(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token);photo(lesson,token);submit(lesson,token)
    with Session.begin() as db:
        stranger=User(id=4,login='stranger',name='Репетитор',role='tutor',password='unused');db.add(stranger);db.flush();db.get(User,3).tutor_id=4
    c.cookies.clear();token=login_as(c,'tutor')
    assert c.post(f'/tutor/student/3/paper/{lesson.work.id}',data={'csrf':token,'result':'wrong'}).status_code==404
    for task in lesson.day.tasks:
        if not task.warmup: assert c.post(f'/tutor/student/2/paper/{task.id}',data={'csrf':token,'result':'correct'},follow_redirects=False).status_code==303
    assert f'href="/tutor/student/2/day/{lesson.day.id}"' not in c.get('/tutor').text


def test_no_keys_in_any_step_or_help(lesson):
    c=lesson.client;token=login_as(c)
    for mode in ('paper','site'):
        choose(lesson,token,mode)
        for step in ('warmup','mode','lesson','submit'):
            html=c.get(f'/day/{lesson.day.id}?step={step}').text
            for secret in ('PRIVATE_CANARY','OTHER_PRIVATE_KEY','SECRET_TUTOR_NOTE','"expected"','"key"'):
                assert secret not in html
    html=c.get('/help/'+lesson.work.id).text
    assert 'PRIVATE_CANARY' not in html and 'SECRET_TUTOR_NOTE' not in html


def test_safe_idempotent_migration_preserves_old_rows(monkeypatch,tmp_path):
    import app.db as module
    old=create_engine('sqlite:///'+str(tmp_path/'old.sqlite3'))
    with old.begin() as db:
        db.execute(text('CREATE TABLE day_logs (id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,day_id VARCHAR NOT NULL,started VARCHAR NOT NULL,submitted VARCHAR,minutes INTEGER,auto_minutes INTEGER,feeling VARCHAR,reflection TEXT)'))
        db.execute(text("INSERT INTO day_logs VALUES (7,2,'old-day','2026-12-01',NULL,40,39,'легко','Не терять')"))
    monkeypatch.setattr(module,'engine',old)
    module.init_db();module.init_db()
    with old.connect() as db:
        row=db.execute(text('SELECT * FROM day_logs')).mappings().one()
        assert row['id']==7 and row['reflection']=='Не терять' and row['minutes']==40 and row['mode']=='site'
        assert row['lesson_started']=='2026-12-01' and row['warmup_skipped'] is None
    old.dispose()


def test_paper_mark_overrides_saved_online_statistics_and_reopens_review(lesson):
    c=lesson.client;token=login_as(c);choose(lesson,token,'site')
    item=lesson.work.items[0]
    c.post('/api/item/'+item.id,headers={'X-CSRF-Token':token},json={'values':['42']})
    c.post(f'/day/{lesson.day.id}/mode',data={'csrf':token,'mode':'paper'})
    photo(lesson,token);submit(lesson,token)
    c.cookies.clear();token=login_as(c,'tutor');url=f'/tutor/student/2/paper/{lesson.work.id}'
    c.post(url,data={'csrf':token,'result':'wrong'})
    with Session.begin() as db:
        r=db.scalar(select(Review).where(Review.item_id==item.id));r.closed=1;r.stage=2
        stats=services.progress(db,2,'2026-12')
        assert stats['topics']['Умножение']=={'correct':0,'total':2}
        assert 'Сайт, первая попытка' not in stats['sources']
    c.post(url,data={'csrf':token,'result':'correct'})
    c.post(url,data={'csrf':token,'result':'wrong'})
    with Session() as db:
        r=db.scalar(select(Review).where(Review.item_id==item.id));assert r.closed==0 and r.stage==0


def test_reset_demo_twice_clears_only_demo_student(lesson,monkeypatch,tmp_path):
    from app import cli
    from app.db import ReviewAttempt
    monkeypatch.setattr(cli,'catalog',lambda:lesson.days)
    tp='qa-tutor-password';sp='qa-student-password'
    with Session.begin() as db:
        db.add(User(id=5,login='qa_tutor',name='QA',role='tutor',password=hash_password(tp)));db.flush()
        db.add(User(id=6,login='qa_student',name='QA',role='student',tutor_id=5,password=hash_password(sp)));db.flush()
        db.add(DayLog(user_id=2,day_id=lesson.day.id,reflection='Сохранить настоящую работу'))
        db.add(DayLog(user_id=6,day_id=lesson.day.id,mode='paper',reflection='Удалить демо'))
        db.add(Warmup(user_id=6,day_id=lesson.day.id,task_id=lesson.warm.id,finished='2026-12-01T13:00:00+00:00'))
        db.add(Attempt(user_id=6,day_id=lesson.day.id,task_id=lesson.work.id,item_id=lesson.work.items[0].id,number=1,value='["42"]',correct=1,topic='Умножение'))
        review=Review(user_id=6,item_id=lesson.work.items[0].id,due='2026-12-02',snapshot='{}');db.add(review);db.flush()
        db.add(ReviewAttempt(review_id=review.id,value='["42"]',correct=1))
    credentials=tmp_path/'credentials';credentials.write_text(f'tutor: qa_tutor\npassword: {tp}\nstudent: qa_student\npassword: {sp}\n')
    fixture=tmp_path/'fixture.json'
    cli.reset_demo(credentials,fixture);cli.reset_demo(credentials,fixture)
    data=json.loads(fixture.read_text());assert data['student_id']==6 and data['site']['id']!=data['paper']['id']
    with Session() as db:
        assert not list(db.scalars(select(Attempt).where(Attempt.user_id==6)))
        assert not list(db.scalars(select(Warmup).where(Warmup.user_id==6)))
        assert not list(db.scalars(select(DayLog).where(DayLog.user_id==6)))
        assert db.scalar(select(DayLog).where(DayLog.user_id==2)).reflection=='Сохранить настоящую работу'
    credentials.write_text('tutor: qa_tutor\npassword: wrong\nstudent: qa_student\npassword: wrong\n')
    with pytest.raises(ValueError):cli.reset_demo(credentials,fixture)
