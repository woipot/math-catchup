from datetime import datetime, timezone
from sqlalchemy import create_engine, event, Column, Integer, String, Text, ForeignKey, UniqueConstraint, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from .config import DATA

engine = create_engine('sqlite:///' + str(DATA / 'math.sqlite3'), connect_args={'check_same_thread': False, 'timeout': 30})
@event.listens_for(engine, 'connect')
def configure(dbapi, record):
    dbapi.execute('PRAGMA foreign_keys=ON')
    dbapi.execute('PRAGMA journal_mode=WAL')
Session = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()
def now():
    return datetime.now(timezone.utc).isoformat()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    login = Column(String(80), unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    role = Column(String(10), nullable=False)
    password = Column(Text, nullable=False)
    tutor_id = Column(Integer, ForeignKey('users.id'))

class LoginSession(Base):
    __tablename__ = 'sessions'
    token = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    csrf = Column(String(64), nullable=False)
    expires = Column(String, nullable=False)

class Schedule(Base):
    __tablename__ = 'schedule'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    day_id = Column(String, nullable=False)
    date = Column(String, nullable=False)
    access = Column(String, default='auto', nullable=False)
    source_date = Column(String)
    __table_args__ = (UniqueConstraint('user_id', 'day_id'),)

class DayLog(Base):
    __tablename__ = 'day_logs'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    day_id = Column(String, nullable=False)
    started = Column(String, default=now, nullable=False)
    submitted = Column(String)
    minutes = Column(Integer)
    auto_minutes = Column(Integer)
    feeling = Column(String)
    reflection = Column(Text, default='')
    mode = Column(String)
    warmup_skipped = Column(String)
    lesson_started = Column(String)
    __table_args__ = (UniqueConstraint('user_id', 'day_id'),)

class Attempt(Base):
    __tablename__ = 'attempts'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    item_id = Column(String, nullable=False)
    day_id = Column(String, nullable=False)
    task_id = Column(String, nullable=False)
    number = Column(Integer, nullable=False)
    value = Column(Text, nullable=False)
    correct = Column(Integer)  # NULL = tutor review
    comment = Column(Text, default='')
    topic = Column(String, nullable=False)
    created = Column(String, default=now)
    __table_args__ = (UniqueConstraint('user_id', 'item_id', 'number'),)

class Review(Base):
    __tablename__ = 'reviews'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    item_id = Column(String, nullable=False)
    due = Column(String, nullable=False)
    stage = Column(Integer, default=0, nullable=False)
    closed = Column(Integer, default=0, nullable=False)
    tries = Column(Integer, default=0, nullable=False)
    waiting = Column(Integer, default=0, nullable=False)
    # Frozen item, including key: never returned to student clients.
    snapshot = Column(Text, nullable=False)
    __table_args__ = (UniqueConstraint('user_id', 'item_id'),)

class ReviewAttempt(Base):
    __tablename__ = 'review_attempts'
    id = Column(Integer, primary_key=True)
    review_id = Column(Integer, ForeignKey('reviews.id'), nullable=False)
    value = Column(Text, nullable=False)
    correct = Column(Integer)
    comment = Column(Text, default='')
    created = Column(String, default=now)

class Warmup(Base):
    __tablename__ = 'warmups'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    task_id = Column(String, nullable=False)
    day_id = Column(String, nullable=False)
    started = Column(String, default=now, nullable=False)
    finished = Column(String)
    seconds = Column(Integer)
    errors = Column(Integer, default=0)
    __table_args__ = (UniqueConstraint('user_id', 'task_id'),)

class Photo(Base):
    __tablename__ = 'photos'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    day_id = Column(String, nullable=False)
    task_id = Column(String, nullable=False)
    filename = Column(String, nullable=False)
    created = Column(String, default=now)

class Chat(Base):
    __tablename__ = 'chats'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    task_id = Column(String, nullable=False)
    role = Column(String, nullable=False)
    text = Column(Text, nullable=False)
    date = Column(String, nullable=False)
    hint_level = Column(Integer)
    created = Column(String, default=now)

class LoginFailure(Base):
    __tablename__ = 'login_failures'
    id = Column(Integer, primary_key=True)
    address = Column(String, nullable=False)
    created = Column(String, default=now)

class PaperMark(Base):
    __tablename__ = 'paper_marks'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    day_id = Column(String, nullable=False)
    task_id = Column(String, nullable=False)
    result = Column(String, nullable=False)
    comment = Column(Text, default='')
    updated = Column(String, default=now, nullable=False)
    __table_args__ = (UniqueConstraint('user_id', 'task_id'),)

class Outbox(Base):
    __tablename__ = 'outbox'
    id = Column(Integer, primary_key=True)
    event_key = Column(String, nullable=False)
    chat_id = Column(String, nullable=False)
    audience = Column(String)
    body = Column(Text, nullable=False)
    created = Column(String, default=now, nullable=False)
    available_at = Column(String, default=now, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    sent = Column(String)
    telegram_message_id = Column(Integer)
    last_error = Column(String)
    __table_args__ = (UniqueConstraint('event_key', 'chat_id'),)

class BotState(Base):
    __tablename__ = 'bot_state'
    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)

def init_db():
    Base.metadata.create_all(engine)
    # create_all does not upgrade existing SQLite tables. Add nullable columns
    # in one write transaction; repeated startup preserves every existing row.
    with engine.begin() as conn:
        if 'audience' not in {c['name'] for c in inspect(conn).get_columns('outbox')}:
            conn.exec_driver_sql('ALTER TABLE outbox ADD COLUMN audience VARCHAR')
        if 'hint_level' not in {c['name'] for c in inspect(conn).get_columns('chats')}:
            conn.exec_driver_sql('ALTER TABLE chats ADD COLUMN hint_level INTEGER')
        schedule_columns={c['name'] for c in inspect(conn).get_columns('schedule')}
        if 'source_date' not in schedule_columns:
            conn.exec_driver_sql('ALTER TABLE schedule ADD COLUMN source_date VARCHAR')
        columns={c['name'] for c in inspect(conn).get_columns('day_logs')}
        legacy='mode' not in columns
        for name in ('mode','warmup_skipped','lesson_started'):
            if name not in columns:
                conn.execute(text(f'ALTER TABLE day_logs ADD COLUMN {name} VARCHAR'))
        if legacy:
            conn.execute(text("UPDATE day_logs SET mode='site', lesson_started=started"))
