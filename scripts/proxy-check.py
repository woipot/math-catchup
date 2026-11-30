"""Run inside the disposable check-proxy.sh network, with its own data volume."""
import io
import re
import socket
import ssl
import struct
import subprocess
import zlib
import httpx
from PIL import Image
from sqlalchemy import select, delete
from app.db import Session, User, Schedule, LoginFailure, Photo
from app.content import catalog
from app.security import verify_password

BASE = 'https://proxy-qa'
SPOOF = '198.51.100.99'


def create(role, login, name):
    command=['python','-m','app.cli','create-'+role,'--login',login,'--name',name]
    result=subprocess.run(command,capture_output=True,text=True,check=True)
    password=result.stdout.split('Пароль (показывается один раз): ')[1].strip()
    assert result.stdout.count(password)==1
    with Session() as db:
        account=db.scalar(select(User).where(User.login==login))
        assert account.name==name and verify_password(account.password,password)
    return password


def csrf(client, path):
    response=client.get(path)
    assert response.status_code==200
    return re.search(r'name="csrf-token" content="([^"]+)"',response.text)[1]


def login(login, password):
    client=httpx.Client(base_url=BASE,verify=False,timeout=120,trust_env=False)
    nonce=csrf(client,'/login')
    assert client.cookies.jar._cookies  # Cookie jar must retain the secure login cookie.
    for cookie in client.cookies.jar: assert cookie.secure
    response=client.post('/login',data={'csrf':nonce,'login':login,'password':password})
    assert response.status_code==303 and response.headers['location']=='/'
    cookies=response.headers.get_list('set-cookie')
    assert any('math_session=' in c and 'Secure' in c and 'HttpOnly' in c for c in cookies)
    response=client.get('/')
    expected='/tutor' if login=='proxy_tutor' else '/today'
    assert response.status_code==303 and response.headers['location']==expected
    assert client.get(expected).status_code==200
    return client,csrf(client,expected)


def photo(size):
    out=io.BytesIO(); Image.new('RGB',(20,20),'white').save(out,'PNG')
    base=out.getvalue()
    data=b'\0'*(size-len(base)-12)
    kind=b'npAD'
    chunk=struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data))
    result=base[:-12]+chunk+base[-12:]
    assert len(result)==size
    return result


def oversized_header(host, port, tls=False):
    with socket.create_connection((host,port),timeout=10) as connection:
        stream=ssl._create_unverified_context().wrap_socket(connection,server_hostname=host) if tls else connection
        stream.sendall((f'POST /login HTTP/1.1\r\nHost: {host}\r\nContent-Length: 100000001\r\nConnection: close\r\n\r\n').encode())
        assert b' 413 ' in stream.recv(4096).split(b'\r\n')[0]


tp=create('tutor','proxy_tutor','Тестовый репетитор')
sp=create('student','proxy_student','Тестовый ученик')
days=list(catalog())[:3]
with Session.begin() as db:
    for schedule in db.scalars(select(Schedule)): schedule.access='open'
print('PASS: account CLI generates passwords once; names and Argon2 hashes verified')

with httpx.Client(base_url=BASE,verify=False,trust_env=False) as anonymous:
    assert anonymous.head('/health').status_code==200
    response=anonymous.get('/today',headers={'Accept':'text/html'})
    assert response.status_code==303 and response.headers['location']=='/login'
    response=anonymous.get('http://proxy-qa/health')
    assert response.status_code==308 and response.headers['location']=='https://proxy-qa/health'
tutor,tc=login('proxy_tutor',tp)
student,sc=login('proxy_student',sp)
print('PASS: tutor/student HTTPS login, Secure+HttpOnly cookies, HTTP→HTTPS and auth redirects')

headers={'X-CSRF-Token':sc}
size=8*1024*1024
oversize=student.post('/api/day/'+days[0]+'/photos',headers=headers,
                      files={'photos':('large.png',photo(size+1),'image/png')})
assert oversize.status_code==413,oversize.text
accepted=student.post('/api/day/'+days[0]+'/photos',headers=headers,
                     files={'photos':('exact.png',photo(size),'image/png')})
assert accepted.status_code==200,accepted.text
batch=student.post('/api/day/'+days[1]+'/photos',headers=headers,
                  files=[('photos',('exact.png',photo(size),'image/png'))]*10)
assert batch.status_code==200,batch.text
eleven=student.post('/api/day/'+days[2]+'/photos',headers=headers,
                   files=[('photos',('small.png',photo(512),'image/png'))]*11)
assert eleven.status_code==422,eleven.text
with Session() as db:
    photos=list(db.scalars(select(Photo)))
    assert len(photos)==11
    for p in photos:
        with Image.open('/data/uploads/'+p.filename) as image: assert image.format=='JPEG'
assert tutor.get('/tutor/student/2/day/'+days[0]).status_code==200
print('PASS: exact 8 MiB photo and 10×8 MiB batch accepted; 8 MiB+1 rejected 413; 11 photos rejected 422')
oversized_header('proxy-qa',443,True)
oversized_header('site-qa',8000)
print('PASS: Caddy and app independently reject bodies above 100 MB (413)')

with httpx.Client(base_url=BASE,verify=False,trust_env=False) as failures:
    nonce=csrf(failures,'/login')
    for n in range(16):
        response=failures.post('/login',data={'csrf':nonce,'login':'missing','password':'incorrect-password'},
                               headers={'X-Forwarded-For':SPOOF,'X-Forwarded-Proto':'http'})
        assert response.status_code==(429 if n==15 else 400),response.text
    with Session.begin() as db:
        addresses=set(db.scalars(select(LoginFailure.address)))
        assert len(addresses)==1 and SPOOF not in addresses
        peer=next(iter(addresses)); assert peer!='127.0.0.1'
        db.execute(delete(LoginFailure))
with httpx.Client(base_url='http://site-qa:8000',trust_env=False) as direct:
    # Obtain a secure cookie via HTTPS first, then deliberately send it manually
    # to the untrusted HTTP peer: the forwarded headers must still be ignored.
    response=direct.post('/login',headers={'X-Forwarded-For':SPOOF,'X-Forwarded-Proto':'https',
        'Cookie':'; '.join(f'{c.name}={c.value}' for c in failures.cookies.jar)},
        data={'csrf':nonce,'login':'missing','password':'incorrect-password'})
    assert response.status_code==400,response.text
    with Session() as db: assert set(db.scalars(select(LoginFailure.address)))=={peer}
print('PASS: forged forwarded headers ignored via Caddy and direct untrusted peer; login limit returns 429')
student.close(); tutor.close()
