"""Independent models for source tables; filled examples are checked as well."""
import math
import re
from model import task_table, parts
from verify import calc, numbers


def prime(n):
    return n >= 2 and all(n % d for d in range(2, math.isqrt(int(n))+1))


def audit_table(task):
    table=task_table(task.text)
    answers=dict(parts(task.answer)[1]); computed=[]; issues=[]
    headers=' '.join(table['headers']).lower()
    for row in table['rows']:
        cells=[re.sub(r'\s*\(образец\)', '', c).strip(' `') for c in row['cells']]
        label='образец' if row['sample'] else row['label']
        key=answers.get(row['label'],task.answer if not answers else '')
        values=cells[1:] if row['sample'] else [v.strip(' .;') for v in key.split(';') if v.strip(' .;')]
        expected=[]; actual=[]
        if 'словами' in headers:
            units={'тыс':1000,'сот':100,'дес':10,'ед':1}
            expected=[sum(int(n)*units[u] for n,u in re.findall(r'(\d+)\s*(тыс|сот|дес|ед)\.',cells[0]))]
            actual=numbers(values[0])
        elif 'в рублях' in headers:
            if cells[0]=='полтора рубля': expected=[calc('1+1/2')]
            else:
                rub,kop=map(int,re.search(r'(\d+) р\. (\d+) к\.',cells[0]).groups())
                expected=[calc(f'{rub}+{kop}/100')]
            actual=numbers(values[0])
        elif 'прикидка' in headers:
            expression=cells[0]; a,op,b=re.search(r'(\d+)\s*([+−])\s*(\d+)',expression).groups()
            expected=[calc(f'{(int(a)+50)//100*100}{op}{(int(b)+50)//100*100}'),calc(expression)]
            if row['sample']:
                actual=[numbers(values[0])[-1],calc(values[1])]
            else:
                ns=numbers(re.sub(r'\([^)]*\)','',key)); actual=ns
        elif 'проба' in headers:
            d,n=map(int,re.search(r'(\d+) в (\d+)',cells[0]).groups())
            expected=[n//d,d*(n//d)]
            if row['sample']:
                actual=[int(cells[-1]),numbers(values[0].split('✓')[0])[-1]]
            else:
                ns=numbers(key); actual=[ns[0],ns[-1]]
        elif 'во сколько раз' in headers:
            a,b=map(int,re.search(r'(\d+) и (\d+)',cells[0]).groups())
            expected=[calc(f'{a}-{b}'),calc(f'{a}/{b}')]
            actual=[calc(v.split('=')[-1]) for v in values] if row['sample'] else numbers(key)
        elif 'скорость' in headers:
            nums=[calc(c) if c else None for c in cells]
            if row['sample']:
                expected=[nums[0]*nums[1]]; actual=[nums[2]]
            else:
                missing=row['blanks'][0]
                expected=[nums[2]/nums[1] if missing==0 else nums[2]/nums[0] if missing==1 else nums[0]*nums[1]]
                actual=numbers(key)
        elif 'на простые множители?' in headers:
            expr=cells[0].split('=')[-1].strip()
            factors=[int(n) for n in re.findall(r'\d+',expr)]
            product=bool(re.fullmatch(r'\d+(?:\s*·\s*\d+)+',expr))
            expected=[product,product and all(prime(n) for n in factors)]
            actual=[bool(re.match(r'(да|✓)',v)) for v in values]
            if calc(expr)!=int(cells[0].split('=')[0]):issues.append(label+': неверное исходное равенство')
        elif 'по разрядам' in headers:
            n=int(cells[0]); expected=[n//10*10+n%10,n]
            actual=[calc(values[0]),calc(values[1])]
            if not all(prime(int(v)) for v in re.findall(r'\d+',values[1])):issues.append(label+': составной множитель')
        else:
            raise ValueError('Missing independent table model: '+headers)
        computed.append(label+': '+str(expected))
        if actual!=expected:issues.append(label+': вычислено '+str(expected)+', дано '+str(actual))
    return computed,issues
