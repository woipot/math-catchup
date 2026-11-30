"""Build Russian notifications and enqueue them in the caller's transaction."""
from collections import Counter
from datetime import datetime, timedelta
import os
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from .config import TIMEZONE
from .content import catalog, lookup
from .db import Outbox, Schedule, DayLog, Warmup, Attempt, Photo, PaperMark, Chat, User


def enqueue(db, key, body, audience='tutor'):
    # Resolve actual chat IDs in the bot, whose .env can change independently
    # of site. Keep a durable role row to deduplicate repeated site events.
    if audience not in ('tutor', 'student'): raise ValueError('Неизвестная роль')
    db.execute(insert(Outbox).values(event_key=key,chat_id='role:'+audience,
               audience=audience,body=body[:4000])
               .on_conflict_do_nothing(index_elements=['event_key','chat_id']))


def codex_login_notice(db):
    # One durable tutor notice per local day, across students/site workers/restarts.
    day = datetime.now(TIMEZONE).date().isoformat()
    enqueue(db, 'codex-login:'+day,
            'ИИ-помощник потерял вход в Codex — выполните вход заново\n'
            'На сервере остановите ai: docker compose stop ai\n'
            'Команда из DEPLOY.md (раздел 5, подставьте свои значения):\n'
            'docker run --rm -it --user 10001:10001 '
            '-e CODEX_HOME=/login -e HOME=/tmp '
            "--network '<EGRESS_NETWORK>' -e HTTPS_PROXY='<UPSTREAM_PROXY>' "
            "-v '<CODEX_HOME_PATH>:/login:rw' math-journal-ai codex login --device-auth\n"
            'Без upstream: уберите HTTPS_PROXY, используйте --network bridge.\n'
            'После входа: docker compose up -d ai', audience='tutor')


def link(uid, day_id=''):
    return os.getenv('PUBLIC_URL','http://localhost:8410').rstrip('/')+f'/tutor/student/{uid}'+(f'/day/{day_id}' if day_id else '')


def label(day): return f'Н{day.week}·Д{day.number}'
def mode(value): return {'paper':'бумага','site':'сайт'}.get(value,'ещё не выбран')
def rows(db, cls, uid, day_id):
    return list(db.scalars(select(cls).where(cls.user_id==uid,cls.day_id==day_id)))


def warmup_notice(db, uid, day, selected=None):
    runs=rows(db,Warmup,uid,day.id)
    tasks=[t for t in day.tasks if t.warmup]
    if not tasks or not all(any(r.task_id==t.id and r.finished for r in runs) for t in tasks): return
    seconds=sum(r.seconds or 0 for r in runs)
    total=sum(len(t.items) for t in tasks)
    body=f'🟢 Разминка {label(day)}: {seconds//60}:{seconds%60:02}, ошибок {sum(r.errors or 0 for r in runs)} (из {total})'
    if selected: body+=f'\nрежим: {mode(selected)}'
    body+='\n'+link(uid,day.id)
    key=f'warmup:{uid}:{day.id}'
    # If delivery has not happened yet, fold a subsequent mode choice into it.
    if selected:
        for out in db.scalars(select(Outbox).where(Outbox.event_key==key,Outbox.sent.is_(None),Outbox.attempts==0)):
            out.body=body
    enqueue(db,key,body)
    if selected and db.scalar(select(Outbox.id).where(Outbox.event_key==key,~Outbox.chat_id.startswith('role:'),(Outbox.sent.is_not(None) | (Outbox.attempts>0)))): enqueue(db,f'mode:{uid}:{day.id}:{selected}',f'{label(day)} · режим: {mode(selected)}\n'+link(uid,day.id))


def accuracy(attempts):
    first=[a for a in attempts if a.number==1 and a.correct is not None]
    return f'{round(100*sum(a.correct==1 for a in first)/len(first))}%' if first else 'нет данных'


def submission_notice(db, uid, day, log):
    attempts=rows(db,Attempt,uid,day.id)
    body=f'✅ День сдан {label(day)}\n{log.minutes} мин · {log.feeling} · режим: {mode(log.mode)}\nНепонятно: {log.reflection.strip()[:1400] or "не указано"}'
    if log.mode=='paper': body+=f'\n📷 {len(rows(db,Photo,uid,day.id))} фото ждут проверки'
    else: body+=f'\nТочность первой попытки: {accuracy(attempts)} · ошибок: {sum(a.correct==0 for a in attempts)}'
    hints=list(db.scalars(select(Chat).where(Chat.user_id==uid,Chat.role=='assistant',Chat.hint_level.is_not(None))))
    tids={t.id for t in day.tasks}
    levels=Counter(h.hint_level for h in hints if h.task_id in tids)
    if levels: body+='\nИИ: '+str(sum(levels.values()))+' подсказок; '+', '.join(f'уровень {n}: {c}' for n,c in sorted(levels.items()))
    enqueue(db,f'submitted:{uid}:{day.id}',body+'\n'+link(uid,day.id))


def weekly_text(db, uid, start, end):
    planned=list(db.scalars(select(Schedule).where(Schedule.user_id==uid,Schedule.date>=start.isoformat(),Schedule.date<=end.isoformat(),Schedule.access!='closed')))
    ids={s.day_id for s in planned}
    logs=[x for x in db.scalars(select(DayLog).where(DayLog.user_id==uid)) if x.day_id in ids and x.submitted]
    attempts=[x for x in db.scalars(select(Attempt).where(Attempt.user_id==uid)) if x.day_id in ids]
    runs=[x for x in db.scalars(select(Warmup).where(Warmup.user_id==uid).order_by(Warmup.day_id)) if x.day_id in ids and x.finished]
    peak=max([r.seconds or 0 for r in runs]+[1]); glyphs='▁▂▃▅▇'
    times=' '.join(f'{catalog()[r.day_id].number}:{(r.seconds or 0)//60}:{(r.seconds or 0)%60:02}' for r in runs if r.day_id in catalog())
    graph=''.join(glyphs[min(4,int(4*(r.seconds or 0)/peak))] for r in runs) or '—'
    errors=Counter(a.topic for a in attempts if a.correct==0)
    items=lookup()[2]
    facts=Counter(items[a.item_id][2].text for a in attempts if a.correct==0 and a.item_id in items and items[a.item_id][1].table)
    pending=0
    for log in logs:
        d=catalog().get(log.day_id)
        if log.mode=='paper' and d:
            needed={t.id for t in d.tasks if not t.warmup and not t.bonus}
            marked={m.task_id for m in rows(db,PaperMark,uid,d.id)}
            pending+=bool(needed-marked)
    controls=[]
    for s in planned:
        d=catalog().get(s.day_id)
        control_ids={t.id for t in d.tasks if t.control and not t.warmup and not t.bonus} if d else set()
        if control_ids:
            log=next((l for l in logs if l.day_id==d.id),None)
            if not log: result='не сдана'
            elif log.mode=='paper':
                marks=[m for m in rows(db,PaperMark,uid,d.id) if m.task_id in control_ids]
                result=f'бумага: проверено {len(marks)}, верно {sum(m.result=="correct" for m in marks)}'
            else: result=accuracy([a for a in attempts if a.day_id==d.id and a.task_id in control_ids])
            controls.append(f'{label(d)}: {result}')
    return (f'📊 Неделя {start:%d.%m}–{end:%d.%m}\nСдано {len(logs)} из {len(planned)} · {sum(l.minutes or 0 for l in logs)} мин'
            f'\nРазминка {graph}\nДень:мин:сек {times or "—"}\nТочность: {accuracy(attempts)}'
            '\nЧастые ошибки: '+('; '.join(f'{t}: {n}' for t,n in errors.most_common(3)) or 'нет')+
            '\nТрудные факты: '+('; '.join(f'{t}: {n}' for t,n in facts.most_common(5)) or 'нет')+
            f'\nБумажных дней ждут проверки: {pending}\nКонтрольная: '+('; '.join(controls) or 'не назначена')+'\n'+link(uid))


def schedule_notifications(db, current=None):
    current=(current or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    date=current.date()
    if current.strftime('%H:%M')>=os.getenv('NOTIFY_REMINDER_TIME','20:00'):
        planned=db.scalars(select(Schedule).where(Schedule.date==date.isoformat(),Schedule.access!='closed'))
        for s in planned:
            d=catalog().get(s.day_id)
            log=db.scalar(select(DayLog).where(DayLog.user_id==s.user_id,DayLog.day_id==s.day_id))
            # Opening the page creates a log and counts as starting the day.
            if d and not log:
                key=f'reminder:{s.user_id}:{s.day_id}:{date}'
                enqueue(db,key,f'⏰ Сегодня {label(d)} ещё не начат\n'+link(s.user_id,s.day_id))
                url=os.getenv('PUBLIC_URL','http://localhost:8410').rstrip('/')+'/day/'+s.day_id
                enqueue(db,key,f'⏰ Сегодня {label(d)} ещё не начат\n'+url,audience='student')
    weekday, clock=os.getenv('NOTIFY_WEEKLY','sun 19:00').split()
    if current.weekday()==['mon','tue','wed','thu','fri','sat','sun'].index(weekday.lower()) and current.strftime('%H:%M')>=clock:
        start=date-timedelta(days=current.weekday())
        users=set(db.scalars(select(Schedule.user_id)))
        for uid in users:
            enqueue(db,f'weekly:{uid}:{start}',weekly_text(db,uid,start,date))


def status_text(db, current=None):
    date=(current or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date().isoformat()
    lines=[f'Сегодня, {date}']
    for pupil in db.scalars(select(User).where(User.role=='student').order_by(User.id)):
        planned=list(db.scalars(select(Schedule).where(Schedule.user_id==pupil.id,
                           Schedule.date==date,Schedule.access!='closed')))
        if not planned:
            lines.append(f'{pupil.name}: день не назначен')
        for schedule in planned:
            day=catalog().get(schedule.day_id)
            if not day: continue
            log=db.scalar(select(DayLog).where(DayLog.user_id==pupil.id,DayLog.day_id==day.id))
            state='сдан' if log and log.submitted else 'начат' if log else 'не начат'
            runs=rows(db,Warmup,pupil.id,day.id)
            tasks=[t for t in day.tasks if t.warmup]
            warmup=('пропущена' if log and log.warmup_skipped else
                    'завершена' if tasks and all(any(r.task_id==t.id and r.finished for r in runs) for t in tasks) else
                    'начата' if runs else 'не начата' if tasks else 'нет')
            lines.append(f'{pupil.name} · {label(day)}: {state}; разминка: {warmup}; режим: {mode(log.mode if log else None)}')
    return '\n'.join(lines)[:4000]
