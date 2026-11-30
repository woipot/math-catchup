"""Lesson presentation comes from source sections, including exams and holidays."""
from pathlib import Path
from . import config


def public_task(task):
    return {k:getattr(task,k) for k in ('id','number','intro','warmup','table','unavailable','bonus','control','squares','source_table','samples','notes')} | {'items':[i.public() for i in task.items]}


def lesson_sections(day):
    sections=[]
    pending=[]
    for section in day.sections:
        blocks=[({'kind':'task','task':public_task(b['task'])} if 'task' in b else b)
                for b in section['blocks'] if 'task' not in b or not b['task'].warmup]
        if not blocks: continue
        is_theory=section['title'].startswith('Теория')
        if not any(b['kind']=='task' for b in blocks) and not is_theory:
            pending+=blocks
            continue
        title=section['title'] or 'Занятие'
        if any(b.get('task') and b['task'].warmup for b in section['blocks']):
            title=title.replace('Разминка и повторение','Повторение').replace('Разминка','После разминки')
        name,_,minutes=title.partition('≈')
        sections.append({'theory':is_theory,'bonus':section.get('bonus','Бонус' in title),'control':section.get('control',False),'title':title,'name':name.strip(),'minutes':minutes.strip(),
                         'blocks':pending+blocks,'numbers':[b['task']['number'] for b in blocks if b['kind']=='task']})
        pending=[]
    if pending:
        sections.append({'title':'Справка','name':'Справка','minutes':'','blocks':pending,'numbers':[]})
    return sections


def day_pdf(day):
    # source is derived by the content parser, never from a user filename.
    folder=Path(day.source).parent
    if not folder.is_absolute(): folder=config.CONTENT_ROOT/folder
    name=f'К_Д{day.number}.pdf' if day.week==5 else f'Н{day.week}_Д{day.number}.pdf'
    path=folder/'Дни'/name
    return path if path.is_file() else None


def required_items(day):
    return [item for task in day.tasks if not task.bonus for item in task.items]
