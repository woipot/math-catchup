"""Credential rotation and cross-process locking, using synthetic credentials only."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from fastapi import HTTPException
import server


def auth(generation=0):
    return json.dumps({'tokens': {'access_token': f'fake-access-{generation}',
                                  'refresh_token': f'fake-refresh-{generation}'},
                       'last_refresh': f'2026-11-{20+generation:02}T00:00:00Z'}).encode()


# A real child process emulates both Codex file-saving implementations. It also
# rejects a second consumption of the old refresh token, even across workers.
FAKE_CODEX = '''\
#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
home = Path(os.environ['CODEX_HOME'])
if 'status' in sys.argv:
    sys.exit(int(os.getenv('FAKE_STATUS', '0')))
sys.stdin.read()
path = home/'auth.json'
value = json.loads(path.read_text())
mode = os.getenv('FAKE_MODE', 'rename')
shared = Path(os.environ['FAKE_SHARED'])
if value['tokens']['refresh_token'] == 'fake-refresh-0':
    try:
        marker = os.open(shared/'consumed', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(marker)
    except FileExistsError:
        print('refresh_token_reused PRIVATE_CANARY', file=sys.stderr)
        sys.exit(1)
    with (shared/'refreshes').open('a') as stream:
        stream.write('refresh\\n')
    time.sleep(float(os.getenv('FAKE_DELAY', '.25')))
    value['tokens'] = {'access_token': 'fake-access-1', 'refresh_token': 'fake-refresh-1'}
    value['last_refresh'] = '2026-11-21T00:00:00Z'
    updated = json.dumps(value)
    if mode == 'invalid':
        updated = '{broken'
    if mode == 'inplace':
        path.write_text(updated)
    else:
        pending = home/'auth.pending'
        pending.write_text(updated)
        pending.replace(path)
    (shared/'rotated').touch()
if mode == 'timeout':
    time.sleep(30)
if mode == 'orphan':
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    (shared/'child-pid').write_text(str(child.pid))
    sys.exit(0)
if mode == 'failure':
    print('upstream unavailable PRIVATE_CANARY', file=sys.stderr)
    sys.exit(1)
error = os.getenv('FAKE_ERROR')
if error:
    if os.getenv('FAKE_ERROR_CHANNEL') == 'stdout':
        print(json.dumps({'type': 'turn.failed', 'error': {'message': error+' PRIVATE_CANARY'}}))
    else:
        print(error+' PRIVATE_CANARY', file=sys.stderr)
    sys.exit(1)
warning = os.getenv('FAKE_WARNING')
if warning:
    print(warning, file=sys.stderr)
    print(json.dumps({'type': 'error', 'message': warning}))
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Hint 401'}}))
'''


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='math-auth-test-')
        self.root = Path(self.temporary.name)
        self.login = self.root/'login'
        self.login.mkdir()
        (self.login/'auth.json').write_bytes(auth())
        self.bin = self.root/'bin'
        self.bin.mkdir()
        cli = self.bin/'codex'
        cli.write_text(textwrap.dedent(FAKE_CODEX))
        cli.chmod(0o700)
        self.assertTrue(os.access(cli, os.X_OK), 'Fake CLI needs executable /tmp (tmpfs: exec)')
        self.env = patch.dict(os.environ, {'CODEX_HOME': str(self.login), 'AI_MODEL': 'fake',
            'PATH': str(self.bin)+os.pathsep+os.environ['PATH'], 'FAKE_SHARED': str(self.root)})
        self.env.start()
        self.payload = server.Hint(system='Math tutor', context='Public task', history=[], level=1)
        server.slots = asyncio.Semaphore(2)
        server.status.update(last_success=None, last_error_category=None)
        server.failed_auth_revision = None

    async def asyncTearDown(self):
        self.env.stop()
        self.temporary.cleanup()

    async def test_rotation_rename_and_inplace_are_persisted_atomically(self):
        for mode in ('rename', 'inplace'):
            with self.subTest(mode=mode):
                (self.root/'consumed').unlink(missing_ok=True)
                (self.login/'auth.json').write_bytes(auth())
                os.environ['FAKE_MODE'] = mode
                old_inode = (self.login/'auth.json').stat().st_ino
                result = await server.hint(self.payload)
                self.assertEqual(result['message'], 'Hint 401')
                self.assertEqual(json.loads((self.login/'auth.json').read_bytes()), json.loads(auth(1)))
                self.assertNotEqual((self.login/'auth.json').stat().st_ino, old_inode)
                self.assertEqual((self.login/'auth.json').stat().st_mode & 0o777, 0o600)
                self.assertTrue(server.status['last_success'])

    async def test_invalid_rotation_preserves_original(self):
        os.environ['FAKE_MODE'] = 'invalid'
        with self.assertRaises(HTTPException) as raised:
            await server.hint(self.payload)
        self.assertEqual(raised.exception.detail['category'], 'auth_invalid')
        self.assertEqual((self.login/'auth.json').read_bytes(), auth())

    async def test_two_processes_refresh_once_and_read_latest_pair(self):
        # Separate interpreters: an asyncio semaphore alone cannot pass this test.
        worker = ('import asyncio, server; '
                  'print(asyncio.run(server.hint(server.Hint(system="Math", context="Task", '
                  'history=[], level=1)))["message"])')
        processes = [await asyncio.create_subprocess_exec(sys.executable, '-c', worker,
                     cwd=Path(server.__file__).parent, stdout=asyncio.subprocess.PIPE,
                     stderr=asyncio.subprocess.PIPE) for _ in range(2)]
        results = await asyncio.gather(*(p.communicate() for p in processes))
        self.assertEqual([p.returncode for p in processes], [0, 0], results)
        self.assertEqual([out.strip() for out, _ in results], [b'Hint 401', b'Hint 401'])
        self.assertEqual((self.root/'refreshes').read_text(), 'refresh\n')
        self.assertEqual(json.loads((self.login/'auth.json').read_bytes()), json.loads(auth(1)))

    async def test_one_slot_returns_busy_and_recovers(self):
        server.slots = asyncio.Semaphore(1)
        os.environ['FAKE_DELAY'] = '.5'
        first = asyncio.create_task(server.hint(self.payload))
        try:
            async with asyncio.timeout(5):
                while not (self.root/'consumed').exists():
                    await asyncio.sleep(.01)
            with self.assertRaises(HTTPException) as raised:
                await server.hint(self.payload)
            self.assertEqual(raised.exception.status_code, 429)
        finally:
            await first
        await server.hint(self.payload)

    async def test_timeout_waiting_for_external_lock_does_not_read_or_launch(self):
        with (self.login/'.refresh.lock').open('w') as stream:
            server.fcntl.flock(stream, server.fcntl.LOCK_EX)
            with patch.object(server, 'CALL_TIMEOUT', .1):
                with self.assertRaises(HTTPException) as raised:
                    await server.hint(self.payload)
            self.assertEqual(raised.exception.status_code, 504)
            self.assertFalse((self.root/'consumed').exists())
        await server.hint(self.payload)

    async def test_refresh_survives_failed_inference(self):
        os.environ['FAKE_MODE'] = 'failure'
        with self.assertRaises(HTTPException):
            await server.hint(self.payload)
        self.assertEqual(json.loads((self.login/'auth.json').read_bytes()), json.loads(auth(1)))

    async def test_timeout_reaps_child_saves_refresh_and_releases_lock(self):
        os.environ['FAKE_MODE'] = 'timeout'
        with patch.object(server, 'CALL_TIMEOUT', 1):
            with self.assertRaises(HTTPException) as raised:
                await server.hint(self.payload)
        self.assertEqual(raised.exception.status_code, 504)
        self.assertEqual(json.loads((self.login/'auth.json').read_bytes()), json.loads(auth(1)))
        os.environ['FAKE_MODE'] = 'rename'
        self.assertEqual((await server.hint(self.payload))['message'], 'Hint 401')

    async def test_cancellation_saves_refresh_and_releases_lock(self):
        os.environ['FAKE_MODE'] = 'timeout'
        task = asyncio.create_task(server.hint(self.payload))
        async with asyncio.timeout(5):
            while not (self.root/'rotated').exists():
                await asyncio.sleep(.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(json.loads((self.login/'auth.json').read_bytes()), json.loads(auth(1)))
        os.environ['FAKE_MODE'] = 'rename'
        await server.hint(self.payload)

    async def test_timeout_kills_descendants_after_launcher_exits(self):
        os.environ['FAKE_MODE'] = 'orphan'
        with patch.object(server, 'CALL_TIMEOUT', .8):
            with self.assertRaises(HTTPException) as raised:
                await server.hint(self.payload)
        self.assertEqual(raised.exception.status_code, 504)
        pid = int((self.root/'child-pid').read_text())
        # Linux can retain a reparented zombie until PID 1 reaps it; it cannot run.
        process_status = Path(f'/proc/{pid}/stat')
        if process_status.exists():
            self.assertEqual(process_status.read_text().split()[2], 'Z')
        else:
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    async def test_login_errors_are_sanitized_and_make_ready_unhealthy(self):
        for marker in ('refresh_token_reused', 'invalid_grant', 'HTTP 401 Unauthorized', 'not logged in'):
            for channel in ('stdout', 'stderr'):
                with self.subTest(marker=marker, channel=channel):
                    os.environ.update(FAKE_ERROR=marker, FAKE_ERROR_CHANNEL=channel)
                    with self.assertLogs('ai', level='WARNING') as logs:
                        with self.assertRaises(HTTPException) as raised:
                            await server.hint(self.payload)
                    self.assertEqual(raised.exception.detail['category'], 'codex_auth')
                    self.assertNotIn('PRIVATE_CANARY', str(logs.output)+str(raised.exception.detail))
                    response = await server.ready()
                    self.assertEqual(response.status_code, 503)
                    self.assertFalse(json.loads(response.body)['logged_in'])
                    self.assertNotIn(b'fake-access', response.body)

    async def test_recovered_401_is_successful_and_does_not_break_readiness(self):
        os.environ['FAKE_WARNING'] = 'HTTP 401 Unauthorized; reconnecting'
        self.assertEqual((await server.hint(self.payload))['message'], 'Hint 401')
        self.assertEqual((await server.ready()).status_code, 200)
        self.assertIsNone(server.status['last_error_category'])

    async def test_ready_missing_login_status_failure_and_recovery(self):
        (self.login/'auth.json').unlink()
        response = await server.ready()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.body)['last_error_category'], 'not_logged_in')
        (self.login/'auth.json').write_bytes(auth(1))
        os.environ['FAKE_STATUS'] = '1'
        self.assertEqual((await server.ready()).status_code, 503)
        os.environ['FAKE_STATUS'] = '0'
        # Changed credentials clear the cached failure, even when login status is local-only.
        (self.login/'auth.json').write_bytes(auth(2))
        self.assertEqual((await server.ready()).status_code, 200)
        await server.hint(self.payload)
        body = json.loads((await server.ready()).body)
        self.assertTrue(body['logged_in'])
        self.assertTrue(body['last_success'])

    def test_stale_or_external_login_is_never_overwritten(self):
        runtime = self.root/'runtime'
        runtime.mkdir()
        (runtime/'auth.json').write_bytes(auth())
        (self.login/'auth.json').write_bytes(auth(1))
        with self.assertRaisesRegex(server.AuthError, 'auth_stale'):
            server.save_auth(runtime, auth(1), self.login)
        (runtime/'auth.json').write_bytes(auth(2))
        with self.assertRaisesRegex(server.AuthError, 'auth_conflict'):
            server.save_auth(runtime, auth(), self.login)
        self.assertEqual((self.login/'auth.json').read_bytes(), auth(1))

    def test_failed_replace_keeps_valid_previous_auth_and_cleans_temporary_file(self):
        with patch.object(server.os, 'replace', side_effect=OSError('simulated disk failure')):
            with self.assertRaises(OSError):
                server.atomic_write(self.login/'auth.json', auth(1))
        self.assertEqual((self.login/'auth.json').read_bytes(), auth())
        self.assertEqual([p.name for p in self.login.iterdir()], ['auth.json'])


if __name__ == '__main__':
    unittest.main()
