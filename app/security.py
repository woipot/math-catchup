import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import HTTPException, Request
from sqlalchemy import select
from .db import Session, LoginSession, User
from .config import DATA
from itsdangerous import URLSafeTimedSerializer

hasher=PasswordHasher()
secretfile=DATA/'session-secret'
if not secretfile.exists():
    try:
        with secretfile.open('x') as f: f.write(secrets.token_hex(32))
        secretfile.chmod(0o600)
    except FileExistsError: pass
signer=URLSafeTimedSerializer(secretfile.read_text())
DUMMY=hasher.hash('this-is-never-an-account-password')

def hash_password(value):
    if len(value)<10 or len(value)>200: raise ValueError('Пароль: от 10 до 200 символов')
    return hasher.hash(value)

def verify_password(encoded,value):
    try: return hasher.verify(encoded,value)
    except (VerifyMismatchError,InvalidHashError): return False

def token_hash(value): return hashlib.sha256(value.encode()).hexdigest()

def authenticate(request):
    raw=request.cookies.get('math_session','')
    with Session() as db:
        session=db.get(LoginSession,token_hash(raw)) if raw else None
        if session and session.expires>datetime.now(timezone.utc).isoformat():
            request.state.user=db.get(User,session.user_id); request.state.csrf=session.csrf
            return
    request.state.user=None
    request.state.csrf=''

def user(request:Request):
    if not request.state.user: raise HTTPException(401,'Войдите в журнал')
    return request.state.user

def tutor(request:Request):
    value=user(request)
    if value.role!='tutor': raise HTTPException(403,'Только для репетитора')
    return value

def student(request:Request):
    value=user(request)
    if value.role!='student': raise HTTPException(403,'Только для ученика')
    return value

async def csrf(request:Request):
    supplied=request.headers.get('x-csrf-token')
    if not supplied and 'application/json' not in request.headers.get('content-type',''):
        supplied=(await request.form()).get('csrf','')
    expected=request.state.csrf
    if not expected:
        try: expected=signer.loads(request.cookies.get('math_login',''),max_age=3600)
        except Exception: expected=''
    if not expected or not supplied or not secrets.compare_digest(str(expected),str(supplied)):
        raise HTTPException(403,'Обновите страницу и повторите действие')

def owned_student(db, tutor_id, student_id):
    value=db.get(User,student_id)
    if not value or value.role!='student' or value.tutor_id!=tutor_id: raise HTTPException(404,'Ученик не найден')
    return value

def new_session(db,user_id):
    raw=secrets.token_urlsafe(32)
    row=LoginSession(token=token_hash(raw),user_id=user_id,csrf=secrets.token_urlsafe(32),expires=(datetime.now(timezone.utc)+timedelta(days=14)).isoformat())
    db.add(row)
    return raw
