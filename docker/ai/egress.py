"""CONNECT only to exact OpenAI API/auth hosts; no arbitrary web access."""
import asyncio
import base64
import os
import ssl
from urllib.parse import unquote, urlsplit

ALLOWED = {'chatgpt.com', 'api.openai.com', 'auth.openai.com'}


async def connect(host, proxy):
    if not proxy:
        return await asyncio.open_connection(host, 443)
    endpoint = urlsplit(proxy)
    if (endpoint.scheme not in ('http', 'https') or not endpoint.hostname
            or endpoint.path not in ('', '/') or endpoint.query or endpoint.fragment):
        raise ValueError('Invalid UPSTREAM_PROXY')
    tls = ssl.create_default_context() if endpoint.scheme == 'https' else None
    reader, writer = await asyncio.open_connection(
        endpoint.hostname, endpoint.port or (443 if tls else 80), ssl=tls, limit=8192)
    try:
        request = f'CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n'
        if endpoint.username is not None:
            credentials = unquote(endpoint.username) + ':' + unquote(endpoint.password or '')
            auth = base64.b64encode(credentials.encode()).decode('ascii')
            request += f'Proxy-Authorization: Basic {auth}\r\n'
        writer.write((request + '\r\n').encode('ascii'))
        await writer.drain()
        response = await reader.readuntil(b'\r\n\r\n')
        version, status, *_ = response.split(b'\r\n', 1)[0].split()
        if version not in (b'HTTP/1.0', b'HTTP/1.1') or not 200 <= int(status) < 300:
            raise OSError('Upstream CONNECT failed')
        return reader, writer
    except BaseException:
        writer.close()
        await writer.wait_closed()
        raise


async def handle(reader, writer):
    remote = None
    tasks = []
    established = False
    try:
        header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)
        method, target, _ = header.split(b'\r\n', 1)[0].decode('ascii').split()
        host, port = target.rsplit(':', 1)
        if method != 'CONNECT' or host not in ALLOWED or port != '443':
            writer.write(b'HTTP/1.1 403 Forbidden\r\n\r\n')
            await writer.drain()
            return
        upstream, remote = await asyncio.wait_for(connect(host, os.getenv('UPSTREAM_PROXY', '')), 15)
        writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n')
        await writer.drain()
        established = True
        async def pipe(source, dest):
            while data := await source.read(65536):
                dest.write(data)
                await dest.drain()
        tasks = [asyncio.create_task(pipe(reader, remote)), asyncio.create_task(pipe(upstream, writer))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except Exception:
        # No destinations, proxy credentials or exception strings in logs.
        if not established:
            writer.write(b'HTTP/1.1 502 Bad Gateway\r\n\r\n')
    finally:
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if remote: remote.close()
        writer.close()
        await asyncio.gather(*(w.wait_closed() for w in (remote, writer) if w), return_exceptions=True)

async def main():
    server = await asyncio.start_server(handle, '0.0.0.0', 8080, limit=8192)
    async with server: await server.serve_forever()

if __name__ == '__main__':
    asyncio.run(main())
