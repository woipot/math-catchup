import csv
import io
import json
import logging
import secrets
import warnings
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select, delete, text, func
from sqlalchemy.exc import IntegrityError
from . import config
from .db import Session, init_db, User, LoginSession, LoginFailure, DayLog, Attempt, Review, ReviewAttempt, Warmup, Photo, Chat, Schedule, now
from .security import authenticate, csrf, user, student, tutor, owned_student, new_session, token_hash, verify_password, hash_password, signer, DUMMY
from .content import catalog, lookup, render_text, Item, check, student_task_text
from .services import today, schedule_for, available, get_log, item_state, queue_error, advance_review, progress as build_progress
from .answers import solution_text
from .backup import start_worker
from .ai import explain

@asynccontextmanager
async def lifespan(app):
    init_db(); catalog(); stop=start_worker()
    yield
    stop.set(); stop.worker.join(timeout=5)

app=FastAPI(title='Математика — журнал и задания',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None,redirect_slashes=False)
app.mount('/static',StaticFiles(directory=config.ROOT/'app/static'),name='static')
templates=Jinja2Templates(directory=config.ROOT/'app/templates')
templates.env.filters['math']=render_text
templates.env.filters['jsonloads']=json.loads

def db_session():
    with Session() as db:
        try:
            yield db; db.commit()
        except Exception:
            db.rollback(); raise

@app.middleware('http')
async def session_and_headers(request,call_next):
    authenticate(request)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    response.headers['Cache-Control']='no-store'
    return response

@app.exception_handler(HTTPException)
async def errors(request,exc):
    if exc.status_code==401 and 'text/html' in request.headers.get('accept',''):
        return RedirectResponse('/login',status_code=303)
    if request.url.path.startswith('/api/') or 'application/json' in request.headers.get('content-type',''):
        return JSONResponse({'detail':exc.detail},status_code=exc.status_code)
    return page(request,'error.html',status_code=exc.status_code,message=exc.detail)

def page(request,name,status_code=200,**context):
    return templates.TemplateResponse(request=request,name=name,context={'user':request.state.user,'csrf':request.state.csrf,'today':today().isoformat(),**context},status_code=status_code)

def lesson_access(db,uid,day_id):
    day=catalog().get(day_id)
    if not day: raise HTTPException(404,'День не найден')
    s=schedule_for(db,uid).get(day_id)
    if not available(s): raise HTTPException(403,'Этот день пока закрыт. Обратись к репетитору.')
    return day

def lock(db):
    # Serialize read-modify-write operations: two tabs cannot create a third try.
    db.execute(text('BEGIN IMMEDIATE'))

def month_choices(db,uid):
    return sorted({d.month for d in catalog().values()}|{s.date[:7] for s in schedule_for(db,uid).values()})

def progress(db,uid,month=None):
    if month and month not in month_choices(db,uid): raise HTTPException(422,'Такого месяца в плане нет')
    return build_progress(db,uid,month)

def attempts_for(db,uid,day_id):
    return list(db.scalars(select(Attempt).where(Attempt.user_id==uid,Attempt.day_id==day_id).order_by(Attempt.id)))

@app.get('/health')
def health(db=Depends(db_session,scope="function")):
    db.execute(text('SELECT 1'))
    return {'status':'ok'}

@app.get('/')
def index(request:Request):
    u=request.state.user
    return RedirectResponse('/login' if not u else ('/tutor' if u.role=='tutor' else '/today'),status_code=303)

@app.get('/login',response_class=HTMLResponse)
def login_page(request:Request):
    if request.state.user: return RedirectResponse('/',status_code=303)
    nonce=secrets.token_urlsafe(32); request.state.csrf=nonce
    response=page(request,'login.html',error='')
    response.set_cookie('math_login',signer.dumps(nonce),max_age=3600,httponly=True,secure=config.COOKIE_SECURE,samesite='strict')
    return response

@app.post('/login',dependencies=[Depends(csrf)])
async def login(request:Request,db=Depends(db_session,scope="function")):
    form=await request.form(); login=str(form.get('login','')).strip()[:80]; password=str(form.get('password',''))[:201]
    address=request.client.host if request.client else 'local'
    lock(db)
    cutoff=(datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
    db.execute(delete(LoginFailure).where(LoginFailure.created<cutoff))
    count=db.scalar(select(func.count()).select_from(LoginFailure).where(LoginFailure.address==address))
    if count>=15: raise HTTPException(429,'Слишком много попыток. Попробуйте через 15 минут.')
    account=db.scalar(select(User).where(User.login==login))
    if not verify_password(account.password if account else DUMMY,password) or not account:
        db.add(LoginFailure(address=address)); db.commit()
        request.state.csrf=signer.loads(request.cookies.get('math_login',''),max_age=3600)
        return page(request,'login.html',status_code=400,error='Не подошли логин или пароль. Попробуй ещё раз.')
    raw=new_session(db,account.id)
    response=RedirectResponse('/',status_code=303)
    response.set_cookie('math_session',raw,max_age=14*86400,httponly=True,secure=config.COOKIE_SECURE,samesite='lax')
    response.delete_cookie('math_login')
    return response

@app.post('/logout',dependencies=[Depends(csrf)])
def logout(request:Request,db=Depends(db_session,scope="function")):
    db.execute(delete(LoginSession).where(LoginSession.token==token_hash(request.cookies.get('math_session',''))))
    response=RedirectResponse('/login',status_code=303); response.delete_cookie('math_session'); return response

@app.get('/today')
def today_page(request:Request,u=Depends(student),db=Depends(db_session,scope="function"),month:str=''):
    p=progress(db,u.id,month or None)
    open_rows=[r for r in p['rows'] if r['available'] and not (r['log'] and r['log'].submitted)]
    chosen=next((r for r in open_rows if r['schedule'].date==today().isoformat()),open_rows[-1] if open_rows else None)
    due=list(db.scalars(select(Review).where(Review.user_id==u.id,Review.closed==0,Review.due<=today().isoformat())))
    review_cards=[{'id':r.id,'item':Item(**json.loads(r.snapshot)).public(),'stage':r.stage} for r in due]
    return page(request,'today.html',p=p,chosen=chosen,reviews=review_cards,months=month_choices(db,u.id))

@app.get('/day/{day_id}')
def day_page(day_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    day=lesson_access(db,u.id,day_id); log=get_log(db,u.id,day_id)
    attempts=attempts_for(db,u.id,day_id)
    states={i.id:item_state(i,attempts) for t in day.tasks for i in t.items}
    photos=list(db.scalars(select(Photo).where(Photo.user_id==u.id,Photo.day_id==day_id)))
    # Templates receive student DTOs only: neither Item.expected nor Item.key.
    sections=[]
    for s in day.sections:
        blocks=[]
        for b in s['blocks']:
            if 'task' not in b: blocks.append(b); continue
            t=b['task']; blocks.append({'kind':'task','task':{'id':t.id,'number':t.number,'intro':t.intro,'warmup':t.warmup,'table':t.table,'unavailable':t.unavailable,'items':[i.public() for i in t.items]}})
        sections.append({'title':s['title'],'blocks':blocks})
    return page(request,'day.html',day={'id':day.id,'title':day.title,'week':day.week,'number':day.number,'month':day.month},sections=sections,states=states,photos=photos,log=log,completed=sum(v['done'] for v in states.values()),total=len(states))

@app.post('/api/item/{item_id}',dependencies=[Depends(csrf)])
async def answer(item_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[2].get(item_id)
    if not entry: raise HTTPException(404,'Пункт не найден')
    data=await request.json(); values=data.get('values')
    if not isinstance(values,list) or not 1<=len(values)<=10 or any(not isinstance(v,str) or len(v)>3000 or not v.strip() for v in values): raise HTTPException(422,'Заполни все поля ответа')
    lock(db); day,task,item=entry; lesson_access(db,u.id,day.id)
    if task.warmup:
        run=db.scalar(select(Warmup).where(Warmup.user_id==u.id,Warmup.task_id==task.id))
        if not run or run.finished: raise HTTPException(409,'Сначала начни разминку')
    old=attempts_for(db,u.id,day.id); state=item_state(item,old)
    if state['done']: raise HTTPException(409,'Этот пункт уже сохранён')
    get_log(db,u.id,day.id)
    result=check(item,values)
    row=Attempt(user_id=u.id,item_id=item.id,day_id=day.id,task_id=task.id,number=state['count']+1,value=json.dumps(values,ensure_ascii=False),correct=None if result is None else int(result),topic=item.topic)
    db.add(row); db.flush()
    if row.number==1 and result is False: queue_error(db,u.id,item)
    return item_state(item,old+[row])

@app.get('/trainer/{task_id}')
def trainer_page(task_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[1].get(task_id)
    if not entry: raise HTTPException(404,'Разминка не найдена')
    day,task=entry; lesson_access(db,u.id,day.id)
    if not task.warmup: raise HTTPException(400,'Это задание не является разминкой')
    attempts=attempts_for(db,u.id,day.id)
    run=db.scalar(select(Warmup).where(Warmup.user_id==u.id,Warmup.task_id==task.id))
    public={'id':task.id,'table':task.table,'items':[i.public() for i in task.items]}
    return page(request,'trainer.html',day={'id':day.id,'title':day.title},task=public,states={i.id:item_state(i,attempts) for i in task.items},run=run)

@app.post('/api/trainer/{task_id}/start',dependencies=[Depends(csrf)])
def start_trainer(task_id:str,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[1].get(task_id)
    if not entry or not entry[1].warmup: raise HTTPException(404,'Разминка не найдена')
    lock(db); day,task=entry; lesson_access(db,u.id,day.id); get_log(db,u.id,day.id)
    run=db.scalar(select(Warmup).where(Warmup.user_id==u.id,Warmup.task_id==task_id))
    if not run:
        run=Warmup(user_id=u.id,task_id=task_id,day_id=day.id); db.add(run); db.flush()
    return {'started':run.started,'finished':run.finished,'seconds':run.seconds,'errors':run.errors}

@app.post('/api/trainer/{task_id}/finish',dependencies=[Depends(csrf)])
def finish_trainer(task_id:str,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[1].get(task_id)
    if not entry: raise HTTPException(404,'Разминка не найдена')
    lock(db); day,task=entry; lesson_access(db,u.id,day.id)
    run=db.scalar(select(Warmup).where(Warmup.user_id==u.id,Warmup.task_id==task_id))
    attempts=attempts_for(db,u.id,day.id)
    if not run or not all(item_state(i,attempts)['done'] for i in task.items): raise HTTPException(409,'Сначала закончи все примеры разминки')
    if not run.finished:
        run.finished=now(); run.seconds=max(1,int((datetime.fromisoformat(run.finished)-datetime.fromisoformat(run.started)).total_seconds()))
        run.errors=sum(a.number==1 and a.correct==0 and a.task_id==task_id for a in attempts)
    return {'seconds':run.seconds,'errors':run.errors}

@app.post('/api/photo/{task_id}',dependencies=[Depends(csrf)])
async def upload(task_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[1].get(task_id)
    if not entry: raise HTTPException(404,'Задание не найдено')
    form=await request.form(); files=form.getlist('photos')
    if not 1<=len(files)<=3: raise HTTPException(422,'Выбери от 1 до 3 фотографий')
    # Read at most 8 MiB per file; a request-body cap also applies at the ASGI boundary.
    converted=[]
    for f in files:
        if not hasattr(f,'read') or f.content_type not in ('image/jpeg','image/png','image/webp'): raise HTTPException(422,'Подходят JPEG, PNG и WebP')
        raw=await f.read(config.MAX_UPLOAD+1)
        if len(raw)>config.MAX_UPLOAD: raise HTTPException(413,'Фото больше 8 МБ')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as image:
                    if image.format not in ('JPEG','PNG','WEBP'): raise ValueError()
                    from PIL import ImageOps
                    image=ImageOps.exif_transpose(image).convert('RGB'); image.thumbnail((1600,1600)); out=io.BytesIO(); image.save(out,format='JPEG',quality=85); converted.append(out.getvalue())
        except (UnidentifiedImageError,ValueError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning): raise HTTPException(422,'Не удалось прочитать изображение')
    lock(db); day,task=entry; lesson_access(db,u.id,day.id)
    count=db.scalar(select(func.count()).select_from(Photo).where(Photo.user_id==u.id,Photo.task_id==task_id))
    if count+len(files)>3: raise HTTPException(422,'У задания уже есть фото. Всего можно 3.')
    folder=config.DATA/'uploads'; folder.mkdir(exist_ok=True)
    for data in converted:
        name=secrets.token_hex(20)+'.jpg'; (folder/name).write_bytes(data)
        db.add(Photo(user_id=u.id,day_id=day.id,task_id=task_id,filename=name))
    return {'message':'Фото сохранены'}

@app.get('/photo/{photo_id}')
def photo(photo_id:int,u=Depends(user),db=Depends(db_session,scope="function")):
    p=db.get(Photo,photo_id)
    if not p: raise HTTPException(404,'Фото не найдено')
    owner=db.get(User,p.user_id)
    if p.user_id!=u.id and not (u.role=='tutor' and owner.tutor_id==u.id): raise HTTPException(404,'Фото не найдено')
    path=config.DATA/'uploads'/p.filename
    if not path.is_file(): raise HTTPException(404,'Файл фото не найден в хранилище')
    return FileResponse(path,media_type='image/jpeg',headers={'Content-Disposition':'inline'})

@app.post('/day/{day_id}/submit',dependencies=[Depends(csrf)])
async def submit(day_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    form=await request.form(); feeling=form.get('feeling'); reflection=str(form.get('reflection',''))[:4000]
    if feeling not in ('легко','нормально','трудно'): raise HTTPException(422,'Выбери самооценку')
    lock(db); lesson_access(db,u.id,day_id); log=get_log(db,u.id,day_id)
    if log.submitted: raise HTTPException(409,'День уже сдан')
    auto=max(1,int((datetime.now(timezone.utc)-datetime.fromisoformat(log.started)).total_seconds()/60))
    raw=str(form.get('minutes','')).strip()
    try: minutes=int(raw) if raw else auto
    except ValueError: raise HTTPException(422,'Время нужно указать в минутах')
    if not 1<=minutes<=1440: raise HTTPException(422,'Время: от 1 до 1440 минут')
    log.auto_minutes=auto; log.minutes=minutes; log.feeling=feeling; log.reflection=reflection; log.submitted=now()
    return RedirectResponse('/today',status_code=303)

@app.get('/reviews')
def reviews_page(request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    rows=list(db.scalars(select(Review).where(Review.user_id==u.id,Review.closed==0,Review.due<=today().isoformat())))
    cards=[]
    for r in rows:
        last=db.scalar(select(ReviewAttempt).where(ReviewAttempt.review_id==r.id).order_by(ReviewAttempt.id.desc()).limit(1))
        cards.append({'review':{'id':r.id,'stage':r.stage,'tries':r.tries},'item':Item(**json.loads(r.snapshot)).public(),'state':{'done':bool(r.waiting),'count':1 if r.waiting else r.tries,'correct':None if r.waiting else 0 if r.tries else None,'value':json.loads(last.value) if r.waiting and last else [],'comment':last.comment if last else ''}})
    recent=db.execute(select(ReviewAttempt,Review).join(Review,ReviewAttempt.review_id==Review.id).where(Review.user_id==u.id).order_by(ReviewAttempt.id.desc()).limit(20)).all()
    history=[{'text':Item(**json.loads(r.snapshot)).text,'correct':a.correct,'comment':a.comment,'date':a.created[:10]} for a,r in recent]
    return page(request,'reviews.html',cards=cards,history=history)

@app.post('/api/review/{review_id}',dependencies=[Depends(csrf)])
async def review_answer(review_id:int,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    data=await request.json(); values=data.get('values')
    if not isinstance(values,list) or not 1<=len(values)<=10 or any(not isinstance(v,str) or not v.strip() or len(v)>3000 for v in values): raise HTTPException(422,'Заполни ответ')
    lock(db); r=db.get(Review,review_id)
    if not r or r.user_id!=u.id: raise HTTPException(404,'Повторение не найдено')
    if r.closed or r.waiting or r.due>today().isoformat(): raise HTTPException(409,'Этот пункт уже повторён')
    item=Item(**json.loads(r.snapshot))
    if item.kind=='manual':
        db.add(ReviewAttempt(review_id=r.id,value=json.dumps(values,ensure_ascii=False),correct=None)); r.waiting=1
        return {'correct':None,'done':True}
    result=bool(check(item,values)); tries=r.tries
    db.add(ReviewAttempt(review_id=r.id,value=json.dumps(values,ensure_ascii=False),correct=int(result)))
    response={'correct':result,'done':False}
    if result or tries>=1:
        advance_review(r,result and tries==0); response.update(done=True,due=None if r.closed else r.due)
        if not result: response['solution']=solution_text(item)
    else: r.tries=1
    return response

@app.get('/help/{task_id}')
def help_page(task_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function")):
    entry=lookup()[1].get(task_id)
    if not entry: raise HTTPException(404,'Задание не найдено')
    day,task=entry; lesson_access(db,u.id,day.id)
    messages=list(db.scalars(select(Chat).where(Chat.user_id==u.id,Chat.task_id==task_id).order_by(Chat.id)))
    return page(request,'help.html',day={'id':day.id,'title':day.title},task={'id':task.id,'number':task.number,'text':student_task_text(task)},messages=messages,connected=bool(__import__('os').getenv('OPENAI_API_KEY')),limit=config.AI_DAILY_LIMIT)

@app.post('/api/help/{task_id}',dependencies=[Depends(csrf)])
def help_message(task_id:str,request:Request,u=Depends(student),db=Depends(db_session,scope="function"),payload:dict=None):
    # JSON body is bound independently from cookies; the key stays on the server.
    entry=lookup()[1].get(task_id)
    if not entry: raise HTTPException(404,'Задание не найдено')
    value=str((payload or {}).get('message','')).strip()
    if not value or len(value)>2000: raise HTTPException(422,'Сообщение: от 1 до 2000 символов')
    lock(db); day,task=entry; lesson_access(db,u.id,day.id)
    count=db.scalar(select(func.count()).select_from(Chat).where(Chat.user_id==u.id,Chat.role=='user',Chat.date==today().isoformat()))
    if count>=config.AI_DAILY_LIMIT: raise HTTPException(429,'Сегодня лимит подсказок исчерпан. Продолжим завтра.')
    db.add(Chat(user_id=u.id,task_id=task_id,role='user',text=value,date=today().isoformat())); db.commit()
    messages=list(db.scalars(select(Chat).where(Chat.user_id==u.id,Chat.task_id==task_id).order_by(Chat.id)))
    try: result=explain(day,task,[{'role':m.role,'content':m.text} for m in messages])
    except Exception as exc:
        logging.warning('OpenAI request failed (%s)',type(exc).__name__); result='ИИ-помощник сейчас недоступен. Напиши репетитору или попробуй позже.'
    db.add(Chat(user_id=u.id,task_id=task_id,role='assistant',text=result,date=today().isoformat()))
    return {'message':result}

@app.get('/pdf/{month}/{filename}')
def pdf(month:str,filename:str,u=Depends(user)):
    if not __import__('re').fullmatch(r'20[0-9]{2}-[0-9]{2}',month): raise HTTPException(404,'PDF не найден')
    if '/' in filename or '\\' in filename or any(c in filename for c in '*?[]') or not filename.endswith('.pdf') or 'ответ' in filename.lower(): raise HTTPException(404,'PDF не найден')
    matches=list(config.CONTENT_ROOT.glob(month+'_*/'+filename))
    if not matches: raise HTTPException(404,'PDF пока не собран')
    return FileResponse(matches[0],media_type='application/pdf')

@app.get('/tutor')
def tutor_index(request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    pupils=list(db.scalars(select(User).where(User.tutor_id==u.id,User.role=='student')))
    cards=[{'student':p,'p':progress(db,p.id)} for p in pupils]
    return page(request,'tutor.html',cards=cards)

@app.post('/tutor/students',dependencies=[Depends(csrf)])
async def add_student(request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    f=await request.form(); login=str(f.get('login','')).strip(); name=str(f.get('name','')).strip()
    if not name or len(name)>100 or not __import__('re').fullmatch(r'[A-Za-z0-9_.-]{3,80}',login): raise HTTPException(422,'Имя до 100 символов; логин — 3–80 латинских букв, цифр, точек или дефисов')
    try: encoded=hash_password(str(f.get('password','')))
    except ValueError as e: raise HTTPException(422,str(e))
    if db.scalar(select(User).where(User.login==login)): raise HTTPException(409,'Такой логин уже занят')
    p=User(login=login,name=name,password=encoded,role='student',tutor_id=u.id); db.add(p); db.flush(); schedule_for(db,p.id)
    return RedirectResponse('/tutor/student/'+str(p.id),status_code=303)

@app.get('/tutor/student/{uid}')
def pupil_page(uid:int,request:Request,u=Depends(tutor),db=Depends(db_session,scope="function"),month:str=''):
    pupil=owned_student(db,u.id,uid); p=progress(db,uid,month or None)
    source_months={r['day'].month for r in p['rows']} or {p['month']}
    pdfs=[{'month':month,'name':pdf.name} for month in sorted(source_months) for pdf in sorted(config.CONTENT_ROOT.glob(month+'_*/'+ '*.pdf')) if 'ответ' not in pdf.name.lower()]
    finished=[w for w in p['warmups'] if w.finished]
    dates=schedule_for(db,uid); step=max(1,(len(finished)+7)//8)
    chart=[{'day':w.day_id,'seconds':w.seconds,'errors':w.errors,'label':dates[w.day_id].date[8:10]+'.'+dates[w.day_id].date[5:7],'show_label':n%step==0 or n==len(finished)-1} for n,w in enumerate(finished)]
    return page(request,'pupil.html',pupil=pupil,p=p,pdfs=pdfs,chart=chart,months=month_choices(db,uid))

@app.get('/tutor/student/{uid}/day/{day_id}')
def pupil_day(uid:int,day_id:str,request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    pupil=owned_student(db,u.id,uid); day=catalog().get(day_id)
    if not day: raise HTTPException(404,'День не найден')
    attempts=attempts_for(db,uid,day_id)
    photos=list(db.scalars(select(Photo).where(Photo.user_id==uid,Photo.day_id==day_id)))
    taskids=[t.id for t in day.tasks]
    messages=list(db.scalars(select(Chat).where(Chat.user_id==uid,Chat.task_id.in_(taskids)).order_by(Chat.id)))
    log=db.scalar(select(DayLog).where(DayLog.user_id==uid,DayLog.day_id==day_id))
    itemids=[i.id for t in day.tasks for i in t.items]
    reviews=list(db.scalars(select(Review).where(Review.user_id==uid,Review.item_id.in_(itemids))))
    reviewids=[r.id for r in reviews]
    review_attempts=list(db.scalars(select(ReviewAttempt).where(ReviewAttempt.review_id.in_(reviewids)).order_by(ReviewAttempt.id)))
    return page(request,'pupil_day.html',pupil=pupil,day=day,attempts=attempts,photos=photos,messages=messages,log=log,reviews=reviews,review_attempts=review_attempts)

@app.post('/tutor/attempt/{aid}',dependencies=[Depends(csrf)])
async def mark_attempt(aid:int,request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    f=await request.form(); a=db.get(Attempt,aid)
    if not a: raise HTTPException(404,'Ответ не найден')
    owned_student(db,u.id,a.user_id)
    if f.get('correct') not in ('0','1'): raise HTTPException(422,'Выберите результат проверки')
    a.correct=int(f['correct']); a.comment=str(f.get('comment',''))[:2000]
    if a.number==1 and a.correct==0:
        entry=lookup()[2].get(a.item_id)
        if entry: queue_error(db,a.user_id,entry[2])
    return RedirectResponse(f'/tutor/student/{a.user_id}/day/{a.day_id}#'+a.item_id,status_code=303)


@app.post('/tutor/review-attempt/{aid}',dependencies=[Depends(csrf)])
async def mark_review_attempt(aid:int,request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    f=await request.form(); a=db.get(ReviewAttempt,aid)
    if not a: raise HTTPException(404,'Повторение не найдено')
    r=db.get(Review,a.review_id); owned_student(db,u.id,r.user_id)
    if a.correct is not None: raise HTTPException(409,'Повторение уже проверено')
    if f.get('correct') not in ('0','1'): raise HTTPException(422,'Выберите результат проверки')
    a.correct=int(f['correct']); a.comment=str(f.get('comment',''))[:2000]; r.waiting=0
    advance_review(r,bool(a.correct))
    day_id=lookup()[2][r.item_id][0].id
    return RedirectResponse(f'/tutor/student/{r.user_id}/day/{day_id}#review-history',status_code=303)

@app.post('/tutor/student/{uid}/schedule/{day_id}',dependencies=[Depends(csrf)])
async def change_schedule(uid:int,day_id:str,request:Request,u=Depends(tutor),db=Depends(db_session,scope="function")):
    owned_student(db,u.id,uid); f=await request.form(); s=schedule_for(db,uid).get(day_id)
    if not s: raise HTTPException(404,'День не найден')
    try: when=date.fromisoformat(str(f.get('date','')))
    except ValueError: raise HTTPException(422,'Нужна дата')
    access=f.get('access')
    if access not in ('auto','open','closed'): raise HTTPException(422,'Неверный режим доступа')
    s.date=when.isoformat(); s.access=access
    return RedirectResponse('/tutor/student/'+str(uid)+'#schedule',status_code=303)

@app.get('/tutor/student/{uid}/export.csv')
def export_csv(uid:int,u=Depends(tutor),db=Depends(db_session,scope="function"),month:str=''):
    owned_student(db,u.id,uid)
    months=[month] if month else month_choices(db,uid)
    records=[progress(db,uid,m) for m in months]
    rows=[r for p in records for r in p['rows']]
    attempts=list(db.scalars(select(Attempt).where(Attempt.user_id==uid)))
    warmups=list(db.scalars(select(Warmup).where(Warmup.user_id==uid)))
    out=io.StringIO(); writer=csv.writer(out,delimiter=';')
    writer.writerow(['date','day','status','minutes','auto_minutes','feeling','reflection','first_correct','first_total','warmup_seconds','warmup_errors'])
    def cell(v):
        v=str(v if v is not None else '')
        return "'"+v if v.lstrip()[:1] in ('=','+','-','@','\t','\r') else v
    for r in rows:
        log=r['log']; first=[a for a in attempts if a.day_id==r['day'].id and a.number==1 and a.correct is not None]
        warm=[w for w in warmups if w.day_id==r['day'].id and w.finished]
        writer.writerow([cell(v) for v in [r['schedule'].date,r['day'].title,r['status'],log.minutes if log else '',log.auto_minutes if log else '',log.feeling if log else '',log.reflection if log else '',sum(a.correct for a in first),len(first),sum(w.seconds for w in warm),sum(w.errors for w in warm)]])
    return Response('\ufeff'+out.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="journal-{uid}.csv"'})

class BodyLimit:
    def __init__(self,app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        # Check content length and streamed bytes (covers chunked uploads too).
        length=dict(scope['headers']).get(b'content-length',b'0')
        try: size=int(length)
        except ValueError: size=0
        if size>26*1024*1024:
            return await JSONResponse({'detail':'Загрузка больше 26 МБ'},status_code=413)(scope,receive,send)
        consumed=0
        async def limited():
            nonlocal consumed
            message=await receive(); consumed+=len(message.get('body',b''))
            if consumed>26*1024*1024: raise HTTPException(413,'Загрузка больше 26 МБ')
            return message
        return await self.app(scope,limited,send)
app.add_middleware(BodyLimit)
