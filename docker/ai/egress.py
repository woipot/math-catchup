"""CONNECT only to exact OpenAI API/auth hosts; no arbitrary web access."""
import asyncio

ALLOWED = {'chatgpt.com', 'api.openai.com', 'auth.openai.com'}

async def handle(reader, writer):
    remote = None
    try:
        header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)
        method, target, _ = header.split(b'\r\n', 1)[0].decode('ascii').split()
        host, port = target.rsplit(':', 1)
        if method != 'CONNECT' or host not in ALLOWED or port != '443':
            writer.write(b'HTTP/1.1 403 Forbidden\r\n\r\n')
            await writer.drain()
            return
        upstream, remote = await asyncio.wait_for(asyncio.open_connection(host, 443), 15)
        writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n')
        await writer.drain()
        async def pipe(source, dest):
            while data := await source.read(65536):
                dest.write(data)
                await dest.drain()
        tasks = [asyncio.create_task(pipe(reader, remote)), asyncio.create_task(pipe(upstream, writer))]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    except Exception:
        pass
    finally:
        if remote: remote.close()
        writer.close()

async def main():
    server = await asyncio.start_server(handle, '0.0.0.0', 8080, limit=8192)
    async with server: await server.serve_forever()

asyncio.run(main())
