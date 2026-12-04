"""Standalone HTTP key-value server with one asyncio event loop per shard."""

import asyncio
import hmac
import json
import logging
import os
import queue
import time
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path

from aiohttp import web

SNAPSHOT_INTERVAL = 5
STORE = web.AppKey("store", dict)
DATA_DIR = web.AppKey("data_dir", Path)
LOGGER = web.AppKey("operation_logger", logging.Logger)


MEMBERSHIP_TOKEN = web.AppKey("membership_token", bytes)
SNAPSHOT_LOCK = web.AppKey("snapshot_lock", asyncio.Lock)

OPERATIONS = web.AppKey("operation_records", queue.SimpleQueue)


class OperationLogListener(QueueListener):
    def handle(self, entry):
        if isinstance(entry, tuple):
            timestamp, operation, key, status = entry
            record = logging.LogRecord(
                "kv_store", logging.INFO, __file__, 0,
                "%s key=%r status=%d", (operation, key, status), None,
            )
            # Log when the operation completed, even if the writer was busy.
            record.created = timestamp
            record.msecs = (timestamp % 1) * 1000
            entry = record
        super().handle(entry)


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
            payload = await request.json()
        except (ValueError, LookupError):
            payload = None
        except web.HTTPRequestEntityTooLarge:
            status, body = 413, LARGE_BODY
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
        request.app[OPERATIONS].put((time.time(), operation, key, status))
        return web.json_response({"value": store[key]})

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
    listener = OperationLogListener(records, handler)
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
    web.run_app(
        create_app(),
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8080")),
        access_log=None,
        loop=server_event_loop(),
        handle_signals=os.name != "nt",
    )
