import pytest
from sqlalchemy import select
from app.cli import main
from app.db import Session, User, Schedule
from app.security import verify_password


def run_cli(monkeypatch, *args):
    monkeypatch.setattr('sys.argv',['app.cli',*args]); main()


def test_generated_account_password_and_student_relationship(client,monkeypatch,capsys):
    run_cli(monkeypatch,'create-student','--login','new_pupil','--name','Выбранное имя','--tutor-login','tutor')
    output=capsys.readouterr().out
    password=output.split('Пароль (показывается один раз): ')[1].strip()
    assert output.count(password)==1
    with Session() as db:
        row=db.scalar(select(User).where(User.login=='new_pupil'))
        assert row.name=='Выбранное имя' and row.role=='student' and row.tutor_id==1
        assert row.password!=password and verify_password(row.password,password)
        assert db.scalar(select(Schedule).where(Schedule.user_id==row.id))
    with pytest.raises(SystemExit):
        run_cli(monkeypatch,'create-student','--login','new_pupil','--name','Другое имя')
    assert 'Пароль (показывается один раз)' not in capsys.readouterr().out


def test_tutor_hidden_password_is_never_echoed(client,monkeypatch,capsys):
    password='hidden-console-password'
    monkeypatch.setattr('getpass.getpass',lambda prompt:password)
    run_cli(monkeypatch,'create-tutor','--login','chosen_tutor','--name','Имя репетитора','--prompt-password')
    captured=capsys.readouterr()
    assert password not in captured.out+captured.err
    with Session() as db:
        row=db.scalar(select(User).where(User.login=='chosen_tutor'))
        assert row.name=='Имя репетитора' and verify_password(row.password,password)
    with pytest.raises(SystemExit):
        run_cli(monkeypatch,'create-student','--login','ambiguous','--name','Имя')


def test_outbox_upgrade_preserves_legacy_queue(tmp_path,monkeypatch):
    import app.db as module
    from sqlalchemy import create_engine, text
    old=create_engine('sqlite:///'+str(tmp_path/'old.sqlite3'))
    with old.begin() as db:
        db.execute(text('CREATE TABLE outbox (id INTEGER PRIMARY KEY, event_key VARCHAR NOT NULL, chat_id VARCHAR NOT NULL, body TEXT NOT NULL)'))
        db.execute(text("INSERT INTO outbox VALUES (1,'old','123','Сохранить')"))
    monkeypatch.setattr(module,'engine',old)
    module.init_db(); module.init_db()
    with old.connect() as db:
        row=db.execute(text('SELECT * FROM outbox')).mappings().one()
        assert row['body']=='Сохранить' and row['audience'] is None
    old.dispose()
