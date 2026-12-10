"""Measure one, two, and three active shards from the running Compose network."""

import argparse
import csv
import json
import statistics
import subprocess
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKENDS = ("http://kv1:8080", "http://kv2:8080", "http://kv3:8080")
FIELDS = ("nodes", "run", "phase", "ops_per_s", "avg_ms", "p99_ms",
          "attempted", "ok", "mismatch", "error", "error_rate", "elapsed_s",
          "concurrency", "shard_attempts", "event_loop", "http_client", "processes")

# Run inside Docker so all configurations use the same client and network.
MEASURE = """
import asyncio
import json
import sys

import kv_bench

config = json.loads(sys.argv[1])
if config["uvloop"]:
    import uvloop
    runner = uvloop.run
else:
    runner = asyncio.run
print("Client event loop: " + ("uvloop" if config["uvloop"] else "asyncio"))
if config["processes"] > 1:
    print(f"Client processes: {config['processes']}")
    results = kv_bench.run_phases_in_processes(
        config["phases"], config["keys"], config["concurrency"], config["backends"],
        config["client"], config["processes"],
    )
else:
    results = runner(kv_bench.run_phases(
        config["phases"], config["keys"], config["concurrency"],
        kv_bench.BASE_URL, config["backends"], client=config["client"],
    ))
rows = []
for phase, (stats, elapsed) in zip(config["phases"], results):
    latencies = sorted(stats.latencies)
    ok = len(latencies)
    rows.append({
        "phase": phase,
        "ops_per_s": ok / elapsed,
        "avg_ms": 1000 * sum(latencies) / ok if ok else None,
        "p99_ms": 1000 * latencies[int(0.99 * (ok - 1))] if ok else None,
        "attempted": stats.attempted,
        "ok": ok,
        "mismatch": stats.mismatch,
        "error": stats.error,
        "error_rate": 100 * (stats.error + stats.mismatch) / stats.attempted,
        "elapsed_s": elapsed,
        "shard_attempts": dict(stats.by_shard),
    })
print("KV_RESULTS " + json.dumps(rows))
"""


def compose(*args, **kwargs):
    return subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, check=True, text=True, **kwargs,
    )


def trial(directory, nodes, keys, concurrency, use_uvloop, client, processes,
          phases=("set", "get")):
    config = json.dumps({
        "backends": BACKENDS[:nodes], "keys": keys, "concurrency": concurrency,
        "uvloop": use_uvloop, "client": client, "processes": processes,
        "phases": list(phases),
    })
    result = compose(
        "exec", "-T", "-w", directory, "router", "python", "-", config,
        input=MEASURE, stdout=subprocess.PIPE,
    )
    for line in result.stdout.splitlines():
        if line.startswith("KV_RESULTS "):
            return json.loads(line.removeprefix("KV_RESULTS "))
        print(line)
    raise RuntimeError("Benchmark did not return measurements")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes", nargs="+", type=int, choices=(1, 2, 3),
                        default=[1, 2, 3])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--keys", type=int, default=12000)
    parser.add_argument("--concurrency", type=int, default=64)
    parser.add_argument("--out", type=Path, default=Path("results/scaling_direct.csv"))
    parser.add_argument("--uvloop", action="store_true", help="Use uvloop inside the router container")
    parser.add_argument("--client", choices=("aiohttp", "lean", "protocol"), default="aiohttp")
    parser.add_argument("--processes", type=int, default=5)
    args = parser.parse_args()
    if min(args.runs, args.keys, args.concurrency, args.processes) < 1:
        parser.error("--runs, --keys, --concurrency and --processes must be positive")
    if args.keys < max(args.nodes):
        parser.error("--keys must be at least the largest node count")

    if args.out.exists():
        # Keep earlier results. Write this run to a new file named with the time.
        args.out = args.out.with_name(f"{args.out.stem}-{time.strftime('%Y%m%d-%H%M%S')}{args.out.suffix}")
        print(f"The output file already exists, so this run writes to {args.out}")

    directory = f"/tmp/kv-scaling-{uuid.uuid4().hex}"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    compose("exec", "-T", "router", "mkdir", directory)
    try:
        compose("cp", "kv_bench.py", f"router:{directory}/kv_bench.py")
        # Exclusive creation protects results from earlier runs.
        with args.out.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            for nodes in dict.fromkeys(args.nodes):
                rates, latencies = [], []
                # A fresh store is slow on its first pass. Run one practice run that is
                # not counted, so the numbered runs all start from a warmed-up store.
                trial(directory, nodes, args.keys, args.concurrency, args.uvloop,
                      args.client, args.processes)
                print(f"{nodes} store(s): practice run done, not counted", flush=True)
                for run in range(1, args.runs + 1):
                    rows = trial(directory, nodes, args.keys, args.concurrency, args.uvloop,
                                 args.client, args.processes)
                    expected_shards = set(BACKENDS[:nodes])
                    for row in rows:
                        counts = row["shard_attempts"]
                        writer.writerow(dict(
                            row, nodes=nodes, run=run, concurrency=args.concurrency,
                            shard_attempts=json.dumps(counts, sort_keys=True),
                            event_loop="uvloop" if args.uvloop else "asyncio", http_client=args.client,
                            processes=args.processes,
                        ))
                    stream.flush()
                    if len(rows) != 2 or any(
                        row["ok"] != args.keys or row["attempted"] != args.keys
                        or set(row["shard_attempts"]) != expected_shards
                        for row in rows
                    ):
                        raise RuntimeError(f"Validation failed at {nodes} stores, run {run}. "
                                           f"Measurements are in {args.out}")
                    elapsed = sum(row["elapsed_s"] for row in rows)
                    combined = sum(row["ok"] for row in rows) / elapsed
                    latency = sum(row["avg_ms"] for row in rows) / len(rows)
                    rates.append(combined)
                    latencies.append(latency)
                    print(f"{nodes} store(s), run {run}: {combined:.1f} ops/s, "
                          f"avg={latency:.3f} ms, error_rate=0.00%", flush=True)
                print(f"{nodes} store(s), median: {statistics.median(rates):.1f} ops/s, "
                      f"avg={statistics.median(latencies):.3f} ms", flush=True)
    finally:
        subprocess.run(
            ["docker", "compose", "exec", "-T", "router", "rm", "-rf", directory],
            cwd=ROOT, check=False,
        )
    print(f"CSV written to {args.out}")


if __name__ == "__main__":
    main()
