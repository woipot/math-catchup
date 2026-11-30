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


@dataclass
class Section:
    title: str
    blocks: list = field(default_factory=list)


@dataclass
class Day:
    number: int
    title: str
    sections: list = field(default_factory=list)
    tutor: str = ""


@dataclass
class Week:
    number: int
    title: str
    dates: str
    goals: list
    days: list
    source: Path


def read_week(path, number):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    dates = re.search(r"\*\*Даты:\*\*\s*(.+)", text).group(1)
    goals = re.findall(r"^- (.+)$", text.split("---", 1)[0], re.M)
    week = Week(number, title, dates, goals, [], path)
    day = section = block = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "---":
            continue
        match = re.match(r"## День (\d+) [—–-] (.+)", line)
        if match:
            day = Day(int(match[1]), match[2])
            week.days.append(day)
            section = block = None
        elif day is None:
            continue
        elif line.startswith("### "):
            section = Section(line[4:])
            day.sections.append(section)
            block = None
        elif line.startswith("**Репетитору"):
            day.tutor = re.sub(r"^\*\*Репетитору.*?:\*\*\s*", "", line)
            block = None
        elif line.startswith("Ответ:"):
            if not block or block.kind != "task":
                raise ValueError("Answer without exercise: " + line)
            block.answer = line[6:].strip()
        else:
            match = re.match(r"\*\*(\d+)\.\*\*\s*(.*)", line)
            box = re.match(r"\*\*(Правило|Пример)\.\*\*\s*(.*)", line)
            if match:
                block = Block("task", match[2], int(match[1]))
                section.blocks.append(block)
            elif box:
                block = Block("rule" if box[1] == "Правило" else "example", box[2])
                section.blocks.append(block)
            elif block:
                # Lines following Ответ may contain a student-facing score field.
                block.text += "\n" + line
            elif day.tutor:
                day.tutor += "\n" + line
            else:
                raise ValueError("Unparsed line: " + line)
    for day in week.days:
        numbers = [b.number for s in day.sections for b in s.blocks if b.kind == "task"]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("Nonconsecutive exercise numbers, day " + str(day.number))
    return week


def parts(text):
    """Split Cyrillic or numeric item labels, preserving the source wording."""
    pattern = re.compile(r"(?<!\S)([а-яё]|\d+)\)\s*")
    special_spans = [m.span() for m in re.finditer(r"\[[^\]]*\]", text)]
    matches = [m for m in pattern.finditer(text) if not any(a<=m.start()<b for a,b in special_spans)]
    if not matches:
        return text.strip(), []
    return text[:matches[0].start()].strip(), [
        (m[1], text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip())
        for i, m in enumerate(matches)
    ]
