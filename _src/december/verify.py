"""Arithmetic audit using a tiny AST interpreter, never eval()."""
import ast
from decimal import Decimal
import re
from model import parts,item_label,power_expression
from generators import generate


def calc(expression):
    expression = power_expression(expression).strip().replace("−", "-").replace("·", "*").replace("×", "*").replace(":", "/").replace(",", ".")
    expression = re.sub(r"(?<=\d)\s+(?=\d)", "", expression)
    tree = ast.parse(expression, mode="eval")
    def visit(node):
        if isinstance(node, ast.Expression): return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int,float)):
            return Decimal(str(node.value))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub): return -visit(node.operand)
        if isinstance(node, ast.BinOp):
            a,b = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add): return a+b
            if isinstance(node.op, ast.Sub): return a-b
            if isinstance(node.op, ast.Mult): return a*b
            if isinstance(node.op, ast.Div): return a/b
            if isinstance(node.op, ast.FloorDiv): return a//b
            if isinstance(node.op, ast.Mod): return a%b
            if isinstance(node.op, ast.Pow) and b==int(b) and 0<=b<=100 and abs(a)<=10000: return a**int(b)
        raise ValueError("Not an arithmetic expression: " + expression)
    return visit(tree)


def fmt(value):
    return format(Decimal(value).normalize(), "f").replace(".", ",")


def numbers(text):
    return [calc(m[0]) for m in re.finditer(r"\d+(?:[ \u00a0]\d{3})*(?:,\d+)?", text)]


def expression_at_start(text):
    match=re.match(r"[\d\s,·×:*+/−()_-]+", power_expression(text))
    if not match: raise ValueError("Cannot infer arithmetic: "+text)
    return match.group(0).strip()


def question_value(text):
    text = text.strip().splitlines()[0]
    if '=' in text and "__" in text.split("=",1)[0]:
        left,right = text.split("=",1)
        right = expression_at_start(right)
        a,op,b = re.match(r"\s*([\d ,]+|_+)\s*([·×:])\s*([\d ,]+|_+)",left).groups()
        result = calc(right)
        if "_" in a:
            return result/calc(b) if op in "·×" else result*calc(b)
        return result/calc(a) if op in "·×" else calc(a)/result
    return calc(expression_at_start(text))


def equality_audit(answer):
    answer=power_expression(answer)
    answer=re.sub(r'(?<=\d): (?=\d)', '; ', answer)
    # An incremental story annotation omits the previous height; its full model
    # (including all numeric claims) is checked by the snail policy.
    answer=re.sub(r'ещё \+\d+\s*=\s*\d+', '', answer)
    answer=re.sub(r'(\d+)\s*:\s*(\d+)\s*=\s*(\d+)\s*\(ост\.\s*(\d+)\)', lambda m:f'{m[2]} * {m[3]} + {m[4]} = {m[1]}', answer)
    answer=re.sub(r"=\s*\d+\s+(?:дес|сот|тыс)\.", ";", answer)
    errors, count = [],0
    for fragment in re.split(r";|,(?!\d)", answer):
        fragment = re.sub(r"^\s*(?:[а-яё]|\d+)\)\s*", "", fragment)
        for match in re.finditer(r"[\d(][\d\s,·×:*+/−()\-]*(?:=[\d\s,·×:*+/−()\-]+)+",fragment):
            chain = match[0].rstrip(". ")
            vals=[]
            for term in chain.split('='):
                term=term.strip()
                # A prose parenthesis may wrap a complete equality, e.g.
                # "3124 (3124 + 1876 = 5000)". Only evaluate balanced maths.
                while term.endswith(')') and term.count(')')>term.count('('): term=term[:-1].rstrip()
                while term.endswith('(') and term.count('(')>term.count(')'): term=term[:-1].rstrip()
                candidates=[0]+[m.start() for m in re.finditer(r'(?<!\d)\d|\(',term) if m.start()]
                for start in candidates:
                    candidate=term[start:]
                    if candidate.count('(')!=candidate.count(')'): continue
                    try:
                        vals.append(calc(candidate))
                        break
                    except (SyntaxError,ValueError): pass
                else: raise ValueError('Cannot audit equality: '+chain)
            count += len(vals)-1
            if any(v != vals[0] for v in vals[1:]): errors.append(chain)
    return errors,count


def verify_week(week, config):
    if config.get("version")==2:
        from audit_v2 import verify_v2
        return verify_v2(week,config)
    if config.get('notebook'):
        from verify_new import verify_registered
        return verify_registered(week,config)
    report = {"discrepancies": [], "exercises": [], "item_checks": 0,"equality_checks": 0,"generated_examples": 0}
    rendered_answers = {}
    for day in week.days:
        for section in day.sections:
            for task in section.blocks:
                if task.kind != "task": continue
                key=(day.number,task.number)
                generated=[]
                for token in re.findall(r"\[ГЕН[^\]]+\]",task.text):
                    generated += generate(token)
                if generated:
                    for row in generated:
                        assert calc(f'{row["left"]}{row["op"]}{row["right"]}') == row["answer"]
                    report["generated_examples"] += len(generated)
                    rendered_answers[key] = "; ".join(f'{item_label(i+1)}) {r["left"]} {r["op"]} {r["right"]} = {r["answer"]}' for i,r in enumerate(generated))
                    report["exercises"].append({"day":day.number,"task":task.number,"method":"seeded generator","items":len(generated)})
                    continue
                if not task.answer:
                    if "Мои трудные" in task.text:
                        answer="Индивидуальные 6 примеров ученика; проверить каждый результат по таблице."
                    elif "ошиб" in task.text:
                        answer="Индивидуальная работа: переписанные примеры решены верно, ход исправления понятен."
                    else:
                        raise ValueError(f"No answer / rubric for day {day.number}, task {task.number}")
                    rendered_answers[key]=answer
                    report["exercises"].append({"day":day.number,"task":task.number,"method":"individual rubric","items":0})
                    continue
                if "ТАБЛИЦА" in task.text:
                    table=[[a*b for b in range(2,10)] for a in range(2,10)]
                    assert len(table)==8 and all(len(row)==8 for row in table)
                    rendered_answers[key]="; ".join(str(a)+": "+", ".join(str(a*b) for b in range(2,10)) for a in range(2,10))
                    report["item_checks"]+=64
                    report["exercises"].append({"day":day.number,"task":task.number,"method":"computed 8×8 table","items":64})
                    continue
                _,qparts=parts(task.text)
                _,aparts=parts(task.answer)
                if not qparts: qparts=[("",task.text)]
                if not aparts: aparts=[("",task.answer)]
                check=config.get("checks",{}).get(key,{})
                mode=check.get("mode","last")
                bad,eqcount=equality_audit(task.answer)
                report["equality_checks"]+=eqcount
                errors=["неверное равенство: "+x for x in bad]
                corrected=[]
                if mode=="family":
                    for (label,q),(_,a) in zip(qparts,aparts):
                        m=re.match(r"(\d+)\s*·\s*(\d+)\s*=\s*(\d+)",q)
                        x,y,z=map(int,m.groups())
                        expected=[f"{y}·{x}={z}",f"{z}:{x}={y}",f"{z}:{y}={x}"]
                        compact=re.sub(r"\s+","",a).rstrip(".;")
                        if compact != ",".join(expected): errors.append(label+") семейка не соответствует примеру")
                        assert x*y==z
                        corrected.append(label+") "+", ".join(expected))
                        report["item_checks"]+=3
                elif mode=="find_errors":
                    for (label,q),(_,a) in zip(qparts,aparts):
                        lhs,rhs=q.rstrip(".").split("=")
                        expected, given=calc(lhs),calc(rhs)
                        verdict="верно" if expected==given else "неверно"
                        if not a.startswith(verdict) or (verdict=="неверно" and numbers(a)[-1]!=expected):
                            errors.append(label+") неверно проверена ошибка")
                        corrected.append(label+") "+verdict+("" if verdict=="верно" else ", "+fmt(expected)))
                        report["item_checks"]+=1
                else:
                    expressions=check.get("expressions")
                    limit=len(expressions) if expressions else len(aparts)
                    for index,(label,a) in enumerate(aparts[:limit]):
                        if mode in ("literal_numbers","story_numbers"):
                            expected=[calc(e) for e in expressions[index]]
                            # Story solutions may include intermediate arithmetic before the final result.
                            actual=[]
                            for chunk in a.split(';'):
                                if '=' in chunk and re.search(r'[·:+−]',chunk.split('=')[0]):
                                    nums=numbers(chunk.split('=')[-1])
                                    if nums: actual.append(nums[-1])
                                else:
                                    actual.extend(numbers(chunk))
                            if mode=="literal_numbers": actual=numbers(a)
                            if actual != expected: errors.append(label+") значения "+str(actual)+" вместо "+str(expected))
                            corrected.append(label+") "+"; ".join(fmt(v) for v in expected))
                            report["item_checks"]+=len(expected)
                            continue
                        if expressions:
                            expected=calc(expressions[index])
                        elif mode=="half":
                            expected=calc(expression_at_start(qparts[index][1]))/2
                        else:
                            expected=question_value(qparts[index][1])
                        nums=numbers(a)
                        if not nums or nums[-1]!=expected:
                            errors.append(label+") ожидалось "+fmt(expected)+", дано "+a)
                        corrected.append(label+") "+fmt(expected))
                        report["item_checks"]+=1
                    if mode=="zero":
                        # ax=5 with a=0 has no solution; checks the explanatory answer.
                        assert calc("0*0")==0 and calc("0*1")==0 and calc("5")!=0
                        explanation=aparts[-1][1]
                        if "такого числа нет" not in explanation or "любое число" not in explanation:
                            errors.append("не обоснована невозможность деления на ноль")
                        corrected.append("и) такого числа нет: 0 · x = 0 при любом x, а 5 ≠ 0.")
                        report["item_checks"]+=1
                    for required in check.get("required",[]):
                        if required not in task.answer: errors.append("неверные границы: "+required)
                if len(qparts)!=len(aparts) and mode not in ("zero",):
                    raise ValueError(f"Answer item count differs in {key}: {len(qparts)} vs {len(aparts)}")
                rendered_answers[key] = task.answer if not errors else "⚠ Вычислено: "+"; ".join(corrected)+" Исходный ответ: "+task.answer
                if errors:
                    report["discrepancies"].append({"day":day.number,"task":task.number,"issues":errors,"computed":"; ".join(corrected)})
                report["exercises"].append({"day":day.number,"task":task.number,"method":mode,"items":len(aparts)})
    return rendered_answers,report
