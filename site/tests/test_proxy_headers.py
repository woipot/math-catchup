import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware


@pytest.mark.parametrize('peer,expected,scheme',[
    ('10.88.0.1','198.51.100.7','https'),
    ('10.88.0.9','10.88.0.9','http'),
])
def test_forwarded_headers_require_trusted_peer(peer,expected,scheme):
    import asyncio
    received=[]
    async def app(scope,receive,send): received.append(scope)
    middleware=ProxyHeadersMiddleware(app,trusted_hosts='10.88.0.1')
    scope={'type':'http','client':(peer,1234),'scheme':'http',
           'headers':[(b'x-forwarded-for',b'198.51.100.7'),(b'x-forwarded-proto',b'https')]}
    asyncio.run(middleware(scope,None,None))
    assert received[0]['client'][0]==expected
    assert received[0]['scheme']==scheme


@pytest.mark.parametrize('chunked',[False,True])
def test_body_limit_with_length_and_streamed_form(client,monkeypatch,chunked):
    from app import config
    from .conftest import csrf_of
    nonce=csrf_of(client,'/login')
    monkeypatch.setattr(config,'MAX_BODY',1024)
    body=('csrf='+nonce+'&padding='+'a'*2048).encode()
    content=iter([body[:700],body[700:]]) if chunked else body
    response=client.post('/login',content=content,headers={'Content-Type':'application/x-www-form-urlencoded'})
    assert response.status_code==413
