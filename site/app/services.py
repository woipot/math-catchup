import json
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import calendar
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from .db import Schedule, DayLog, Attempt, Review, Warmup, PaperMark
from .content import Item, catalog
from .config import TIMEZONE
from .answers import item_state

def today():
    return datetime.now(TIMEZONE).date()

def ensure_schedule(db,user_id):
    existing={s.day_id:s for s in db.scalars(select(Schedule).where(Schedule.user_id==user_id))}
    for d in catalog().values():
        row=existing.get(d.id)
        if row is None:
            db.execute(insert(Schedule).values(user_id=user_id,day_id=d.id,date=d.date,source_date=d.date,access='auto').on_conflict_do_nothing(index_elements=['user_id','day_id']))
        else:
            # v1 had only four holiday days, on 28–31 December. Preserve tutor
            # overrides; move only the old automatic date of holiday day 4.
            previous=row.source_date or ('2026-12-31' if d.id=='2026-12-w5-d4' else d.date)
            if row.access=='auto' and row.date==previous: row.date=d.date
            row.source_date=d.date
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

def queue_error(db,user_id,item,on=None,reset=False):
    on=on or today()
    review=db.scalar(select(Review).where(Review.user_id==user_id,Review.item_id==item.id))
    if not review:
        db.add(Review(user_id=user_id,item_id=item.id,due=(on+timedelta(days=1)).isoformat(),snapshot=json.dumps(asdict(item),ensure_ascii=False)))
    elif reset:
        review.stage=0; review.closed=0; review.tries=0; review.waiting=0
        review.due=(on+timedelta(days=1)).isoformat()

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
    marks=list(db.scalars(select(PaperMark).where(PaperMark.user_id==user_id)))
    paper_scores={m.task_id:{'correct':1,'partial':0.5,'wrong':0}[m.result] for m in marks}
    months=sorted({d.month for d in catalog().values()}|{s.date[:7] for s in schedule.values()})
    current=today().strftime('%Y-%m')
    month=month or (current if current in months else next((m for m in months if m>current),months[-1]))
    days=sorted((d for d in catalog().values() if schedule[d.id].date[:7]==month),key=lambda d:(schedule[d.id].date,d.week,d.number))
    selected_ids={d.id for d in days}
    bylog={l.day_id:l for l in logs}
    answered={a.item_id for a in attempts}
    first_checked={a.item_id:a.correct for a in attempts if a.number==1 and a.correct is not None}
    rows=[]
    for d in days:
        required_tasks=[t for t in d.tasks if not t.bonus]
        count=sum(i.id in answered for t in required_tasks for i in t.items); total=sum(len(t.items) for t in required_tasks)
        log=bylog.get(d.id); sch=schedule[d.id]
        done=bool(log and log.submitted and (log.mode=='paper' or count==total) and not any(t.unavailable for t in required_tasks))
        status='done' if done else ('partial' if count or (log and log.submitted) else ('missed' if sch.date<today().isoformat() else 'future'))
        day_accuracy=None
        if log and log.submitted:
            if log.mode=='paper':
                scores=[paper_scores[t.id] for t in required_tasks if t.id in paper_scores for _ in t.items]
            else:
                scores=[first_checked[i.id] for t in required_tasks for i in t.items if i.id in first_checked]
            if scores:
                day_accuracy=round(100*sum(scores)/len(scores))
        rows.append({'day':d,'schedule':sch,'log':log,'count':count,'total':total,'status':status,'available':available(sch),'accuracy':day_accuracy})
    month_attempts=[a for a in attempts if a.day_id in selected_ids]
    month_warmups=[w for w in warmups if w.day_id in selected_ids]
    topics={}; sources={}; errors={}
    def accuracy(topic,score,source):
        for group,key in ((topics,topic),(sources,source)):
            s=group.setdefault(key,{'correct':0,'total':0}); s['total']+=1; s['correct']+=score
        if score<1: errors[topic]=errors.get(topic,0)+1
    for a in month_attempts:
        if a.number!=1 or a.correct is None or a.task_id in paper_scores: continue
        accuracy(a.topic,a.correct,'Сайт, первая попытка')
    tasks={t.id:t for d in days for t in d.tasks}
    for m in marks:
        if m.day_id not in selected_ids or m.task_id not in tasks: continue
        for item in tasks[m.task_id].items:
            accuracy(item.topic,paper_scores[m.task_id],'Бумага, проверка репетитора')
    year,monthnum=map(int,month.split('-'))
    first,length=calendar.monthrange(year,monthnum)
    cells=[None]*first
    for n in range(1,length+1):
        iso=f'{year:04}-{monthnum:02}-{n:02}'
        cells.append({'number':n,'date':iso,'rows':[r for r in rows if r['schedule'].date==iso]})
    return {'calendar':cells,'month':month,'rows':rows,'logs':[l for l in logs if l.day_id in selected_ids],'attempts':month_attempts,'warmups':month_warmups,'streak':streak(logs),'submitted':sum(bool(r['log'] and r['log'].submitted) for r in rows),'topics':topics,'sources':sources,'errors':sorted(errors.items(),key=lambda x:-x[1])}
