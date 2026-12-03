import argparse
from http.client import HTTPConnection, HTTPException
import json
import queue
import sys
import threading
import time
from urllib.parse import urlsplit

import requests

from kvstore.ring import Ring


BASE_URL = "http://127.0.0.1:8080"
NUM_THREADS = 3
OPS_PER_THREAD = 100
NUM_KEYS = NUM_THREADS * OPS_PER_THREAD
MAX_LOGGED_PROBLEMS = 5

# Connection timeout and response read timeout, in seconds.
REQUEST_TIMEOUT = (3, 5)

_log_lock = threading.Lock()
_logged = 0


def log_problem(msg):
    global _logged
    with _log_lock:
        _logged += 1
        if _logged <= MAX_LOGGED_PROBLEMS:
            print(msg)
        elif _logged == MAX_LOGGED_PROBLEMS + 1:
            print("  (further errors/mismatches suppressed; see counts in the results)")


class RequestsTransport:
    def __init__(self):
        self.session = requests.Session()

    def send(self, method, url, payload):
        response = self.session.request(
            method, url, json=payload, timeout=REQUEST_TIMEOUT, allow_redirects=False
        )
        return response.status_code, response.content

    def close(self):
        self.session.close()


class PooledHTTPTransport:
    def __init__(self):
        self.connections = {}

    def send(self, method, url, payload):
        address = urlsplit(url)
        if address.scheme != "http" or not address.hostname:
            raise ValueError("The http-client transport requires an HTTP endpoint")
        target = (address.hostname, address.port or 80)
        connection = self.connections.get(target)
        if connection is None:
            connection = HTTPConnection(*target, timeout=REQUEST_TIMEOUT[0])
            self.connections[target] = connection

        path = address.path or "/"
        if address.query:
            path += f"?{address.query}"

        body = None
        headers = {}
        if payload is not None:
            body = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        try:
            # Fully read the response before reusing this worker's connection.
            if connection.sock is None:
                connection.connect()
            connection.sock.settimeout(REQUEST_TIMEOUT[1])
            connection.request(method, path, body=body, headers=headers)
            with connection.getresponse() as response:
                return response.status, response.read()
        except (HTTPException, OSError):
            # Close a broken connection. Never replay a write after a failure.
            connection.close()
            raise

    def close(self):
        for connection in self.connections.values():
            connection.close()


TRANSPORTS = {"requests": RequestsTransport, "http-client": PooledHTTPTransport}


def kv_store_operation(op_type, key, value, ring, client):
    try:
        url = f"{ring.owner(key) if ring else BASE_URL}/{key}"
        if op_type == "set":
            status, body = client.send("POST", url, {"value": value})
        else:
            status, body = client.send("GET", url, None)

        if not 200 <= status < 300:
            raise ValueError(f"Expected HTTP 2xx, got {status}")

        if op_type == "get":
            # Successful reads have to return the exact value written.
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object in the response")
            actual = data.get("value")
            if actual != value:
                log_problem(
                    f"Mismatch on get '{key}': expected {value!r}, got {actual!r}"
                )
                return "mismatch"

        return "ok"
    except (requests.RequestException, HTTPException, OSError, ValueError) as exc:
        log_problem(f"Error during {op_type} for '{key}': {exc}")
        return "error"


class PhaseStats:
    def __init__(self):
        self.lock = threading.Lock()
        self.latencies = []
        self.mismatch = 0
        self.error = 0


def worker(jobs, stats, barrier, ring, transport):
    barrier.wait()
    client = TRANSPORTS[transport]()
    try:
        while True:
            try:
                operation, key, value = jobs.get_nowait()
            except queue.Empty:
                return

            start = time.perf_counter()
            status = kv_store_operation(operation, key, value, ring, client)
            latency = time.perf_counter() - start

            # Only the statistics update holds the lock. HTTP requests overlap.
            with stats.lock:
                if status == "ok":
                    stats.latencies.append(latency)
                elif status == "mismatch":
                    stats.mismatch += 1
                else:
                    stats.error += 1
    finally:
        client.close()


def run_phase(op_type, ring=None, transport="requests", *, keys=NUM_KEYS, worker_count=NUM_THREADS):
    if transport == "prepared-http":
        from benchmarks.prepared_http import run_phase as run_prepared

        return run_prepared(
            op_type, ring, BASE_URL, keys, worker_count, PhaseStats(), log_problem
        )

    jobs = queue.Queue()
    for i in range(keys):
        # Matching key-value pairs allow a GET-only run after restarting.
        jobs.put((op_type, f"key_{i}", f"value_{i}"))

    stats = PhaseStats()
    phase_started = []

    # Start timing before the barrier releases the workers.
    barrier = threading.Barrier(
        worker_count + 1,
        action=lambda: phase_started.append(time.perf_counter()),
    )
    workers = [
        threading.Thread(target=worker, args=(jobs, stats, barrier, ring, transport))
        for _ in range(worker_count)
    ]

    for thread in workers:
        thread.start()

    barrier.wait()
    for thread in workers:
        thread.join()

    elapsed = time.perf_counter() - phase_started[0]
    return stats, elapsed


def error_rate(attempts, successful):
    return 100 * (attempts - successful) / attempts


def report(name, stats, elapsed):
    # Latency statistics use successful operations.
    latencies = sorted(stats.latencies)
    ok = len(latencies)
    avg = 1e3 * sum(latencies) / ok if ok else float("nan")
    p99 = 1e3 * latencies[int(0.99 * (ok - 1))] if ok else float("nan")

    print(
        f"{name}: ok={ok} mismatch={stats.mismatch} error={stats.error} "
        f"time={elapsed:.2f}s throughput={ok / elapsed:.1f} ops/s "
        f"avg={avg:.2f} ms p99={p99:.2f} ms"
    )


def main():
    global BASE_URL

    parser = argparse.ArgumentParser(
        description="Benchmark the KV store with verified reads."
    )
    parser.add_argument("phases", nargs="*", metavar="{set,get}")

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--url", default=BASE_URL, help="Standalone store or gateway URL")
    mode.add_argument(
        "--targets",
        nargs=3,
        metavar=("NODE1", "NODE2", "NODE3"),
        help="Route directly to three KV stores with the same consistent hash ring",
    )
    parser.add_argument(
        "--transport", choices=(*TRANSPORTS, "prepared-http"), default="requests",
        help="HTTP client implementation (default: requests)",
    )
    parser.add_argument("--keys", type=int, default=NUM_KEYS, help="Keys per phase (default: 300)")
    parser.add_argument("--workers", type=int, default=NUM_THREADS, help="Concurrent workers (default: 3)")
    parser.add_argument("--json", action="store_true", help="Append a JSON summary")
    args = parser.parse_args()

    if args.keys < 1 or not 1 <= args.workers <= 256:
        parser.error("--keys must be positive and --workers must be between 1 and 256")

    phases = args.phases or ["set", "get"]
    if any(phase not in ("set", "get") for phase in phases):
        parser.error("phases must be set or get")

    BASE_URL = args.url.rstrip("/")
    if args.transport != "requests" and not args.targets:
        if urlsplit(BASE_URL).scheme != "http":
            parser.error(f"the {args.transport} transport requires an HTTP endpoint")
    try:
        ring = Ring(args.targets) if args.targets else None
    except ValueError as exc:
        parser.error(str(exc))

    print(f"{args.transport} | {args.workers} workers | {args.keys} keys per phase")
    results = []
    for phase in phases:
        stats, elapsed = run_phase(
            phase, ring, args.transport, keys=args.keys, worker_count=args.workers
        )
        results.append((phase, stats, elapsed))

    print("\nResults")
    for phase, stats, elapsed in results:
        report(phase.upper(), stats, elapsed)

    total_ok = sum(len(stats.latencies) for _, stats, _ in results)
    total_time = sum(elapsed for _, _, elapsed in results)
    total_latency = sum(sum(stats.latencies) for _, stats, _ in results)
    attempts = len(results) * args.keys

    # Use the total operation count and elapsed time for combined throughput.
    throughput = total_ok / total_time
    average = 1000 * total_latency / total_ok if total_ok else None
    failures = error_rate(attempts, total_ok)

    print(f"TOTAL: {total_ok} successful ops in {total_time:.2f}s ({throughput:.1f} ops/s)")
    if average is not None:
        print(f"Combined average latency: {average:.2f} ms")
    print(f"Combined error rate: {failures:.2f}% ({attempts - total_ok}/{attempts})")

    if args.json:
        latencies = sorted(value for _, stats, _ in results for value in stats.latencies)
        p99 = 1000 * latencies[int(0.99 * (total_ok - 1))] if latencies else None
        print(json.dumps({
            "transport": args.transport,
            "keys_per_phase": args.keys,
            "workers": args.workers,
            "attempts": attempts,
            "successful": total_ok,
            "errors": sum(stats.error for _, stats, _ in results),
            "mismatches": sum(stats.mismatch for _, stats, _ in results),
            "throughput": throughput,
            "avg_ms": average,
            "p99_ms": p99,
            "error_rate_pct": failures,
        }))

    # Return a nonzero exit status if any operation failed.
    return int(total_ok != attempts)


if __name__ == "__main__":
    sys.exit(main())