"""Compare durable commit settings for one fixed benchmark workload."""

import argparse
from contextlib import ExitStack
import csv
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from .run_scaling import ROOT, start_process


PROFILES = {
    "immediate": (1, 0),
    "grouped": (16, 0),
    "grouped-250us": (16, 250),
}


def start_cluster(stack, workspace, profile):
    data = workspace / profile
    data.mkdir()
    batch, window = PROFILES[profile]
    nodes = [
        stack.enter_context(start_process(
            "kvstore.server",
            ["--db", str(data / f"store-{i}.sqlite"), "--commit-batch-size", str(batch),
             "--commit-window-us", str(window)],
            data / f"store-{i}.log",
        ))
        for i in range(3)
    ]
    return data, nodes


def command_for(args, stack, data, nodes):
    if args.route == "pipeline":
        return [
            "-m", "benchmarks.pipeline_bench", "--targets", *nodes,
            "--keys", str(args.keys), "--depth", str(args.depth),
            "--connections", str(args.connections),
        ]
    if args.route == "gateway":
        gateway = stack.enter_context(start_process(
            "kvstore.gateway", ["--state", str(data / "members.json"), *nodes],
            data / "gateway.log",
        ))
        target = ["--url", gateway]
    else:
        target = ["--targets", *nodes]
    return [
        "kv_bench.py", *target, "--keys", str(args.keys),
        "--workers", str(args.workers), "--transport", args.transport, "--json",
    ]


def bench(command, expected, phases=()):
    result = subprocess.run(
        [sys.executable, *command, *phases], cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Benchmark failed.\n{result.stdout}{result.stderr}")
    row = json.loads(result.stdout.splitlines()[-1])
    if row["successful"] != expected or row.get("error_rate_pct", 0) != 0:
        raise RuntimeError(f"Expected {expected} successful operations. Received {row}")
    return {name: row[name] for name in ("successful", "throughput", "avg_ms", "p99_ms")}


def measure(args):
    rows = []
    expected = args.keys * len(args.phases)
    with TemporaryDirectory(prefix="kv-tune-") as folder, ExitStack() as stack:
        commands = {}
        for profile in PROFILES:
            data, nodes = start_cluster(stack, Path(folder), profile)
            commands[profile] = command_for(args, stack, data, nodes)
            # Seed data for read-only tests and warm the same SET + GET path
            # before each profile is sampled.
            bench(commands[profile], args.keys * 2)

        profiles = tuple(commands)
        for trial in range(args.runs):
            offset = trial % len(profiles)
            for profile in profiles[offset:] + profiles[:offset]:
                phases = () if args.route == "pipeline" else args.phases
                row = bench(commands[profile], expected, phases)
                rows.append(dict(profile=profile, trial=trial + 1, **row))
                print(f"{profile} trial {trial + 1} | {row['throughput']:,.1f} ops/s | "
                      f"{row['avg_ms']:.3f} ms average | {row['p99_ms']:.3f} ms p99", flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=("gateway", "direct", "pipeline"), required=True)
    parser.add_argument("--keys", type=int, default=300)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--transport", choices=("requests", "http-client", "prepared-http"),
                        default="prepared-http")
    parser.add_argument("--depth", type=int, default=8, help="Requests per pipeline batch")
    parser.add_argument("--connections", type=int, default=2, help="Pipeline connections per store")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--phases", nargs="+", choices=("set", "get"), default=("set", "get"))
    parser.add_argument("--output", type=Path, required=True, help="CSV path for individual trials")
    parser.add_argument("--rank-by", choices=("throughput", "avg_ms", "p99_ms"),
                        default="throughput")
    parser.add_argument("--max-mean-ms", type=float, help="Only rank settings below this median mean latency")
    parser.add_argument("--max-p99-ms", type=float, help="Only rank settings below this median p99")
    args = parser.parse_args()
    if args.runs < 1 or args.keys < 1 or not 1 <= args.workers <= 256:
        parser.error("Runs and keys must be positive. Workers must be between 1 and 256.")
    if not 1 <= args.depth <= 32 or not 1 <= args.connections <= 16:
        parser.error("Depth must be 1 to 32 and connections must be 1 to 16.")
    if args.route == "pipeline" and tuple(args.phases) != ("set", "get"):
        parser.error("The pipelined workload runs SET and GET in that order.")
    for limit in (args.max_mean_ms, args.max_p99_ms):
        if limit is not None and (not math.isfinite(limit) or limit <= 0):
            parser.error("Latency limits must be finite and positive.")
    if args.output.exists():
        parser.error("Choose an output path that does not exist.")
    if args.route == "pipeline":
        print(f"Pipeline | {args.keys} keys per phase | depth {args.depth} | "
              f"{args.connections} connections per store", flush=True)
    else:
        print(f"{args.route} | {args.keys} keys per phase | {args.workers} workers | "
              f"{args.transport} | {' '.join(args.phases)}", flush=True)

    rows = measure(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as file:
        settings = {
            "route": args.route,
            "keys_per_phase": args.keys,
            "phases": " ".join(args.phases),
            "transport": "pipelined-http" if args.route == "pipeline" else args.transport,
            "workers": "" if args.route == "pipeline" else args.workers,
            "depth": args.depth if args.route == "pipeline" else "",
            "connections_per_store": args.connections if args.route == "pipeline" else "",
        }
        writer = csv.DictWriter(
            file, fieldnames=[*settings, *rows[0], "commit_batch_size", "commit_window_us"]
        )
        writer.writeheader()
        for row in rows:
            batch, window = PROFILES[row["profile"]]
            writer.writerow({**settings, **row, "commit_batch_size": batch, "commit_window_us": window})

    print("\nMedians")
    medians = {}
    for profile in PROFILES:
        group = [row for row in rows if row["profile"] == profile]
        metrics = {
            metric: median(row[metric] for row in group)
            for metric in ("throughput", "avg_ms", "p99_ms")
        }
        medians[profile] = metrics
        rate, average, p99 = (metrics[key] for key in ("throughput", "avg_ms", "p99_ms"))
        print(f"{profile} | {rate:,.1f} ops/s | {average:.3f} ms average | {p99:.3f} ms p99")

    eligible = {
        profile: metrics[args.rank_by] for profile, metrics in medians.items()
        if (args.max_mean_ms is None or metrics["avg_ms"] <= args.max_mean_ms)
        and (args.max_p99_ms is None or metrics["p99_ms"] <= args.max_p99_ms)
    }
    if eligible:
        select = max if args.rank_by == "throughput" else min
        profile = select(eligible, key=eligible.__getitem__)
        print(f"Best measured profile by {args.rank_by}: {profile}")
    else:
        print("No tested profile met the latency limits.")


if __name__ == "__main__":
    main()
