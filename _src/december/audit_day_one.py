"""Independent checks for the new week-one lesson, including every filled example."""
import re
from model import markdown_table, parts
from verify import calc, fmt, numbers, question_value, equality_audit


def canonical(text):
    return re.sub(r'\s+', '', text).rstrip('.;')


def table_rows(task):
    return markdown_table('\n'.join(line for line in task.text.splitlines() if line.startswith('|')))[1]


def audit_task(task):
    computed=[]
    issues=[]
    answers=dict(parts(task.answer)[1])
    questions=dict(parts(task.text)[1])

    def check(actual, expected, label):
        computed.append(str(expected))
        if actual != expected:
            issues.append(label+': ожидалось '+str(expected)+', дано '+str(actual))

    def dot_row(cell):
        r,c=map(int,re.search(r'ТОЧКИ (\d+)×(\d+)',cell).groups())
        return [r,c,f'{r}·{c}',f'{c}·{r}',r*c]

    def family(cell):
        x,y,z=map(int,re.search(r'(\d+)\s*·\s*(\d+)\s*=\s*(\d+)',cell).groups())
        check(x*y,z,'исходное умножение')
        return [f'{y}·{x}={z}',f'{z}:{x}={y}',f'{z}:{y}={x}']

    if task.number in (2,4,5,7):
        for row in table_rows(task):
            sample='(образец)' in row[0]
            label='образец' if sample else re.search(r'([а-я])\)',row[0])[1]
            values=row[1:] if sample else [v.strip(' .') for v in answers[label].split(';') if v.strip(' .')]
            if task.number==2:
                check([canonical(str(v)) for v in values],list(map(str,dot_row(row[0]))),label)
            elif task.number==4:
                check(list(map(canonical,values)),family(row[0]),label)
            elif task.number==5:
                expression=re.sub(r'^\s*[а-я]\)\s*','',row[0]).split('(образец)')[0].strip()
                expected='сумма' if '+' in expression else 'произведение'
                actual=('сумма' if values==['✓',''] else 'произведение' if values==['','✓'] else 'не отмечено') if sample else canonical(answers[label])
                check(actual,expected,label)
                computed.append(fmt(calc(expression)))
            else:
                n=int(re.search(r'\d+',row[0])[0])
                if len(values)!=2:
                    issues.append(label+': нужны разряды и множители');continue
                check(calc(values[0]),calc(f'{n}//10*10+{n}%10'),label+' разряды')
                check(canonical(values[0]),f'{n//10*10}+{n%10}',label+' запись разрядов')
                products=re.findall(r'\d+\s*·\s*\d+',values[1])
                if not products:issues.append(label+': нет произведения')
                for expression in products:check(calc(expression),calc(str(n)),label+' множители')
    elif task.number in (3,9,12):
        check(list(answers),list(questions),'буквы пунктов')
        for label,q in questions.items():
            expected=question_value(q)
            check(numbers(answers[label])[-1],expected,label)
            if task.number==3:
                terms=q.split('=')[0].split('+')
                check(list(map(int,re.search(r'(\d+)\s*·\s*(\d+)',answers[label]).groups())),[len(terms),int(terms[0])],label+' группы')
    elif task.number==6:
        for label,q in questions.items():
            expression=q.split('→')[0].strip()
            expected='множители,произведение' if '·' in expression else 'слагаемые,сумма'
            check(canonical(answers[label]),expected,label)
            bad,_=equality_audit(expression)
            if bad:issues+=bad
    elif task.number==8:
        n=int(re.search(r'на множители: (\d+)',task.text)[1])
        check(task.answer.startswith('нет'),True,'оценка ошибки')
        check('сумма' in task.answer and 'произведением' in task.answer,True,'объяснение')
        for expression in re.findall(r'\d+\s*·\s*\d+',task.answer):check(calc(expression),calc(str(n)),'правильное произведение')
    elif task.number==10:
        count,price,quantity=map(int,re.findall(r'\d+',task.text.splitlines()[0]))
        actual=[numbers(fragment.split('=')[-1])[0] for fragment in task.answer.split(';')]
        check(actual,[calc(f'{price}/{count}'),calc(f'{price}/{count}*{quantity}')],'цена и стоимость')
    elif task.number==11:
        n=int(re.search(r'число (\d+)',task.text)[1])
        products=re.findall(r'(\d+)\s*·\s*(\d+)',task.answer)
        pairs={tuple(sorted(map(int,p))) for p in products}
        check(len(pairs)>=3,True,'три разных произведения')
        for a,b in products:check(calc(f'{a}*{b}'),calc(str(n)),'произведение')
    elif task.number==13:
        check(all(word in task.answer for word in ('нет числа','любое число','равно 0')),True,'обоснование деления на ноль')
        check(calc('0*5'),calc('0'),'нулевой множитель')
        check(calc('5')!=calc('0'),True,'невозможность получить ненулевое число')
    else:
        raise ValueError('Missing new-format audit for task '+str(task.number))

    for line in task.text.splitlines():
        if line.startswith('Образец:'):
            bad,count=equality_audit(line)
            computed.append('образец: '+str(count)+' равенств')
            issues+=['Неверный образец: '+value for value in bad]
    return computed,issues
