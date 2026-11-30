"""Console integration test with fake values; never opens the project's .env."""
import os
from pathlib import Path
import pty
import select
import shutil
import tempfile
import time
import unittest

SCRIPT=Path(__file__).with_name('set-secret.sh')


class SecretScriptTests(unittest.TestCase):
    def console(self, folder, key, value):
        pid,fd=pty.fork()
        if pid==0:
            os.chdir(folder)
            os.execv('/bin/bash',['bash','scripts/set-secret.sh',key])
        output=b''
        sent=False
        deadline=time.monotonic()+10
        try:
            while time.monotonic()<deadline:
                if select.select([fd],[],[],0.1)[0]:
                    try: chunk=os.read(fd,4096)
                    except OSError: break
                    if not chunk: break
                    output+=chunk
                    if not sent and b': ' in output:
                        os.write(fd,value.encode()+b'\n'); sent=True
            else:
                os.kill(pid,9)
                self.fail('Console timed out')
        finally:
            os.close(fd)
            _,status=os.waitpid(pid,0)
        self.assertEqual(os.waitstatus_to_exitcode(status),0)
        return output.decode()

    def test_hidden_token_atomic_update_and_normal_chat_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); (root/'scripts').mkdir()
            shutil.copyfile(SCRIPT,root/'scripts/set-secret.sh')
            env=root/'.env'
            env.write_text('# keep comment\nAPP_BIND=127.0.0.1\nTELEGRAM_BOT_TOKEN=old\nTELEGRAM_BOT_TOKEN=duplicate\nLAST=keep')
            token='123456:FAKE_console_test_token'
            output=self.console(root,'TELEGRAM_BOT_TOKEN',token)
            self.assertNotIn(token,output)
            value=env.read_text()
            self.assertEqual(value.count('TELEGRAM_BOT_TOKEN='),1)
            self.assertIn("TELEGRAM_BOT_TOKEN='"+token+"'",value)
            self.assertIn('LAST=keep\n',value)
            self.assertEqual(env.stat().st_mode&0o777,0o600)
            self.console(root,'TELEGRAM_ALLOWED_CHATS','tutor:-100123,student:456')
            self.assertIn("TELEGRAM_ALLOWED_CHATS='tutor:-100123,student:456'",env.read_text())
            self.assertIn(token,env.read_text())
            self.assertFalse(list(root.glob('.env.tmp.*')))


if __name__=='__main__': unittest.main()
