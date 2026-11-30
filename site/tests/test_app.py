import io
import json
import pytest
from datetime import date,timedelta
from pathlib import Path
from PIL import Image
from sqlalchemy import select
from app.db import Session,Attempt,Review,Warmup,DayLog,Photo,User,Schedule,Chat
from app.content import lookup
from app.lesson import lesson_sections
from app.services import item_state,advance_review,queue_error,today
from app.ai import task_context
from .conftest import login_as,csrf_of

DAY='2026-12-w1-d1'
ITEM=next(i.id for t in lookup()[0][DAY].tasks if not t.warmup for i in t.items if i.expected==['8'])
MANUAL=next(i.id for t in lookup()[0][DAY].tasks if not t.warmup for i in t.items if i.kind=='manual')
WORK=lookup()[2][ITEM][1].id

def post(client,token,path,values):
    entry=lookup()[2].get(path.removeprefix('/api/item/')) if path.startswith('/api/item/') else None
    if entry and not entry[1].warmup:
        # API tests enter the same explicit skip + site choice as the UI.
        client.post('/day/'+entry[0].id+'/skip-warmup',data={'csrf':token})
        client.post('/day/'+entry[0].id+'/mode',data={'csrf':token,'mode':'site'})
    return client.post(path,json={'values':values},headers={'X-CSRF-Token':token})

def item_page(client,item_id):
    day,task,_=lookup()[2][item_id]
    block=next(n for n,s in enumerate(lesson_sections(day)) if any(b.get('task',{}).get('id')==task.id for b in s['blocks']))
    return client.get(f'/day/{day.id}?step=lesson&block={block}').text

def test_student_cannot_enter_tutor_cabinet(client):
    login_as(client)
    for path in ['/tutor','/tutor/student/2','/tutor/student/3/day/'+DAY,'/tutor/student/2/export.csv']:
        assert client.get(path).status_code==403

def test_unauthenticated_is_rejected(client):
    assert client.get('/today',headers={'Accept':'text/html'},follow_redirects=False).status_code==303
    assert client.get('/photo/1').status_code==401

def test_csrf_required(client):
    login_as(client)
    assert client.post('/api/item/'+ITEM,json={'values':['8']}).status_code==403
    assert client.post('/logout',data={'csrf':'wrong'}).status_code==403

def test_answers_do_not_leak_until_two_failures(client):
    token=login_as(client)
    item=lookup()[2][ITEM][2];original=item.key;item.key='PRIVATE_ANSWER_CANARY_982735'
    try:
        html=client.get('/day/'+DAY).text
        assert item.key not in html and '"expected"' not in html and '"key"' not in html
        a=post(client,token,'/api/item/'+ITEM,['0']);assert a.status_code==200
        assert a.json()['count']==1 and not a.json()['done'] and 'solution' not in a.json()
        assert item.key not in item_page(client,ITEM)
        a=post(client,token,'/api/item/'+ITEM,['1']);assert a.status_code==200
        assert a.json()['solution']==item.key and a.json()['done']
        assert item.key in item_page(client,ITEM)
        assert post(client,token,'/api/item/'+ITEM,['8']).status_code==409
        with Session() as db:
            rows=list(db.scalars(select(Attempt).where(Attempt.item_id==ITEM)))
            assert [a.correct for a in rows]==[0,0]
            assert db.scalar(select(Review).where(Review.item_id==ITEM)).snapshot
    finally: item.key=original

def test_first_correct_does_not_reveal_key(client):
    token=login_as(client)
    response=post(client,token,'/api/item/'+ITEM,['8'])
    assert response.json()['correct']==1 and 'solution' not in response.json()
    assert post(client,token,'/api/item/'+ITEM,['9']).status_code==409

def test_first_attempt_kept_when_retry_correct(client):
    token=login_as(client)
    post(client,token,'/api/item/'+ITEM,['0'])
    assert post(client,token,'/api/item/'+ITEM,['8']).json()['correct']==1
    with Session() as db:
        assert [a.correct for a in db.scalars(select(Attempt).where(Attempt.item_id==ITEM).order_by(Attempt.number))]==[0,1]
        review=db.scalar(select(Review).where(Review.item_id==ITEM))
        assert review.due==(today()+timedelta(days=1)).isoformat()

def test_bad_values_and_unknown_items(client):
    token=login_as(client)
    for value in [[],[''],['a'*3001],[3]]: assert post(client,token,'/api/item/'+ITEM,value).status_code==422
    assert post(client,token,'/api/item/not-found',['8']).status_code==404

def test_future_day_is_closed_unless_opened(client):
    token=login_as(client)
    with Session.begin() as db:
        row=db.scalar(select(Schedule).where(Schedule.user_id==2,Schedule.day_id==DAY));row.access='auto';row.date=(today()+timedelta(days=10)).isoformat()
    assert client.get('/day/'+DAY).status_code==403
    assert post(client,token,'/api/item/'+ITEM,['8']).status_code==403

def test_review_intervals_and_reset(client):
    r=Review(stage=0,closed=0,tries=0)
    on=date(2026,12,1)
    advance_review(r,True,on);assert r.stage==1 and r.due=='2026-12-08'
    advance_review(r,True,date(2026,12,8));assert r.stage==2 and r.due=='2027-01-07'
    advance_review(r,True,date(2027,1,7));assert r.closed==1
    advance_review(r,False,on);assert r.stage==0 and r.closed==0 and r.due=='2026-12-02'

def test_review_ownership_and_no_key_leak(client):
    token=login_as(client);post(client,token,'/api/item/'+ITEM,['0'])
    with Session.begin() as db:
        r=db.scalar(select(Review));rid=r.id;r.due=today().isoformat()
    response=post(client,token,f'/api/review/{rid}',['0']);assert 'solution' not in response.json()
    response=post(client,token,f'/api/review/{rid}',['0']);assert response.json()['solution']=='8'
    assert post(client,token,f'/api/review/{rid}',['8']).status_code==409
    client.post('/logout',data={'csrf':token});other=login_as(client,'other')
    assert post(client,other,f'/api/review/{rid}',['8']).status_code==404

from app.answers import solution_text
FORMAT_ITEMS=[]
for kind in ('number','remainder'):
    candidate=next((i for d,t,i in lookup()[2].values() if not t.warmup and i.kind==kind and i.key.endswith(';')),None)
    if candidate: FORMAT_ITEMS.append((candidate.id,solution_text(candidate)))
@pytest.mark.parametrize('item_id,solution',FORMAT_ITEMS)
def test_item_and_saved_review_solution_format(client,item_id,solution):
    token=login_as(client)
    first=post(client,token,'/api/item/'+item_id,['0'])
    assert first.status_code==200 and 'solution' not in first.json()
    assert post(client,token,'/api/item/'+item_id,['0']).json()['solution']==solution
    with Session.begin() as db:
        review=db.scalar(select(Review).where(Review.item_id==item_id))
        rid=review.id;review.due=today().isoformat()
        # Keep the source punctuation in the snapshot, as in existing databases.
        assert json.loads(review.snapshot)['key'].endswith(';')
    assert 'solution' not in post(client,token,f'/api/review/{rid}',['0']).json()
    assert post(client,token,f'/api/review/{rid}',['0']).json()['solution']==solution

def test_trainer_table_timer_and_first_errors(client):
    token=login_as(client);task=lookup()[1][DAY+'-t1'][1]
    assert post(client,token,'/api/item/'+task.items[0].id,['4']).status_code==409
    assert client.post('/api/trainer/'+task.id+'/start',headers={'X-CSRF-Token':token}).status_code==200
    assert client.post('/api/trainer/'+task.id+'/finish',headers={'X-CSRF-Token':token}).status_code==409
    for n,item in enumerate(task.items):
        if n==0: post(client,token,'/api/item/'+item.id,['0'])
        assert post(client,token,'/api/item/'+item.id,item.expected).json()['done']
    result=client.post('/api/trainer/'+task.id+'/finish',headers={'X-CSRF-Token':token}).json()
    assert result['seconds']>=1 and result['errors']==1
    assert client.post('/api/trainer/'+task.id+'/finish',headers={'X-CSRF-Token':token}).json()==result
    with Session() as db: assert db.scalar(select(Warmup)).finished

def test_photo_validation_and_ownership(client):
    token=login_as(client)
    out=io.BytesIO();Image.new('RGB',(1800,900),'white').save(out,'PNG')
    headers={'X-CSRF-Token':token};url='/api/photo/'+WORK
    response=client.post(url,files=[('photos',('solution.png',out.getvalue(),'image/png'))],headers=headers)
    assert response.status_code==200,response.text
    with Session() as db: pid=db.scalar(select(Photo)).id
    image=client.get('/photo/'+str(pid));assert image.status_code==200
    assert Image.open(io.BytesIO(image.content)).width==1600
    assert client.post(url,files={'photos':('bad.svg',b'<svg/>','image/svg+xml')},headers=headers).status_code==422
    assert client.post(url,files={'photos':('bad.jpg',b'not an image','image/jpeg')},headers=headers).status_code==422
    client.post('/logout',data={'csrf':token});login_as(client,'other')
    assert client.get('/photo/'+str(pid)).status_code==404
    client.cookies.clear();login_as(client,'tutor')
    assert client.get('/photo/'+str(pid)).status_code==200

def test_manual_mark_visible_and_student_cannot_mark(client):
    token=login_as(client);iid=MANUAL
    response=post(client,token,'/api/item/'+iid,['Никакое число при умножении на ноль не даёт пять.'])
    assert response.json()['correct'] is None
    with Session() as db: aid=db.scalar(select(Attempt).where(Attempt.item_id==iid)).id
    assert client.post('/tutor/attempt/'+str(aid),data={'csrf':token,'correct':'1'}).status_code==403
    client.post('/logout',data={'csrf':token});token=login_as(client,'tutor')
    response=client.post('/tutor/attempt/'+str(aid),data={'csrf':token,'correct':'1','comment':'Верное объяснение, молодец.'},follow_redirects=False)
    assert response.status_code==303
    client.post('/logout',data={'csrf':token});login_as(client)
    assert 'Верное объяснение, молодец.' in item_page(client,MANUAL)

def test_submit_day_and_tutor_report_csv(client):
    token=login_as(client);client.get('/day/'+DAY);post(client,token,'/api/item/'+ITEM,['8'])
    response=client.post('/day/'+DAY+'/submit',data={'csrf':token,'feeling':'нормально','reflection':'Трудно делить','minutes':'60'},follow_redirects=False)
    assert response.status_code==303
    with Session() as db:
        log=db.scalar(select(DayLog));assert log.minutes==60 and log.auto_minutes>=1
    client.post('/logout',data={'csrf':token});login_as(client,'tutor')
    response=client.get('/tutor/student/2');assert response.status_code==200 and 'Точность первой попытки' in response.text
    response=client.get('/tutor/student/2/day/'+DAY);assert response.status_code==200 and 'Трудно делить' in response.text
    response=client.get('/tutor/student/2/export.csv');assert response.status_code==200 and '60' in response.text

def test_tutor_cannot_see_other_tutors_student(client):
    with Session.begin() as db:
        t=User(login='stranger',name='Другой репетитор',role='tutor',password='unused');db.add(t);db.flush()
        pupil=db.get(User,3);pupil.tutor_id=t.id
    login_as(client,'tutor')
    assert client.get('/tutor/student/3').status_code==404
    assert client.get('/tutor/student/3/day/'+DAY).status_code==404

def test_ai_missing_key_and_context_without_keys(client):
    token=login_as(client);tid=WORK
    response=client.post('/api/help/'+tid,json={'message':'Не понимаю деление'},headers={'X-CSRF-Token':token})
    assert response.status_code==200 and response.json()['message']=='ИИ-помощник пока не подключён'
    with Session() as db: assert len(list(db.scalars(select(Chat))))==2
    d,t=lookup()[1][tid];original=t.items[0].key;t.items[0].key='PRIVATE_CANARY'
    try: assert 'PRIVATE_CANARY' not in task_context(d,t)
    finally: t.items[0].key=original

def test_ai_daily_limit(client,monkeypatch):
    from app import config
    monkeypatch.setattr(config,'AI_DAILY_LIMIT',1)
    token=login_as(client);headers={'X-CSRF-Token':token};url='/api/help/'+WORK
    assert client.post(url,json={'message':'Подскажи'},headers=headers).status_code==200
    assert client.post(url,json={'message':'Ещё'},headers=headers).status_code==429

def test_answer_pdfs_not_accessible(client):
    login_as(client)
    assert client.get('/pdf/2026-12/Неделя_1_ответы.pdf').status_code==404

def test_backup_and_restore(client,tmp_path,monkeypatch):
    from app import backup
    from app.config import DATA
    target=backup.backup();assert target.exists()
    import sqlite3
    with sqlite3.connect(target) as db: assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    for n in range(35): (DATA/'backups'/f'math-2000-01-{n:02}.sqlite3').write_bytes(target.read_bytes())
    backup.backup();assert len(list((DATA/'backups').glob('math-*.sqlite3')))==30


def test_manual_mistake_can_be_repeated_and_reviewed(client):
    from app.db import ReviewAttempt
    token=login_as(client);iid=MANUAL
    post(client,token,'/api/item/'+iid,['Пока не знаю.'])
    with Session() as db: aid=db.scalar(select(Attempt).where(Attempt.item_id==iid)).id
    client.post('/logout',data={'csrf':token});token=login_as(client,'tutor')
    assert client.post('/tutor/attempt/'+str(aid),data={'csrf':token,'correct':'0','comment':'Вспомни, что получается при умножении на ноль.'},follow_redirects=False).status_code==303
    with Session.begin() as db:
        r=db.scalar(select(Review).where(Review.item_id==iid));rid=r.id;r.due=today().isoformat()
    client.post('/logout',data={'csrf':token});token=login_as(client)
    response=post(client,token,f'/api/review/{rid}',['При умножении на ноль всегда ноль.'])
    assert response.json()=={'correct':None,'done':True}
    assert post(client,token,f'/api/review/{rid}',['Дубль']).status_code==409
    with Session() as db: raid=db.scalar(select(ReviewAttempt).where(ReviewAttempt.review_id==rid)).id
    client.post('/logout',data={'csrf':token});token=login_as(client,'tutor')
    assert client.post('/tutor/review-attempt/'+str(raid),data={'csrf':token,'correct':'1','comment':'Теперь всё понятно.'},follow_redirects=False).status_code==303
    with Session() as db:
        r=db.get(Review,rid);assert r.waiting==0 and r.stage==1 and r.due==(today()+timedelta(days=7)).isoformat()
    client.post('/logout',data={'csrf':token});login_as(client)
    assert 'Теперь всё понятно.' in client.get('/reviews').text


def test_rescheduled_day_appears_in_its_calendar_month(client):
    token=login_as(client,'tutor')
    response=client.post('/tutor/student/2/schedule/'+DAY,data={'csrf':token,'date':'2027-01-03','access':'open'},follow_redirects=False)
    assert response.status_code==303
    response=client.get('/tutor/student/2?month=2027-01')
    assert response.status_code==200 and '/day/'+DAY in response.text
    from app.config import CONTENT_ROOT
    if any(CONTENT_ROOT.glob('2026-12_*/*_ученик.pdf')): assert '/pdf/2026-12/' in response.text
    client.post('/logout',data={'csrf':token});login_as(client)
    response=client.get('/today?month=2027-01')
    assert response.status_code==200 and '/day/'+DAY in response.text
