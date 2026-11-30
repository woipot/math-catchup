import logging
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from .config import DATA, TIMEZONE

def backup():
    folder=DATA/'backups'; folder.mkdir(exist_ok=True)
    target=folder/('math-'+datetime.now(TIMEZONE).strftime('%Y-%m-%d')+'.sqlite3')
    temp=target.with_suffix('.tmp')
    with sqlite3.connect(DATA/'math.sqlite3') as source, sqlite3.connect(temp) as dest: source.backup(dest)
    temp.replace(target)
    for old in sorted(folder.glob('math-*.sqlite3'))[:-30]: old.unlink()
    return target

def restore(path):
    source=Path(path)
    with sqlite3.connect(source) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('Повреждённый backup')
    backup()
    with sqlite3.connect(source) as src,sqlite3.connect(DATA/'math.sqlite3') as dst: src.backup(dst)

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
    worker=threading.Thread(target=loop,daemon=True,name='daily-backup'); worker.start()
    return stop
