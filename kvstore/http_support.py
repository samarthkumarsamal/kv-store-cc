import asyncio
import os
import re
import signal
from contextlib import suppress
from urllib.parse import unquote

from aiohttp import web


MAX_BODY = 1024 * 1024  # 1 MiB
ADMIN_KEYS = {"__members", "__snapshot"}
CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f]")


def request_key(request):
    # Check the raw path first. An encoded slash can be part of one key,
    # while a literal slash separates path segments.
    path = request.raw_path.partition("?")[0]
    if not path.startswith("/") or len(path) < 2 or "/" in path[1:]:
        return None

    key = path[1:]
    if "%" in key:
        try:
            key = unquote(key, errors="strict")
        except UnicodeError:
            return None

    # Reserve the cluster's administrative routes.
    if key in ADMIN_KEYS or key in (".", ".."):
        return None
    if CONTROL_CHARACTER.search(key):
        return None

    return key


def error(message, status):
    return web.json_response({"error": message}, status=status)


async def read_body(request):
    size = request.content_length
    if size is not None and size > MAX_BODY:
        raise web.HTTPRequestEntityTooLarge(
            max_size=MAX_BODY, actual_size=size
        )

    # Small requests often arrive in one packet. Consume an already complete
    # body without building a second buffer. Check the decoded size as well.
    if request.content.is_eof():
        body = await request.content.readany()
        if len(body) > MAX_BODY:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_BODY, actual_size=len(body))
        return body

    # A streamed request may omit its total size, so check as chunks arrive.
    body = bytearray()
    async for chunk in request.content.iter_chunked(64 * 1024):
        body.extend(chunk)
        if len(body) > MAX_BODY:
            raise web.HTTPRequestEntityTooLarge(
                max_size=MAX_BODY, actual_size=len(body)
            )

    return body


def authorized(request, token):
    return bool(token) and request.headers.get("Authorization") == f"Bearer {token}"


def add_network_args(parser):
    parser.add_argument("--host", default=os.environ.get("KV_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=8080)


async def serve(handler, host, port):
    # Let benchmark workers reuse HTTP connections across requests.
    server = web.Server(handler, keepalive_timeout=30)
    runner = web.ServerRunner(server, shutdown_timeout=3)
    await runner.setup()

    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()

    # Windows handles Ctrl+C through asyncio.run.
    with suppress(NotImplementedError):
        loop.add_signal_handler(signal.SIGTERM, stopping.set)

    try:
        site = web.TCPSite(runner, host, port)
        await site.start()
        actual_port = runner.addresses[0][1]
        print(f"Listening on {host}:{actual_port}", flush=True)
        await stopping.wait()
    finally:
        await runner.cleanup()


def run(coroutine):
    # Use uvloop when it is installed. The Windows environment uses asyncio.
    try:
        import uvloop
    except ImportError:
        uvloop = None

    with suppress(KeyboardInterrupt):
        if uvloop is None:
            asyncio.run(coroutine)
        else:
            uvloop.run(coroutine)
