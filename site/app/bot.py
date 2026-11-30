"""Durable single-consumer Telegram worker. No network activity without a token."""
from datetime import datetime, timedelta, timezone
import os
import time
import httpx
from sqlalchemy import select, text
from sqlalchemy.dialects.sqlite import insert
from .db import Session, init_db, Outbox, BotState
from .notifications import schedule_notifications, status_text
from .telegram_chats import allowed_chats

class DeliveryError(Exception):
    def __init__(self, retry_after=0): self.retry_after=retry_after

class Telegram:
    def __init__(self, token):
        self.base='https://api.telegram.org/bot'+token+'/'
        # An explicit proxy overrides HTTPX's environment routing. Keep local
        # addresses direct even when the upstream cannot reach our Docker DNS.
        local=('localhost','127.0.0.1','[::1]','site','ai','ai-egress')
        self.client=httpx.Client(proxy=os.getenv('UPSTREAM_PROXY') or None,trust_env=False,
                                 mounts={f'all://{host}':httpx.HTTPTransport() for host in local})
    def call(self, method, **data):
        # Never log response bodies, URLs, tokens or HTTP exception strings.
        try:
            response=self.client.post(self.base+method,json=data,timeout=30 if method=='getUpdates' else 10)
            payload=response.json()
            if not payload.get('ok'): raise DeliveryError(payload.get('parameters',{}).get('retry_after',0))
            return payload['result']
        except (httpx.HTTPError,ValueError): raise DeliveryError() from None
    def send(self, chat, body):
        return self.call('sendMessage',chat_id=chat,text=body,link_preview_options={'is_disabled':True})['message_id']


def expand_notifications(db, current):
    allowed=allowed_chats()
    sources=list(db.scalars(select(Outbox).where(Outbox.chat_id.startswith('role:'),Outbox.sent.is_(None))))
    for source in sources:
        for chat in allowed.get(source.audience,set()):
            # Tutor receives all notices; a chat with both roles needs only
            # the tutor's reminder (with the tutor URL).
            if source.audience=='student' and chat in allowed['tutor']: continue
            db.execute(insert(Outbox).values(event_key=source.event_key,chat_id=chat,
                       audience=source.audience,body=source.body,available_at=current.isoformat())
                       .on_conflict_do_nothing(index_elements=['event_key','chat_id']))
        source.sent=current.isoformat()
    db.flush()


def permitted(row):
    allowed=allowed_chats()
    if row.audience=='help': return row.event_key.startswith('help:')
    if row.audience=='trusted': return row.chat_id in (allowed['tutor'] | allowed['student'])
    # Old queues have no audience: conservatively allow tutor chats only.
    return row.chat_id in allowed.get(row.audience or 'tutor',set())


def deliver(telegram, current=None):
    current=current or datetime.now(timezone.utc)
    # Claim under a short SQLite transaction. A lease lets another worker retry
    # after a crash, while a slow Telegram request never holds the journal lock.
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        expand_notifications(db,current)
        row=db.scalar(select(Outbox).where(Outbox.sent.is_(None),Outbox.available_at<=current.isoformat()).order_by(Outbox.id).limit(1))
        if row is None: db.commit(); return False
        if not permitted(row):
            row.sent=current.isoformat(); row.last_error='ChatNotAllowed'
            db.commit(); return True
        row.attempts+=1
        row.available_at=(current+timedelta(minutes=2)).isoformat()
        row_id,attempt,chat,body=row.id,row.attempts,row.chat_id,row.body
        db.commit()
    try:
        message_id=telegram.send(chat,body)
        error=None
    except Exception as exc:
        message_id=None
        delay=max(getattr(exc,'retry_after',0),min(3600,2**min(attempt,11)*15))
        error=type(exc).__name__
    with Session.begin() as db:
        row=db.get(Outbox,row_id)
        if row.attempts!=attempt or row.sent: return True
        if error is None:
            row.telegram_message_id=message_id
            row.sent=current.isoformat(); row.last_error=None
        else:
            row.available_at=(current+timedelta(seconds=delay)).isoformat()
            row.last_error=error
    # Telegram has no idempotency key: crash between remote acceptance and this
    # commit remains ambiguous and can cause one duplicate (see DEPLOY).
    return True


def process_updates(db, updates, username='', current=None):
    allowed=allowed_chats()
    for update in updates:
        message=update.get('message') or update.get('channel_post',{})
        chat=str(message.get('chat',{}).get('id',''))
        words=message.get('text','').split()
        command,_,target=(words[0] if words else '').partition('@')
        body=audience=None
        if target and target.lower()!=username.lower(): command=''
        if chat and command=='/help':
            kind={'private':'личный','group':'группа','supergroup':'группа','channel':'канал'}.get(message.get('chat',{}).get('type'),'неизвестный')
            body=f'ID этого чата: {chat}\nТип чата: {kind}\nВпишите ID в .env → TELEGRAM_ALLOWED_CHATS: tutor:<id> или student:<id>.'
            audience='help'
        elif chat in allowed['tutor'] and command=='/status':
            body=status_text(db,current); audience='tutor'
        elif chat in (allowed['tutor'] | allowed['student']) and command=='/start':
            body=f'Ваш chat id: {chat}\nУведомления математики подключены.'; audience='trusted'
        if body:
            db.execute(insert(Outbox).values(event_key=command[1:]+':'+str(update['update_id']),chat_id=chat,
                       audience=audience,body=body).on_conflict_do_nothing(index_elements=['event_key','chat_id']))
        state=db.get(BotState,'offset')
        offset=str(update['update_id']+1)
        if state: state.value=str(max(int(state.value),int(offset)))
        else: db.add(BotState(key='offset',value=offset)); db.flush()


def main():
    token=os.getenv('TELEGRAM_BOT_TOKEN','')
    if not token:
        while True: time.sleep(60)
    allowed_chats()  # Fail closed on malformed configuration, without its values.
    telegram=Telegram(token); init_db(); username=''
    while True:
        try:
            if not username:
                username=telegram.call('getMe')['username']
                telegram.call('setMyCommands',commands=[{'command':'help','description':'ID и тип этого чата'},
                                                       {'command':'status','description':'Статус дня (для репетитора)'}])
            with Session.begin() as db: schedule_notifications(db)
            for _ in range(20):
                if not deliver(telegram): break
            with Session() as db:
                state=db.get(BotState,'offset'); offset=int(state.value) if state else 0
            updates=telegram.call('getUpdates',offset=offset,timeout=20,allowed_updates=['message','channel_post'])
            with Session.begin() as db: process_updates(db,updates,username)
        except Exception:
            time.sleep(5)

if __name__=='__main__': main()
