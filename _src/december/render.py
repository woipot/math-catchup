"""Shared HTML renderer. Week-specific text and layout hints live in data/."""
from pathlib import Path
import html
import re
from generators import generate
from model import parts,item_label,math_markup
from specials import special, multiplication_table, work_table


HERE=Path(__file__).resolve().parent


def inline(text,filled=False,notebook=False):
    text=text.replace('`','')
    # Physical lines replace the source placeholders; do not alter numerical text.
    pieces=re.split(r'(\[[^\]]+\])',text)
    result=[]
    for piece in pieces:
        if piece.startswith('['):
            result.append(special(piece,filled,notebook))
            continue
        piece=math_markup(html.escape(piece.replace('×','·')))
        piece=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',piece)
        piece=re.sub(r'([vS])([₀₁₂₃₄₅₆₇₈₉]+)',lambda m:m[1]+'<sub>'+m[2].translate(str.maketrans('₀₁₂₃₄₅₆₇₈₉','0123456789'))+'</sub>',piece)
        piece=re.sub(r'_{2,}',lambda m:'<span class="blank'+(' short' if len(m[0])==2 else '')+'"></span>',piece)
        result.append(piece)
    return ''.join(result)


def lines(count):
    return special(f'[ЛИНИИ {count}]') if count else ''


def section_title(title):
    bits=title.split('≈',1)
    return '<div class="section-title"><span>'+html.escape(bits[0].strip())+'</span>'+('<span class="time">≈ '+html.escape(bits[1].strip())+'</span>' if len(bits)>1 else '')+'</div>'


def box(block,notebook=False):
    text=block.text
    filled=block.kind=='rule' or '(заполненный' in text
    # This is a layout directive from the source, already expressed in the diagram.
    text=re.sub(r'\(в правиле\s*—\s*заполненный:[^)]*\)','',text)
    text=re.sub(r'\(заполненный[^)]*\)','',text)
    paragraphs=text.splitlines()
    label=block.label or ('Правило' if block.kind=='rule' else 'Пример')
    if notebook:
        # Keep block-level diagrams outside paragraphs (valid HTML, stable height).
        content='<br>'.join(inline(t,filled,notebook) for t in paragraphs)
        return f'<div class="{block.kind}{" tip" if label=="Приём дня" else ""}"><span class="box-label">'+label+'.</span> '+content+'</div>'
    return f'<div class="{block.kind}{" tip" if label=="Приём дня" else ""}"><p><span class="box-label">'+label+'.</span> '+inline(paragraphs[0],filled)+'</p>'+''.join('<p>'+inline(t,filled)+'</p>' for t in paragraphs[1:])+'</div>'


def task_html(day,task,config):
    hints=config.get('task_layout',{}).get((day.number,task.number),{})
    notebook=config.get('notebook',False)
    text=re.sub(r'\n(?:Строка(?: внизу)?|Внизу):.*','',task.text)
    text=re.sub(r'\n\(под каждой картинкой[^\n]*','',text)
    score=re.search(r'Правильно:.*?из (\d+)',task.text)
    points=re.search(r'Баллы:.*?Всего ___ /\d+',task.text)
    if notebook:
        text=re.sub(r'\n(?:Строка|Внизу):.*','',text)
    def handwriting(value,label=''):
        count=hints.get('item_lines',{}).get(label,hints.get('lines',0))
        if not count and '[ЛИНИИ' not in value:
            specified=re.search(r'по (\d+) лини[ия]',text)
            if specified: count=int(specified[1])
        return lines(count)
    tokens=re.findall(r'\[ГЕН[^\]]+\]',text)
    if 'Таблица квадратов' in text:
        intro=text.split('—')[0]+' — заполни.'
        body='<table class="squares-table"><tr><th>n</th>'+''.join(f'<th>{n}</th>' for n in range(1,16))+'</tr><tr><th>n<sup>2</sup></th>'+''.join('<td></td>' for _ in range(15))+'</tr></table>'
    elif hints.get('table'):
        table=hints['table']
        intro=re.sub(r'\s*\((?:Таблица:|столбцы:).*?\)\.?','',text,flags=re.S) if table['kind']!='price' else text
        if table['kind']=='price':
            intro,items=parts(text)
            body=''.join('<div class="table-story"><span class="item-label">'+label+')</span> '+inline(re.sub(r'\n\(для каждой задачи.*','',value)) +work_table(table['headers'],[['']*3 for _ in range(2)])+lines(2)+'</div>' for label,value in items)
        elif table['kind']=='motion':
            intro=parts(intro)[0]
            body=work_table(['Пункт']+table['headers'],[[label+')']+[v if v!='?' else '' for v in value.split(' | ')] for label,value in parts(text)[1]])
        else:
            body=work_table(['Число']+table['headers'],[[n]+['']*len(table['headers']) for n in table['numbers']])
    elif tokens:
        intro=re.sub(r'`?\[ГЕН[^\]]+\]`?','',text).strip()
        rows=[r for token in tokens for r in generate(token)]
        columns=hints.get('columns',4)
        diagrams=any(r.get('diagram') for r in rows)
        timed=any(re.match(r'\[ГЕН ТАБЛИЦА\b',token) for token in tokens)
        body='<div class="timer">Время: ___ мин ___ сек &nbsp;&nbsp; Ошибок: ___</div>' if timed else ''
        body+=f'<div class="task-grid generator-grid cols-{columns}'+(' with-lines' if hints.get('lines') else '')+f'" style="--columns:{columns}">'
        for i,row in enumerate(rows,1):
            expression=f'{row["left"]} {row["op"]} {row["right"]}'
            if diagrams:
                expression=special('['+row['diagram']+' '+expression.replace('·','×')+']',notebook=True)
            else: expression+=' = <span class="blank"></span>'
            body+='<div class="item"><span class="item-label">'+item_label(i)+')</span> '+expression+lines(hints.get('lines',0))+'</div>'
        body+='</div>'
    elif 'Мои трудные примеры' in text:
        intro=text.split(': 6 пустых строк')[0]+'.'
        body='<div class="task-grid cols-2" style="--columns:2">'+''.join('<div class="item">'+inline('___ · ___ = ___')+'</div>' for _ in range(6))+'</div>'
    else:
        intro,items=parts(text)
        if not items:
            # Put standalone diagrams on their own line, never inside a paragraph.
            intro=re.split(r'`?\[',text,1)[0].strip()
            body=inline(text[len(intro):],notebook=notebook).replace('\n','<br>')+handwriting(text)
        else:
            body=''
            columns=hints.get('columns')
            if not columns:
                columns=4 if 'сетка 4 колонки' in intro else (2 if any(len(v)>60 for _,v in items) else 3)
            grid=[]
            for label,value in items:
                # A long explanatory item gets a full-width row, but stays in the task.
                wide=len(value)>110 and not any(t in value for t in ('ТОЧКИ','ПРЯМОУГОЛЬНИК'))
                cls='item diagram-item' if any(t in value for t in ('ТОЧКИ','ПРЯМОУГОЛЬНИК')) else 'item'
                tag='div' if notebook else 'span'
                item=f'<div class="{cls}"'+(' style="grid-column:1/-1"' if wide else '')+'><'+tag+' class="item-text"><span class="item-label">'+label+')</span> '
                if '[ТОЧКИ' in value:
                    token=re.search(r'\[ТОЧКИ[^\]]+\]',value)[0]
                    item+=special(token)+'</'+tag+'><div class="dot-response">'
                    caption=value.replace('`','').replace(token,'').strip(' —')
                    if caption in ('','то же'): caption='___ рядов по ___: ___ · ___ = ___; поверни лист: ___ · ___ = ___'
                    caption=caption.replace('; поверни лист:', '\nПоверни лист:')
                    item+=''.join('<div class="dot-response-line">'+inline(line)+'</div>' for line in caption.splitlines())+'</div>'
                else:
                    item+=inline(value,notebook=notebook)
                    if not ('_' in value or '[' in value) and not hints.get('lines'):
                        item+=' <span class="blank"></span>'
                    item+='</'+tag+'>'
                item+=handwriting(value,label)+'</div>'
                grid.append(item)
            body=f'<div class="task-grid cols-{columns}" style="--columns:{columns}">'+''.join(grid)+'</div>'
        # The source's score instruction is rendered as the actual writing field.
        if score:
            body+='<div class="score">Правильно: <span class="blank short"></span> из '+score[1]+'</div>'
    if points: body+='<div class="score">'+inline(points[0])+'</div>'
    return f'<div class="task" data-task="{task.number}"><div class="task-title"><strong>{task.number}.</strong> '+inline(intro)+'</div>'+body+'</div>'


def cover(week):
    theme=week.title.split('·',1)[-1].strip()
    goals=''.join('<li>'+inline(g)+'</li>' for g in week.goals)
    rows=''.join('<tr><td>'+str(d.number)+'</td><td></td><td></td><td></td><td>легко / норм / трудно</td><td></td></tr>' for d in week.days)
    return '<section class="page cover"><div class="page-content"><div class="eyebrow">Декабрь · модуль М1 · рабочие листы</div><h1>Неделя '+str(week.number)+' ·<br>'+html.escape(theme)+'</h1><div class="dates">'+html.escape(week.dates)+'</div><h2>Цели недели</h2><ul>'+goals+'</ul><div class="work-rules"><h2>Как работаем</h2><ul><li>Без калькулятора.</li><li>Пиши ход решения.</li><li>«Не знаю» — нормально.</li><li>Обязательная часть ≈ 45 минут, бонус — по желанию.</li><li>Ошибку обведи и подпиши тип: С — счёт, П — правило, Н — невнимательность, ? — не понял.</li><li>Деление проверяй умножением.</li></ul></div><h2>Журнал недели</h2><table class="journal"><thead><tr><th>День</th><th>Дата</th><th>Время разминки</th><th>Ошибок в разминке</th><th>Самооценка<br>легко / норм / трудно</th><th>Проверил себя (✓)</th></tr></thead><tbody>'+rows+'</tbody></table><p class="cover-note">В конце каждого дня отметь, как прошла работа. Журнал поможет увидеть, что уже получается быстрее.</p></div></section>'


def header(week,day,continued=False):
    if day.holiday:
        return '<header class="day-header"><div class="eyebrow">Каникулы · '+html.escape(week.holiday_dates or week.dates)+'</div><h1>Каникулы · День '+str(day.number)+' — '+html.escape(day.title)+'</h1><div class="day-fields">Дата: '+html.escape(day.date_label or '______________')+' &nbsp;&nbsp; Начал: __________ &nbsp;&nbsp; Закончил: __________</div></header>'
    result='<header class="day-header'+(' continued' if continued else '')+'"><div class="eyebrow">М1 · устный счёт'+(' · продолжение' if continued else '')+'</div><h1>Неделя '+str(week.number)+' · День '+str(day.number)+' — '+html.escape(day.title)+'</h1>'+('' if continued else '<div class="day-fields"><span>Дата: ______________</span><span>Начал: __________</span><span>Закончил: __________</span></div>')+'</header>'
    if day.note and not continued:
        result+='<div class="exam-note">Без калькулятора. Пиши решение. Время — 60 минут. Подсказки ИИ сегодня не работают.</div>'
    return result


def self_assessment():
    return '<div class="self-assessment">Сегодня было: <span class="checkbox"></span>легко <span class="checkbox"></span>нормально <span class="checkbox"></span>трудно.<div class="reflection">Что было непонятно: <span class="blank"></span></div></div>'


def student_body(week,config):
    body='' if config.get('holiday') or config.get('day_only') else cover(week)
    for day in week.days:
        starts=config.get('page_starts',{}).get(day.number,[])
        units=[]
        pending=''
        for section in day.sections:
            section_start=len(units)
            if section.title: pending+=section_title(section.title)
            for bi,block in enumerate(section.blocks):
                if block.kind!='task':
                    paired=day.number in config.get('parallel_examples',[]) and block.kind=='example'
                    if paired and (bi==0 or section.blocks[bi-1].kind!='example'):
                        pending+='<div class="examples-pair">'
                    pending+=box(block,config.get('notebook',False))
                    if paired and (bi+1==len(section.blocks) or section.blocks[bi+1].kind!='example'):
                        pending+='</div>'
                    if not paired or bi+1==len(section.blocks) or section.blocks[bi+1].kind!='example':
                        units.append('<div class="unit">'+pending+'</div>');pending=''
                else:
                    if (day.number,block.number) in config.get('prefix_previous',[]):
                        if not units: raise ValueError('Cannot attach a prefix to a missing previous task')
                        units[-1]=units[-1][:-6]+pending+'</div>'
                        pending=''
                    units.append('<div class="unit" data-break="'+str(int(block.number in starts))+'">'+pending+task_html(day,block,config)+'</div>')
                    pending=''
            if section.bonus:
                content=''.join(re.sub(r'^<div class="unit"[^>]*>|</div>$','',u) for u in units[section_start:])
                units[section_start:]=['<div class="unit bonus" data-break="0"><div class="optional-label">необязательно</div>'+content+'</div>']
        if pending: raise ValueError('Unattached trailing material')
        if (day.number in config.get('scores',{})):
            units[-1]=units[-1][:-6]+'<div class="score">'+inline(config['scores'][day.number])+'</div></div>'
        units.append('<div class="unit assessment-unit">'+self_assessment()+'</div>')
        body+=f'<div class="source-day" data-day="{day.number}" data-min="{1 if config.get("holiday") else 2}" data-max="{1 if config.get("holiday") else 3}"><template class="first">'+header(week,day)+'</template><template class="continued">'+header(week,day,True)+'</template>'+''.join(units)+'</div>'
    return body


def answer_day(week,day,answers):
    body='<div class="answer-day"><h2>'+('Каникулы · ' if day.holiday else '')+'День '+str(day.number)+' — '+html.escape(day.title)+'</h2>'
    for section in day.sections:
        if section.bonus: body+='<div class="answer-bonus">Бонус</div>'
        for task in section.blocks:
            if task.kind!='task': continue
            value=answers[(('h'+str(day.number)) if day.holiday else day.number,task.number)]
            if '[ТАБЛИЦА' in task.text:
                rendered=multiplication_table(True)
            elif '[ГЕН' in task.text:
                rows=[r for token in re.findall(r'\[ГЕН[^\]]+\]',task.text) for r in generate(token)]
                # Order is identical to the numbered student grid.
                rendered='<div class="answer-generated">'+''.join(f'<span>{item_label(i)}) {r["answer"]}</span>' for i,r in enumerate(rows,1))+'</div>'
            else:
                rendered=inline(value).replace('\n','<br>')
                if task.answer_caption:
                    rendered='<div class="answer-caption">'+inline(task.answer_caption)+'</div>'+rendered
            body+='<div class="answer-row"><div class="answer-number">№'+str(task.number)+'</div><div class="answer-value">'+rendered+'</div></div>'
    if day.tutor:
        body+='<div class="tutor"><b>Репетитору ('+('каникулы' if day.holiday else 'день '+str(day.number))+'):</b> '+inline(day.tutor)+'</div>'
    return body+'</div>'


def answers_body(week,config,answers):
    return '<div class="source-answers">'+''.join(answer_day(week,day,answers) for day in week.days+week.holidays)+'</div>'


PAGINATE=r"""
const contentLimit=987;
let errors=[];
function newPage(source, continuation) {
  const page=document.createElement('section'); page.className='page day-page'; page.dataset.day=source.dataset.day;
  const content=document.createElement('div'); content.className='page-content';
  content.innerHTML=source.querySelector(continuation?'template.continued':'template.first').innerHTML;
  page.append(content); document.body.append(page); return [page,content];
}
for (const source of document.querySelectorAll('.source-day')) {
  const units=[...source.querySelectorAll(':scope > .unit')];
  const min=Number(source.dataset.min||2), max=Number(source.dataset.max||3);
  // Measure each contiguous range in the real page; margins and headers included.
  const heights=new Map();
  function height(a,b,continued) {
    const key=a+':'+b+':'+continued;
    if(heights.has(key))return heights.get(key);
    const [p,c]=newPage(source,continued);
    for(const u of units.slice(a,b))c.append(u.cloneNode(true));
    const h=c.offsetHeight;p.remove();heights.set(key,h);return h;
  }
  let best=null;
  for(let count=min;count<=max&&!best;count++) {
    function search(a,left,cuts,hs) {
      if(left===0) {
        if(a!==units.length)return;
        const score=Math.max(...hs)-Math.min(...hs);
        if(!best||score<best.score)best={cuts,score};return;
      }
      for(let b=a+1;b<=units.length-left+1;b++) {
        const h=height(a,b,a>0);if(h>contentLimit)break;
        search(b,left-1,[...cuts,b],[...hs,h]);
      }
    }
    search(0,count,[],[]);
  }
  let count=0;
  if(!best) {errors.push('Cannot fit whole tasks: day '+source.dataset.day);best={cuts:[units.length]};}
  let start=0;
  for(const end of best.cuts) {
    const [p,c]=newPage(source,count>0);count++;
    for(const u of units.slice(start,end))c.append(u);start=end;
  }
  if (count<Number(source.dataset.min||2) || count>Number(source.dataset.max||3)) errors.push('Day '+source.dataset.day+' has '+count+' pages');
}
const sourceAnswers=document.querySelector('.source-answers');
if (sourceAnswers) {
  let content;
  const units=[];
  for (const day of [...sourceAnswers.children]) {
    let pending='';
    for (const child of [...day.children]) {
      if (child.matches('h2,.answer-bonus')) { pending+=child.outerHTML; continue; }
      const unit=document.createElement('div');unit.className='unit';unit.innerHTML=pending;pending='';unit.append(child);units.push(unit);
    }
  }
  for (const unit of units) {
    if (!content) { const p=document.createElement('section'); p.className='page answers new-answers'; content=document.createElement('div');content.className='page-content';p.append(content);document.body.append(p); }
    content.append(unit);
    if (content.offsetHeight>contentLimit) { unit.remove(); content=null; const p=document.createElement('section'); p.className='page answers new-answers';content=document.createElement('div');content.className='page-content';p.append(content);content.append(unit);document.body.append(p); }
  }
  sourceAnswers.remove();
}
document.querySelectorAll('.source-day').forEach(x=>x.remove());
const pages=[...document.querySelectorAll('.page')];
const report=[];
pages.forEach((page,i)=>{
  const content=page.querySelector('.page-content');
  const footer=document.createElement('footer');footer.className='footer';
  footer.innerHTML='<span>Декабрь · Неделя WEEK_NUMBER'+(page.dataset.day?' · День '+page.dataset.day:'')+'</span><span>'+String(i+1).padStart(2,'0')+' / '+String(pages.length).padStart(2,'0')+'</span>';page.append(footer);
  const pr=page.getBoundingClientRect(),fr=footer.getBoundingClientRect(),cr=content.getBoundingClientRect();
  if(cr.bottom>fr.top-5) errors.push('Footer overlap on page '+(i+1));
  for(const e of page.querySelectorAll('.item,.rule,.example,.answer-row,.tutor,svg,table')) {
    const r=e.getBoundingClientRect();
    if (r.left<pr.left-1 || r.right>pr.right+1 || r.bottom>fr.top) errors.push('Element outside content on page '+(i+1)+': '+e.className);
    if (e.clientWidth && e.scrollWidth>e.clientWidth+2) errors.push('Horizontal text overflow on page '+(i+1)+': '+e.className);
  }
  if(i>0 && cr.height<260) errors.push('Nearly empty page '+(i+1));
  report.push({page:i+1,day:page.dataset.day||null,height:Math.round(cr.height),tasks:[...page.querySelectorAll('[data-task]')].map(x=>Number(x.dataset.task)),units:[...page.querySelectorAll('.unit')].map(x=>({task:x.querySelector('[data-task]')?.dataset.task,height:Math.round(x.getBoundingClientRect().height)}))});
});
document.getElementById('layout-report').textContent=JSON.stringify({pages:report,errors});
document.documentElement.dataset.ready='true';
"""


def document(week,body,config=None):
    css=(HERE/'style.css').read_text(encoding='utf-8')
    paginate=PAGINATE.replace('WEEK_NUMBER',str(week.number))
    if config and config.get('holiday'):
        paginate=paginate.replace('Декабрь · Неделя '+str(week.number),'Каникулы')
    return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>'+html.escape(week.title)+'</title><style>'+css+'</style></head><body'+(' class="new-week"' if config and config.get('notebook') else '')+'>'+body+'<pre id="layout-report"></pre><script>'+paginate+'</script></body></html>'
