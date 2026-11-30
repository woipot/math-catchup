"""Durable single-consumer Telegram worker. No network activity without a token."""
from datetime import datetime, timedelta, timezone
import os
import sys
import time
import httpx
from sqlalchemy import select, text
from .db import Session, init_db, Outbox, BotState
from .notifications import enqueue, schedule_notifications

class DeliveryError(Exception):
    def __init__(self, retry_after=0): self.retry_after=retry_after

class Telegram:
    def __init__(self, token): self.base='https://api.telegram.org/bot'+token+'/'
    def call(self, method, **data):
        # Never log response bodies, URLs, tokens or HTTP exception strings.
        try:
            response=httpx.post(self.base+method,json=data,timeout=30 if method=='getUpdates' else 10)
            payload=response.json()
            if not payload.get('ok'): raise DeliveryError(payload.get('parameters',{}).get('retry_after',0))
            return payload['result']
        except (httpx.HTTPError,ValueError): raise DeliveryError() from None
    def send(self, chat, body):
        return self.call('sendMessage',chat_id=chat,text=body,link_preview_options={'is_disabled':True})['message_id']


def deliver(telegram, current=None):
    current=current or datetime.now(timezone.utc)
    # Claim under a short SQLite transaction. A lease lets another worker retry
    # after a crash, while a slow Telegram request never holds the journal lock.
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        row=db.scalar(select(Outbox).where(Outbox.sent.is_(None),Outbox.available_at<=current.isoformat()).order_by(Outbox.id).limit(1))
        if row is None: db.rollback(); return False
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


def process_updates(db, updates):
    allowed={os.getenv(k,'').strip() for k in ('TELEGRAM_TUTOR_CHAT_ID','TELEGRAM_STUDENT_CHAT_ID')}-{''}
    for update in updates:
        message=update.get('message',{})
        chat=str(message.get('chat',{}).get('id',''))
        command=message.get('text','').split()
        if chat in allowed and command and command[0].split('@')[0]=='/start':
            # Explicit destination, never broadcast /start to another chat.
            from sqlalchemy.dialects.sqlite import insert
            db.execute(insert(Outbox).values(event_key='start:'+str(update['update_id']),chat_id=chat,
                       body=f'Ваш chat id: {chat}\nУведомления математики подключены.').on_conflict_do_nothing(index_elements=['event_key','chat_id']))
        state=db.get(BotState,'offset')
        offset=str(update['update_id']+1)
        if state: state.value=str(max(int(state.value),int(offset)))
        else: db.add(BotState(key='offset',value=offset)); db.flush()


def main():
    token=os.getenv('TELEGRAM_BOT_TOKEN','')
    if not token:
        while True: time.sleep(60)
    telegram=Telegram(token); init_db()
    if sys.argv[1:]==['chat-ids']:
        # Bootstrap: prints IDs only; no reply to unconfigured chats.
        updates=telegram.call('getUpdates',timeout=0)
        print('\n'.join(sorted({str(u.get('message',{}).get('chat',{}).get('id','')) for u in updates})) or 'Нет сообщений. Сначала отправьте /start боту.')
        return
    while True:
        try:
            with Session.begin() as db: schedule_notifications(db)
            for _ in range(20):
                if not deliver(telegram): break
            with Session() as db:
                state=db.get(BotState,'offset'); offset=int(state.value) if state else 0
            updates=telegram.call('getUpdates',offset=offset,timeout=20,allowed_updates=['message'])
            with Session.begin() as db: process_updates(db,updates)
        except Exception:
            time.sleep(5)

if __name__=='__main__': main()
