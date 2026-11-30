"""Full answer audit for written arithmetic, tables, word problems and holidays."""
import re
from model import parts,item_label
from generators import generate
from verify import calc,fmt,numbers,question_value,equality_audit


def arithmetic(text):
    text=re.sub(r'\([^)]*[а-яА-Яё][^)]*\)','',text)
    match=re.search(r'\[(?:СТОЛБИК|УГОЛОК)\s+([^\]]+)\]',text)
    return calc(match[1]) if match else question_value(text)


def integer_pair(text):
    match=re.search(r'(\d+)\s*:\s*(\d+)',text)
    return tuple(map(int,match.groups()))


def verify_registered(week,config):
    report={'discrepancies':[],'exercises':[],'item_checks':0,'equality_checks':0,'generated_examples':0,'worked_checks':0}
    answers={}
    for day in week.days:
        for section in day.sections:
            for task in section.blocks:
                if task.kind!='task': continue
                key=(day.number,task.number)
                check=config.get('checks',{}).get(key,{})
                generated=[r for token in re.findall(r'\[ГЕН[^\]]+\]',task.text) for r in generate(token)]
                if generated:
                    for row in generated:
                        assert calc(f'{row["left"]}{row["op"]}{row["right"]}')==row['answer']
                    answers[key]='; '.join(f'{item_label(i)}) {r["answer"]}' for i,r in enumerate(generated,1))
                    report['generated_examples']+=len(generated)
                    report['exercises'].append({'day':day.number,'task':task.number,'method':'seeded generator','items':len(generated)})
                    continue
                if not task.answer:
                    if 'ошиб' not in task.text: raise ValueError(f'Unverified answer: {key}')
                    answers[key]='Индивидуальная работа: проверить выбранные примеры и исправления.'
                    report['exercises'].append({'day':day.number,'task':task.number,'method':'individual rubric','items':0})
                    continue
                mode=check.get('mode','result')
                _,qp=parts(task.text)
                _,ap=parts(task.answer)
                qp=qp or [('',task.text)]
                ap=ap or [('',task.answer)]
                errors=[]
                corrected=[]
                if mode=='divisibility':
                    rows=[]
                    for n in check['numbers']:
                        total=sum(map(int,str(n)))
                        signs=['+' if n%d==0 else '−' for d in [2,3,5,9,10]]
                        rows.append(str(n)+' — '+str(total)+'; '+' '.join(signs))
                    expected='\n'.join(rows)
                    if re.sub(r'\s+',' ',task.answer).strip()!=re.sub(r'\s+',' ',expected).strip(): errors.append('Таблица делимости отличается от вычисленной')
                    corrected=[expected]
                    report['item_checks']+=len(rows)*6
                else:
                    if len(qp)!=len(ap): raise ValueError(f'Item count mismatch {key}: {len(qp)} vs {len(ap)}')
                    for i,((qlabel,q),(label,a)) in enumerate(zip(qp,ap)):
                        if qlabel!=label: raise ValueError(f'Item label mismatch {key}: {qlabel} vs {label}')
                        actual=numbers(a)
                        if mode=='numeric':
                            expected=[calc(e) for e in check['expressions'][i]]
                        elif mode=='trial':
                            d,n=map(int,re.search(r'(\d+) в (\d+)',q).groups())
                            expected=[n//d,(n//d)*d]
                        elif mode=='digits':
                            pattern=re.search(r'\d+\*\d*',q)[0]
                            ds=check['divisors'][i]
                            valid=[d for d in range(10) if all(int(pattern.replace('*',str(d)))%v==0 for v in ds)]
                            expected=valid+[int(pattern.replace('*',str(d))) for d in valid]
                        elif mode=='brackets':
                            lhs,rhs=q.split('=')
                            result=calc(a.rstrip('.;'))
                            expected=[calc(rhs)]
                            actual=[result]
                            if re.sub(r'[\s()]','',lhs)!=re.sub(r'[\s()]','',a.rstrip('.;')): errors.append(label+') изменены числа или знаки')
                        elif mode=='first':
                            expected=[arithmetic(q)]
                            actual=actual[:1]
                        elif mode=='find_errors':
                            lhs,rhs=q.split('=')
                            value=calc(lhs)
                            valid=value==calc(rhs)
                            verdict='верно' if valid else 'неверно'
                            if not a.startswith(verdict): errors.append(label+') неверная оценка примера')
                            expected=[] if valid else [value]
                            actual=actual[-1:] if not valid else []
                        elif mode=='remainder' or 'ост.' in a:
                            n,d=integer_pair(q)
                            expected=list(divmod(n,d))
                        else:
                            expected=[calc(check['expressions'][i]) if check.get('expressions') else arithmetic(q)]
                            actual=actual[-1:]
                        report['item_checks']+=len(expected)
                        if actual!=expected: errors.append(label+') вычислено '+str(expected)+', в исходнике '+str(actual))
                        corrected.append((label+') ' if label else '')+'; '.join(fmt(v) for v in expected))
                        # Equality chains without a remainder must independently agree.
                        if 'ост.' not in a:
                            bad,count=equality_audit(a)
                            report['equality_checks']+=count
                            errors+=['неверное равенство: '+x for x in bad]
                    if check.get('yesno'):
                        verdicts=[]
                        for n,d in check['yesno']:
                            verdicts.append('да' if n%d==0 else 'нет')
                        actual=re.findall(r'\b(да|нет)\b',task.answer)
                        if actual!=verdicts: errors.append('Неверные выводы о делимости: '+str(actual)+' вместо '+str(verdicts))
                        report['item_checks']+=len(verdicts)
                answers[key]=task.answer if not errors else '⚠ Вычислено: '+'; '.join(corrected)+'. Исходный ответ: '+task.answer
                if errors: report['discrepancies'].append({'day':day.number,'task':task.number,'issues':errors,'computed':'; '.join(corrected)})
                report['exercises'].append({'day':day.number,'task':task.number,'method':mode,'items':len(ap)})
    for expression,expected in config.get('worked_checks',[]):
        if calc(expression)!=calc(str(expected)): raise ValueError('Wrong worked example: '+expression)
        report['worked_checks']+=1
    return answers,report
