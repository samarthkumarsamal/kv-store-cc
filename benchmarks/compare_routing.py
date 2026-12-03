import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys


BENCHMARK = Path(__file__).resolve().parents[1] / "kv_bench.py"
TRIAL_PAIRS = 5

ROUTES = {
    "gateway": ["--url", "http://gateway:8080"],
    "direct": [
        "--targets",
        "http://node1:8080",
        "http://node2:8080",
        "http://node3:8080",
    ],
}


def run_trial(route, transport):
    command = [sys.executable, str(BENCHMARK), *ROUTES[route], "--transport", transport, "--json"]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=90,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"{route} benchmark failed with exit code {result.returncode}\n"
            f"{result.stdout}{result.stderr}"
        )

    # The benchmark prints its JSON summary on the final line.
    summary = json.loads(result.stdout.splitlines()[-1])
    if (
        summary["transport"] != transport
        or summary["attempts"] != 600
        or summary["successful"] != 600
        or summary["error_rate_pct"] != 0.0
    ):
        raise RuntimeError(f"{route} did not complete 600 successful operations")

    return summary


def main():
    parser = argparse.ArgumentParser(description="Compare gateway and direct routing.")
    parser.add_argument(
        "--transport", choices=("requests", "http-client", "prepared-http"),
        default="requests",
    )
    parser.add_argument("--gateway", help="Override the gateway URL")
    parser.add_argument("--targets", nargs=3, help="Override the three store URLs")
    args = parser.parse_args()
    if args.gateway:
        ROUTES["gateway"] = ["--url", args.gateway]
    if args.targets:
        ROUTES["direct"] = ["--targets", *args.targets]
    print(f"{args.transport} | three stores | {TRIAL_PAIRS} measured pairs", flush=True)
    results = {route: [] for route in ROUTES}

    for route in ROUTES:
        run_trial(route, args.transport)

    for trial in range(1, TRIAL_PAIRS + 1):
        # Alternate order so one route does not always get the first run.
        order = ("gateway", "direct") if trial % 2 else ("direct", "gateway")

        for route in order:
            summary = run_trial(route, args.transport)
            results[route].append(summary)
            print(
                f"Pair {trial} | {route:7s} | "
                f"{summary['throughput']:.1f} ops/s | "
                f"{summary['avg_ms']:.3f} ms avg | "
                f"{summary['error_rate_pct']:.2f}% errors",
                flush=True,
            )

    print("\nMedians across five measured trials per mode:")
    for route, trials in results.items():
        throughput = median(trial["throughput"] for trial in trials)
        latency = median(trial["avg_ms"] for trial in trials)
        failures = median(trial["error_rate_pct"] for trial in trials)
        print(
            f"{route:7s} | {throughput:.1f} ops/s | "
            f"{latency:.3f} ms avg | {failures:.2f}% errors"
        )


if __name__ == "__main__":
    main()