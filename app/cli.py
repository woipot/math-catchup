import argparse
import getpass
import secrets
from pathlib import Path
from sqlalchemy import select
from .db import init_db, Session, User
from .security import hash_password
from .content import lookup, catalog
from .services import schedule_for
from .backup import backup, restore
from .config import ROOT

def main():
    parser=argparse.ArgumentParser(description='Управление журналом математики')
    commands=parser.add_subparsers(dest='command',required=True)
    tutor=commands.add_parser('create-tutor'); tutor.add_argument('--login'); tutor.add_argument('--name')
    demo=commands.add_parser('create-demo',help='Только для локального QA')
    demo.add_argument('--credentials-file',type=Path,default=ROOT/'.local-test-credentials')
    commands.add_parser('check-content')
    commands.add_parser('backup')
    recovery=commands.add_parser('restore'); recovery.add_argument('path')
    args=parser.parse_args(); init_db()
    if args.command=='create-tutor':
        login=args.login or input('Логин репетитора: ').strip(); name=args.name or input('Имя: ').strip()
        password=getpass.getpass('Пароль (не менее 10 символов): ')
        if password!=getpass.getpass('Повторите пароль: '): parser.error('Пароли не совпадают')
        if not login or not name: parser.error('Нужны логин и имя')
        with Session.begin() as db:
            if db.scalar(select(User).where(User.login==login)): parser.error('Логин уже занят')
            db.add(User(login=login,name=name,role='tutor',password=hash_password(password)))
        print('Репетитор создан')
    elif args.command=='create-demo':
        file=args.credentials_file
        if file.exists(): parser.error('Тестовые учётки уже созданы; см. .local-test-credentials')
        with Session.begin() as db:
            if db.scalar(select(User).where(User.login.in_(['qa_tutor','qa_student']))): parser.error('Тестовые логины уже существуют')
            tp=secrets.token_urlsafe(18); sp=secrets.token_urlsafe(18)
            t=User(login='qa_tutor',name='Антон',role='tutor',password=hash_password(tp));db.add(t);db.flush()
            s=User(login='qa_student',name='Саша',role='student',password=hash_password(sp),tutor_id=t.id);db.add(s);db.flush()
            schedule=schedule_for(db,s.id); schedule['2026-12-w1-d1'].access='open'
        file.write_text('Только локальное тестирование. Не использовать на сервере.\nURL: http://localhost:8410\ntutor: qa_tutor\npassword: '+tp+'\nstudent: qa_student\npassword: '+sp+'\n',encoding='utf-8');file.chmod(0o600)
        print('Учётки сохранены в .local-test-credentials. Первый день открыт.')
    elif args.command=='check-content':
        days,tasks,items=lookup(); unavailable=[t.id for d,t in tasks.values() if t.unavailable]
        print(f'Дней: {len(days)}; заданий: {len(tasks)}; пунктов: {len(items)}')
        if unavailable: raise SystemExit('Нет генераторов PDF: '+', '.join(unavailable))
    elif args.command=='backup': print(backup())
    elif args.command=='restore': restore(args.path); print('База восстановлена')

if __name__=='__main__': main()
