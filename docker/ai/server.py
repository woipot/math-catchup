"""Only a bounded Codex subprocess lives here: no journal, content or uploads mounts."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import signal
import tempfile
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
CONCURRENCY = int(os.getenv('AI_CONCURRENCY', '1'))
if CONCURRENCY < 1:
    raise ValueError('AI_CONCURRENCY must be positive')
slots = asyncio.Semaphore(CONCURRENCY)
CALL_TIMEOUT = 60
UNAVAILABLE = 'Помощник временно недоступен, напиши репетитору'
LOGIN_ERRORS = {'refresh_token_reused', 'invalid_grant', 'unauthorized', 'not_logged_in'}
status = {'last_success': None, 'last_error_category': None}
failed_auth_revision = None
logger = logging.getLogger('ai')


class AuthError(Exception):
    """Only a fixed category is carried outside credential-handling code."""


def login_dir():
    return Path(os.getenv('CODEX_HOME', '/login'))


def auth_revision():
    try:
        return hashlib.sha256((login_dir()/'auth.json').read_bytes()).digest()
    except OSError:
        return b''


def failure(category):
    global failed_auth_revision
    status['last_error_category'] = category
    logger.warning('Codex call failed category=%s', category)
    if category in LOGIN_ERRORS:
        failed_auth_revision = auth_revision()
    return HTTPException(503, {'category': 'codex_auth' if category in LOGIN_ERRORS else category,
                               'message': UNAVAILABLE})


def valid_auth(raw):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise AuthError('auth_invalid') from None
    if isinstance(data, dict):
        tokens = data.get('tokens')
        if isinstance(tokens, dict) and all(isinstance(tokens.get(k), str) and tokens[k]
                                           for k in ('access_token', 'refresh_token')):
            return data
        if isinstance(data.get('OPENAI_API_KEY'), str) and data['OPENAI_API_KEY']:
            return data
    raise AuthError('auth_invalid')


def atomic_write(target, raw):
    """The temporary file and rename are on the same filesystem, mode 0600."""
    fd, name = tempfile.mkstemp(prefix='.'+target.name+'-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target)
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def save_auth(runtime, original, login):
    updated = (runtime/'auth.json').read_bytes()
    candidate = valid_auth(updated)
    if updated == original:
        return
    # A login performed by an operator without our lock must never be undone.
    if (login/'auth.json').read_bytes() != original:
        raise AuthError('auth_conflict')
    previous = valid_auth(original)
    try:
        before = datetime.fromisoformat(previous['last_refresh'].replace('Z', '+00:00'))
        after = datetime.fromisoformat(candidate['last_refresh'].replace('Z', '+00:00'))
    except (KeyError, TypeError, ValueError, AttributeError):
        pass  # The format may omit timestamps; the locked snapshot still prevents stale writes.
    else:
        if before.tzinfo and after.tzinfo and after < before:
            raise AuthError('auth_stale')
    atomic_write(login/'auth.json', updated)
    logger.info('Codex credentials saved atomically')


@asynccontextmanager
async def refresh_lock(login):
    # Never replace/unlink this inode. All processes sharing /login use the same lock.
    fd = os.open(login/'.refresh.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(.05)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


async def communicate(process, data=None):
    try:
        return await process.communicate(data)
    except BaseException:
        # Finish killing/reaping before saving credentials and releasing the flock.
        # The launcher may have exited while descendants still hold its pipes.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await process.communicate()
        raise


def login_error(stdout, stderr):
    errors = [stderr.decode(errors='replace')]
    for line in stdout.decode(errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            errors.append(line)
            continue
        if isinstance(event, dict):
            item = event.get('item') or {}
            if (event.get('type') in ('error', 'turn.failed')
                    or isinstance(item, dict) and item.get('type') == 'error'):
                errors.append(json.dumps(event))
    text = '\n'.join(errors).lower()
    for marker in ('refresh_token_reused', 'invalid_grant'):
        if marker in text:
            return marker
    if 'refresh token has already been used' in text:
        return 'refresh_token_reused'
    if re.search(r'\b401\b', text):
        return 'unauthorized'
    if any(marker in text for marker in ('not logged in', 'not authenticated', 'please run codex login')):
        return 'not_logged_in'
    return None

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
            '-c', 'cli_auth_credentials_store="file"',
            '-c', 'history.persistence="none"', '-c', 'model_reasoning_effort="low"',
            '-c', 'developer_instructions='+json.dumps(system, ensure_ascii=False),
            '-c', 'features.skip_host_skill_discovery=true',
            '-c', 'tools.update_plan.enabled=false']
    for feature in DISABLED:
        args += ['-c', f'features.{feature}=false']
    return args + ['-']

async def run_hint(payload):
    global failed_auth_revision
    login = login_dir()
    # Lock BEFORE reading credentials; a waiting process must see the rotated pair.
    # Even a seemingly fresh token can be refreshed after an upstream 401.
    async with refresh_lock(login):
        try:
            original = (login/'auth.json').read_bytes()
            valid_auth(original)
        except (OSError, AuthError):
            raise failure('not_logged_in') from None
        with tempfile.TemporaryDirectory(prefix='math-hint-') as folder:
            runtime = Path(folder)/'codex-home'
            runtime.mkdir(mode=0o700)
            atomic_write(runtime/'auth.json', original)
            environment = dict(os.environ, CODEX_HOME=str(runtime))
            prompt = json.dumps({'task': payload.context, 'hint_level': payload.level,
                                 'conversation': payload.history}, ensure_ascii=False)
            process = await asyncio.create_subprocess_exec(*command(folder, payload.system),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, start_new_session=True, env=environment)
            try:
                stdout, stderr = await communicate(process, prompt.encode())
            finally:
                # Codex may rename over auth.json, write in place, or refresh and then fail.
                # Always retain a valid rotated pair, including on timeout/cancellation.
                save_auth(runtime, original, login)
            if process.returncode:
                raise failure(login_error(stdout, stderr) or 'codex_failed')
            replies = []
            turn_failed = False
            for line in stdout.decode().splitlines():
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise failure('invalid_response')
                item = event.get('item') or {}
                if not isinstance(item, dict):
                    raise failure('invalid_response')
                if item.get('type') in ('command_execution', 'mcp_tool_call', 'web_search', 'file_change'):
                    raise failure('forbidden_tool')
                if event.get('type') == 'turn.failed':
                    turn_failed = True
                if event.get('type') == 'item.completed' and item.get('type') == 'agent_message':
                    if not isinstance(item.get('text'), str):
                        raise failure('invalid_response')
                    replies.append(item['text'])
            if turn_failed or not replies:
                raise failure(login_error(stdout, stderr) or ('codex_failed' if turn_failed else 'empty_reply'))
            # A recovered 401/reconnect may appear in stderr or an error event before
            # the successful reply. It does not mean that the login is broken.
            status['last_success'] = datetime.now(timezone.utc).isoformat()
            failed_auth_revision = None
            return {'message': replies[-1][:4000]}


@app.post('/hint')
async def hint(payload: Hint):
    try:
        await asyncio.wait_for(slots.acquire(), .2)
    except TimeoutError:
        raise HTTPException(429, 'Помощник занят. Попробуй через минуту.')
    try:
        # Includes time waiting for a flock, so the site's HTTP timeout stays valid.
        async with asyncio.timeout(CALL_TIMEOUT):
            return await run_hint(payload)
    except TimeoutError:
        failure('timeout')
        raise HTTPException(504, 'Подсказка заняла больше минуты. Попробуй ещё раз.') from None
    except AuthError as exc:
        raise failure(str(exc)) from None
    except OSError:
        raise failure('auth_io') from None
    except (ValueError, KeyError, TypeError):
        raise failure('invalid_response') from None
    finally:
        slots.release()


@app.get('/ready')
async def ready():
    logged_in = False
    try:
        # login status only inspects local credentials; it does not refresh tokens.
        # A private copy also prevents it from loading any operator configuration.
        original = (login_dir()/'auth.json').read_bytes()
        valid_auth(original)
        with tempfile.TemporaryDirectory(prefix='math-login-status-') as folder:
            runtime = Path(folder)
            atomic_write(runtime/'auth.json', original)
            process = await asyncio.create_subprocess_exec(
                'codex', '-c', 'cli_auth_credentials_store="file"', 'login', 'status',
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True, env=dict(os.environ, CODEX_HOME=folder))
            async with asyncio.timeout(4):
                await communicate(process)
            logged_in = process.returncode == 0
    except (OSError, AuthError, TimeoutError):
        pass
    # login status can report a cached login even after invalid_grant/refresh reuse.
    if failed_auth_revision is not None and failed_auth_revision == auth_revision():
        logged_in = False
    if not logged_in and status['last_error_category'] not in LOGIN_ERRORS:
        failure('not_logged_in')
    return JSONResponse({'logged_in': logged_in, **status}, status_code=200 if logged_in else 503)
