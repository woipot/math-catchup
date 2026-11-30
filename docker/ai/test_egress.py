"""Real loopback CONNECT servers; no internet, Docker DNS or credentials needed."""
import asyncio
import base64
import os
import unittest
from unittest.mock import patch

import egress


class EgressTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.servers = []
        self.writers = []
        self.requests = []
        self.handlers = set()
        self.upstream_reply = b'HTTP/1.1 200 Connection Established\r\n\r\n'
        self.environment = patch.dict(os.environ, {'UPSTREAM_PROXY': ''})
        self.environment.start()

    async def asyncTearDown(self):
        for writer in self.writers:
            writer.close()
        for server in self.servers:
            server.close()
            await server.wait_closed()
        await asyncio.gather(*(w.wait_closed() for w in self.writers), return_exceptions=True)
        if self.handlers:
            await asyncio.wait_for(asyncio.gather(*self.handlers, return_exceptions=True), 2)
        self.environment.stop()

    async def listen(self, handler):
        async def tracked(reader, writer):
            task = asyncio.current_task()
            self.handlers.add(task)
            try:
                await handler(reader, writer)
            finally:
                writer.close()
                await writer.wait_closed()
                self.handlers.discard(task)
        server = await asyncio.start_server(tracked, '127.0.0.1', 0)
        self.servers.append(server)
        return server.sockets[0].getsockname()[1]

    async def upstream(self, reader, writer):
        self.writers.append(writer)
        self.requests.append(await reader.readuntil(b'\r\n\r\n'))
        # Include bytes after the header to catch accidental loss at handshake.
        writer.write(self.upstream_reply)
        await writer.drain()
        if self.upstream_reply.startswith(b'HTTP/1.1 200'):
            writer.write(b'greeting')
            await writer.drain()
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        writer.close()

    async def request(self, target, method='CONNECT'):
        port = await self.listen(egress.handle)
        reader, writer = await asyncio.open_connection('127.0.0.1', port)
        self.writers.append(writer)
        writer.write(f'{method} {target} HTTP/1.1\r\nHost: {target}\r\n\r\n'.encode())
        await writer.drain()
        header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 2)
        return header, reader, writer

    async def test_allowlist_direct(self):
        real_open = asyncio.open_connection
        async def echo(reader, writer):
            self.writers.append(writer)
            writer.write(await reader.readexactly(4))
            await writer.drain()
            writer.close()
        port = await self.listen(echo)
        calls = []
        async def redirect(host, dest_port, **kwargs):
            calls.append((host, dest_port))
            return await real_open('127.0.0.1', port, **kwargs)
        # Patch just the connection helper's dependency, after opening our client.
        for host in sorted(egress.ALLOWED):
            with patch.object(egress, 'connect', wraps=egress.connect) as connect:
                with patch.object(egress.asyncio, 'open_connection', side_effect=redirect):
                    # request() uses the same asyncio module, so use a saved original
                    # to reach the proxy listener without redirecting that connection.
                    proxy_port = await self.listen(egress.handle)
                    reader, writer = await real_open('127.0.0.1', proxy_port)
                    self.writers.append(writer)
                    writer.write(f'CONNECT {host}:443 HTTP/1.1\r\n\r\n'.encode())
                    await writer.drain()
                    self.assertIn(b'200', await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 2))
                    writer.write(b'ping')
                    await writer.drain()
                    self.assertEqual(await asyncio.wait_for(reader.readexactly(4), 2), b'ping')
                connect.assert_awaited_once_with(host, '')
        self.assertEqual(calls, [(host, 443) for host in sorted(egress.ALLOWED)])

    async def test_upstream_connect_and_bidirectional_bytes(self):
        port = await self.listen(self.upstream)
        os.environ['UPSTREAM_PROXY'] = f'http://127.0.0.1:{port}'
        for host in sorted(egress.ALLOWED):
            header, reader, writer = await self.request(host + ':443')
            self.assertIn(b'200', header)
            self.assertEqual(await asyncio.wait_for(reader.readexactly(8), 2), b'greeting')
            payload = b'\x00\xffTLS tunnel\r\n' * 10000
            writer.write(payload)
            await writer.drain()
            self.assertEqual(await asyncio.wait_for(reader.readexactly(len(payload)), 2), payload)
            writer.close()
        self.assertEqual(self.requests, [f'CONNECT {h}:443 HTTP/1.1\r\nHost: {h}:443\r\n\r\n'.encode()
                                        for h in sorted(egress.ALLOWED)])

    async def test_forbidden_never_contacts_upstream_or_direct(self):
        port = await self.listen(self.upstream)
        for proxy in ('', f'http://127.0.0.1:{port}'):
            os.environ['UPSTREAM_PROXY'] = proxy
            for target, method in [('example.com:443', 'CONNECT'), ('chatgpt.com.evil.test:443', 'CONNECT'),
                                   ('chatgpt.com:80', 'CONNECT'), ('127.0.0.1:443', 'CONNECT'),
                                   ('chatgpt.com:443', 'GET')]:
                with patch.object(egress, 'connect') as connect:
                    header, reader, _ = await self.request(target, method)
                    self.assertIn(b'403', header)
                    self.assertEqual(await asyncio.wait_for(reader.read(), 2), b'')
                    connect.assert_not_called()
        self.assertEqual(self.requests, [])

    async def test_upstream_refusal_fails_without_direct_fallback(self):
        port = await self.listen(self.upstream)
        os.environ['UPSTREAM_PROXY'] = f'http://127.0.0.1:{port}'
        self.upstream_reply = b'HTTP/1.1 407 Proxy Authentication Required\r\n\r\n'
        header, reader, _ = await self.request('chatgpt.com:443')
        self.assertIn(b'502', header)
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b'')
        self.assertEqual(len(self.requests), 1)

    async def test_upstream_basic_auth(self):
        port = await self.listen(self.upstream)
        os.environ['UPSTREAM_PROXY'] = f'http://user:p%40ss@127.0.0.1:{port}'
        header, _, _ = await self.request('auth.openai.com:443')
        self.assertIn(b'200', header)
        self.assertIn(b'Proxy-Authorization: Basic ' + base64.b64encode(b'user:p@ss') + b'\r\n', self.requests[0])

    async def test_invalid_upstream_fails_closed(self):
        for proxy in ('socks5://localhost:3128', 'http://localhost:3128/wrong', 'http://'):
            os.environ['UPSTREAM_PROXY'] = proxy
            header, _, _ = await self.request('chatgpt.com:443')
            self.assertIn(b'502', header)


if __name__ == '__main__':
    unittest.main()
