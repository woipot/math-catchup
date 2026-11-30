import json
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import calendar
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from .db import Schedule, DayLog, Attempt, Review, Warmup
from .content import Item, catalog
from .config import TIMEZONE
from .answers import item_state

def today():
    return datetime.now(TIMEZONE).date()

def ensure_schedule(db,user_id):
    existing={s.day_id for s in db.scalars(select(Schedule).where(Schedule.user_id==user_id))}
    for d in catalog().values():
        if d.id not in existing:
            db.execute(insert(Schedule).values(user_id=user_id,day_id=d.id,date=d.date,access='auto').on_conflict_do_nothing(index_elements=['user_id','day_id']))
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

def queue_error(db,user_id,item,on=None):
    on=on or today()
    review=db.scalar(select(Review).where(Review.user_id==user_id,Review.item_id==item.id))
    if not review:
        db.add(Review(user_id=user_id,item_id=item.id,due=(on+timedelta(days=1)).isoformat(),snapshot=json.dumps(asdict(item),ensure_ascii=False)))

def advance_review(review,correct,on=None):
    from .repetition import advance_review as advance
    advance(review,correct,on or today())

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
    months=sorted({d.month for d in catalog().values()}|{s.date[:7] for s in schedule.values()})
    current=today().strftime('%Y-%m')
    month=month or (current if current in months else next((m for m in months if m>current),months[-1]))
    days=sorted((d for d in catalog().values() if schedule[d.id].date[:7]==month),key=lambda d:(schedule[d.id].date,d.week,d.number))
    selected_ids={d.id for d in days}
    bylog={l.day_id:l for l in logs}
    answered={a.item_id for a in attempts}
    rows=[]
    for d in days:
        count=sum(i.id in answered for t in d.tasks for i in t.items); total=sum(len(t.items) for t in d.tasks)
        log=bylog.get(d.id); sch=schedule[d.id]
        status='done' if log and log.submitted and count==total and not any(t.unavailable for t in d.tasks) else ('partial' if count or (log and log.submitted) else ('missed' if sch.date<today().isoformat() else 'future'))
        rows.append({'day':d,'schedule':sch,'log':log,'count':count,'total':total,'status':status,'available':available(sch)})
    month_attempts=[a for a in attempts if a.day_id in selected_ids]
    month_warmups=[w for w in warmups if w.day_id in selected_ids]
    topics={}
    for a in month_attempts:
        if a.number!=1 or a.correct is None: continue
        s=topics.setdefault(a.topic,{'correct':0,'total':0}); s['total']+=1; s['correct']+=a.correct
    errors={}
    for a in month_attempts:
        if a.number==1 and a.correct==0: errors[a.topic]=errors.get(a.topic,0)+1
    year,monthnum=map(int,month.split('-'))
    first,length=calendar.monthrange(year,monthnum)
    cells=[None]*first
    for n in range(1,length+1):
        iso=f'{year:04}-{monthnum:02}-{n:02}'
        cells.append({'number':n,'date':iso,'rows':[r for r in rows if r['schedule'].date==iso]})
    return {'calendar':cells,'month':month,'rows':rows,'logs':[l for l in logs if l.day_id in selected_ids],'attempts':month_attempts,'warmups':month_warmups,'streak':streak(logs),'submitted':sum(bool(r['log'] and r['log'].submitted) for r in rows),'topics':topics,'errors':sorted(errors.items(),key=lambda x:-x[1])}
