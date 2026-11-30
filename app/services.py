import json
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import calendar
from sqlalchemy import select
from .db import Schedule, DayLog, Attempt, Review, Warmup
from .content import Item, catalog
from .config import TIMEZONE

def today():
    return datetime.now(TIMEZONE).date()

def ensure_schedule(db,user_id):
    existing={s.day_id for s in db.scalars(select(Schedule).where(Schedule.user_id==user_id))}
    for d in catalog().values():
        if d.id not in existing: db.add(Schedule(user_id=user_id,day_id=d.id,date=d.date,access='auto'))
    db.flush()

def schedule_for(db,user_id):
    ensure_schedule(db,user_id)
    return {s.day_id:s for s in db.scalars(select(Schedule).where(Schedule.user_id==user_id).order_by(Schedule.date))}

def available(s):
    return s and s.access!='closed' and (s.access=='open' or s.date<=today().isoformat())

def get_log(db,user_id,day_id):
    log=db.scalar(select(DayLog).where(DayLog.user_id==user_id,DayLog.day_id==day_id))
    if not log:
        log=DayLog(user_id=user_id,day_id=day_id); db.add(log); db.flush()
    return log

def item_state(item, attempts):
    rows=[a for a in attempts if a.item_id==item.id]
    rows.sort(key=lambda a:a.number)
    latest=rows[-1] if rows else None
    terminal=bool(latest and (latest.correct==1 or len(rows)>=2 or item.kind=='manual'))
    state={'count':len(rows),'correct':latest.correct if latest else None,'done':terminal,'value':json.loads(latest.value) if latest else [],'comment':latest.comment if latest else ''}
    # Explicit allow-list: keys appear only after two failed attempts.
    if len(rows)>=2 and latest.correct==0:
        state['solution']=item.key or '; '.join(item.expected)
    return state

def queue_error(db,user_id,item,on=None):
    on=on or today()
    review=db.scalar(select(Review).where(Review.user_id==user_id,Review.item_id==item.id))
    if not review:
        db.add(Review(user_id=user_id,item_id=item.id,due=(on+timedelta(days=1)).isoformat(),snapshot=json.dumps(asdict(item),ensure_ascii=False)))

def advance_review(review,correct,on=None):
    on=on or today()
    if not correct:
        review.stage=0; review.closed=0; review.due=(on+timedelta(days=1)).isoformat()
    elif review.stage==0:
        review.stage=1; review.due=(on+timedelta(days=7)).isoformat()
    elif review.stage==1:
        review.stage=2; review.due=(on+timedelta(days=30)).isoformat()
    else: review.closed=1
    review.tries=0

def streak(logs):
    dates={datetime.fromisoformat(x.submitted).astimezone(TIMEZONE).date() for x in logs if x.submitted}
    current=today()
    if current not in dates: current-=timedelta(days=1)
    count=0
    while current in dates:
        count+=1; current-=timedelta(days=1)
    return count

def progress(db,user_id,month=None):
    schedule=schedule_for(db,user_id)
    logs=list(db.scalars(select(DayLog).where(DayLog.user_id==user_id)))
    attempts=list(db.scalars(select(Attempt).where(Attempt.user_id==user_id).order_by(Attempt.id)))
    warmups=list(db.scalars(select(Warmup).where(Warmup.user_id==user_id).order_by(Warmup.started)))
    month=month or (max(catalog().values(),key=lambda d:d.date).month)
    days=[d for d in catalog().values() if d.month==month]
    bylog={l.day_id:l for l in logs}
    answered={a.item_id for a in attempts}
    rows=[]
    for d in days:
        count=sum(i.id in answered for t in d.tasks for i in t.items); total=sum(len(t.items) for t in d.tasks)
        log=bylog.get(d.id); sch=schedule[d.id]
        status='done' if log and log.submitted and count==total and not any(t.unavailable for t in d.tasks) else ('partial' if count or (log and log.submitted) else ('missed' if sch.date<today().isoformat() else 'future'))
        rows.append({'day':d,'schedule':sch,'log':log,'count':count,'total':total,'status':status,'available':available(sch)})
    topics={}
    for a in attempts:
        if a.number!=1 or a.correct is None: continue
        s=topics.setdefault(a.topic,{'correct':0,'total':0}); s['total']+=1; s['correct']+=a.correct
    errors={}
    for a in attempts:
        if a.number==1 and a.correct==0: errors[a.topic]=errors.get(a.topic,0)+1
    year,monthnum=map(int,month.split('-'))
    first,length=calendar.monthrange(year,monthnum)
    cells=[None]*first
    for n in range(1,length+1):
        iso=f'{year:04}-{monthnum:02}-{n:02}'
        cells.append({'number':n,'date':iso,'rows':[r for r in rows if r['schedule'].date==iso]})
    return {'calendar':cells,'month':month,'rows':rows,'logs':logs,'attempts':attempts,'warmups':warmups,'streak':streak(logs),'submitted':sum(bool(r['log'] and r['log'].submitted) for r in rows),'topics':topics,'errors':sorted(errors.items(),key=lambda x:-x[1])}
