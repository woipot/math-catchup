import logging
import sqlite3
import threading
import tempfile
from datetime import datetime
from pathlib import Path
from .config import DATA, TIMEZONE

def backup():
    folder=DATA/'backups'; folder.mkdir(exist_ok=True)
    target=folder/('math-'+datetime.now(TIMEZONE).strftime('%Y-%m-%d')+'.sqlite3')
    # Startup's daily worker and an explicit CLI backup can overlap. Each
    # writer needs its own SQLite staging file before the atomic replacement.
    with tempfile.TemporaryDirectory(dir=folder,prefix='.backup-') as staging:
        temp=Path(staging)/'snapshot.sqlite3'
        with sqlite3.connect(DATA/'math.sqlite3') as source, sqlite3.connect(temp) as dest: source.backup(dest)
        temp.replace(target)
    for old in sorted(folder.glob('math-*.sqlite3'))[:-30]: old.unlink(missing_ok=True)
    return target

def restore(path):
    source=Path(path).resolve()
    live=(DATA/'math.sqlite3').resolve()
    if not source.is_file() or source==live: raise ValueError('Укажите существующий файл резервной копии')
    # Copy before touching any backups: restoring today's daily file must never
    # overwrite that same file with the current database first.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='math-restore-') as folder:
        snapshot=Path(folder)/'restore.sqlite3'
        with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src:
            if src.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('Повреждённый backup')
            with sqlite3.connect(snapshot) as dest: src.backup(dest)
        backups=DATA/'backups'; backups.mkdir(exist_ok=True)
        before=backups/('before-restore-'+datetime.now(TIMEZONE).strftime('%Y%m%dT%H%M%S%f')+'.sqlite3')
        with sqlite3.connect(live) as src,sqlite3.connect(before) as dest: src.backup(dest)
        with sqlite3.connect(snapshot) as src,sqlite3.connect(live) as dest: src.backup(dest)

def start_worker():
    stop=threading.Event()
    def loop():
        last=None
        while not stop.is_set():
            current=datetime.now(TIMEZONE).date()
            if current!=last:
                try: backup(); last=current
                except Exception: logging.exception('Daily database backup failed')
            stop.wait(60)
    worker=threading.Thread(target=loop,daemon=True,name='daily-backup'); worker.start(); stop.worker=worker
    return stop
