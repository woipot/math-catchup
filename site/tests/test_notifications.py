from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import pytest
from sqlalchemy import select
from app import notifications as n
from app.bot import deliver, process_updates, Telegram, DeliveryError, expand_notifications
from app.content import catalog
from app.db import Session, Outbox, BotState, Schedule, DayLog, Warmup, Attempt, Photo, Chat
from .conftest import login_as

@pytest.fixture
def chats(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','tutor:123,student:456')
    monkeypatch.setenv('PUBLIC_URL','https://преподавание.я-точно-не-в.рф')
    monkeypatch.setenv('NOTIFY_REMINDER_TIME','20:00')
    monkeypatch.setenv('NOTIFY_WEEKLY','sun 19:00')

def test_enqueue_transaction_and_dedup(client,chats):
    with Session.begin() as db:
        n.enqueue(db,'same','text'); n.enqueue(db,'same','text')
    with Session() as db: assert len(list(db.scalars(select(Outbox))))==1
    with pytest.raises(ValueError):
        with Session.begin() as db:
            n.enqueue(db,'rolled-back','lost'); raise ValueError()
    with Session() as db: assert len(list(db.scalars(select(Outbox))))==1

def test_retry_then_send_once(client,chats):
    current=datetime.now(timezone.utc)+timedelta(seconds=1)
    with Session.begin() as db: n.enqueue(db,'retry','message')
    transport=Mock(); transport.send.side_effect=[DeliveryError(70),42]
    assert deliver(transport,current)
    assert not deliver(transport,current+timedelta(seconds=69))
    assert deliver(transport,current+timedelta(seconds=71))
    assert not deliver(transport,current+timedelta(days=2))
    assert transport.send.call_count==2
    with Session() as db:
        row=db.scalar(select(Outbox).where(Outbox.chat_id=='123'));assert row.sent and row.telegram_message_id==42 and row.attempts==2

def test_start_allowlist_offset_and_duplicate_updates(client,chats):
    updates=[{'update_id':4,'message':{'chat':{'id':123},'text':'/start'}},
             {'update_id':5,'message':{'chat':{'id':999},'text':'/start'}}]
    with Session.begin() as db: process_updates(db,updates); process_updates(db,updates)
    with Session() as db:
        rows=list(db.scalars(select(Outbox)));assert len(rows)==1
        assert rows[0].chat_id=='123' and 'Ваш chat id: 123' in rows[0].body
        assert db.get(BotState,'offset').value=='6'

def test_telegram_mock(monkeypatch):
    post=Mock(return_value=Mock(json=lambda:{'ok':True,'result':{'message_id':7}}))
    monkeypatch.setattr('app.bot.httpx.Client',Mock(return_value=Mock(post=post)))
    assert Telegram('mock').send('123','текст')==7
    assert post.call_args.kwargs['json']['text']=='текст'

def test_reminder_local_timezone_started_closed_and_dedup(client,chats):
    date='2026-12-01'; days=list(catalog())[:3]
    with Session.begin() as db:
        for s in db.scalars(select(Schedule)): s.access='closed'
        for i,did in enumerate(days):
            s=db.scalar(select(Schedule).where(Schedule.user_id==2,Schedule.day_id==did));s.date=date;s.access='open' if i<2 else 'closed'
        db.add(DayLog(user_id=2,day_id=days[1]))
    before=datetime(2026,12,1,16,59,tzinfo=timezone.utc)
    after=before+timedelta(minutes=1)
    with Session.begin() as db: n.schedule_notifications(db,before)
    with Session() as db: assert not db.scalar(select(Outbox))
    with Session.begin() as db: n.schedule_notifications(db,after);n.schedule_notifications(db,after)
    with Session() as db:
        rows=list(db.scalars(select(Outbox)));assert len(rows)==2
        assert {r.chat_id for r in rows}=={'role:tutor','role:student'}
        assert next(r for r in rows if r.chat_id=='role:student').body.endswith('/day/'+days[0])

def test_submission_has_assessment_site_accuracy_and_hint_levels(client,chats):
    day=next(iter(catalog().values()));task=day.tasks[0]
    with Session.begin() as db:
        log=DayLog(user_id=2,day_id=day.id,mode='site',minutes=37,feeling='трудно',reflection='Деление',started='2026-12-01T00:00:00+00:00')
        db.add(log);db.flush()
        db.add_all([Attempt(user_id=2,item_id='a',day_id=day.id,task_id=task.id,number=1,value='[]',correct=0,topic='деление'),
                    Attempt(user_id=2,item_id='b',day_id=day.id,task_id=task.id,number=1,value='[]',correct=1,topic='деление'),
                    Chat(user_id=2,task_id=task.id,role='assistant',text='Подсказка',date='2026-12-01',hint_level=2)])
        db.flush();n.submission_notice(db,2,day,log)
    with Session() as db:
        body=db.scalar(select(Outbox)).body
        for part in ('37 мин','трудно','Деление','режим: сайт','50%','ошибок: 1','уровень 2: 1',f'/tutor/student/2/day/{day.id}'): assert part in body

def test_paper_submission_photo_count(client,chats):
    day=next(iter(catalog().values()))
    with Session.begin() as db:
        log=DayLog(user_id=2,day_id=day.id,mode='paper',minutes=20,feeling='нормально',reflection='');db.add(log);db.flush()
        db.add_all([Photo(user_id=2,day_id=day.id,task_id='',filename=str(i)+'.jpg') for i in range(2)]);db.flush()
        n.submission_notice(db,2,day,log)
    with Session() as db: assert '📷 2 фото ждут проверки' in db.scalar(select(Outbox)).body

def test_warmup_then_selected_mode_folds_into_pending_notice(client,chats):
    day=next(iter(catalog().values()));tasks=[t for t in day.tasks if t.warmup]
    with Session.begin() as db:
        for t in tasks: db.add(Warmup(user_id=2,day_id=day.id,task_id=t.id,finished='now',seconds=222,errors=2))
        db.flush();n.warmup_notice(db,2,day);n.warmup_notice(db,2,day,'paper')
    with Session() as db:
        messages=list(db.scalars(select(Outbox)));assert len(messages)==1
        assert '3:42' in messages[0].body and 'режим: бумага' in messages[0].body

def test_weekly_schedule_and_summary(client,chats):
    before=datetime(2026,12,6,15,59,tzinfo=timezone.utc)
    with Session.begin() as db:
        n.schedule_notifications(db,before)
        assert not db.scalar(select(Outbox).where(Outbox.event_key.like('weekly:%')))
        n.schedule_notifications(db,before+timedelta(minutes=1));n.schedule_notifications(db,before+timedelta(minutes=1))
    with Session() as db:
        messages=list(db.scalars(select(Outbox).where(Outbox.event_key.like('weekly:%'))));assert len(messages)==2
        for row in messages:
            for value in ('Сдано','мин','Разминка','Точность','Частые ошибки','Трудные факты','ждут проверки','Контрольная'): assert value in row.body

def test_submit_route_queues_only_when_assessment_valid(client,chats):
    token=login_as(client);day=next(iter(catalog().values()))
    with Session.begin() as db: db.add(DayLog(user_id=2,day_id=day.id,mode='site',warmup_skipped='now'))
    url='/day/'+day.id+'/submit';headers={'X-CSRF-Token':token}
    assert client.post(url,data={'minutes':'25'},headers=headers).status_code==422
    with Session() as db: assert not db.scalar(select(Outbox))
    assert client.post(url,data={'minutes':'25','feeling':'легко','reflection':'Всё ясно'},headers=headers,follow_redirects=False).status_code==303
    with Session() as db: assert 'Всё ясно' in db.scalar(select(Outbox)).body
    assert client.post(url,data={'minutes':'25','feeling':'легко'},headers=headers).status_code==409
    with Session() as db: assert len(list(db.scalars(select(Outbox))))==1

def test_no_token_worker_does_not_touch_telegram(monkeypatch):
    from app import bot
    monkeypatch.delenv('TELEGRAM_BOT_TOKEN',raising=False)
    network=Mock();monkeypatch.setattr(bot.httpx,'Client',network)
    monkeypatch.setattr(bot.time,'sleep',Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt): bot.main()
    network.assert_not_called()

def test_weekly_real_metrics_and_control_result(client,chats):
    from datetime import date
    days=list(catalog().values());day=days[0];control=next(d for d in days if d.control)
    table=next(t for t in day.tasks if t.table);item=table.items[0]
    start=date(2026,12,1);end=date(2026,12,6)
    with Session.begin() as db:
        for s in db.scalars(select(Schedule).where(Schedule.user_id==2)):
            s.access='open' if s.day_id in {day.id,control.id} else 'closed'
            s.date='2026-12-01'
        for d,seconds in [(day,60),(control,120)]:
            db.add(DayLog(user_id=2,day_id=d.id,submitted='2026-12-01T19:00:00+00:00',minutes=30,mode='site'))
            db.add(Warmup(user_id=2,day_id=d.id,task_id=d.tasks[0].id,seconds=seconds,finished='2026-12-01T19:00:00+00:00'))
        for d,correct in [(day,0),(control,1)]:
            db.add(Attempt(user_id=2,day_id=d.id,task_id=(next(t.id for t in control.tasks if t.control and not t.warmup) if correct else table.id),item_id=item.id+str(correct),number=1,value='[]',correct=correct,topic='деление'))
        # Use the actual table item id so the fact is identified without answer keys.
        db.flush();row=db.scalar(select(Attempt).where(Attempt.correct==0));row.item_id=item.id;db.flush()
        body=n.weekly_text(db,2,start,end)
        assert 'Сдано 2 из 2 · 60 мин' in body
        assert 'Разминка ▃▇' in body and 'Точность: 50%' in body
        assert 'деление: 1' in body and item.text in body
        assert n.label(control)+': 100%' in body

def test_delivery_claim_excludes_second_worker_without_locking_journal(client,chats):
    current=datetime.now(timezone.utc)+timedelta(seconds=1)
    with Session.begin() as db: n.enqueue(db,'lease','message')
    second=Mock()
    first=Mock()
    def remote_send(chat,body):
        # A second consumer and a normal journal transaction can run while the
        # first consumer waits for Telegram; the same event stays leased.
        assert not deliver(second,current)
        with Session.begin() as db: db.add(BotState(key='journal-write-during-send',value='ok'))
        return 123
    first.send.side_effect=remote_send
    assert deliver(first,current)
    second.send.assert_not_called()
    with Session() as db: assert db.get(BotState,'journal-write-during-send').value=='ok'

def test_abandoned_delivery_lease_expires(client,chats):
    current=datetime.now(timezone.utc)
    with Session.begin() as db:
        db.add(Outbox(event_key='crashed-worker',chat_id='123',body='message',attempts=1,
                      available_at=(current+timedelta(minutes=2)).isoformat()))
    transport=Mock();transport.send.return_value=77
    assert not deliver(transport,current+timedelta(seconds=119))
    assert deliver(transport,current+timedelta(seconds=121))
    assert not deliver(transport,current+timedelta(days=1))
    transport.send.assert_called_once()

def test_mode_is_announced_if_warmup_is_already_in_flight(client,chats):
    day=next(iter(catalog().values()))
    with Session.begin() as db:
        for t in day.tasks:
            if t.warmup: db.add(Warmup(user_id=2,day_id=day.id,task_id=t.id,finished='now',seconds=10,errors=0))
        db.flush();n.warmup_notice(db,2,day)
        expand_notifications(db,datetime.now(timezone.utc))
        row=db.scalar(select(Outbox).where(Outbox.chat_id=='123'));row.attempts=1;db.flush()
        n.warmup_notice(db,2,day,'paper')
    with Session() as db:
        messages=list(db.scalars(select(Outbox)))
        assert len(messages)==3 and any(m.event_key.startswith('mode:') and 'режим: бумага' in m.body for m in messages)
