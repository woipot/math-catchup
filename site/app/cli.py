import argparse
import getpass
import secrets
import json
import re
from pathlib import Path
from sqlalchemy import select, delete
from .db import init_db, Session, User, LoginSession, ReviewAttempt, Review, Photo, Chat, Warmup, Attempt, PaperMark, DayLog, Schedule
from .security import hash_password, verify_password
from .content import lookup, catalog
from .services import schedule_for
from .lesson import lesson_sections
from .backup import backup, restore
from .config import ROOT, DATA

def demo_days():
    days=[d for d in catalog().values() if any(t.warmup for t in d.tasks) and any(i.kind=='number' and i.expected for t in d.tasks if not t.warmup for i in t.items) and not any(t.unavailable for t in d.tasks)]
    if len(days)<2: raise ValueError('Для QA нужны два дня с разминкой и занятием')
    return days[:2]

def reset_demo(credentials_file,fixture_file):
    credentials=credentials_file.read_text(encoding='utf-8')
    passwords={role:re.search(role+': qa_'+role+r'\npassword: (.+)',credentials) for role in ('tutor','student')}
    days=demo_days(); filenames=[]
    with Session.begin() as db:
        accounts={role:db.scalar(select(User).where(User.login=='qa_'+role)) for role in passwords}
        if any(not accounts[role] or accounts[role].role!=role or not passwords[role] or not verify_password(accounts[role].password,passwords[role][1]) for role in passwords):
            raise ValueError('reset-demo работает только с QA-учётками и их файлом паролей')
        uid=accounts['student'].id
        if accounts['student'].tutor_id!=accounts['tutor'].id: raise ValueError('QA-ученик принадлежит другому репетитору')
        filenames=list(db.scalars(select(Photo.filename).where(Photo.user_id==uid)))
        reviewids=select(Review.id).where(Review.user_id==uid)
        db.execute(delete(ReviewAttempt).where(ReviewAttempt.review_id.in_(reviewids)))
        for table in (LoginSession,Review,Photo,Chat,Warmup,Attempt,PaperMark,DayLog,Schedule):
            db.execute(delete(table).where(table.user_id==uid))
        for s in schedule_for(db,uid).values(): s.access='open' if s.day_id in {d.id for d in days} else 'closed'
    for filename in filenames: (DATA/'uploads'/Path(filename).name).unlink(missing_ok=True)
    def fixture(day):
        tasks=[t for t in day.tasks if not t.warmup]
        item=next(i for t in tasks for i in t.items if i.kind=='number' and i.expected)
        table_item=next((i for t in tasks if t.source_table for i in t.items if i.kind=='cells'),None)
        return {'id':day.id,'sections':[s['name'] for s in lesson_sections(day)],'warmups':[{'id':t.id,'table':t.table,'items':[{'id':i.id,'expected':i.expected} for i in t.items]} for t in day.tasks if t.warmup], 'item':{'id':item.id,'expected':item.expected},'tableItem':{'id':table_item.id,'expected':table_item.expected} if table_item else None,'paperTasks':[{'id':t.id,'number':t.number,'items':[i.id for i in t.items]} for t in tasks]}
    fixture_file.parent.mkdir(parents=True,exist_ok=True)
    fixture_file.write_text(json.dumps({'student_id':uid,'site':fixture(days[0]),'paper':fixture(days[1])},ensure_ascii=False),encoding='utf-8'); fixture_file.chmod(0o600)

def main():
    parser=argparse.ArgumentParser(description='Управление журналом математики')
    commands=parser.add_subparsers(dest='command',required=True)
    for role in ('tutor','student'):
        account=commands.add_parser('create-'+role)
        account.add_argument('--login'); account.add_argument('--name')
        account.add_argument('--prompt-password',action='store_true',help='Ввести пароль скрыто вместо генерации')
        if role=='student': account.add_argument('--tutor-login',help='Обязательно, если репетиторов несколько')
    demo=commands.add_parser('create-demo',help='Только для локального QA')
    demo.add_argument('--credentials-file',type=Path,default=ROOT/'.local-test-credentials')
    reset=commands.add_parser('reset-demo',help='Сбросить только данные QA-ученика перед повторным E2E')
    reset.add_argument('--credentials-file',type=Path,default=ROOT/'.local-test-credentials')
    reset.add_argument('--fixture-file',type=Path,default=ROOT/'qa/e2e-fixture.json')
    commands.add_parser('check-content')
    commands.add_parser('backup')
    recovery=commands.add_parser('restore'); recovery.add_argument('path')
    args=parser.parse_args(); init_db()
    if args.command in ('create-tutor','create-student'):
        role=args.command.removeprefix('create-')
        login=(args.login or input('Логин: ')).strip(); name=(args.name or input('Имя: ')).strip()
        if not login or len(login)>80 or not name or len(name)>100: parser.error('Нужны логин до 80 и имя до 100 символов')
        password=secrets.token_urlsafe(18)
        if args.prompt_password:
            password=getpass.getpass('Пароль (не менее 10 символов): ')
            if password!=getpass.getpass('Повторите пароль: '): parser.error('Пароли не совпадают')
        try: encoded=hash_password(password)
        except ValueError as exc: parser.error(str(exc))
        with Session.begin() as db:
            if db.scalar(select(User).where(User.login==login)): parser.error('Логин уже занят')
            tutor_id=None
            if role=='student':
                query=select(User).where(User.role=='tutor')
                if args.tutor_login: query=query.where(User.login==args.tutor_login)
                tutors=list(db.scalars(query))
                if len(tutors)!=1: parser.error('Укажите --tutor-login существующего репетитора')
                tutor_id=tutors[0].id
            account=User(login=login,name=name,role=role,password=encoded,tutor_id=tutor_id)
            db.add(account); db.flush()
            if role=='student': schedule_for(db,account.id)
        print('Аккаунт создан: '+login)
        if not args.prompt_password: print('Пароль (показывается один раз): '+password)
    elif args.command=='create-demo':
        file=args.credentials_file
        if file.exists(): parser.error('Тестовые учётки уже созданы; см. .local-test-credentials')
        with Session.begin() as db:
            if db.scalar(select(User).where(User.login.in_(['qa_tutor','qa_student']))): parser.error('Тестовые логины уже существуют')
            tp=secrets.token_urlsafe(18); sp=secrets.token_urlsafe(18)
            t=User(login='qa_tutor',name='Репетитор',role='tutor',password=hash_password(tp));db.add(t);db.flush()
            s=User(login='qa_student',name='Саша',role='student',password=hash_password(sp),tutor_id=t.id);db.add(s);db.flush()
            schedule=schedule_for(db,s.id)
            for day in demo_days(): schedule[day.id].access='open'
        file.write_text('Только локальное тестирование. Не использовать на сервере.\nURL: http://localhost:8410\ntutor: qa_tutor\npassword: '+tp+'\nstudent: qa_student\npassword: '+sp+'\n',encoding='utf-8');file.chmod(0o600)
        print('Учётки сохранены в .local-test-credentials. Первый день открыт.')
    elif args.command=='reset-demo':
        reset_demo(args.credentials_file,args.fixture_file)
        print('Данные QA-ученика сброшены; два дня открыты. Остальные ученики не затронуты.')
    elif args.command=='check-content':
        days,tasks,items=lookup(); unavailable=[t.id for d,t in tasks.values() if t.unavailable]
        print(f'Дней: {len(days)}; заданий: {len(tasks)}; пунктов: {len(items)}')
        if unavailable: raise SystemExit('Нет генераторов PDF: '+', '.join(unavailable))
    elif args.command=='backup': print(backup())
    elif args.command=='restore': restore(args.path); print('База восстановлена')

if __name__=='__main__': main()
