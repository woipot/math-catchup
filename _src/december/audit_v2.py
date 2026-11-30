"""Fail-closed audit of v2: computed arithmetic plus explicit proofs for word tasks.

No source answer is used to derive an expected value. Every task is accounted for;
new prose tasks require a computation/proof policy rather than silently passing.
"""
import itertools
from copy import copy
import math
import re
from model import parts, item_label, power_expression
from generators import generate
from verify import calc, fmt, numbers, question_value, equality_audit, expression_at_start


def clean(text):
    return re.sub(r'\([^()]*\)', '', text).strip(' .;')

def result(text):
    text=clean(text)
    if '=' in text: text=text.rsplit('=',1)[1]
    ns=numbers(text)
    if not ns: raise ValueError('No numeric result: '+text)
    return ns[0]


def results(text):
    return [result(t) for t in clean(text).split(';') if numbers(t)]


def expr(q):
    m=re.search(r'\[(?:СТОЛБИК|УГОЛОК) ([^\]]+)\]',q)
    if m: return m[1]
    return q.split('=')[0].strip()


# Independent mathematical models for narrative questions. None stores the answer.
# Tuple: expressions, extraction (result / results / all / first / last).
POLICIES={
 (1,1,11):(['90/6','90/6*10'],'results'),
 (1,2,3):(['4*100+7','3*1000+5*10','12*10','45*100'],'items'),
 (1,2,4):(['370//10','2400//100','4370//10','5208//100'],'items'),
 (1,2,10):(['(47+5)//10*10','(83+5)//10*10','(125+5)//10*10','(487+50)//100*100','(1350+50)//100*100','(920+50)//100*100'],'items'),
 (1,2,11):(['4800/600'],'result'), (1,2,13):(['40*30','2400/6'],'results'),
 (1,3,9):(['12*18'],'result'),
 (1,4,4):(['12','13','12*13','144','144/12'],'all'),
 (1,4,5):(['3+50/100','1+1/2','12+50/100'],'items'),
 (1,4,6):(['18/2','50/2','7/2','15/2','1/2','25/2'],'items'),
 (1,4,9):([['6','12','6*1.5'],['1.5*60'],['2.5*60']],'item_all'),
 (1,4,11):(['80*1.5','1.5*60'],'results'),
 (1,5,3):([['1.5*6'],['12*25'],['480/4'],['18*1.5','135/(18*1.5)']],'item_results'),
 (1,5,5):(['(10-3)/(3-2)+1','(10-3)/(3-2)','10-3','(10-3)/(3-2)+1','3','10'],'all'),
 (2,1,4):([['(498+50)//100*100+(307+50)//100*100','498+307'],['(912+50)//100*100-(389+50)//100*100','912-389']],'item_all_clean'),
 (2,1,7):(['(28-4)/2'],'result'), (2,2,3):(['347*6'],'last'),
 (2,2,7):(['1250*6'],'result'), (2,3,8):(['18*54'],'result'),
 (2,4,2):(['756/6'],'last'), (2,4,6):(['24','4','24*4','816','816/4'],'all'),
 (2,4,8):(['100//8','100%8'],'last2'), (2,5,5):(['(40-7)/3'],'first'),
 (3,1,6):(['1000//45','1000%45'],'all_clean'),
 (3,2,3):(['36/6*3'],'last'), (3,2,7):(['3*45+120'],'last'),
 (3,3,5):([str(n)+'**2' for n in range(1,16)],'all'),
 (3,3,7):(['4**4'],'result'),
 (3,4,7):(['6000/4','6000/4*3'],'results'),
 (3,5,5):(['3*45+120','(960-2*30)/4'],'items'),
 (3,5,7):(['1**2+2**2+3**2'],'first'),
 (4,1,2):([['72-8','72/8'],['120-15','120/15']],'item_all'),
 (4,1,3):(['175/5','24/3+8','85+85+37'],'items'),
 (4,1,5):([['2000/4','2000/4*7'],['1200/8','1800/(1200/8)']],'item_first_result'),
 (4,1,6):(['(4000+450-1)//450'],'last'), (4,1,7):(['3*120','1200/75'],'items'),
 (4,2,2):(['60*4','350/5','90/15','1.5*4'],'items'),
 (4,2,3):([['27/(4+5)'],['24/(16-4)'],['4+5','(4+5)*3']],'item_results'),
 (4,2,4):(['45*4','210/3','60/12','480/6'],'items'),
 (4,2,5):(['3*14+2*12'],'result'), (4,2,6):(['420/(60+80)','2.5*80'],'items'),
 (4,3,8):([str(math.lcm(4,6,10))] if hasattr(math,'lcm') else ['4*3*5'],'first'),
 (5,1,3):(['3*24-17'],'result'), (5,2,3):(['3*12/9'],'result'),
 (5,3,3):(['2.5*60'],'result'), (5,4,3):(['5**2','6*7'],'items'),
 (5,6,3):([str(sum(len(str(n)) for n in range(1,31)))],'first'),
 (5,7,3):(['120/24'],'first'),
}


def policy_values(task, expressions, mode):
    _,ap=parts(task.answer)
    if mode=='items': return [result(a) for _,a in ap], [calc(e) for e in expressions]
    if mode.startswith('item_'):
        actual=[];expected=[]
        for (_,a),es in zip(ap,expressions):
            if mode=='item_results': vals=results(a)
            elif mode=='item_all_clean': vals=numbers(clean(a))
            elif mode=='item_first_result': vals=[numbers(a)[0],result(a)]
            else: vals=numbers(a)
            actual+=vals;expected += [calc(e) for e in es]
        if len(ap)!=len(expressions): raise ValueError('Policy item count mismatch')
        return actual,expected
    if mode=='result': actual=[result(task.answer)]
    elif mode=='results': actual=results(task.answer)
    elif mode=='first': actual=numbers(task.answer)[:1]
    elif mode=='last': actual=numbers(task.answer)[-1:]
    elif mode=='last2': actual=numbers(task.answer)[-2:]
    elif mode=='all_clean': actual=numbers(clean(task.answer))
    else: actual=numbers(task.answer)
    return actual,[calc(e) for e in expressions]


def proofs(key,task):
    """Return computed evidence + a predicate binding the source to that evidence."""
    a=task.answer; compact=re.sub(r'\s+','',a).rstrip('.')
    qp=parts(task.text)[1];ap=parts(a)[1]
    def terms(e): return [calc(v) for v in re.split(r'[·×]',e)]
    def prime(n): return n>=2 and all(n%d for d in range(2,math.isqrt(int(n))+1))
    if key==(1,1,5): return ['addition operands → слагаемые, sum; multiplication operands → множители, product'],compact=='слагаемые,сумма;множители,произведение'
    if key==(1,1,6):
        sums,products=a.split('произведения:')
        ss=sums.split(':',1)[1].strip(' ;').split(',');ps=products.rstrip('.').split(',')
        original=task.text.split(':',1)[1].split('\n')[0].rstrip('.').split(';')
        canon=lambda x:re.sub(r'\s+','',x).rstrip('.')
        return [str(calc(v)) for v in ss+ps], all('+' in v for v in ss) and all('·' in v for v in ps) and sorted(map(canon,original))==sorted(map(canon,ss+ps))
    if key in ((1,1,7),(1,1,12)):
        # Verify every alternative, including 60 = 6 tens; distinguish + from ·.
        expressions=re.findall(r'\d+(?:\s*[+·]\s*\d+)+',a)
        vals=[calc(e) for e in expressions]
        if key==(1,1,12): return list(map(str,vals)),all(v==36 for v in vals) and len(expressions)>=6
        return list(map(str,vals)),all(v in (36,60) for v in vals) and 'нет' in a and 'сумма' in a and 'произведение' in a and '60 = 6 дес.' in a and calc('6*10')==60
    if key==(1,1,10): return ['0*x=0 ≠ 5 for every x'],all(v in a for v in ('такого числа нет','любое число','даёт 0')) and 5!=0
    if key==(1,2,5): return [str(calc('24*10'))], '24 десятка' in a and numbers(a)[-1]==calc('24*10')
    if key==(1,3,7):return [str(calc('7*10+7*2'))],all(v in a for v in ('обе части','7 · 2 = 14'))
    if key==(1,4,8):return [str(calc('6*2')>calc('6*1.5')),str(calc('9*0.5')==calc('9/2'))],'больше' in ap[0][1] and '6 · 2' in ap[0][1] and 'одно и то же' in ap[1][1]
    if key==(2,1,5):return [str(calc('537+463')),str(calc('6000-2384'))], 'обратное сложению' in ap[0][1] and result(ap[1][1])==calc('6000-2384')
    if key==(2,3,5):return [str(calc('50*40')),str(calc('47*30'))],calc('423')<calc('50*40') and numbers(a)[-2:]==[calc('47*30'),calc('141')] and 'намного меньше' in a
    if key==(2,5,2):return [str(50//6),str(math.ceil(50/6)),'7 ≥ 6'], '→ 8' in a and '→ 9' in a and 'нет, остаток всегда меньше' in a
    if key==(3,3,8):
        vals=[2**n for n in (6,7,8,10)]
        return list(map(str,vals)),all(str(v) in a for v in vals) and numbers(a)[-1]==2**10%10 and '2, 4, 8, 6' in a
    if key==(4,1,4):return [str(calc(e)) for e in ['20-5','12000/4','18+6','3']], [result(v) for _,v in ap[:3]]==[calc(e) for e in ['20-5','12000/4','18+6']] and 'у Ани; разделить на 3' in ap[3][1]
    if key in ((4,3,2),(4,3,9)):
        n=24 if key[-1]==2 else 36
        pairs=[(i,n//i) for i in range(1,math.isqrt(n)+1) if n%i==0]
        given=[tuple(map(int,m)) for m in re.findall(r'(\d+)\s*·\s*(\d+)',a)]
        return list(map(str,pairs)),given==pairs
    if key==(2,2,3):return [str(calc(e)) for e in ('300*6','40*6','7*6','347*6')],numbers(a.split(';')[0])==[calc(e) for e in ('300*6','40*6','7*6','347*6')] and '4 десятка' in a and '2 единицы' in a
    if key==(2,4,2):return [str(calc('945/7'))],numbers(a)[-1]==calc('945/7') and all(v in a for v in ('24 десятки','35','по 5'))
    if key==(4,3,4):return [str(84%d==0) for d in (6,14,5)]+[str(2*2*3*7)],re.findall(r'— (да|нет)',a)==['да','да','нет'] and result(a.split(';')[-1])==2*2*3*7
    if key==(4,3,5):
        given=[terms(v.rstrip('.;')) for _,v in ap]
        return [str(math.prod(v)) for v in given], [math.prod(v) for v in given]==[int(re.search(r'\d+',v)[0]) for _,v in qp] and all(prime(n) for v in given for n in v)
    if key==(4,3,7):return [str(2*2*3*3),str(2*2*3*5)], '36 = 2 · 2 · 3 · 3' in a and '60 = 2 · 2 · 3 · 5' in a and 'сумма' in a and 'составные' in a
    if key==(4,4,4):
        vs=[result(ap[0][1]),result(ap[1][1]),numbers(ap[2][1])[-1],calc(ap[3][1].split('(')[0])]
        expected=[calc('4200+4200/3'),calc('75/(12+13)'),calc('(100+30-1)//30'),calc('2*3*3*5')]
        return list(map(str,expected)),vs==expected and all(prime(n) for n in [2,3,3,5]) and 'не простые' in a and 'сумма' in a
    if key==(4,5,4):
        possible=[(10-k)+5*k for k in range(11)]
        return list(map(str,possible)),25 not in possible and a.startswith('нельзя') and 'чётна' in a
    if key==(4,5,5):
        possible={calc('2'+''.join(op+'2' for op in ops)) for ops in itertools.product(['+','*'],repeat=3)}
        valid=len(qp)==len(ap)
        for (_,q),(_,v) in zip(qp,ap):
            # Parentheses can belong to the solution itself. Strip only a prose
            # alternative, such as " (или ...)", before checking all four twos.
            candidate=re.split(r'\s+\((?:или|например)\b',v,maxsplit=1)[0].rstrip('.; ')
            target=re.fullmatch(r'(\d+)(?:\s+\(здесь можно поставить скобки\))?\.?',q)
            valid &= bool(target) and bool(re.fullmatch(r'[2+·×*()\s]+',candidate)) and re.findall(r'\d+',candidate)==['2']*4 and calc(candidate)==calc(target[1])
        return ['Без скобок возможны: '+', '.join(fmt(v) for v in sorted(possible)), '12 недостижимо четырьмя двойками и знаками +, ·; со скобками (2 + 2 + 2) · 2 = 12'],valid
    if key==(5,5,3):return [str((19*60+40+90)//60)+':'+str((19*60+40+90)%60).zfill(2)], '21:10' in a
    if key==(5,8,3):
        # Enumerate all nine possible light coins and both ternary outcomes.
        outcomes=[((coin//3)-1,coin%3-1) for coin in range(9)]
        return list(map(str,outcomes)),len(set(outcomes))==9 and '3 + 3 + 3' in a and '1 и 1' in a and 'если равны' in a
    return None


def quantity_equalities(text):
    text=re.sub(r'(\d+) тысячи, (\d+) сотен, (\d+) десятков, (\d+) единиц',r'(\1 * 1000 + \2 * 100 + \3 * 10 + \4)',text)
    text=re.sub(r'(\d+) десятка и (\d+) единицы',r'(\1 * 10 + \2)',text)
    text=re.sub(r'(\d+) (?:десятка|десятков|десятки)',r'(\1 * 10)',text)
    text=re.sub(r'(\d+) сотни',r'(\1 * 100)',text)
    text=re.sub(r'(\d+) тысячи',r'(\1 * 1000)',text)
    text=re.sub(r'(\d+) р\. (\d+) к\.',r'(\1 + \2 / 100)',text)
    # The source marks incorrect attempts with a cross before showing a correction.
    return re.sub(r'[^;\n]*?✗\s*→', '', text)


def audit_boxes(week,report):
    records=[]
    for day in week.days:
        for sec in day.sections:
            for block in sec.blocks:
                if block.kind=='task':continue
                text=re.sub(r'\*\*(.+?)\*\*',r'\1',block.text)
                text=quantity_equalities(text)
                # Expand quantities before comparing them: 24 tens = 240,
                # 3 rubles 50 kopecks = 3.5 rubles. Never compare unlike units.
                text=re.sub(r'(\d+) р\. (\d+) к\.',r'(\1 + \2 : 100)',text)
                text=text.replace('½','0,5').replace('рубля','').replace('копеек',': 100').replace(' р.',';')
                text=re.sub(r'(\d+) (?:десятка|десятков|десятки|дес\.)',r'(\1 · 10)',text)
                text=re.sub(r'(\d+) (?:сотни|сотен|сот\.)',r'(\1 · 100)',text)
                # A carry explanation omits the previously calculated product.
                text=re.sub(r'(\d+\s*·\s*\d+)\s*=\s*(\d+), плюс (\d+)\s*=\s*(\d+)',r'\1 = \2; \2 + \3 = \4',text)
                # Separate a parenthesized check from the outer equality.
                text=re.sub(r'\(([^()]*(?:=)[^()]*)\)',r'; \1; ',text)
                # ×25 = ×100 and :4 describes a transformation of operations.
                shorthand='×25 = ×100 и : 4' in text
                if shorthand:
                    assert calc('100/4')==25
                    text=text.replace('×25 = ×100 и : 4','')
                text=re.sub(r'×(?:99|101|11) = ×(?:100|10)', '', text)
                text=quantity_equalities(text)
                text=re.sub(r'\([^)]*\):', ';', text)
                # Expanded place-value descriptions are lists of addends.
                text=re.sub(r'(\d+) = \((\d+) \* 1000\), 0 сотен, (\d+) десятков, 0 единиц',r'\1 = \2 * 1000 + \3 * 10',text)
                bad,count=equality_audit(text)
                report['equality_checks']+=count
                record={'day':day.number,'label':block.label,'equalities':count,'diagram_answers':[]}
                for line in block.text.splitlines():
                    token=re.search(r'\[(?:СТОЛБИК|УГОЛОК) ([^\]]+)\]',line)
                    answer=re.search(r'Ответ:\s*\**(\d+)',line)
                    if token and answer:
                        expected=calc(token[1]);given=calc(answer[1]);report['worked_checks']+=1
                        record['diagram_answers'].append(str(expected))
                        if given!=expected:bad.append('Ответ образца: '+str(given)+' вместо '+str(expected))
                if bad:report['discrepancies'].append({'week':week.number,'day':day.number,'task':0,'label':block.label,'issues':bad,'source_answer':block.text})
                records.append(record)
    report['worked_examples']=records


def verify_v2(week,config):
    report={'discrepancies':[],'exercises':[],'item_checks':0,'equality_checks':0,'generated_examples':0,'worked_checks':0}
    answers={}
    for day in week.days:
        for section in day.sections:
            for task in section.blocks:
                if task.kind!='task':continue
                key=(5 if day.holiday else week.number,day.number,task.number)
                issues=[];computed=[];method='arithmetic'
                source_task=task
                task=copy(task)
                task.text='\n'.join(line for line in task.text.splitlines() if not line.startswith(('Образец:', 'Образец проверки:')))
                task.text=re.sub(r'\s*`?\[ЛИНИИ \d+\]`?', '', task.text)
                rows=[r for token in re.findall(r'\[ГЕН[^\]]+\]',task.text) for r in generate(token)]
                if rows:
                    for r in rows:
                        assert calc(f'{r["left"]}{r["op"]}{r["right"]}')==r['answer']
                    report['generated_examples']+=len(rows)
                    value='; '.join(f'{item_label(i)}) {r["answer"]}' for i,r in enumerate(rows,1));method='seeded generator'
                elif '[ТАБЛИЦА' in task.text:
                    computed=[str(a*b) for a in range(2,10) for b in range(2,10)]
                    value='; '.join(computed);method='computed 8×8 table'
                elif not task.answer:
                    if not any(v in task.text.lower() for v in ('ошиб','научился')):raise ValueError('Missing answer '+str(key))
                    value='Индивидуальная работа: проверить решения / три достижения ученика.';method='individual rubric'
                else:
                    value=task.answer
                    from model import task_table
                    table=task_table(task.text)
                    policy=POLICIES.get(key)
                    proof=None if table or (week.number==1 and day.number==1) else proofs(key,task)
                    _,qp=parts(task.text);_,ap=parts(task.answer)
                    if week.number==1 and day.number==1:
                        from audit_day_one import audit_task
                        computed,pilot_issues=audit_task(source_task)
                        issues+=pilot_issues;method='new-format independent model / worked examples'
                    elif table:
                        from audit_tables import audit_table
                        computed,table_issues=audit_table(task);issues+=table_issues;method='independent table model / filled examples'
                    elif proof:
                        computed,valid=proof;method='enumeration / mathematical proof'
                        if not valid:issues.append('Ответ не соответствует вычислению / условию')
                    elif policy:
                        actual,expected=policy_values(task,*policy)
                        computed=list(map(fmt,expected));method='independent word/quantity model'
                        if actual!=expected:issues.append('Вычислено '+str(expected)+', в источнике '+str(actual))
                    else:
                        qp=qp or [('',task.text)];ap=ap or [('',task.answer)]
                        if len(qp)!=len(ap):raise ValueError('Item count mismatch '+str(key))
                        for (label,q),(alabel,a) in zip(qp,ap):
                            if label!=alabel:raise ValueError('Label mismatch '+str(key))
                            expected=None
                            q=re.sub(r'\n(?:Строка|Внизу).*','',q,flags=re.S)
                            q=re.sub(r'\([^()]*[а-яА-Я][^()]*\)', '', q).strip(' .;')
                            if '[ТОЧКИ' in q:
                                x,y=map(int,re.search(r'(\d+)×(\d+)',q).groups());expected=calc(f'{x}*{y}')
                            elif '[ПРЯМОУГОЛЬНИК' in q:
                                expected=calc(re.search(r'ПРЯМОУГОЛЬНИК ([^\]]+)',q)[1])
                            elif 'семейк' in task.text.lower():
                                x,y,z=map(int,re.findall(r'\d+',q))
                                canonical=f'{y}·{x}={z},{z}:{x}={y},{z}:{y}={x}'
                                computed.append(canonical)
                                if re.sub(r'\s+','',a).rstrip('; .')!=canonical or x*y!=z:issues.append(label+') неверная семейка')
                                continue
                            elif 'Сколько раз помещается' in task.text:
                                d,n=map(int,re.search(r'(\d+) в (\d+)',q).groups());expected=[calc(f'{n}//{d}'),calc(f'{n}//{d}*{d}')]
                                actual=numbers(a)
                            elif 'Запиши степенью' in task.text:
                                fs=[calc(e) for e in q.split('=')[0].split('·')];base=fs[0];power=len(fs)
                                expected=base**power;actual=calc(a.rstrip('.;'))
                                if not all(f==base for f in fs) or power_expression(a).rstrip('.;').replace(' ','')!=f'{fmt(base)}**{power}':issues.append(label+') неверная запись степени')
                            elif 'Сравни (поставь' in task.text:
                                left,right=re.split(r' и |_{2,}',q);x,y=calc(left),calc(right);sign='>' if x>y else '<' if x<y else '='
                                computed.append(f'{fmt(x)} {sign} {fmt(y)}')
                                if numbers(a)!=[x,y] or sign not in a:issues.append(label+') неверное сравнение')
                                continue
                            elif ('Поставь скобки' in task.text or 'Поставь скобки' in q) and '=' in q:
                                q=q.split(':',1)[-1].strip() if q.startswith('Поставь скобки:') else q
                                lhs,rhs=q.split('=');expected=calc(rhs);actual=calc(a.rstrip('.;'))
                                if re.sub(r'[\s()]','',a).rstrip('.;')!=re.sub(r'[\s()]','',lhs):issues.append(label+') изменены операнды')
                            elif 'Найди ошиб' in task.text or 'Найди ошиб' in q:
                                lhs,rhs=q.split('=');expected=calc(lhs);actual=result(a) if numbers(a) else expected
                                if 'верно' in a:
                                    valid=expected==calc(expression_at_start(rhs))
                                    if a.startswith('неверно')==valid:issues.append(label+') неверная оценка')
                                    if valid:actual=expected
                            elif 'ост.' in a:
                                n,d=map(int,re.search(r'(\d+)\s*:\s*(\d+)',expr(q)).groups());expected=list(map(calc,map(str,divmod(n,d))));actual=numbers(a)[:2]
                            else:
                                try:
                                    expected=question_value(q if '=' in q and '__' in q.split('=')[0] else expr(q));actual=result(a)
                                except Exception as exc:
                                    raise ValueError(f'Cannot audit {key} {label}: {q}') from exc
                            if not isinstance(expected,list):
                                if '[ТОЧКИ' in q or '[ПРЯМОУГОЛЬНИК' in q:actual=result(a)
                            computed.append(str(expected))
                            if actual!=expected:issues.append(label+') вычислено '+str(expected)+', дано '+str(actual))
                    # Audit all equalities with arithmetic-only, balanced terms.
                    bad,count=equality_audit(quantity_equalities(task.answer))
                    report['equality_checks']+=count
                    issues+=['Неверное равенство: '+v for v in bad]
                    report['item_checks']+=len(computed)
                for sample in source_task.text.splitlines():
                    if sample.startswith(('Образец:', 'Образец проверки:')) and not (week.number==1 and day.number==1):
                        sample=re.sub(r'→ неверно,', '→',sample)
                        if 'неверно' in source_task.text.lower() or 'Найди ошиб' in source_task.text or 'Поставь скобки' in source_task.text:
                            sample=re.sub(r'Образец:.*?→', 'Образец:',sample, count=1)
                        if re.search(r'/.*\*\*\d+\*\*.*?/',sample):
                            sample=re.sub(r'=.*?\*\*(\d+)\*\*.*?(?=\(прикидка)',r'= \1 ',sample)
                        bad,count=equality_audit(quantity_equalities(sample));report['worked_checks']+=count
                        issues+=['Неверный образец: '+v for v in bad]
                if issues:
                    value='⚠ Вычислено: '+'; '.join(computed)+'. Исходный ответ: '+task.answer
                    report['discrepancies'].append({'week':key[0],'day':day.number,'task':task.number,'issues':issues,'computed':computed,'source_answer':task.answer})
                answers[(day.number,task.number)]=value
                report['exercises'].append({'day':day.number,'task':task.number,'method':method,'computed':computed,'source_answer':task.answer,'bonus':section.bonus,'control':day.control or section.control})
    audit_boxes(week,report)
    return answers,report
