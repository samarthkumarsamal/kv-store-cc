"""Measure verified HTTP requests through a gateway or directly to KV shards."""

import argparse
import asyncio
import json
import multiprocessing
import time
from collections import Counter

import aiohttp
from uhashring import HashRing
from yarl import URL

BASE_URL = "http://127.0.0.1:8080"
NUM_THREADS = 3  # Retained for bench_scaling.py. Controls concurrent requests.
NUM_KEYS = 300
MAX_LOGGED_PROBLEMS = 5


class PhaseStats:
    def __init__(self):
        self.latencies = []
        self.mismatch = 0
        self.error = 0
        self.by_shard = Counter()

    @property
    def attempted(self):
        return len(self.latencies) + self.mismatch + self.error

    def problem(self, message, *, mismatch=False):
        if mismatch:
            self.mismatch += 1
        else:
            self.error += 1
        if self.error + self.mismatch <= MAX_LOGGED_PROBLEMS:
            print(f"  {message}")


def make_workload(keys, base_url, backends):
    ring = HashRing(nodes=list(backends)) if backends else None
    owners = {owner: URL(owner) for owner in (backends or (base_url,))}
    jobs = []
    for i in range(keys):
        key = f"key_{i}"
        value = f"value_{i}"
        owner = ring.get_node(key) if ring is not None else base_url
        body = json.dumps({"value": value}).encode("utf-8")
        jobs.append((owner, owners[owner] / key, value, body))
    return jobs


async def measure(session, phase, jobs, concurrency):
    stats = PhaseStats()
    pending = iter(jobs)
    writing = phase == "set"
    method = "POST" if writing else "GET"
    headers = {"Content-Type": "application/json"} if writing else None

    async def worker():
        for owner, url, value, body in pending:
            stats.by_shard[owner] += 1
            started = time.perf_counter()
            try:
                async with session.request(
                    method, url, data=body if writing else None, headers=headers,
                    allow_redirects=False,
                ) as response:
                    response_body = await response.read()
                    if response.status != 200:
                        stats.problem(f"{method} {url}: HTTP {response.status}")
                        continue
                    if not writing:
                        payload = json.loads(response_body)
                        if not isinstance(payload, dict) or payload.get("value") != value:
                            stats.problem(f"GET {url}: value mismatch", mismatch=True)
                            continue
                stats.latencies.append(time.perf_counter() - started)
            except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
                stats.problem(f"{method} {url}: {exc!r}")

    start = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(min(concurrency, len(jobs)))))
    return stats, time.perf_counter() - start


def wire_workload(jobs, writing):
    wire_jobs = []
    for owner, url, value, body in jobs:
        request = (f"{'POST' if writing else 'GET'} {url.raw_path_qs} HTTP/1.1\r\n"
                   f"Host: {url.raw_authority}\r\n").encode("ascii")
        if writing:
            request += (f"Content-Type: application/json\r\n"
                        f"Content-Length: {len(body)}\r\n\r\n").encode("ascii") + body
        else:
            request += b"\r\n"
        wire_jobs.append((owner, url, value, request))
    return wire_jobs


def parse_fixed_header(header):
    status_line, *fields = header[:-4].split(b"\r\n")
    version, status, _ = status_line.split(b" ", 2)
    if version != b"HTTP/1.1":
        raise ValueError("Expected an HTTP/1.1 response")
    length = None
    close = False
    for field in fields:
        name, _, value = field.partition(b":")
        name = name.lower()
        if name == b"transfer-encoding":
            raise ValueError("Expected Content-Length framing")
        if name == b"content-length":
            value = value.strip()
            if length is not None or not value.isdigit() or len(value) > 7:
                raise ValueError("Invalid Content-Length")
            length = int(value)
        if name == b"connection":
            close = b"close" in value.lower().replace(b" ", b"").split(b",")
    if length is None or length > 1024 * 1024:
        raise ValueError("Missing or oversized response body")
    return int(status), length, close


async def read_fixed_response(reader):
    status, length, close = parse_fixed_header(await reader.readuntil(b"\r\n\r\n"))
    return status, await reader.readexactly(length), close


class FixedHTTPProtocol(asyncio.Protocol):
    """Read one fixed-length HTTP reply at a time on a reusable connection."""

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.transport = None
        self.pending = None
        self.buffer = b""
        self.reply = None

    def connection_made(self, transport):
        self.transport = transport

    def connection_lost(self, exc):
        if self.pending is not None and not self.pending.done():
            self.pending.set_exception(exc or ConnectionError("Shard closed the connection"))

    async def request(self, request):
        if self.transport.is_closing():
            raise ConnectionError("Shard connection is closed")
        self.pending = pending = self.loop.create_future()
        self.buffer = b""
        self.reply = None
        try:
            self.transport.write(request)
            return await pending
        finally:
            self.pending = None

    def data_received(self, data):
        pending = self.pending
        if pending is None or pending.done():
            self.transport.close()
            return
        self.buffer += data
        try:
            if self.reply is None:
                end = self.buffer.find(b"\r\n\r\n")
                if end == -1:
                    if len(self.buffer) > 8192:
                        raise ValueError("Oversized response header")
                    return
                if end > 8192:
                    raise ValueError("Oversized response header")
                self.reply = parse_fixed_header(self.buffer[:end + 4])
                self.buffer = self.buffer[end + 4:]
            status, length, close = self.reply
            if len(self.buffer) > length:
                raise ValueError("Unexpected bytes after response body")
            if len(self.buffer) == length:
                pending.set_result((status, self.buffer, close))
        except ValueError as exc:
            pending.set_exception(exc)
            self.transport.close()


async def open_protocol_connection(url):
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_connection(FixedHTTPProtocol, url.host, url.port)
    return protocol, transport


async def measure_lean(phase, jobs, concurrency, idle, use_protocol=False):
    stats = PhaseStats()
    writing = phase == "set"
    pending = iter(wire_workload(jobs, writing))

    async def worker():
        for owner, url, expected, request in pending:
            stats.by_shard[owner] += 1
            started = time.perf_counter()
            conn = idle[owner].pop() if idle[owner] else None
            try:
                async with asyncio.timeout(10):
                    if conn is None:
                        async with asyncio.timeout(3):
                            if use_protocol:
                                conn = await open_protocol_connection(url)
                            else:
                                conn = await asyncio.open_connection(
                                    url.host, url.port, limit=8192,
                                )
                    if use_protocol:
                        status, body, close = await conn[0].request(request)
                    else:
                        reader, writer = conn
                        writer.write(request)
                        await writer.drain()
                        status, body, close = await read_fixed_response(reader)
                if not close:
                    idle[owner].append(conn)
                    conn = None
                if status != 200:
                    stats.problem(f"{phase} {url}: HTTP {status}")
                elif not writing and not valid_value(body, expected):
                    stats.problem(f"GET {url}: value mismatch", mismatch=True)
                else:
                    stats.latencies.append(time.perf_counter() - started)
            except (OSError, TimeoutError, ValueError, asyncio.IncompleteReadError,
                    asyncio.LimitOverrunError) as exc:
                stats.problem(f"{phase} {url}: {exc!r}")
            finally:
                if conn is not None:
                    conn[1].close()

    start = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(min(concurrency, len(jobs)))))
    return stats, time.perf_counter() - start


def valid_value(body, expected):
    payload = json.loads(body)
    return isinstance(payload, dict) and payload.get("value") == expected


async def run_lean(phases, jobs, concurrency, backends, use_protocol=False):
    # This client is for known KV shards with fixed-length HTTP responses.
    for backend in backends:
        url = URL(backend)
        if url.scheme != "http" or not url.host or url.user is not None:
            raise ValueError("Lean mode requires plain HTTP shard URLs")
    idle = {owner: [] for owner in backends}
    try:
        return [await measure_lean(phase, jobs, concurrency, idle, use_protocol) for phase in phases]
    finally:
        for connections in idle.values():
            for _, writer in connections:
                writer.close()


async def run_phases(phases, keys, concurrency, base_url, backends=(), client="aiohttp"):
    jobs = make_workload(keys, base_url, backends)
    if client in {"lean", "protocol"}:
        if not backends:
            raise ValueError("Lean mode requires direct shard URLs")
        return await run_lean(phases, jobs, concurrency, backends, use_protocol=client == "protocol")
    connector = aiohttp.TCPConnector(limit=concurrency)
    timeout = aiohttp.ClientTimeout(total=10, connect=3)
    # Share the pool across workers and phases. Include actual connection setup.
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        return [await measure(session, phase, jobs, concurrency) for phase in phases]


# Multiprocess for client
async def run_share(phases, jobs, concurrency, backends, use_protocol, barrier):
    idle = {owner: [] for owner in backends}
    results = []
    try:
        for phase in phases:
            barrier.wait()
            start = time.perf_counter()
            stats, _ = await measure_lean(phase, jobs, concurrency, idle, use_protocol)
            results.append((stats, start, time.perf_counter()))
    finally:
        for connections in idle.values():
            for _, writer in connections:
                writer.close()
    return results


def share_process(index, processes, phases, keys, concurrency, backends, client, barrier, out):
    try:
        import uvloop
        jobs = make_workload(keys, BASE_URL, backends)[index::processes]
        result = uvloop.run(run_share(phases, jobs, concurrency, backends, client == "protocol", barrier))
    except Exception as exc:
        barrier.abort()
        result = exc
    out.put(result)


def run_phases_in_processes(phases, keys, concurrency, backends, client, processes):
    shares = [concurrency // processes + (i < concurrency % processes) for i in range(processes)]
    barrier = multiprocessing.Barrier(processes)
    out = multiprocessing.Queue()
    workers = [multiprocessing.Process(target=share_process, args=(
        i, processes, phases, keys, shares[i], backends, client, barrier, out,
    )) for i in range(processes)]
    
    for worker in workers:
        worker.start()
    parts = [out.get() for _ in workers]
    for worker in workers:
        worker.join()
    for part in parts:
        if isinstance(part, Exception):
            raise RuntimeError("A benchmark process failed") from part

    results = []
    for p in range(len(phases)):
        stats = PhaseStats()
        for part in parts:
            part_stats = part[p][0]
            stats.latencies += part_stats.latencies
            stats.mismatch += part_stats.mismatch
            stats.error += part_stats.error
            stats.by_shard.update(part_stats.by_shard)
        elapsed = max(part[p][2] for part in parts) - min(part[p][1] for part in parts)
        results.append((stats, elapsed))
    return results


def run_phase(op_type):
    """Compatibility entry point for the existing scaling script."""
    return asyncio.run(run_phases([op_type], NUM_KEYS, NUM_THREADS, BASE_URL))[0]


def report(name, stats, elapsed):
    latencies = sorted(stats.latencies)
    ok = len(latencies)
    avg = 1000 * sum(latencies) / ok if ok else float("nan")
    p99 = 1000 * latencies[int(.99 * (ok - 1))] if ok else float("nan")
    error_rate = 100 * (stats.error + stats.mismatch) / stats.attempted
    print(f"{name}: ok={ok} mismatch={stats.mismatch} error={stats.error} "
          f"error_rate={error_rate:.2f}% time={elapsed:.3f}s "
          f"throughput={ok / elapsed:.1f} ops/s avg={avg:.3f} ms p99={p99:.3f} ms")
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phases", nargs="*", metavar="{set,get}")
    parser.add_argument("--url", default=BASE_URL, help="Standalone server or gateway URL")
    parser.add_argument("--backends", nargs="+", metavar="URL",
                        help="Send directly to the owners on the consistent hash ring")
    parser.add_argument("--keys", type=int, default=NUM_KEYS)
    parser.add_argument("--concurrency", type=int, default=NUM_THREADS)
    args = parser.parse_args()
    phases = args.phases or ["set", "get"]
    if any(phase not in ("set", "get") for phase in phases):
        parser.error("phases must be set or get")
    if min(args.keys, args.concurrency) < 1:
        parser.error("--keys and --concurrency must be positive")

    backends = tuple(dict.fromkeys(url.rstrip("/") for url in args.backends or ()))
    base_url = args.url.rstrip("/")
    print(f"Mode: {'direct-to-shard' if backends else 'server/gateway'} | "
          f"{args.keys} keys per phase | concurrency {args.concurrency}")
    results = asyncio.run(run_phases(phases, args.keys, args.concurrency, base_url, backends))
    total_ok = total_attempts = 0
    total_time = total_latency = 0.0
    for phase, (stats, elapsed) in zip(phases, results):
        total_ok += report(phase.upper(), stats, elapsed)
        total_attempts += stats.attempted
        total_time += elapsed
        total_latency += sum(stats.latencies)
        if backends:
            print("  Attempts by shard: " + ", ".join(
                f"{owner}={stats.by_shard[owner]}" for owner in backends
            ))

    avg = 1000 * total_latency / total_ok if total_ok else float("nan")
    error_rate = 100 * (total_attempts - total_ok) / total_attempts
    print(f"TOTAL: {total_ok}/{total_attempts} successful ops in {total_time:.3f}s "
          f"({total_ok / total_time:.1f} ops/s), avg={avg:.3f} ms, error_rate={error_rate:.2f}%")
    return int(total_ok != total_attempts)


if __name__ == "__main__":
    raise SystemExit(main())
