"""Measure direct HTTP throughput with multiple requests in flight."""

import argparse
import asyncio
from collections import defaultdict
import json
from statistics import fmean
from time import perf_counter

from kvstore.http_support import run
from kvstore.ring import Ring

from .prepared_http import Connection, prepare_jobs


async def measure_stream(phase, target, jobs, depth):
    connection = Connection()
    latencies = []
    try:
        for start in range(0, len(jobs), depth):
            batch = jobs[start:start + depth]
            payload = b"".join(request for _, _, _, request in batch)
            sent = perf_counter()
            await connection.write(target, payload)
            # HTTP/1.1 returns replies in request order on each connection.
            for key, expected, _, _ in batch:
                status, body = await connection.read()
                if not 200 <= status < 300:
                    raise ValueError(f"{phase} {key}: HTTP {status}")
                if phase == "get":
                    response = json.loads(body)
                    if not isinstance(response, dict) or response.get("value") != expected:
                        raise ValueError(f"{key}: expected {expected!r}, got {response!r}")
                latencies.append(perf_counter() - sent)
    finally:
        connection.close()
    return latencies


async def benchmark(args, ring):
    seconds = 0
    all_latencies = []
    for phase in ("set", "get"):
        streams = defaultdict(list)
        next_stream = defaultdict(int)
        for job in prepare_jobs(phase, ring, None, args.keys, key_prefix="perf_"):
            target = job[2]
            stream = next_stream[target]
            streams[target, stream].append(job)
            next_stream[target] = (stream + 1) % args.connections

        started = perf_counter()
        measured = await asyncio.gather(*(
            measure_stream(phase, target, jobs, args.depth)
            for (target, _), jobs in streams.items()
        ))
        duration = perf_counter() - started
        latencies = sorted(value for group in measured for value in group)
        p99 = latencies[int(0.99 * (len(latencies) - 1))]
        print(
            f"{phase.upper()}: {len(latencies)} successful, "
            f"{len(latencies) / duration:,.1f} ops/s, "
            f"{1000 * fmean(latencies):.3f} ms average, {1000 * p99:.3f} ms p99"
        )
        seconds += duration
        all_latencies.extend(latencies)

    total = len(all_latencies)
    all_latencies.sort()
    p99_ms = 1000 * all_latencies[int(0.99 * (total - 1))]
    print(f"TOTAL: {total:,} successful at {total / seconds:,.1f} ops/s, "
          f"{1000 * fmean(all_latencies):.3f} ms average")
    print(json.dumps({"successful": total, "throughput": total / seconds,
                      "avg_ms": 1000 * fmean(all_latencies), "p99_ms": p99_ms}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", nargs=3, required=True)
    parser.add_argument("--keys", type=int, default=20_000, help="Keys per phase")
    parser.add_argument("--depth", type=int, default=16, help="Requests per batch")
    parser.add_argument("--connections", type=int, default=2, help="Sockets per store")
    args = parser.parse_args()
    if args.keys < 1 or not 1 <= args.depth <= 32 or not 1 <= args.connections <= 16:
        parser.error("Use at least 1 key, depth 1 to 32, and 1 to 16 sockets per store")
    try:
        ring = Ring(args.targets)
        run(benchmark(args, ring))
    except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
        parser.exit(1, f"Benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
