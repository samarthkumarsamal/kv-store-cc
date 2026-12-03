"""Sequential HTTP/1.1 connections for the local KV benchmark."""

import asyncio
import json
from time import perf_counter
from urllib.parse import urlsplit


MAX_HEADER = 64 * 1024
MAX_BODY = 1024 * 1024


class Connection:
    def __init__(self):
        self.stream = None
        self.writer = None

    async def write(self, target, request):
        if self.writer is None:
            async with asyncio.timeout(3):
                self.stream, self.writer = await asyncio.open_connection(
                    *target, limit=MAX_HEADER
                )

        async with asyncio.timeout(5):
            self.writer.write(request)
            await self.writer.drain()

    async def read(self):
        if self.stream is None:
            raise OSError("Connection closed before the next response")
        async with asyncio.timeout(5):
            head = await self.stream.readuntil(b"\r\n\r\n")
            status_line, *headers = head[:-4].split(b"\r\n")
            version, status, *_ = status_line.split()
            if version != b"HTTP/1.1":
                raise ValueError("Expected an HTTP/1.1 response")
            fields = {}
            for line in headers:
                name, value = line.split(b":", 1)
                fields.setdefault(name.lower(), []).append(value.strip().lower())
            lengths = fields.get(b"content-length", [])
            if b"transfer-encoding" in fields or len(lengths) != 1:
                raise ValueError("Expected one Content-Length in the KV response")
            length = int(lengths[0])
            if not 0 <= length <= MAX_BODY:
                raise ValueError("Invalid KV response length")
            body = await self.stream.readexactly(length)
            if any(
                token.strip() == b"close"
                for field in fields.get(b"connection", [])
                for token in field.split(b",")
            ):
                self.close()
            return int(status), body

    def close(self):
        if self.writer is not None:
            self.writer.close()
            self.writer = None
            self.stream = None


def prepare_jobs(phase, nodes, base_url, count, key_prefix="key_"):
    jobs = []
    for index in range(count):
        key = f"{key_prefix}{index}"
        value = f"value_{index}"
        address = urlsplit(f"{nodes.owner(key) if nodes else base_url}/{key}")
        if address.scheme != "http" or not address.hostname:
            raise ValueError("prepared-http requires an HTTP endpoint")
        target = (address.hostname, address.port or 80)
        path = address.path + ("?" + address.query if address.query else "")
        method = "POST" if phase == "set" else "GET"
        head = f"{method} {path} HTTP/1.1\r\nHost: {address.netloc}\r\n"
        if phase == "set":
            body = json.dumps({"value": value}, separators=(",", ":")).encode()
            head += f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
        else:
            body = b""
        jobs.append((key, value, target, head.encode("ascii") + b"\r\n" + body))
    return iter(jobs)


async def measure(phase, jobs, count, stats, log_problem):
    async def worker():
        connections = {}
        try:
            for key, expected, target, request in jobs:
                start = perf_counter()
                connection = connections.get(target)
                if connection is None:
                    connection = connections[target] = Connection()
                try:
                    await connection.write(target, request)
                    status, body = await connection.read()
                    if not 200 <= status < 300:
                        raise ValueError(f"Expected HTTP 2xx, got {status}")
                    if phase == "get":
                        data = json.loads(body)
                        if not isinstance(data, dict):
                            raise ValueError("Expected a JSON object in the response")
                        if data.get("value") != expected:
                            stats.mismatch += 1
                            log_problem(f"Mismatch on get {key!r}: expected {expected!r}")
                            continue
                    stats.latencies.append(perf_counter() - start)
                except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
                    connection.close()
                    stats.error += 1
                    log_problem(f"Error during {phase} for {key!r}: {exc}")
        finally:
            for connection in connections.values():
                connection.close()

    start = perf_counter()
    await asyncio.gather(*(worker() for _ in range(count)))
    return stats, perf_counter() - start


def run_phase(phase, ring, base_url, keys, workers, stats, log_problem):
    jobs = prepare_jobs(phase, ring, base_url, keys)
    try:
        import uvloop
    except ImportError:
        runner = asyncio.run
    else:
        runner = uvloop.run
    return runner(measure(phase, jobs, workers, stats, log_problem))
