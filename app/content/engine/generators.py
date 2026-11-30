"""Deterministic exercise generation. No dependence on process-global random state."""
import math
import random
import re


def generate(token):
    seed_match = re.search(r"seed\s+(\d+)", token)
    if not seed_match:
        raise ValueError("Generator needs a seed: " + token)
    rng = random.Random(int(seed_match[1]))
    if 'столбик' in token or 'столбика' in token or 'столбиков' in token:
        count=int(re.search(r'ГЕН:\s*(\d+)',token)[1])
        if '102..989' in token:
            pool=[(a,b) for a in range(102,990) for b in range(3,10)]
        elif '13..98' in token:
            pool=[(a,b) for a in range(13,99) for b in range(13,99) if b%10]
        else: raise ValueError('Unsupported column generator: '+token)
        return [dict(left=a,op='·',right=b,answer=a*b,factors=[a,b],diagram='СТОЛБИК') for a,b in rng.sample(pool,count)]
    if re.search(r'угол(?:ок|ка|ков)\b',token):
        count=int(re.search(r'ГЕН:\s*(\d+)',token)[1])
        dmin,dmax=map(int,re.search(r'd ∈ (\d+)\.\.(\d+)',token).groups())
        bounds=re.search(r'q ∈ (\d+)\.\.(\d+)',token)
        if bounds:
            qmin,qmax=map(int,bounds.groups())
            quotients=range(qmin,qmax+1)
        elif 'трёхзначное с нулём в середине' in token:
            quotients=[q for q in range(101,1000) if str(q)[1]=='0' and q%10]
        else: raise ValueError('Unsupported division generator: '+token)
        pool=[(q,d) for q in quotients for d in range(dmin,dmax+1) if 'не больше 4 цифр' not in token or q*d<10000]
        chosen=[]
        if '0 внутри' in token:
            chosen.append(rng.choice([(q,d) for q,d in pool if '0' in str(q)[1:-1]]))
        chosen+=rng.sample([p for p in pool if p not in chosen],count-len(chosen))
        rng.shuffle(chosen)
        return [dict(left=q*d,op=':',right=d,answer=q,factors=[q,d],diagram='УГОЛОК') for q,d in chosen]
    if "ТАБЛИЦА" in token:
        count = int(re.search(r"ТАБЛИЦА\s+(\d+)", token)[1])
        mul_count = round(count * .6)
        ops = ["·"] * mul_count + [":"] * (count - mul_count)
        emphasis = "упор" in token
        pool = [(a, b) for a in range(2, 10) for b in range(2, 10)]
        hard = [p for p in pool if max(p) >= 6]
        required = math.ceil(.8 * count) if emphasis else 0
    elif "только на деление" in token:
        count = int(re.search(r"ГЕН:\s*(\d+)", token)[1])
        ops, pool, hard, required = [":"] * count, [(a,b) for a in range(3,10) for b in range(3,10)], [], 0
    elif "a · b" in token:
        count = int(re.search(r"ГЕН:\s*(\d+)", token)[1])
        ops, pool, hard, required = ["·"] * count, [(a,b) for a in range(3,10) for b in range(11,30) if b % 10], [], 0
    else:
        raise ValueError("Unsupported generator: " + token)
    rng.shuffle(ops)
    rows, used = [], set()
    for i, op in enumerate(ops):
        candidates = hard if i < required else pool
        candidates = [(a,b) for a,b in candidates if ((a if op == "·" else a*b), op, (b if op == "·" else a)) not in used]
        if not candidates:
            raise ValueError("Not enough unique examples: " + token)
        a,b = rng.choice(candidates)
        left, right, answer = (a,b,a*b) if op == "·" else (a*b,a,b)
        used.add((left,op,right))
        rows.append(dict(left=left, op=op, right=right, answer=answer, factors=[a,b]))
    rng.shuffle(rows)
    assert len(used) == count
    assert sum(max(r["factors"]) >= 6 for r in rows) >= required
    return rows
