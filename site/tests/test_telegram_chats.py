from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import pytest
from sqlalchemy import select
from app.bot import deliver, process_updates, expand_notifications, main
from app.notifications import enqueue, status_text
from app.db import Session, Outbox, BotState, DayLog, Schedule, Warmup
from app.content import catalog
from app.telegram_chats import allowed_chats


def update(number, chat, text, kind='private'):
    return {'update_id':number,'message':{'chat':{'id':chat,'type':kind},'text':text}}


def test_help_everywhere_and_no_other_disclosure(client,monkeypatch):
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','tutor:123,student:456')
    updates=[update(1,-100987,'/help@MathTestBot','supergroup'),update(2,999,'/help'),
             update(3,999,'/status'),update(4,999,'/start'),update(5,999,'обычный текст'),
             update(6,999,'/help@DifferentBot'),update(7,-888,'/help','group')]
    with Session.begin() as db:
        process_updates(db,updates,'MathTestBot'); process_updates(db,updates,'MathTestBot')
    transport=Mock(); transport.send.return_value=42
    current=datetime.now(timezone.utc)+timedelta(seconds=1)
    while deliver(transport,current): pass
    assert transport.send.call_count==3
    for call in transport.send.call_args_list:
        chat,body=call.args
        assert body.startswith('ID этого чата: '+chat+'\nТип чата: ')
        assert len(body.splitlines())==3 and 'TELEGRAM_ALLOWED_CHATS' in body
        assert all(word not in body for word in ('Ученик','https://','Пароль','разминка'))
    assert 'группа' in transport.send.call_args_list[0].args[1]
    with Session() as db: assert db.get(BotState,'offset').value=='8'


def test_status_tutor_only_and_todays_state(client,monkeypatch):
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','tutor:-100123,student:456')
    current=datetime(2026,12,1,18,tzinfo=timezone.utc)
    day=next(iter(catalog().values()))
    with Session.begin() as db:
        for s in db.scalars(select(Schedule)):
            s.access='closed'
            if s.user_id==2 and s.day_id==day.id: s.date='2026-12-01'; s.access='open'
        log=DayLog(user_id=2,day_id=day.id,mode='paper'); db.add(log)
        for task in day.tasks:
            if task.warmup: db.add(Warmup(user_id=2,day_id=day.id,task_id=task.id,finished='now'))
        db.flush()
        assert 'начат; разминка: завершена; режим: бумага' in status_text(db,current)
        log.submitted='now'; db.flush()
        process_updates(db,[update(1,-100123,'/status@MathBot','supergroup'),update(2,456,'/status'),update(3,999,'/status')],'MathBot',current)
    with Session() as db:
        row=db.scalar(select(Outbox)); assert row.chat_id=='-100123'
        assert 'сдан; разминка: завершена; режим: бумага' in row.body
        assert len(list(db.scalars(select(Outbox))))==1


def test_bot_resolves_new_chat_without_restarting_site_and_revokes_retry(client,monkeypatch):
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','tutor:123,student:456')
    with Session.begin() as db:
        enqueue(db,'submitted:1','День сдан')
        enqueue(db,'reminder:1','Напоминание ученику',audience='student')
        expand_notifications(db,datetime.now(timezone.utc))
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','tutor:-100321,student:789')
    with Session.begin() as db:
        enqueue(db,'warmup:2','Новая разминка')
        enqueue(db,'reminder:2','Пропуск',audience='student')
        enqueue(db,'weekly:2','Сводка')
    transport=Mock(); transport.send.return_value=5
    current=datetime.now(timezone.utc)+timedelta(seconds=1)
    while deliver(transport,current): pass
    assert {c.args for c in transport.send.call_args_list}=={
        ('-100321','Новая разминка'),('-100321','Сводка'),('789','Пропуск')}
    with Session() as db:
        assert all(r.last_error=='ChatNotAllowed' for r in db.scalars(select(Outbox).where(Outbox.chat_id.in_(['123','456']))))


def test_invalid_allowlist_fails_closed(monkeypatch):
    for value in ('admin:123','tutor:*','tutor:0','tutor:123,invalid','student:abc'):
        monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS',value)
        with pytest.raises(ValueError): allowed_chats()


def test_worker_handles_addressed_group_help_with_mock_api(client,monkeypatch):
    from app import bot
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN','mock-token')
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHATS','')
    api=Mock(); api.send.return_value=7
    api.call.side_effect=[{'username':'MathBot'},True,[update(1,-100777,'/help@MathBot','supergroup')],KeyboardInterrupt()]
    monkeypatch.setattr(bot,'Telegram',Mock(return_value=api))
    with pytest.raises(KeyboardInterrupt): main()
    api.send.assert_called_once()
    assert api.send.call_args.args[0]=='-100777'
    assert 'Тип чата: группа' in api.send.call_args.args[1]
