from unittest.mock import Mock

import httpx
import pytest

from app.bot import Telegram, DeliveryError


@pytest.mark.parametrize('proxy', ['', 'http://egress:3128'])
def test_explicit_proxy_and_local_bypass(monkeypatch, proxy):
    monkeypatch.setenv('UPSTREAM_PROXY', proxy)
    monkeypatch.setenv('HTTPS_PROXY', 'http://unrelated.invalid:9999')
    constructor=Mock(return_value=Mock())
    monkeypatch.setattr('app.bot.httpx.Client', constructor)
    Telegram('test')
    options=constructor.call_args.kwargs
    assert options['proxy']==(proxy or None)
    assert options['trust_env'] is False
    assert set(options['mounts'])=={f'all://{host}' for host in
                                  ('localhost','127.0.0.1','[::1]','site','ai','ai-egress')}
    for transport in options['mounts'].values():
        transport.close()


@pytest.mark.parametrize('method,timeout', [('getMe',10), ('getUpdates',30)])
def test_timeouts_and_safe_network_errors(monkeypatch, method, timeout):
    client=Mock()
    client.post.side_effect=httpx.ConnectError('secret URL must stay private')
    monkeypatch.setattr('app.bot.httpx.Client', Mock(return_value=client))
    with pytest.raises(DeliveryError) as error:
        Telegram('test').call(method)
    assert str(error.value)==''
    assert error.value.__cause__ is None
    assert client.post.call_args.kwargs['timeout']==timeout
