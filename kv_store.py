"""Standalone HTTP key-value server with one asyncio event loop per shard."""

import asyncio
import gc
import hmac
import json
import logging
import os
import queue
import signal
import threading
import time
from contextlib import asynccontextmanager
from email.utils import formatdate
from logging.handlers import QueueHandler, RotatingFileHandler
from pathlib import Path
from urllib.parse import unquote

import httptools
from aiohttp import web

SNAPSHOT_INTERVAL = 5
STORE = web.AppKey("store", dict)
DATA_DIR = web.AppKey("data_dir", Path)
LOGGER = web.AppKey("operation_logger", logging.Logger)


MEMBERSHIP_TOKEN = web.AppKey("membership_token", bytes)
SNAPSHOT_LOCK = web.AppKey("snapshot_lock", asyncio.Lock)

OPERATIONS = web.AppKey("operation_records", queue.SimpleQueue)
ENABLE_LOGS = os.environ.get("KV_ENABLE_LOGS", "1") != "0"


class OperationLogWriter(threading.Thread):
    """Writes queued operations to the log file in batches.

    Producing a LogRecord and formatting it for every operation cost more than serving the
    request. This thread formats the same text with plain string operations and writes one
    batch at a time. Other records (such as exceptions) still go through the log handler.
    """

    BATCH = 2000
    DELAY = float(os.environ.get("KV_LOG_DELAY", "0.005"))
    STOP = object()

    def __init__(self, records, handler):
        super().__init__(name="operation-log", daemon=True)
        self.records = records
        self.handler = handler
        self.second = None
        self.prefix = ""

    def stop(self):
        self.records.put(self.STOP)
        self.join()

    def stamp(self, timestamp):
        seconds = int(timestamp)
        if seconds != self.second:
            self.second = seconds
            self.prefix = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seconds))
        return f"{self.prefix},{int((timestamp - seconds) * 1000):03d}"

    def run(self):
        records, handler = self.records, self.handler
        done = False
        while not done:
            batch = [records.get()]
            if self.DELAY:
                time.sleep(self.DELAY)   # let more entries pile up so each wake-up writes more
            while len(batch) < self.BATCH:
                try:
                    batch.append(records.get_nowait())
                except queue.Empty:
                    break
            lines = []
            for entry in batch:
                if entry is self.STOP:
                    done = True
                elif isinstance(entry, tuple):
                    timestamp, operation, key, status = entry
                    lines.append(f"{self.stamp(timestamp)} INFO {operation} key={key!r} status={status}\n")
                else:
                    handler.handle(entry)
            if lines:
                handler.acquire()
                try:
                    if handler.stream is None:
                        handler.stream = handler._open()
                    handler.stream.write("".join(lines))
                    handler.flush()
                    if handler.maxBytes and handler.stream.tell() >= handler.maxBytes:
                        handler.doRollover()
                finally:
                    handler.release()


OPERATION_NAMES = {"POST": "PUT", "DELETE": "DEL"}
SET_OK = b'{"message": "Value set successfully"}'
DELETE_OK = b'{"message": "Key deleted successfully"}'
NOT_FOUND = b'{"error": "Key not found"}'
INVALID_KEY = b'{"error": "Invalid key"}'
INVALID_BODY = b'{"error": "Invalid request, missing value"}'
LARGE_BODY = b'{"error": "Request body too large"}'


def fixed_response(body, status):
    # Reuse immutable bytes, but give every request its own response object.
    return web.Response(body=body, status=status, content_type="application/json")


def valid_key(key):
    return bool(key) and "/" not in key and key not in {".", ".."}


async def handle_key(request):
    key = request.match_info["key"]
    store = request.app[STORE]
    method = request.method
    operation = OPERATION_NAMES.get(method, method)
    status = 200

    if not valid_key(key):
        status, body = 400, INVALID_KEY
    elif method in {"POST", "PUT"}:
        try:
            payload = json.loads(await request.read())
        except (ValueError, LookupError):
            payload = None
        except web.HTTPRequestEntityTooLarge:
            status, body = 413, LARGE_BODY
            if ENABLE_LOGS:
                request.app[OPERATIONS].put((time.time(), operation, key, status))
            return fixed_response(body, status)
        if not isinstance(payload, dict) or "value" not in payload:
            status, body = 400, INVALID_BODY
        else:
            # No await inside the mutation. Other requests run before or after it.
            store[key] = payload["value"]
            body = SET_OK
    elif key not in store:
        status, body = 404, NOT_FOUND
    elif method == "DELETE":
        del store[key]
        body = DELETE_OK
    else:
        if ENABLE_LOGS:
            request.app[OPERATIONS].put((time.time(), operation, key, status))
        return fixed_response(json.dumps({"value": store[key]}).encode(), 200)

    if ENABLE_LOGS:
        request.app[OPERATIONS].put((time.time(), operation, key, status))
    return fixed_response(body, status)


def write_snapshot(path, data):
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, separators=(",", ":"), ensure_ascii=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


async def save_snapshot(app):
    # Serialize writes so migration cannot race the periodic snapshot.
    async with app[SNAPSHOT_LOCK]:
        path = app[DATA_DIR] / "kv_snapshot.json"
        await asyncio.to_thread(write_snapshot, path, app[STORE].copy())


async def migration_state(request):
    token = request.app[MEMBERSHIP_TOKEN]
    supplied = request.headers.get("X-Membership-Token", "").encode()
    if not token or not hmac.compare_digest(token, supplied):
        raise web.HTTPNotFound()
    if request.method == "GET":
        return web.json_response(request.app[STORE])
    try:
        await save_snapshot(request.app)
    except (OSError, ValueError, TypeError, RecursionError):
        request.app[LOGGER].exception("Migration snapshot failed")
        raise web.HTTPServiceUnavailable(reason="Cannot save migration snapshot")
    return web.Response(status=204)


async def persistence(app):
    folder = app[DATA_DIR]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "kv_snapshot.json"
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            saved = json.load(stream)
        if not isinstance(saved, dict):
            raise ValueError(f"Expected a JSON object in {path}")
        app[STORE].update(saved)

    handler = RotatingFileHandler(
        folder / "server.log", maxBytes=10 * 1024 * 1024, backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    records = app[OPERATIONS]
    listener = OperationLogWriter(records, handler)
    logger = app[LOGGER]
    queued = QueueHandler(records)
    logger.addHandler(queued)
    listener.start()

    stop = asyncio.Event()

    async def save_periodically():
        while True:
            try:
                await asyncio.wait_for(stop.wait(), timeout=SNAPSHOT_INTERVAL)
                return
            except TimeoutError:
                pass
            try:
                # Copy on the event loop. Serialize and write in a background thread.
                await save_snapshot(app)
            except (OSError, ValueError, TypeError, RecursionError):
                logger.exception("Periodic snapshot failed")

    worker = asyncio.create_task(save_periodically())
    try:
        yield
    finally:
        stop.set()
        try:
            await worker
            await save_snapshot(app)
        except (OSError, ValueError, TypeError, RecursionError):
            logger.exception("Final snapshot failed")
            raise
        finally:
            await asyncio.to_thread(listener.stop)
            logger.removeHandler(queued)
            handler.close()


def create_app(data_dir=None):
    app = web.Application()
    app[STORE] = {}
    app[DATA_DIR] = Path(data_dir if data_dir is not None else os.getenv("DATA_DIR", "."))
    logger = logging.Logger("kv_store", level=logging.INFO)
    logger.propagate = False
    app[LOGGER] = logger
    app[OPERATIONS] = queue.SimpleQueue()
    app[SNAPSHOT_LOCK] = asyncio.Lock()
    app[MEMBERSHIP_TOKEN] = os.getenv("KV_MEMBERSHIP_TOKEN", "").encode()
    app.router.add_route("GET", "/_internal/migration", migration_state)
    app.router.add_route("POST", "/_internal/migration", migration_state)
    app.cleanup_ctx.append(persistence)
    for method in ("GET", "POST", "PUT", "DELETE"):
        app.router.add_route(method, "/{key}", handle_key)
    return app


# Fast server
MAX_BODY = 1024 ** 2

REASONS = {200: b"OK", 400: b"Bad Request", 404: b"Not Found", 405: b"Method Not Allowed",
           413: b"Request Entity Too Large", 500: b"Internal Server Error"}

BAD_REQUEST = b'{"error": "Bad request"}'
METHOD_NOT_ALLOWED = b'{"error": "Method not allowed"}'
SERVER_ERROR = b'{"error": "Internal server error"}'

OPERATION_BY_METHOD = {b"GET": "GET", b"POST": "PUT", b"PUT": "PUT", b"DELETE": "DEL"}

date_header = b""


def refresh_date(loop):
    global date_header
    date_header = b"Date: " + formatdate(usegmt=True).encode("ascii") + b"\r\n"
    loop.call_later(1, refresh_date, loop)


def http_response(status, body, close=False):
    return b"HTTP/1.1 %d %s\r\n%sContent-Type: application/json\r\nContent-Length: %d\r\n%s\r\n%s" % (
        status, REASONS[status], date_header, len(body),
        b"Connection: close\r\n" if close else b"", body,
    )


class KVConnection(asyncio.Protocol):
    def __init__(self, app, connections):
        self.app = app
        self.store = app[STORE]
        self.records = app[OPERATIONS]
        self.connections = connections
        self.parser = httptools.HttpRequestParser(self)
        self.transport = None
        self.url = b""
        self.body = b""
        self.body_size = 0
        self.closing = False

    def connection_made(self, transport):
        self.transport = transport
        self.connections.add(self)

    def connection_lost(self, exc):
        self.connections.discard(self)

    def data_received(self, data):
        try:
            self.parser.feed_data(data)
        except httptools.HttpParserCallbackError:
            self.app[LOGGER].exception("Request handling failed")
            self.reply(500, SERVER_ERROR, close=True)
        except (httptools.HttpParserError, httptools.HttpParserUpgrade):
            self.reply(400, BAD_REQUEST, close=True)
        if self.closing:
            self.transport.close()

    def reply(self, status, body, close=False):
        if not self.closing:
            self.transport.write(http_response(status, body, close))
            self.closing = close

    def on_message_begin(self):
        self.url = b""
        self.body = b""
        self.body_size = 0

    def on_url(self, url):
        self.url += url

    def on_body(self, body):
        self.body_size += len(body)
        if self.body_size <= MAX_BODY:
            self.body += body

    def on_message_complete(self):
        if self.closing:
            return
        status, body = self.handle(self.parser.get_method())
        self.reply(status, body, close=not self.parser.should_keep_alive())

    def handle(self, method):
        url = self.url
        query = url.find(b"?")
        path = url if query < 0 else url[:query]
        if not path.startswith(b"/"):
            return 400, BAD_REQUEST
        try:
            key = unquote(path[1:].decode("utf-8"), errors="strict")
        except UnicodeDecodeError:
            return 400, INVALID_KEY
        if not key:
            return 404, NOT_FOUND
        operation = OPERATION_BY_METHOD.get(method)
        if operation is None:
            return 405, METHOD_NOT_ALLOWED

        # line for line copy of handle_key from aiohttp handler
        store = self.store
        if not valid_key(key):
            status, body = 400, INVALID_KEY
        elif operation == "PUT":
            if self.body_size > MAX_BODY:
                status, body = 413, LARGE_BODY
            else:
                try:
                    payload = json.loads(self.body)
                except ValueError:
                    payload = None
                if not isinstance(payload, dict) or "value" not in payload:
                    status, body = 400, INVALID_BODY
                else:
                    store[key] = payload["value"]
                    status, body = 200, SET_OK
        elif key not in store:
            status, body = 404, NOT_FOUND
        elif operation == "DEL":
            del store[key]
            status, body = 200, DELETE_OK
        else:
            status, body = 200, json.dumps({"value": store[key]}).encode()
        if ENABLE_LOGS:
            self.records.put((time.time(), operation, key, status))
        return status, body


async def run_fast_server(app, host, port):
    async with asynccontextmanager(persistence)(app):
        loop = asyncio.get_running_loop()
        refresh_date(loop)
        connections = set()
        server = await loop.create_server(lambda: KVConnection(app, connections), host, port)
        stop = asyncio.Event()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        print(f"Fast server running on http://{host}:{port}", flush=True)

        try:
            await stop.wait()
        finally:
            server.close()
            for connection in list(connections):
                connection.transport.close()
            await server.wait_closed()


def server_event_loop():
    """Use uvloop when installed, including in the Linux Docker image."""
    try:
        import uvloop
    except ModuleNotFoundError as exc:
        if exc.name != "uvloop":
            raise
        return None
    return uvloop.new_event_loop()


if __name__ == "__main__":
    # The store holds only strings and numbers, so collections rarely free anything. Run them less often.
    gc.set_threshold(50000, 20, 20)
    if os.getenv("KV_SERVER") == "fast":
        with asyncio.Runner(loop_factory=lambda: server_event_loop() or asyncio.new_event_loop()) as runner:
            runner.run(run_fast_server(
                create_app(), os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8080")),
            ))
    else:
        web.run_app(
            create_app(),
            host=os.getenv("HOST", "127.0.0.1"),
            port=int(os.getenv("PORT", "8080")),
            access_log=None,
            loop=server_event_loop(),
            handle_signals=os.name != "nt",
        )
