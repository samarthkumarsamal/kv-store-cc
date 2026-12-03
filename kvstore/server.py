import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys

from aiohttp import web

from .commit_queue import CommitQueue
from .http_support import (
    MAX_BODY,
    add_network_args,
    authorized,
    error,
    read_body,
    request_key,
    run,
    serve,
)
from .store import Store


OPERATIONS = {"GET": "GET", "PUT": "PUT", "POST": "PUT", "DELETE": "DEL"}
OK_BODY = b'{"ok": true}'


class OperationLog:
    def __init__(self, output):
        self.output = output
        self.lines = []
        self.timer = None

    def record(self, timestamp, operation, key, status):
        self.lines.append(f"{timestamp} {operation} {key!r} {status}\n")

        # Batch log lines so each request does not flush the output separately.
        if self.timer is None:
            self.timer = asyncio.get_running_loop().call_later(0.01, self.flush)

    def flush(self):
        self.timer = None
        if self.lines:
            self.output.write("".join(self.lines))
            self.output.flush()
            self.lines.clear()


async def handle_operation(request, store, key, commits=None):
    if key is None:
        return error("Expected one valid key in the URL", 400)

    if request.method == "GET":
        value = store.get(key)
        if value is None:
            return error("Key not found", 404)

        # Reuse the stored JSON bytes without decoding and encoding them again.
        body = b'{"value":' + value + b"}"
        return web.Response(body=body, content_type="application/json")

    if request.method in ("PUT", "POST"):
        # The course benchmark writes with POST. Both methods use the same logic.
        try:
            payload = json.loads(await read_body(request))
            if not isinstance(payload, dict) or "value" not in payload:
                return error("Expected a JSON object with a value field", 400)

            value = json.dumps(
                payload["value"], separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        except web.HTTPRequestEntityTooLarge:
            return error("Request body exceeds 1 MiB", 413)
        except (ValueError, RecursionError):
            return error("Invalid JSON body", 400)

        # The encoded value must also fit in a request during key migration.
        if len(value) + len(b'{"value":}') > MAX_BODY:
            return error("Encoded value exceeds 1 MiB", 413)

        if commits is None:
            store.put(key, value)
        else:
            await commits.submit(key, value)
        return web.Response(body=OK_BODY, content_type="application/json")

    if request.method == "DELETE":
        deleted = store.delete(key) if commits is None else await commits.submit(key, None)
        if not deleted:
            return error("Key not found", 404)
        return web.Response(body=OK_BODY, content_type="application/json")

    return web.json_response(
        {"error": "Method not allowed"},
        status=405,
        headers={"Allow": "GET, PUT, POST, DELETE"},
    )


async def main(args):
    store = Store(args.db)
    output = sys.stderr

    try:
        commits = None
        if store.db is not None and args.commit_batch_size > 1:
            commits = CommitQueue(store, args.commit_batch_size, args.commit_window_us / 1_000_000)

        if args.log_file:
            log_path = Path(args.log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            output = log_path.open("a", encoding="utf-8")

        operation_log = OperationLog(output)
        token = os.environ.get("KV_ADMIN_TOKEN")

        async def handle(request):
            # The gateway uses this protected endpoint during key migration.
            if request.raw_path == "/__snapshot" and request.method == "GET":
                if not authorized(request, token):
                    return error("Snapshot access denied", 403)
                return web.json_response(store.snapshot())

            operation = OPERATIONS.get(request.method)
            timestamp = datetime.now(timezone.utc).isoformat() if operation else None
            key = request_key(request)

            try:
                response = await handle_operation(request, store, key, commits)
            except sqlite3.Error:
                logging.exception("SQLite operation failed")
                response = error("Storage error", 500)

            if operation:
                operation_log.record(timestamp, operation, key, response.status)
            return response

        try:
            await serve(handle, args.host, args.port)
        finally:
            if commits is not None:
                commits.flush()
            operation_log.flush()
    finally:
        store.close()
        if output is not sys.stderr:
            output.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_network_args(parser)
    parser.add_argument("--db", default="data/store.sqlite")
    parser.add_argument("--log-file", help="Append operations to a log file")
    parser.add_argument(
        "--commit-batch-size", type=int, default=os.environ.get("KV_COMMIT_BATCH_SIZE", "1"),
        help="Maximum mutations per durable transaction (default: 1)",
    )
    parser.add_argument(
        "--commit-window-us", type=int, default=os.environ.get("KV_COMMIT_WINDOW_US", "0"),
        help="Maximum scheduling window for grouped commits, in microseconds (default: 0)",
    )
    args = parser.parse_args()
    if not 1 <= args.commit_batch_size <= 128:
        parser.error("--commit-batch-size must be between 1 and 128")
    if not 0 <= args.commit_window_us <= 10_000:
        parser.error("--commit-window-us must be between 0 and 10000")
    if args.commit_batch_size == 1 and args.commit_window_us:
        parser.error("--commit-window-us requires batching")
    run(main(args))
