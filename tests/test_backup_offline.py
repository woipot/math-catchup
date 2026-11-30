import sqlite3
import tempfile
from pathlib import Path
import unittest
from app import backup

class BackupTests(unittest.TestCase):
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
