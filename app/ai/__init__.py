import os
from pathlib import Path
from ..config import OPENAI_MODEL
from ..content import student_task_text

def task_context(day,task):
    boxes=[b['text'] for s in day.sections for b in s['blocks'] if b['kind'] in ('rule','example')]
    # Do not serialize Task/Item: those objects contain the private answer key.
    return 'Тема дня: '+day.title+'\nПравило и пример:\n'+'\n'.join(boxes)+'\nЗадание ученика:\n'+student_task_text(task)

def explain(day,task,history):
    if not os.getenv('OPENAI_API_KEY'): return 'ИИ-помощник пока не подключён'
    from openai import OpenAI
    client=OpenAI(timeout=35,max_retries=1)
    response=client.responses.create(model=OPENAI_MODEL,instructions=Path(__file__).with_name('system_prompt.md').read_text(encoding='utf-8'),input=[{'role':'developer','content':task_context(day,task)}]+history[-16:],max_output_tokens=900,store=False)
    result=response.output_text.strip()
    return result or 'Не получилось подготовить подсказку. Попробуй позже или напиши репетитору.'
