"""Render real templates with synthetic journal data; no running backend required."""
import calendar
from pathlib import Path
from types import SimpleNamespace as NS
import json
from jinja2 import Environment,FileSystemLoader,select_autoescape
from app.content import catalog,render_text,student_task_text
from app.lesson import lesson_sections,public_task
from app.answers import item_state
from app.config import ROOT

out=ROOT/'qa/previews';out.mkdir(parents=True,exist_ok=True)
env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape())
env.filters['math']=render_text;env.filters['jsonloads']=json.loads
student=NS(id=2,name='Саша',login='qa_student',role='student')
tutor=NS(id=1,name='Антон',login='qa_tutor',role='tutor')
days=catalog()
day=next(d for d in days.values() if any(t.table and t.warmup for t in d.tasks))
log=NS(day_id=day.id,started='2026-12-01T13:00:00+00:00',lesson_started='2026-12-01T13:07:00+00:00',submitted='2026-12-01T14:00:00+00:00',minutes=45,auto_minutes=45,feeling='нормально',reflection='Хочу ещё разобрать деление через умножение.',mode='paper',warmup_skipped=None)
rows=[]
for d in days.values():
 rows.append(NS(day=d,schedule=NS(date=d.date,access='open' if d.id==day.id else 'auto'),log=log if d.id==day.id else None,count=64 if d.id==day.id else 0,total=sum(len(t.items) for t in d.tasks),status='done' if d.id==day.id else 'future',available=d.id==day.id))
cells=[None]*calendar.monthrange(2026,12)[0]
for n in range(1,32):cells.append(NS(number=n,date=f'2026-12-{n:02}',rows=[r for r in rows if r.schedule.date==f'2026-12-{n:02}']))
p=NS(month='2026-12',calendar=cells,rows=rows,logs=[log],submitted=1,streak=1,topics={'Таблица умножения':NS(correct=61,total=64)},sources={'Сайт, первая попытка':NS(correct=61,total=64),'Бумага, проверка репетитора':NS(correct=5,total=8)},errors=[('Таблица умножения',3)])
fixture=(ROOT/'qa/fixture-solution.jpg').as_uri()
names=[]

def render(name,template,user=student,**ctx):
 request=NS(url=NS(path=ctx.pop('path','/'+name)))
 html=env.get_template(template).render(request=request,user=user,csrf='offline-preview-no-session',today='2026-12-01',**ctx)
 html=html.replace('<link rel="stylesheet" href="/static/app.css">','<style>'+(ROOT/'app/static/app.css').read_text()+'</style>')
 html=html.replace('src="/static/app.js"','src="'+(ROOT/'app/static/app.js').as_uri()+'"')
 html=html.replace('href="/static/icon.svg"','href="'+(ROOT/'app/static/icon.svg').as_uri()+'"')
 for n in range(1,11):
  for attr in ('src','href'):html=html.replace(attr+'="/photo/'+str(n)+'"',attr+'="'+fixture+'"')
 (out/(name+'.html')).write_text(html);names.append(name)

render('login','login.html',user=None,error='')
render('today','today.html',p=p,chosen=rows[0],reviews=[{'id':1}],months=['2026-12'])
sections=lesson_sections(day);task=next(t for t in day.tasks if t.warmup)
photos=[NS(id=1,task_id='')]
marks={next(t.id for t in day.tasks if not t.warmup):NS(result='partial',comment='Смысл верный. Подпиши, что означает каждое число.')}

def lesson_preview(name,step,mode=None,block=0,images=None,submitted=False,feedback=None,pdf=True,which=day):
 active=NS(**vars(log));active.mode=mode;active.submitted=log.submitted if submitted else None
 active.minutes=45 if submitted else None
 ss=lesson_sections(which);warm=next((t for t in which.tasks if t.warmup),None)
 render(name,'day.html',day=which,sections=ss,states={i.id:item_state(i,[]) for t in which.tasks for i in t.items},photos=images or [],log=active,completed=0,total=sum(len(t.items) for t in which.tasks),step=step,block=block,ready=step!='warmup',pdf_ready=pdf,warmups=[public_task(t) for t in which.tasks if t.warmup],task=public_task(warm) if warm else None,run=None,marks=feedback or {})

lesson_preview('day','warmup')
lesson_preview('mode','mode')
lesson_preview('pdf-pending','mode',pdf=False)
lesson_preview('paper','lesson','paper')
lesson_preview('paper-photos','lesson','paper',images=photos)
for n,name in enumerate(['site-new','site-practice','site-repeat']):lesson_preview(name,'lesson','site',block=min(n,len(sections)-1))
lesson_preview('submit-site','submit','site')
lesson_preview('submit-paper-missing','submit','paper')
lesson_preview('submit-paper','submit','paper',images=photos)
lesson_preview('paper-feedback','submit','paper',images=photos,submitted=True,feedback=marks)
written=next(d for d in days.values() if any(i.written for t in d.tasks for i in t.items))
lesson_preview('written','lesson','site',which=written)
render('trainer','trainer.html',day=day,task=public_task(task),states={i.id:item_state(i,[]) for i in task.items},run=None,pdf_ready=True)
path=out/'trainer.html';path.write_text(path.read_text().replace('class="panel trainer-intro"','class="panel trainer-intro" hidden').replace('id="trainer-active" hidden','id="trainer-active"'))
pending=[{'pupil':student,'day':day,'marked':1,'total':sum(not t.warmup for t in day.tasks)}]
render('tutor','tutor.html',user=tutor,cards=[{'student':student,'p':p}],pending=pending)
render('pupil','pupil.html',user=tutor,pupil=student,p=p,pdfs=[{'month':'2026-12','name':'Неделя_1_ученик.pdf'}],months=['2026-12'],chart=[{'day':day.id,'seconds':345,'errors':3,'label':'01.12'},{'day':day.id,'seconds':290,'errors':1,'label':'02.12'}])
common=dict(pupil=student,day=day,attempts=[],photos=photos,messages=[],log=log,reviews=[],review_attempts=[],marks=marks,warmups=[NS(finished=True,seconds=345,errors=3)])
render('pupil-day','pupil_day.html',user=tutor,**common)
render('reviews','reviews.html',cards=[{'review':{'id':1,'stage':0,'tries':0},'state':{'count':0,'value':[],'done':False},'item':day.tasks[-1].items[0].public()}],history=[])
last=day.tasks[-1]
render('help','help.html',day=day,task={'id':last.id,'number':last.number,'text':student_task_text(last)},messages=[],connected=False)
(ROOT/'qa/preview-screens.json').write_text(json.dumps(names,ensure_ascii=False,indent=2))
print('Rendered '+str(len(names))+' offline QA pages from real templates')
