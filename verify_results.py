"""Run the optimized one-, two-, and three-node benchmark in a fresh Docker Compose project."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
RUNS = (("results.csv", ("1", "2", "3"), 64, 5, "protocol"),)


def main():
    if importlib.util.find_spec("matplotlib") is None:
        raise SystemExit("Install the plotting dependency with: "
                         "python -m pip install matplotlib==3.10.8")
    for filename in ("Dockerfile", "docker-compose.yml", "kv_store.py",
                     "router.py", "kv_bench.py", "run_benchmarks.py",
                     "requirements.txt", "plot_results.py"):
        if not (ROOT / filename).is_file():
            raise SystemExit(f"Missing project file: {filename}")
    existing = [name for name, *_ in RUNS if (RESULTS / name).exists()]
    if existing:
        raise SystemExit("Existing result files would be overwritten. Move them "
                         "out of results/ before retrying: " + ", ".join(existing))

    subprocess.run(["docker", "compose", "version"], cwd=ROOT, check=True)
    project = f"kv-verify-{uuid4().hex[:10]}"
    env = dict(os.environ, COMPOSE_PROJECT_NAME=project)
    compose = ["docker", "compose", "-p", project]
    print(f"Fresh Compose project: {project}", flush=True)
    try:
        subprocess.run([*compose, "up", "--build", "-d", "--wait"],
                       cwd=ROOT, env=env, check=True)
        for name, nodes, concurrency, runs, client in RUNS:
            print(f"Generating results/{name}", flush=True)
            subprocess.run([
                sys.executable, "run_benchmarks.py",
                "--nodes", *nodes, "--keys", "12000",
                "--concurrency", str(concurrency), "--runs", str(runs),
                "--uvloop", "--client", client, "--out", str(RESULTS / name),
            ], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, "plot_results.py"], cwd=ROOT, check=True)
    finally:
        cleanup = subprocess.run([*compose, "down"], cwd=ROOT, env=env, check=False)
        if cleanup.returncode:
            print(f"Could not stop Compose project {project}.", file=sys.stderr)
    print("Fresh CSVs and figures are in results/.", flush=True)


if __name__ == "__main__":
    main()
