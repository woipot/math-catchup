import sqlite3
import tempfile
from pathlib import Path
import unittest
from app import backup

class BackupTests(unittest.TestCase):
    def test_concurrent_manual_and_daily_backups(self):
        from concurrent.futures import ThreadPoolExecutor
        previous=backup.DATA
        with tempfile.TemporaryDirectory(prefix='math-backup-concurrent-') as folder:
            backup.DATA=Path(folder)
            try:
                with sqlite3.connect(backup.DATA/'math.sqlite3') as db:
                    db.execute('CREATE TABLE example (value INTEGER)')
                    db.execute('INSERT INTO example VALUES (42)')
                with ThreadPoolExecutor(max_workers=4) as workers:
                    targets=list(workers.map(lambda _:backup.backup(),range(8)))
                with sqlite3.connect(targets[-1]) as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                    self.assertEqual(db.execute('SELECT value FROM example').fetchone()[0],42)
                self.assertFalse(list((backup.DATA/'backups').glob('.backup-*')))
            finally: backup.DATA=previous

    def test_restore_todays_file_keeps_original_snapshot(self):
        previous=backup.DATA
        with tempfile.TemporaryDirectory(prefix='math-backup-test-') as folder:
            backup.DATA=Path(folder)
            try:
                live=backup.DATA/'math.sqlite3'
                with sqlite3.connect(live) as db: db.execute('CREATE TABLE example (value INTEGER)');db.execute('INSERT INTO example VALUES (42)')
                target=backup.backup()
                with sqlite3.connect(live) as db: db.execute('UPDATE example SET value=99')
                backup.restore(target)
                with sqlite3.connect(live) as db:self.assertEqual(db.execute('SELECT value FROM example').fetchone()[0],42)
                before=list((backup.DATA/'backups').glob('before-restore-*'))
                self.assertEqual(len(before),1)
                with sqlite3.connect(before[0]) as db:self.assertEqual(db.execute('SELECT value FROM example').fetchone()[0],99)
            finally: backup.DATA=previous

    def test_keep_thirty_daily_backups(self):
        previous=backup.DATA
        with tempfile.TemporaryDirectory(prefix='math-backup-test-') as folder:
            backup.DATA=Path(folder)
            try:
                target=backup.backup()
                for n in range(35): (backup.DATA/'backups'/f'math-2000-01-{n:02}.sqlite3').write_bytes(target.read_bytes())
                backup.backup()
                self.assertEqual(len(list((backup.DATA/'backups').glob('math-*.sqlite3'))),30)
            finally: backup.DATA=previous
