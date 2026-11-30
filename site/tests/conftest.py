import os
from pathlib import Path
import tempfile

# Must be set before importing the app: never use the running journal's volume.
os.environ['DATA_DIR']=tempfile.mkdtemp(prefix='math-site-pytest-')
os.environ['CONTENT_ROOT']=str(Path(__file__).resolve().parents[2]) if not Path('/content').exists() else '/content'
os.environ['COOKIE_SECURE']='false'
os.environ.pop('OPENAI_API_KEY',None)
os.environ['AI_PROVIDER']='openai'
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,Session,User
from app.security import hash_password
from app.services import schedule_for

@pytest.fixture
def client():
    Base.metadata.drop_all(engine);Base.metadata.create_all(engine)
    with Session.begin() as db:
        t=User(login='tutor',name='Репетитор',role='tutor',password=hash_password('test-password-123'));db.add(t);db.flush()
        s=User(login='student',name='Ученик',role='student',password=hash_password('test-password-123'),tutor_id=t.id);db.add(s)
        other=User(login='other',name='Другой ученик',role='student',password=hash_password('test-password-123'),tutor_id=t.id);db.add(other);db.flush()
        for p in [s,other]:
            for schedule in schedule_for(db,p.id).values(): schedule.access='open'
    with TestClient(app) as c: yield c

def csrf_of(client,path='/today'):
    import re
    response=client.get(path)
    return re.search(r'name="csrf-token" content="([^"]+)"',response.text)[1]

def login_as(client,login='student'):
    token=csrf_of(client,'/login')
    response=client.post('/login',data={'csrf':token,'login':login,'password':'test-password-123'},follow_redirects=False)
    assert response.status_code==303,response.text
    return csrf_of(client,'/tutor' if login=='tutor' else '/today')
