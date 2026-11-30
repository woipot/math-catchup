"""Strict reader for the methodologist's day / section / exercise Markdown."""
from dataclasses import dataclass, field
from pathlib import Path
import re


@dataclass
class Block:
    kind: str
    text: str
    number: int = 0
    answer: str = ""
    label: str = ""
    answer_caption: str = ""


@dataclass
class Section:
    title: str
    blocks: list = field(default_factory=list)

    @property
    def bonus(self):
        return 'бонус' in self.title.lower()

    @property
    def control(self):
        return 'контрольная' in self.title.lower()


@dataclass
class Day:
    number: int
    title: str
    sections: list = field(default_factory=list)
    tutor: str = ""
    note: str = ""
    holiday: bool = False
    date_label: str = ""

    @property
    def control(self):
        return 'итоговая контрольная' in self.title.lower()


@dataclass
class Week:
    number: int
    title: str
    dates: str
    goals: list
    days: list
    source: Path
    holidays: list = field(default_factory=list)
    holiday_dates: str = ""


def read_week(path, number):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    dates = re.search(r"\*\*Даты:\*\*\s*(.+)", text).group(1)
    goals = re.findall(r"^- (.+)$", text.split("---", 1)[0], re.M)
    week = Week(number, title, dates, goals, [], path)
    day = section = block = None
    holiday = answering = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "---":
            continue
        if line.startswith('# Каникулы'):
            week.holiday_dates=line.removeprefix('# Каникулы').strip(' ·').split('·')[0].strip()
            holiday = True
            day = section = block = None
            continue
        match = re.match(r"## День (\d+) [—–-] (.+)", line)
        hmatch = re.match(r"## Каникулы, день (\d+)(?:\s*\(([^)]+)\))?", line)
        if hmatch:
            day = Day(int(hmatch[1]), '15 минут', holiday=True, date_label=hmatch[2] or '')
            week.holidays.append(day)
            section = Section('')
            day.sections.append(section)
            block = None
            answering = False
            continue
        if match:
            day = Day(int(match[1]), match[2])
            week.days.append(day)
            section = block = None
            answering = False
        elif day is None:
            continue
        elif line.startswith("### "):
            section = Section(line[4:])
            day.sections.append(section)
            block = None
            answering = False
        elif line.startswith("**Репетитору"):
            day.tutor = re.sub(r"^\*\*Репетитору.*?:\*\*\s*", "", line)
            block = None
            answering = False
        elif re.match(r"Ответ(?: \([^)]*\))?:", line):
            if not block or block.kind != "task":
                raise ValueError("Answer without exercise: " + line)
            block.answer = line.split(':', 1)[1].strip()
            caption=re.match(r'Ответ \(([^)]*)\):',line)
            if caption: block.answer_caption=caption[1]
            answering = True
        else:
            match = re.match(r"\*\*(\d+)\.\*\*\s*(.*)", line)
            box = re.match(r"\*\*(Правило|Приём(?: дня)?|Пример(?: с нулём)?)\.\*\*\s*(.*)", line)
            if match:
                block = Block("task", match[2], int(match[1]))
                section.blocks.append(block)
                answering = False
            elif box:
                block = Block("example" if box[1].startswith("Пример") else "rule", box[2], label=box[1])
                section.blocks.append(block)
                answering = False
            elif section and section.title.startswith('Теория'):
                heading = re.fullmatch(r'\*\*(.+)\*\*', line)
                if heading:
                    block = Block('theory', '', label=heading[1])
                    section.blocks.append(block)
                elif block and block.kind == 'theory':
                    block.text += ('\n' if block.text else '') + line
                else:
                    block = Block('theory', line)
                    section.blocks.append(block)
                answering = False
            elif answering and not line.startswith(('Строка', 'Внизу')):
                block.answer += '\n' + line
            elif block:
                # Lines following Ответ may contain a student-facing score field.
                block.text += "\n" + line
            elif day.tutor:
                day.tutor += "\n" + line
            elif section is None:
                day.note += line
            else:
                raise ValueError("Unparsed line: " + line)
    for day in week.days + week.holidays:
        # A single answer key may cover several adjacent numbered tasks.
        tasks = [b for s in day.sections for b in s.blocks if b.kind == 'task']
        for task in tasks:
            _, answer_parts = parts(task.answer)
            _, question_parts = parts(task.text)
            if answer_parts and all(k.isdigit() for k, _ in answer_parts) and len(answer_parts) > len(question_parts):
                lookup = dict(answer_parts)
                for earlier in tasks:
                    _, items = parts(earlier.text)
                    if items and all(k in lookup for k, _ in items):
                        earlier.answer = '; '.join(k + ') ' + lookup[k].rstrip('; ') for k, _ in items)
        numbers = [b.number for s in day.sections for b in s.blocks if b.kind == "task"]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("Nonconsecutive exercise numbers, day " + str(day.number))
    return week


def markdown_table(text):
    """Read a contiguous pipe table, rejecting malformed rows instead of losing cells."""
    rows = []
    for line in text.splitlines():
        if not line.strip().startswith('|'):
            raise ValueError('Non-table line: ' + line)
        rows.append([cell.strip().replace(r'\|', '|') for cell in re.split(r'(?<!\\)\|', line.strip().strip('|'))])
    if len(rows) < 3 or not all(re.fullmatch(r':?-{3,}:?', cell) for cell in rows[1]):
        raise ValueError('Missing Markdown table separator')
    if any(len(row) != len(rows[0]) for row in rows):
        raise ValueError('Inconsistent Markdown table column count')
    return rows[0], rows[2:]


def day_page_range(day, config):
    if day.holiday or config.get('holiday'):
        return 1, 1
    return tuple(config.get('day_pages', {}).get(day.number, (2, 6)))


def task_table(text):
    """Keep every source column, including a label-only (empty) first cell."""
    lines = [line for line in text.splitlines() if line.strip().startswith('|')]
    if not lines:
        return None
    headers, values = markdown_table('\n'.join(lines))
    rows = []
    for cells in values:
        sample = any('(образец)' in cell.lower() for cell in cells)
        match = re.match(r'^([а-яё]|\d+)\)\s*', cells[0])
        label = match[1] if match else ''
        cells = list(cells)
        if match:
            cells[0] = cells[0][match.end():]
        rows.append({'label': label, 'sample': sample, 'cells': cells,
                     'blanks': [] if sample else [i for i, c in enumerate(cells) if not c.strip()]})
    return {'headers': headers, 'rows': rows}


def parts(text):
    """Split Cyrillic or numeric item labels, preserving the source wording."""
    pattern = re.compile(r"(?<!\S)([а-яё]|\d+)\)\s*")
    special_spans = [m.span() for m in re.finditer(r"\[[^\]]*\]", text)]
    depth=0
    depths=[]
    for ch in text:
        depths.append(depth)
        if ch=='(': depth+=1
        elif ch==')': depth=max(0,depth-1)
    matches = [m for m in pattern.finditer(text) if depths[m.start()]==0 and not any(a<=m.start()<b for a,b in special_spans)]
    if not matches:
        return text.strip(), []
    return text[:matches[0].start()].strip(), [
        (m[1], text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip())
        for i, m in enumerate(matches)
    ]


def item_label(index):
    """One-based Cyrillic exercise labels; й/ё/ъ/ь/ы are skipped."""
    alphabet='абвгдежзиклмнопрстуфхцчшщэюя'
    result=''
    while index:
        index,remainder=divmod(index-1,len(alphabet))
        result=alphabet[remainder]+result
    return result


SUPERSCRIPTS = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')

def math_markup(escaped):
    """Only numeric sub/sup tags are allowed through escaped source HTML."""
    escaped = re.sub(r'&lt;(sub|sup)&gt;(\d+)&lt;/\1&gt;', r'<\1>\2</\1>', escaped)
    return re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+', lambda m: '<sup>'+m[0].translate(SUPERSCRIPTS)+'</sup>', escaped)

def power_expression(text):
    """Unicode powers, including powers of a parenthesized expression."""
    return re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+', lambda m: '**'+m[0].translate(SUPERSCRIPTS), text)
