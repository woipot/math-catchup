"""PDF content adapter. Engine modules are a pinned, byte-for-byte snapshot."""
import ast
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import hashlib
import html
import json
from pathlib import Path
import re
import tempfile
from .engine import model, generators, specials
from ..config import CONTENT_ROOT

@dataclass
class Item:
    id: str
    label: str
    text: str
    kind: str = 'number'
    fields: list = field(default_factory=lambda: ['Ответ'])
    expected: list = field(default_factory=list)
    key: str = ''
    topic: str = ''
    written: bool = False
    def public(self):
        return {k:v for k,v in asdict(self).items() if k not in ('expected','key')}

@dataclass
class Task:
    id: str
    number: int
    intro: str
    text: str
    items: list
    warmup: bool = False
    table: bool = False
    unavailable: str = ''

@dataclass
class Lesson:
    id: str
    month: str
    week: int
    number: int
    title: str
    date: str
    sections: list
    tutor: str
    source: str
    @property
    def tasks(self):
        return [b['task'] for s in self.sections for b in s['blocks'] if 'task' in b]

NUM = r'-?\d+(?:[ \u00a0\u202f]\d{3})*(?:[,.]\d+)?'

def normalize(value):
    return re.sub(r'\s+', '', str(value)).replace(',', '.').replace('−','-').replace('×','*').replace('·','*').replace(':','/').strip(';')

def decimal(value):
    return Decimal(normalize(value))

def arithmetic(text):
    tree = ast.parse(normalize(text), mode='eval')
    def visit(n):
        if isinstance(n, ast.Expression): return visit(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int,float): return Decimal(str(n.value))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub): return -visit(n.operand)
        if isinstance(n, ast.BinOp):
            a,b = visit(n.left),visit(n.right)
            if isinstance(n.op, ast.Add): return a+b
            if isinstance(n.op, ast.Sub): return a-b
            if isinstance(n.op, ast.Mult): return a*b
            if isinstance(n.op, ast.Div): return a/b
        raise ValueError('Не арифметическое выражение')
    return visit(tree)

def check(item, values):
    if item.kind == 'manual': return None
    try:
        if item.kind == 'remainder' and len(values)==1:
            m=re.fullmatch(r'\s*(\d+)\s*\(?\s*ост\.?\s*(\d+)\s*\)?\s*',values[0],re.I)
            if m: values=list(m.groups())
        if item.kind == 'set':
            actual=set(re.findall(r'\d+', values[0]))
            return actual == set(str(v) for v in item.expected)
        if item.kind == 'brackets':
            entered=values[0].split('=')[0]
            original=item.text.split('=')[0]
            # Only parentheses may change: preserve every operand and operator.
            return normalize(entered).replace('(','').replace(')','') == normalize(original).replace('(','').replace(')','') and arithmetic(entered)==Decimal(item.expected[0])
        if item.kind == 'family':
            return len(values)==3 and sorted(normalize(v) for v in values)==sorted(normalize(v) for v in item.expected)
        if len(values) != len(item.expected): return False
        if item.kind == 'signs':
            return all(normalize(a)==normalize(b) for a,b in zip(values,item.expected))
        return all(decimal(a).is_finite() and decimal(a)==decimal(b) for a,b in zip(values,item.expected))
    except (InvalidOperation,ValueError,SyntaxError,ZeroDivisionError,IndexError,TypeError,OverflowError):
        return False

def render_text(text):
    result=[]
    for piece in re.split(r'(\[[^\]]+\])',text.replace('`','')):
        if piece.startswith('['):
            if piece.startswith('[ГЕН'): continue
            try: result.append(specials.special(piece))
            except (ValueError,AttributeError,TypeError):
                result.append('<span class="paper-token">'+html.escape(piece.strip('[]'))+' · реши на бумаге</span>')
        else:
            value=html.escape(piece)
            value=re.sub(r'\*\*(.+?)\*\*',r'<strong>\1</strong>',value)
            result.append(value.replace('\n','<br>'))
    return ''.join(result)

def topic_for(title, section, text):
    if 'СТОЛБИК' in text: return 'Столбик'
    if 'УГОЛОК' in text or 'остатком' in text: return 'Уголок и остаток'
    if 'Разминка' in section or 'ТАБЛИЦА' in text: return 'Таблица умножения'
    if 'задач' in section.lower() or 'задач' in text.lower(): return 'Текстовые задачи'
    return title

def numeric_key(answer):
    a=answer.strip().rstrip('.;')
    # A leading number before an explanatory parenthesis is the final answer.
    if re.match(r'^'+NUM+r'\s*\(',a): return re.match(NUM,a)[0]
    if '→' in a: a=a.rsplit('→',1)[1]
    if '=' in a: a=a.rsplit('=',1)[1]
    m=re.search(NUM,a)
    return m[0] if m else None

def make_item(task_id,label,q,a,intro,topic):
    item=Item(task_id+'-i'+(label or '1'),label,q,key=a,topic=topic,written=any(v in q for v in ('СТОЛБИК','УГОЛОК')))
    context=intro+' '+q
    if not a or re.search(r'Почему|Где ошибка|В чём|Объясни|Прав ли|Перепиши|Мои трудные',context,re.I):
        item.kind='manual'; item.fields=['Решение и объяснение']; return item
    if 'семейк' in intro.lower():
        item.kind='family'; item.fields=['Перестановка множителей','Первое деление','Второе деление']; item.expected=[v.strip(' .;') for v in a.split(',')]; return item
    if 'Поставь скобки' in intro:
        item.kind='brackets'; item.fields=['Выражение со скобками']; item.expected=[str(arithmetic(q.split('=')[1]))]; return item
    if 'Найди ошиб' in intro or 'Найди ошиб' in q:
        item.kind='signs'; item.fields=['Верно / неверно','Правильный результат']; m=re.search(r'([^=]+)=',q)
        if m:
            n=str(arithmetic(m[1])); item.expected=['верно' if a.startswith('верно') else 'неверно',n]
            return item
    if 'звёздоч' in intro:
        digits=a.split('(')[0]; item.kind='set'; item.fields=['Все подходящие цифры через пробел']; item.expected=re.findall(r'\d',digits); return item
    if '[ТОЧКИ' in q:
        x,y=map(int,re.search(r'(\d+)×(\d+)',q).groups()); item.fields=['Рядов','Точек в ряду','Всего','После поворота: рядов','Точек в ряду','Всего']; item.expected=list(map(str,[x,y,x*y,y,x,x*y])); return item
    if '[ПРЯМОУГОЛЬНИК' in q:
        x,y,z=map(int,re.search(r'(\d+)\s*[×·]\s*\((\d+)\s*\+\s*(\d+)\)',q).groups()); item.fields=['Левая часть','Правая часть','Всего']; item.expected=list(map(str,[x*y,x*z,x*(y+z)])); return item
    if 'Замени сложение умножением' in intro:
        ns=re.findall(r'\d+',q.split('=')[0]); item.fields=['Число слагаемых','Слагаемое','Результат']; item.expected=[str(len(ns)),ns[0],str(sum(map(int,ns)))]; return item
    if 'ост.' in a and '→' not in a:
        m=re.search(r'(\d+)\s*\(ост\.\s*(\d+)\)',a)
        if m: item.kind='remainder'; item.fields=['Частное','Остаток']; item.expected=list(m.groups()); return item
    if 'на сколько больше' in intro:
        item.fields=['На сколько','Во сколько раз']; item.expected=re.findall(NUM,a); return item
    if 'между какими' in intro and label in 'абв':
        item.fields=['Нижняя граница','Верхняя граница','Результат']; item.expected=re.findall(NUM,a); return item
    if 'прикидк' in intro.lower() and 'точно' in q:
        item.fields=['Приблизительно','Точно']; item.expected=[re.findall(NUM,a)[0],re.findall(NUM,a)[-1]]; return item
    if 'семейк' in context or 'Не деля' in intro or 'Поставь «+»' in intro or re.search(r'делится ли|Если можно|на 3\?|на 5\?|на 9\?',q,re.I):
        item.kind='manual'; item.fields=['Ответ с объяснением']; return item
    # Multiple final quantities: retain every requested value, not intermediate work.
    if 'крит' in q and 'Сколько критов' in q:
        item.fields=['Урон крита','Число критов']; item.expected=['27','5']; return item
    if 'Сколько часов в неделю' in q:
        item.fields=['Часов','Минут']; item.expected=['6','360']; return item
    if 'полных недель' in q:
        item.fields=['Недель','Дней осталось']; item.expected=['52','1']; return item
    if 'полных кульков' in q:
        item.fields=['Кульков','Конфет осталось']; item.expected=['12','4']; return item
    if 'сколько останется сдачи' in q:
        item.fields=['Билетов','Сдача']; item.expected=['22','10']; return item
    if 'Заполни таблицу «цена' in intro:
        item.fields=['Цена','Искомое количество / стоимость']; item.expected=['500','3500'] if label=='а' else ['150','12']; return item
    key=numeric_key(a)
    if key is None:
        item.kind='manual'; item.fields=['Ответ и объяснение']
    else: item.expected=[key]
    return item

def normalize_document(text,holiday=False):
    lines=text.splitlines(); out=[]; answer=False
    for raw in lines:
        line=raw.strip()
        if re.match(r'^Ответ(?: \([^)]*\))?:',line):
            line=re.sub(r'^Ответ(?: \([^)]*\))?:', 'Ответ:',line)
            out.append(line); answer=True; continue
        if answer and line and not re.match(r'^(?:#|\*\*|---|Строка|Внизу)',line):
            out[-1]+=' '+line; continue
        if line: answer=False
        if line.startswith('## День'):
            out.append(line); out.append('### Инструкция'); continue
        if line.startswith('Формат дня'):
            out.append('**Правило.** '+line); continue
        out.append(line)
    return '\n'.join(out)

def read_document(text,number):
    # Use the PDF parser itself; the normalization only handles structural extensions.
    with tempfile.TemporaryDirectory(prefix='math-adapter-') as tmp:
        path=Path(tmp)/'source.md'; path.write_text(normalize_document(text),encoding='utf-8')
        return model.read_week(path,number)

def compile_day(month,week,day,when,source):
    dayid=f'{month}-w{week}-d{day.number}'
    # A combined key at the end of a control work belongs to all labelled tasks.
    all_answers={}
    for s in day.sections:
        for b in s.blocks:
            if b.kind=='task' and b.answer:
                _,ap=model.parts(b.answer)
                for label,a in ap: all_answers[label]=a
    sections=[]
    for s in day.sections:
        blocks=[]
        for b in s.blocks:
            if b.kind!='task': blocks.append({'kind':b.kind,'text':b.text}); continue
            tid=dayid+'-t'+str(b.number)
            text=re.sub(r'\n(?:Строка|Внизу).*','',b.text)
            intro,qp=model.parts(text)
            task=Task(tid,b.number,intro,text,[],warmup='Разминка' in s.title or ('Каникулы' in day.title and b.number==1),table='[ТАБЛИЦА' in text)
            topic=topic_for(day.title,s.title,text)
            tokens=re.findall(r'\[ГЕН[^\]]+\]',text)
            if tokens:
                task.intro=re.sub(r'`?\[ГЕН[^\]]+\]`?','',intro).strip()
                for token in tokens:
                    try: rows=generators.generate(token)
                    except ValueError as exc:
                        task.unavailable='Генератор PDF ещё не поддерживает это задание. Репетитор добавит его после обновления движка.'
                        continue
                    for i,r in enumerate(rows,1):
                        task.items.append(Item(tid+'-i'+str(i),str(i),f'{r["left"]} {r["op"]} {r["right"]}',expected=[str(r['answer'])],key=str(r['answer']),topic=topic,written='столбик' in token or 'уголк' in token))
            elif task.table:
                task.items=[Item(tid+f'-i{a}x{b}',f'{a}×{b}',f'{a} · {b}',expected=[str(a*b)],key=str(a*b),topic='Таблица умножения') for a in range(2,10) for b in range(2,10)]
                task.intro=text.split('`')[0]
            elif 'Поставь «+»' in text:
                task.intro=intro
                for n in [126,235,340,999,1002,4515,7380,28]:
                    vals=[str(sum(map(int,str(n))))]+['+' if n%d==0 else '−' for d in [2,3,5,9,10]]
                    task.items.append(Item(tid+'-i'+str(n),str(n),str(n),kind='signs',fields=['Сумма цифр','На 2','На 3','На 5','На 9','На 10'],expected=vals,key='; '.join(vals),topic='Признаки делимости'))
            else:
                _,ap=model.parts(b.answer); answers=dict(ap)
                if not qp: qp=[('',text)]
                for label,q in qp:
                    a=answers.get(label,'') if ap else (b.answer if len(qp)==1 else '')
                    if not a and label.isdigit(): a=all_answers.get(label,'')
                    task.items.append(make_item(tid,label,q,a,intro,topic))
            blocks.append({'kind':'task','task':task})
        if blocks: sections.append({'title':s.title,'blocks':blocks})
    return Lesson(dayid,month,week,day.number,day.title,when.isoformat(),sections,day.tutor,source)

@lru_cache(maxsize=1)
def catalog():
    lessons={}; sources=[]
    for path in sorted(CONTENT_ROOT.glob('20??-??_*/*_содержание.md')):
        month=path.parent.name[:7]; match=re.search(r'Неделя_(\d+)',path.name)
        if not match: continue
        number=int(match[1]); text=path.read_text(encoding='utf-8'); sources.append(path)
        main,_,holiday=text.partition('# Каникулы')
        week=read_document(main,number)
        # Dates come from each file, rather than assuming every month starts Monday.
        dm=re.search(r'\*\*Даты:\*\*\s*(\d+)',main)
        start=date.fromisoformat(month+'-'+dm[1].zfill(2))
        for offset,day in enumerate(week.days):
            lesson=compile_day(month,number,day,start+timedelta(days=offset),str(path))
            lessons[lesson.id]=lesson
        if holiday:
            htext='# Каникулы\n**Даты:** 28–31\n'+re.sub(r'## Каникулы, день (\d+)',r'## День \1 — Каникулы · 15 минут',holiday[holiday.index('## Каникулы, день'):])
            htext=re.sub(r'(## День[^\n]+)',r'\1\n### Разминка и повторение ≈ 15 мин',htext)
            hw=read_document(htext,5)
            hm=re.search(r'·\s*(\d+)[–-]',holiday)
            hstart=date.fromisoformat(month+'-'+(hm[1] if hm else '28'))
            for offset,day in enumerate(hw.days):
                lesson=compile_day(month,5,day,hstart+timedelta(days=offset),str(path)); lessons[lesson.id]=lesson
    if not lessons: raise RuntimeError('Нет файлов *_содержание.md в CONTENT_ROOT')
    return lessons

def lookup():
    days=catalog(); tasks={t.id:(d,t) for d in days.values() for t in d.tasks}
    items={i.id:(d,t,i) for d in days.values() for t in d.tasks for i in t.items}
    return days,tasks,items
