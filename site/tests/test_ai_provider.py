from unittest.mock import Mock
import httpx
import pytest
from app.ai import explain, connected
from app.content import lookup
from app.db import Session, Chat, Outbox
from sqlalchemy import select
from .conftest import login_as

def task(): return next((d,t) for d,t in lookup()[1].values() if not t.control and not t.warmup)

def test_codex_context_and_level(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','codex')
    post=Mock(return_value=Mock(status_code=200,json=lambda:{'message':'Вспомни правило.'}))
    monkeypatch.setattr('httpx.post',post)
    day,t=task();history=[{'role':'user','content':'Помоги'},{'role':'assistant','content':'Вопрос'},{'role':'user','content':'Ещё'}]
    assert connected() and explain(day,t,history)=='Вспомни правило.'
    payload=post.call_args.kwargs['json'];assert payload['level']==2
    assert 'Лестница' in payload['system'] and 'expected' not in payload['context']
    assert post.call_args.kwargs['timeout']==62

def test_off_provider_never_calls_network(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','off');post=Mock();monkeypatch.setattr('httpx.post',post)
    assert not connected();assert explain(*task(),[])=='ИИ-помощник пока не подключён';post.assert_not_called()

def test_codex_busy_status(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','codex');monkeypatch.setattr('httpx.post',Mock(return_value=Mock(status_code=429)))
    assert 'занят' in explain(*task(),[])

def test_route_persists_hint_level(client,monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','codex');monkeypatch.setattr('app.main.explain',lambda *args:'Вспомни правило.')
    token=login_as(client);day,t=task()
    for level in range(1,6):
        r=client.post('/api/help/'+t.id,json={'message':'Помоги'},headers={'X-CSRF-Token':token});assert r.status_code==200
    with Session() as db:
        assert [c.hint_level for c in db.scalars(select(Chat).where(Chat.role=='assistant').order_by(Chat.id))]==[1,2,3,4,4]

def test_codex_failure_does_not_expose_exception(client,monkeypatch):
    def fail(*args): raise RuntimeError('PRIVATE_CANARY_EXCEPTION')
    monkeypatch.setattr('app.main.explain',fail)
    token=login_as(client);_,t=task()
    response=client.post('/api/help/'+t.id,json={'message':'Подскажи'},headers={'X-CSRF-Token':token})
    assert response.status_code==200 and 'PRIVATE_CANARY' not in response.text
    assert 'недоступен' in response.json()['message']


def test_login_failure_enqueues_only_tutor_notice_once(client,monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','codex')
    monkeypatch.setattr('httpx.post',Mock(return_value=httpx.Response(503,
        json={'detail':{'category':'codex_auth','message':'Unavailable'}},
        request=httpx.Request('POST','http://ai/hint'))))
    token=login_as(client);_,t=task()
    for _ in range(2):
        response=client.post('/api/help/'+t.id,json={'message':'Подскажи'},headers={'X-CSRF-Token':token})
        assert response.status_code==200
        assert response.json()['message']=='Помощник временно недоступен, напиши репетитору'
        assert 'docker' not in response.text and 'codex_auth' not in response.text
    with Session() as db:
        notices=list(db.scalars(select(Outbox).where(Outbox.event_key.startswith('codex-login:'))))
        assert len(notices)==1
        notice=notices[0]
        assert notice.audience=='tutor' and notice.chat_id=='role:tutor'
        assert 'ИИ-помощник потерял вход в Codex — выполните вход заново' in notice.body
        for part in ('DEPLOY.md','docker compose stop ai','--user 10001:10001',
                     'CODEX_HOME=/login','HOME=/tmp',"--network '<EGRESS_NETWORK>'",
                     "HTTPS_PROXY='<UPSTREAM_PROXY>'",':/login:rw',
                     'math-journal-ai codex login --device-auth','--network bridge'):
            assert part in notice.body
        assert all(c.hint_level is None for c in db.scalars(select(Chat).where(Chat.role=='assistant')))


@pytest.mark.parametrize('code,detail',[(503,{'category':'codex_failed'}),(503,'Unavailable'),(401,'Unauthorized')])
def test_other_failures_do_not_enqueue_login_notice(client,monkeypatch,code,detail):
    monkeypatch.setenv('AI_PROVIDER','codex')
    monkeypatch.setattr('httpx.post',Mock(return_value=httpx.Response(code,json={'detail':detail},
        request=httpx.Request('POST','http://ai/hint'))))
    token=login_as(client);_,t=task()
    response=client.post('/api/help/'+t.id,json={'message':'Подскажи'},headers={'X-CSRF-Token':token})
    assert response.status_code==200 and 'недоступен' in response.json()['message']
    with Session() as db:
        assert not db.scalar(select(Outbox).where(Outbox.event_key.startswith('codex-login:')))
