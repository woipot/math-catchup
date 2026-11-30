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
from .engine import model, generators, specials, content_html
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
    choices: dict = field(default_factory=dict)
    validators: list = field(default_factory=list)
    def public(self):
        return {k:v for k,v in asdict(self).items() if k not in ('expected','key','validators')}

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
    bonus: bool = False
    control: bool = False
    squares: bool = False
    source_table: dict = field(default_factory=dict)
    samples: list = field(default_factory=list)
    notes: list = field(default_factory=list)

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
    control: bool = False
    @property
    def tasks(self):
        return [b['task'] for s in self.sections for b in s['blocks'] if 'task' in b]

NUM = r'-?\d+(?:[ \u00a0\u202f]\d{3})*(?:[,.]\d+)?'

def normalize(value):
    return re.sub(r'\s+', '', str(value)).lower().replace(',', '.').replace('−','-').replace('×','*').replace('·','*').replace('x','*').replace('х','*').replace(':','/').strip(';')

def decimal(value):
    return Decimal(normalize(value))

def arithmetic(text):
    expression=model.power_expression(text)
    if len(expression)>500: raise ValueError('Слишком длинное выражение')
    tree = ast.parse(normalize(expression), mode='eval')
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
            if isinstance(n.op, ast.Pow) and b==int(b) and 0<=b<=100 and abs(a)<=10000: return a**int(b)
        raise ValueError('Не арифметическое выражение')
    return visit(tree)

def check(item, values):
    if item.kind == 'manual': return None
    try:
        if item.kind == 'cells':
            if len(values)!=len(item.expected) or len(item.validators)!=len(values):return False
            results=[check_cell(v,e,mode) for v,e,mode in zip(values,item.expected,item.validators)]
            if False in results:return False
            return None if None in results else True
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
            def same(a,b):
                try: return decimal(a).is_finite() and decimal(a)==decimal(b)
                except InvalidOperation: return normalize(a)==normalize(b)
            return all(same(a,b) for a,b in zip(values,item.expected))
        return all(decimal(a).is_finite() and decimal(a)==decimal(b) for a,b in zip(values,item.expected))
    except (InvalidOperation,ValueError,SyntaxError,ZeroDivisionError,IndexError,TypeError,OverflowError):
        return False


def valid_values(item, values):
    if not isinstance(values,list) or not 1<=len(values)<=10:return False
    for index,value in enumerate(values):
        if not isinstance(value,str) or len(value)>3000:return False
        allow_blank=item.kind=='cells' and index<len(item.validators) and item.validators[index]=='mark'
        if not value.strip() and not allow_blank:return False
    return True

def render_text(text,filled=False):
    return content_html.inline(text,filled=filled,notebook=True).replace('\n','<br>')


def render_prose(text):
    return content_html.prose(content_html.student_text(text),notebook=True)


def check_cell(value, expected, mode):
    value=value.strip(); expected=expected.strip()
    if mode=='manual':return None
    if mode=='yesno':
        verdict=lambda s: 'да' if re.match(r'^(?:да\b|✓|✔)',s.lower()) else 'нет' if re.match(r'^(?:нет\b|✗|✘)',s.lower()) else ''
        return bool(verdict(value)) and verdict(value)==verdict(expected)
    if mode=='mark':
        mark=lambda s: '✓' if s.strip().lower() in ('✓','✔','+','да') else '' if s.strip().lower() in ('','нет','-','−') else '?'
        return mark(value)==mark(expected)
    if mode in ('factors','prime_factors','product'):
        expression=normalize(model.power_expression(value)).replace('^','**')
        if mode=='product':
            if not re.fullmatch(r'\d+\*\d+',expression):return False
            return sorted(map(int,expression.split('*')))==sorted(map(int,normalize(expected).split('*')))
        if len(expression)>500 or not re.fullmatch(r'\d+(?:\*\*\d+)?(?:\*\d+(?:\*\*\d+)?)*',expression):return False
        terms=re.findall(r'(\d+)(?:\*\*(\d+))?',expression)
        if any(int(base)<1 or int(base)>10**12 or not 1<=int(power or 1)<=100 for base,power in terms):return False
        factors=[int(base) for base,power in terms for _ in range(int(power or 1))]
        if len(factors)<2:return False
        import math
        if math.prod(factors)!=arithmetic(re.split(r'\s*\(',expected)[0]):return False
        if mode=='prime_factors':
            if not all(n>=2 and all(n%d for d in range(2,math.isqrt(n)+1)) for n in factors):return False
        return True
    if mode=='sum':
        return bool(re.fullmatch(r'\d+(?:\+\d+)+',normalize(value))) and sorted(normalize(value).split('+'))==sorted(normalize(expected).split('+'))
    if mode=='equation':return normalize(value)==normalize(expected)
    if mode=='approx':
        return arithmetic(re.split(r'≈|=',value)[-1])==arithmetic(expected)
    if mode=='number':return decimal(value).is_finite() and decimal(value)==decimal(expected)
    return normalize(value).strip('.')==normalize(expected).strip('.')

def student_task_text(task):
    if '[ГЕН' not in task.text: return task.text
    intro=re.sub(r'`?\[ГЕН[^\]]+\]`?','',task.text).strip()
    return intro+'\n'+'\n'.join(i.label+') '+i.text for i in task.items)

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
    dividend=re.search(r'(\d[\d \u00a0]*)(?=\s+на)',q)
    if dividend and re.search(r'Делится ли',q,re.I) and not re.search(r'Объясни',q,re.I):
        n=int(normalize(dividend[1]))
        divisors=list(map(int,re.findall(r'на (\d+)',q)))
        item.kind='signs'; item.fields=[f'На {d}?' for d in divisors]
        item.choices={name:['да','нет'] for name in item.fields}
        item.expected=['да' if n%d==0 else 'нет' for d in divisors]
        return item
    if 'Запиши степенью' in intro:
        factors=[arithmetic(v) for v in q.split('=')[0].split('·')]
        if factors and all(v==factors[0] for v in factors):
            item.kind='power'; item.fields=['Основание','Показатель']; item.expected=[str(factors[0]),str(len(factors))]; return item
    if 'степенью и числом' in context:
        item.kind='power'; item.fields=['Основание','Показатель','Число']; item.expected=['4','4','256']; return item
    if 'Сравни (поставь' in intro:
        left,right=re.split(r' и |_{2,}',q); a1,b1=arithmetic(left),arithmetic(right)
        item.kind='signs'; item.fields=['Знак']; item.choices={'Знак':['>','<','=']}; item.expected=['>' if a1>b1 else '<' if a1<b1 else '=']; return item
    if '135 конфет' in q and 'Если можно' in q:
        item.kind='signs'; item.fields=['В 9 коробок?','По сколько в 9','В 2 коробки?','В 5 коробок?','По сколько в 5']
        item.choices={name:['да','нет'] for name in item.fields if '?' in name}
        item.expected=['да','15','нет','да','27']; return item
    if 'Когда он закончился' in q:
        match=re.search(r'(\d+):(\d+)',a);item.fields=['Часы','Минуты'];item.expected=list(match.groups());return item
    if 'увеличивается или уменьшается' in q:
        item.kind='signs';item.fields=['Расстояние','За час, км','Через 3 часа, км'];item.choices={'Расстояние':['увеличивается','уменьшается']};item.expected=['увеличивается','9','27'];return item
    if 'Расставь знаки' in intro or 'Разложи' in intro or 'множител' in intro.lower():
        item.kind='manual'; item.fields=['Разложение и объяснение']
        candidate=re.split(r'\s+\((?:или|например)\b',a,maxsplit=1)[0]
        if 'между четырьмя двойками' in intro and re.findall(r'\d+',candidate)!=['2']*4:
            item.key='⚠ В исходном ответе пять двоек. Четырьмя двойками без скобок возможны 8, 10, 16; для 12 нужны скобки: (2 + 2 + 2) · 2. Исходный ответ: '+a
        return item
    if not a or (re.search(r'Почему|Где ошибка|В чём|Объясни|Прав ли|Перепиши|Мои трудные',context,re.I) and 'Найди ошиб' not in intro):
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
    if 'Сколько это минут' in q:
        item.fields=['Километров','Минут']; item.expected=['120','90']; return item
    if 'Пачка из 6 яиц' in q:
        item.fields=['Одно яйцо, рублей','10 яиц, рублей']; item.expected=['15','150']; return item
    if 'Тетрадь стоит 40' in q:
        item.fields=['30 тетрадей, рублей','Каждому, рублей']; item.expected=['1200','400']; return item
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


def compile_table(task, block, topic):
    table=model.task_table(block.text)
    answers=dict(model.parts(block.answer)[1])
    task.source_table=table
    task.intro=block.text.splitlines()[0]
    for index,row in enumerate(table['rows']):
        if row['sample']:continue
        label=row['label']
        key=answers.get(label,block.answer if not answers else '')
        fields=[table['headers'][c] for c in row['blanks']]
        values=[v.strip(' .;') for v in key.split(';') if v.strip(' .;')]
        modes=[]; manual=False
        if fields==['Сумма (+)','Произведение (·)']:
            values=['✓',''] if key.strip(' .;')=='сумма' else ['','✓']
            modes=['mark','mark']
        elif 'Проба' in fields:
            # A prose trial needs the tutor; the numeric quotient still gets
            # checked before the row can be submitted for manual review.
            values=['',numeric_key(key)];modes=['manual','number']
            note='Пробу проверит репетитор. Число в колонке «Ответ» проверяется автоматически.'
            if note not in task.notes:task.notes.append(note)
        elif 'Прикидка' in fields:
            nums=re.findall(NUM,re.sub(r'\([^)]*\)','',key))
            values=nums;modes=['approx','number']
        elif 'На сколько больше' in fields:
            values=re.findall(NUM,key);modes=['number','number']
        if not modes:
            for column,expected in zip(row['blanks'],values):
                heading=table['headers'][column].lower()
                if 'простые множители?' in heading or heading.endswith('множители?'):mode='yesno'
                elif 'простые множители' in heading:mode='prime_factors'
                elif 'на множители' in heading:mode='factors'
                elif 'по разрядам' in heading:mode='sum'
                elif 'Умножение'==table['headers'][column] or 'Повернул' in table['headers'][column]:mode='product'
                elif '=' in expected:mode='equation'
                elif re.fullmatch(NUM,expected):mode='number'
                elif re.match(r'^(да|нет)\b',expected):mode='yesno'
                elif re.fullmatch(r'[а-яё, ]+',expected,re.I):mode='words'
                else:manual=True;mode='words'
                modes.append(mode)
        if len(values)!=len(fields):raise ValueError(f'Table key/cell mismatch {task.id} {label}: {values} / {fields}')
        values=[re.split(r'\s+\((?:или|например)\b',v)[0] if mode in ('factors','prime_factors') else v for v,mode in zip(values,modes)] if not manual else values
        itemid=task.id+'-i'+(label or str(index+1))
        row['item_id']=itemid
        item=Item(itemid,label,'; '.join(h+': '+c for h,c in zip(table['headers'],row['cells']) if c),
                  kind='manual' if manual else 'cells',fields=fields,expected=values,key=key,topic=topic,validators=modes)
        for heading,mode in zip(fields,modes):
            if mode=='yesno':item.choices[heading]=['да','нет']
            elif mode=='mark':item.choices[heading]=['✓','нет']
        task.items.append(item)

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
    if day.note:
        note=re.search(r'В шапке: «([^»]+)»',day.note)
        sections.append({'title':'Инструкция','blocks':[{'kind':'rule','label':'Инструкция','text':note[1] if note else day.note}]})
    for s in day.sections:
        blocks=[]
        for b in s.blocks:
            if b.kind!='task': blocks.append({'kind':b.kind,'text':b.text,'label':b.label}); continue
            tid=dayid+'-t'+str(b.number)
            text=content_html.student_text(re.sub(r'\n(?:Строка|Внизу).*','',b.text))
            samples=[line for line in text.splitlines() if line.startswith(('Образец:', 'Образец проверки:'))]
            notes=[line for line in text.splitlines() if line.startswith('Подсказка:')]
            text='\n'.join(line for line in text.splitlines() if line not in samples+notes)
            text=re.sub(r'\s*`?\[ЛИНИИ \d+\]`?', '',text)
            intro,qp=model.parts(text)
            task=Task(tid,b.number,intro,text,[],warmup='Разминка' in s.title or ('Каникулы' in day.title and b.number==1),table='[ТАБЛИЦА' in text,bonus=s.bonus,control=day.control or s.control)
            task.samples=samples;task.notes=notes
            topic=topic_for(day.title,s.title,text)
            tokens=re.findall(r'\[ГЕН[^\]]+\]',text)
            if model.task_table(text):
                compile_table(task,b,topic)
            elif tokens:
                task.intro=re.sub(r'`?\[ГЕН[^\]]+\]`?','',intro).strip()
                for token in tokens:
                    try: rows=generators.generate(token)
                    except ValueError as exc:
                        task.unavailable='Генератор PDF ещё не поддерживает это задание. Репетитор добавит его после обновления движка.'
                        continue
                    for i,r in enumerate(rows,1):
                        expression=f'{r["left"]} {r["op"]} {r["right"]}'
                        if r.get('diagram'): expression+=' '+f'[{r["diagram"]} {r["left"]} {"×" if r["op"]=="·" else ":"} {r["right"]}]'
                        task.items.append(Item(tid+'-i'+str(i),model.item_label(i),expression,expected=[str(r['answer'])],key=str(r['answer']),topic=topic,written='столбик' in token or 'уголк' in token))
            elif task.table:
                task.items=[Item(tid+f'-i{a}x{b}',f'{a}×{b}',f'{a} · {b}',expected=[str(a*b)],key=str(a*b),topic='Таблица умножения') for a in range(2,10) for b in range(2,10)]
                task.intro=text.split('`')[0]
            elif 'Таблица квадратов' in text:
                task.squares=True
                task.intro='Таблица квадратов — заполни.'
                task.items=[Item(tid+f'-i{n}',str(n),f'{n}²',expected=[str(n*n)],key=str(n*n),topic='Степени') for n in range(3,16)]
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
            task.warmup=bool(task.warmup and (task.table or tokens))
            blocks.append({'kind':'task','task':task})
        if blocks: sections.append({'title':s.title,'blocks':blocks,'bonus':s.bonus,'control':day.control or s.control})
    return Lesson(dayid,month,week,day.number,day.title,when.isoformat(),sections,day.tutor,source,day.control or any(s.control for s in day.sections))

def holiday_date(label,month,fallback):
    names=('января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря')
    match=re.search(r'(?<!\d)(\d{1,2})\s+('+'|'.join(names)+r')(?:\s+(\d{4}))?',label.strip())
    if not match:
        numeric=re.search(r'(?<!\d)(\d{1,2})[.](\d{1,2})(?:[.](\d{4}))?(?!\d)',label)
        if not numeric: return fallback
        year,source_month=map(int,month.split('-'));number=int(numeric[2])
        return date(int(numeric[3]) if numeric[3] else year+int(number<source_month),number,int(numeric[1]))
    year,source_month=map(int,month.split('-')); number=names.index(match[2])+1
    return date(int(match[3]) if match[3] else year+int(number<source_month),number,int(match[1]))

@lru_cache(maxsize=1)
def catalog():
    lessons={}; sources=[]
    for path in sorted(CONTENT_ROOT.glob('20??-??_*/*_содержание.md')):
        month=path.parent.name[:7]; match=re.search(r'Неделя_(\d+)',path.name)
        if not match: continue
        number=int(match[1]); text=path.read_text(encoding='utf-8'); sources.append(path)
        week=model.read_week(path,number)
        dm=re.search(r'\*\*Даты:\*\*\s*(\d+)',text)
        start=date.fromisoformat(month+'-'+dm[1].zfill(2))
        for offset,day in enumerate(week.days):
            lesson=compile_day(month,number,day,holiday_date(day.date_label or day.title,month,start+timedelta(days=offset)),str(path))
            lessons[lesson.id]=lesson
        if week.holidays:
            hm=re.search(r'# Каникулы[^\n]*?·\s*(\d+)[–-]',text)
            hstart=date.fromisoformat(month+'-'+(hm[1] if hm else '28'))
            for offset,day in enumerate(week.holidays):
                day.title='Каникулы · '+day.title
                for section in day.sections:
                    section.title='Разминка и повторение ≈ 15 мин'
                lesson=compile_day(month,5,day,holiday_date(day.date_label,month,hstart+timedelta(days=offset)),str(path))
                lessons[lesson.id]=lesson
    if not lessons: raise RuntimeError('Нет файлов *_содержание.md в CONTENT_ROOT')
    return lessons

def lookup():
    days=catalog(); tasks={t.id:(d,t) for d in days.values() for t in d.tasks}
    items={i.id:(d,t,i) for d in days.values() for t in d.tasks for i in t.items}
    return days,tasks,items
