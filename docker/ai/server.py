"""Only a bounded Codex subprocess lives here: no journal, content or uploads mounts."""
import asyncio
import json
import os
from pathlib import Path
import signal
import tempfile
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
slots = asyncio.Semaphore(2)

class Hint(BaseModel):
    system: str = Field(max_length=12000)
    context: str = Field(max_length=40000)
    history: list[dict[str, str]] = Field(max_length=16)
    level: int = Field(ge=1, le=4)

# Each flag exists in the pinned version's config.schema.json. No user config,
# MCP servers, plugins, skills, hooks or shell tools may enter this service.
DISABLED = ('shell_tool', 'unified_exec', 'code_mode', 'js_repl', 'apply_patch_freeform',
            'apps', 'plugins', 'hooks', 'codex_hooks', 'multi_agent', 'collab',
            'browser_use', 'computer_use', 'image_generation', 'view_image',
            'memory_tool', 'memories', 'skill_search', 'tool_search', 'search_tool',
            'web_search', 'web_search_cached', 'responses_websockets', 'responses_websockets_v2')

def command(folder, system):
    args = ['codex', 'exec', '--ignore-user-config', '--ignore-rules', '--ephemeral',
            '--skip-git-repo-check', '--sandbox', 'read-only', '--json',
            '--model', os.environ['AI_MODEL'], '--cd', folder,
            '-c', 'approval_policy="never"', '-c', 'web_search="disabled"',
            '-c', 'history.persistence="none"', '-c', 'model_reasoning_effort="low"',
            '-c', 'developer_instructions='+json.dumps(system, ensure_ascii=False),
            '-c', 'features.skip_host_skill_discovery=true',
            '-c', 'tools.update_plan.enabled=false']
    for feature in DISABLED:
        args += ['-c', f'features.{feature}=false']
    return args + ['-']

@app.post('/hint')
async def hint(payload: Hint):
    try:
        await asyncio.wait_for(slots.acquire(), .2)
    except TimeoutError:
        raise HTTPException(429, 'Помощник занят. Попробуй через минуту.')
    try:
        with tempfile.TemporaryDirectory(prefix='math-hint-') as folder:
            runtime=Path(folder)/'codex-home'; runtime.mkdir()
            # Credentials stay on the read-only mount. Only Codex reads this link;
            # caches, SQLite state and session locks go to ephemeral tmpfs.
            (runtime/'auth.json').symlink_to(Path(os.environ['CODEX_HOME'])/'auth.json')
            environment=dict(os.environ,CODEX_HOME=str(runtime))
            prompt = json.dumps({'task': payload.context, 'hint_level': payload.level,
                                 'conversation': payload.history}, ensure_ascii=False)
            process = await asyncio.create_subprocess_exec(*command(folder, payload.system),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, start_new_session=True, env=environment)
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(prompt.encode()), 60)
            except (TimeoutError, asyncio.CancelledError):
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
                raise HTTPException(504, 'Подсказка заняла больше минуты. Попробуй ещё раз.')
            if process.returncode:
                raise HTTPException(503, 'Codex недоступен. Проверьте login и AI_MODEL.')
            replies = []
            for line in stdout.decode().splitlines():
                event = json.loads(line)
                item = event.get('item', {})
                if item.get('type') in ('command_execution', 'mcp_tool_call', 'web_search', 'file_change'):
                    raise HTTPException(503, 'Недопустимый инструмент в ответе помощника.')
                if event.get('type') == 'item.completed' and item.get('type') == 'agent_message':
                    replies.append(item['text'])
            if not replies: raise HTTPException(503, 'Codex не вернул подсказку.')
            return {'message': replies[-1][:4000]}
    finally:
        slots.release()
