import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
from shutil import rmtree
from statistics import median
import subprocess
import sys
from tempfile import mkdtemp
from time import monotonic, sleep

import requests

import kv_bench
from kvstore.ring import Ring

from .plot_results import write_results


ROOT = Path(__file__).resolve().parents[1]
AUTH = {"Authorization": "Bearer demo-local-token"}
STARTED = re.compile(r"^Listening on (127\.0\.0\.1:\d+)$", re.MULTILINE)

# Each trial runs in a separate process so the runner can time out a stalled
# benchmark. Import the existing benchmark to keep its workload and timing.
CLIENT = """
import json
import sys
from statistics import fmean

import kv_bench

kv_bench.BASE_URL = sys.argv[1]
row = {}
seconds = 0.0

for phase in sys.argv[2:]:
    stats, elapsed = kv_bench.run_phase(phase)
    values = sorted(stats.latencies)

    if len(values) != kv_bench.NUM_KEYS or stats.error or stats.mismatch:
        raise SystemExit(
            f"{phase}: ok={len(values)}, errors={stats.error}, "
            f"mismatches={stats.mismatch}"
        )

    seconds += elapsed
    row[f"{phase}_ops_per_sec"] = len(values) / elapsed
    row[f"{phase}_avg_ms"] = fmean(values) * 1000
    row[f"{phase}_p99_ms"] = values[int(0.99 * (len(values) - 1))] * 1000

row["combined_ops_per_sec"] = (len(sys.argv) - 2) * kv_bench.NUM_KEYS / seconds
print(json.dumps(row))
"""


@contextmanager
def start_process(module, args, log_path):
    # Port 0 asks the operating system to pick an available port.
    env = {
        **os.environ,
        "KV_HOST": "127.0.0.1",
        "KV_ADMIN_TOKEN": "demo-local-token",
    }
    command = [sys.executable, "-m", module, "--port", "0", *args]

    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, cwd=ROOT, env=env, stdout=log, stderr=log
        )
        try:
            deadline = monotonic() + 15
            while monotonic() < deadline and process.poll() is None:
                output = log_path.read_text(encoding="utf-8", errors="replace")
                match = STARTED.search(output)
                if match:
                    yield f"http://{match[1]}"
                    return
                sleep(0.05)

            details = log_path.read_text(encoding="utf-8", errors="replace").strip()
            raise RuntimeError(f"{module} did not start.\n{details}")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


@contextmanager
def temporary_data():
    path = Path(mkdtemp(prefix="kv-scaling-"))
    try:
        yield path
    finally:
        # On Windows, a SQLite file can stay locked briefly after shutdown.
        for attempt in range(10):
            try:
                rmtree(path)
                break
            except FileNotFoundError:
                if not path.exists():
                    break
                if os.name != "nt" or attempt == 9:
                    raise
            except PermissionError:
                if os.name != "nt":
                    raise
                if attempt == 9:
                    print(
                        f"Warning: Windows still has a file open in {path}. "
                        "Benchmark results will still be saved.",
                        file=sys.stderr,
                    )
                    break
            sleep(0.25)


def course(gateway, *phases):
    output = subprocess.check_output(
        [sys.executable, "-c", CLIENT, gateway, *phases],
        cwd=ROOT,
        text=True,
        timeout=90,
    )

    return json.loads(output.splitlines()[-1])


def measure(runs, output):
    summary = []

    # Stop the gateway and stores before deleting their temporary databases.
    with temporary_data() as data, ExitStack() as processes:
        stores = [
            processes.enter_context(
                start_process(
                    "kvstore.server",
                    ["--db", str(data / f"store-{i}.sqlite")],
                    data / f"store-{i}.log",
                )
            )
            for i in range(1, 4)
        ]

        gateway = processes.enter_context(
            start_process(
                "kvstore.gateway",
                ["--state", str(data / "members.json"), stores[0]],
                data / "gateway.log",
            )
        )

        for count in range(1, 4):
            if count > 1:
                response = requests.put(
                    gateway + "/__members",
                    json=stores[:count],
                    headers=AUTH,
                    timeout=60,
                )
                response.raise_for_status()
                membership = response.json()

                if membership["members"] != stores[:count]:
                    raise RuntimeError("The gateway returned an unexpected membership")

                # The native node URLs include temporary ports, so calculate
                # the expected moves for these actual addresses.
                previous_ring = Ring(stores[:count - 1])
                current_ring = Ring(stores[:count])
                keys = (f"key_{i}" for i in range(kv_bench.NUM_KEYS))
                expected_moves = sum(
                    previous_ring.owner(key) != current_ring.owner(key)
                    for key in keys
                )
                if membership["moved"] != expected_moves:
                    raise RuntimeError(
                        f"Expected {expected_moves} moves; gateway reported "
                        f"{membership['moved']}"
                    )

                # Prove the values survived before the next warm-up rewrites them.
                course(gateway, "get")
                print(
                    f"Migration {count - 1} -> {count}: "
                    f"{expected_moves} keys moved, {kv_bench.NUM_KEYS} reads verified",
                    flush=True,
                )

            course(gateway, "set", "get")  # Warm-up, excluded from the results.
            measurements = [course(gateway, "set", "get") for _ in range(runs)]
            row = {
                metric: median(trial[metric] for trial in measurements)
                for metric in measurements[0]
            }
            summary.append(dict(stores=count, **row))
            print(
                f"{count} store(s): median {row['combined_ops_per_sec']:.1f} ops/s",
                flush=True,
            )

    write_results(summary, output, "Native course benchmark")


def main():
    parser = argparse.ArgumentParser(description="Measure native KV cluster scaling.")
    parser.add_argument("--runs", type=int, default=5, help="Measured trials per store count")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports" / "assignment-3" / "native",
    )
    args = parser.parse_args()

    if args.runs < 1:
        parser.error("--runs must be at least 1")

    output = args.output.resolve()
    try:
        output.mkdir(parents=True)
    except FileExistsError:
        parser.error(f"Output directory already exists: {output}. Choose another --output.")

    print(f"Course workload: {kv_bench.NUM_THREADS} threads, {kv_bench.NUM_KEYS} keys per phase")
    measure(args.runs, output)


if __name__ == "__main__":
    main()