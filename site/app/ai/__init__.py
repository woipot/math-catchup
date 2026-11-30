import os
from pathlib import Path
from ..config import OPENAI_MODEL
from ..content import student_task_text

class CodexLoginError(Exception):
    pass

def task_context(day,task):
    boxes=[b['text'] for s in day.sections for b in s['blocks'] if b['kind'] in ('rule','example')]
    # Do not serialize Task/Item: those objects contain the private answer key.
    return 'Тема дня: '+day.title+'\nПравило и пример:\n'+'\n'.join(boxes)+'\nЗадание ученика:\n'+student_task_text(task)

def connected():
    provider=os.getenv('AI_PROVIDER','codex')
    return provider=='codex' or (provider=='openai' and bool(os.getenv('OPENAI_API_KEY')))


def explain(day,task,history):
    provider=os.getenv('AI_PROVIDER','codex')
    if provider=='off' or not connected(): return 'ИИ-помощник пока не подключён'
    system=Path(__file__).with_name('system_prompt.md').read_text(encoding='utf-8')
    level=min(4,1+sum(m['role']=='assistant' for m in history))
    if provider=='codex':
        import httpx
        response=httpx.post(os.getenv('AI_URL','http://ai:8001')+'/hint',
            json={'system':system,'context':task_context(day,task),'history':history[-16:],'level':level},timeout=62)
        if response.status_code==429: return 'Помощник занят. Попробуй через минуту.'
        if response.status_code==503:
            detail=response.json().get('detail')
            if isinstance(detail,dict) and detail.get('category')=='codex_auth':
                raise CodexLoginError()
        response.raise_for_status()
        return response.json()['message']
    if provider!='openai': return 'ИИ-помощник пока не подключён'
    from openai import OpenAI
    client=OpenAI(timeout=35,max_retries=1)
    response=client.responses.create(model=os.getenv('AI_MODEL',OPENAI_MODEL),instructions=system+f'\nУровень подсказки: {level}',input=[{'role':'developer','content':task_context(day,task)}]+history[-16:],max_output_tokens=900,store=False)
    return response.output_text.strip() or 'Не получилось подготовить подсказку. Попробуй позже или напиши репетитору.'
