"""Render real Jinja templates with clearly synthetic QA data; no running backend."""
import calendar
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace as NS
from datetime import date
import json
from jinja2 import Environment,FileSystemLoader,select_autoescape
from app.content import catalog,lookup,render_text
from app.answers import item_state
from app.config import ROOT

out=ROOT/'qa/previews';out.mkdir(parents=True,exist_ok=True)
env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape())
env.filters['math']=render_text;env.filters['jsonloads']=json.loads
student=NS(id=2,name='Саша',login='qa_student',role='student')
tutor=NS(id=1,name='Антон',login='qa_tutor',role='tutor')
days=catalog();day=days['2026-12-w1-d1']
log=NS(day_id=day.id,started='2026-12-01T13:00:00+00:00',submitted='2026-12-01T14:00:00+00:00',minutes=60,auto_minutes=60,feeling='нормально',reflection='Хочу ещё разобрать деление через умножение.')
rows=[]
for d in days.values():
 rows.append(NS(day=d,schedule=NS(date=d.date,access='open' if d.id==day.id else 'auto'),log=log if d.id==day.id else None,count=72 if d.id==day.id else 0,total=sum(len(t.items) for t in d.tasks),status='partial' if d.id==day.id else 'future',available=d.id==day.id))
cells=[None]*calendar.monthrange(2026,12)[0]
for n in range(1,32):cells.append(NS(number=n,date=f'2026-12-{n:02}',rows=[r for r in rows if r.schedule.date==f'2026-12-{n:02}']))
p=NS(month='2026-12',calendar=cells,rows=rows,logs=[log],submitted=1,streak=1,topics={'Таблица умножения':NS(correct=61,total=64),'Текстовые задачи':NS(correct=4,total=5)},errors=[('Таблица умножения',3),('Текстовые задачи',1)])

def render(name,template,user=student,**ctx):
 request=NS(url=NS(path=ctx.pop('path','/'+name)))
 html=env.get_template(template).render(request=request,user=user,csrf='offline-preview-no-session',today='2026-12-01',**ctx)
 css=(ROOT/'app/static/app.css').read_text()
 html=html.replace('<link rel="stylesheet" href="/static/app.css">','<style>'+css+'</style>').replace('<script src="/static/app.js" defer></script>','')
 html=html.replace('href="/static/icon.svg"','href="'+(ROOT/'app/static/icon.svg').as_uri()+'"')
 (out/(name+'.html')).write_text(html)

render('login','login.html',user=None,error='')
render('today','today.html',p=p,chosen=rows[0],reviews=[{'id':1}],months=['2026-12'])
for suffix,which in [('day',day),('written',days['2026-12-w2-d1'])]:
 states={i.id:item_state(i,[]) for t in which.tasks for i in t.items}
 sections=[]
 for s in which.sections:
  blocks=[]
  for b in s['blocks']:
   if 'task' not in b:blocks.append(b);continue
   t=b['task'];blocks.append({'kind':'task','task':{'id':t.id,'number':t.number,'intro':t.intro,'warmup':t.warmup,'table':t.table,'unavailable':t.unavailable,'items':[i.public() for i in t.items]}})
  sections.append({'title':s['title'],'blocks':blocks})
 render(suffix,'day.html',day=which,sections=sections,states=states,photos=[],log=NS(submitted=None),completed=0,total=len(states))
task=day.tasks[0];public={'id':task.id,'table':True,'items':[i.public() for i in task.items]}
render('trainer','trainer.html',day=day,task=public,states={i.id:item_state(i,[]) for i in task.items},run=None)
path=out/'trainer.html';html=path.read_text().replace('class="panel trainer-intro"','class="panel trainer-intro" hidden').replace('id="trainer-active" hidden','id="trainer-active"');path.write_text(html)
render('tutor','tutor.html',user=tutor,cards=[{'student':student,'p':p}])
render('pupil','pupil.html',user=tutor,pupil=student,p=p,pdfs=[{'month':'2026-12','name':'Неделя_1_ученик.pdf'}],months=['2026-12'],chart=[{'day':day.id,'seconds':345,'errors':3,'label':'12-01'},{'day':day.id,'seconds':290,'errors':1,'label':'12-02'}])
attempts=[NS(id=1,item_id=day.id+'-t5-iи',number=1,correct=None,value=json.dumps(['При умножении на ноль получается ноль.']),comment=''),NS(id=2,item_id=day.id+'-t6-iа',number=1,correct=0,value='["7"]',comment='Проверь обратным действием'),NS(id=3,item_id=day.id+'-t6-iа',number=2,correct=1,value='["8"]',comment='')]
render('pupil-day','pupil_day.html',user=tutor,pupil=student,day=day,attempts=attempts,photos=[NS(id=1,task_id=day.id+'-t6')],messages=[],log=log,reviews=[],review_attempts=[])
pd=out/'pupil-day.html';pd.write_text(pd.read_text().replace('src="/photo/1"','src="'+(ROOT/'qa/fixture-solution.jpg').as_uri()+'"'))
render('reviews','reviews.html',cards=[{'review':{'id':1,'stage':0,'tries':0},'state':{'count':0,'value':[],'done':False},'item':day.tasks[-1].items[0].public()}])
render('help','help.html',day=day,task={'id':day.tasks[-1].id,'number':8,'text':day.tasks[-1].text},messages=[],connected=False)
print('Rendered 10 offline QA pages from real templates')
