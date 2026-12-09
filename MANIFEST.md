# Submission Manifest

This is the file list for the submission ZIP. Start with [README.md](README.md) for the commands and see [Assignment4.md](reports/Assignment4.md) for the leaderboard result. The adapted benchmark is `kv_bench.py`. The `run_benchmarks.py` script runs the trials against the storage nodes.

## Files

| Path | Purpose |
| --- | --- |
| `MANIFEST.md` | File inventory and assignment entry points. |
| `README.md` | Windows setup, API demo, Docker and benchmark commands. |
| `kv_store.py` | HTTP storage service with snapshots and operation logging. |
| `router.py` | Consistent hashing gateway and planned membership migration. |
| `kv_bench.py` | Adapted SET and GET client with consistent hashing, request timing, and value verification. |
| `run_benchmarks.py` | Trial runner for one, two, or three nodes and raw CSV output. |
| `verify_membership.py` | Checks existing values, updates, and deletes during membership changes. |
| `verify_results.py` | Repeats the one, two, and three node scaling run with the protocol client and 64 requests in flight, then draws the charts. |
| `plot_results.py` | Creates throughput and latency charts from scaling CSV data. |
| `Dockerfile` | Builds the Python service image. |
| `docker-compose.yml` | Defines three storage nodes, the gateway, and named volumes. |
| `requirements.txt` | Pinned Python dependencies. |
| `.dockerignore` | Limits files sent to Docker during builds. |
| `.gitignore` | Excludes local runtime files and artifacts. |
| `reports/Assignment1.md` | Standalone service design and verification. |
| `reports/Assignment2.md` | Single Docker container and volume persistence tests. |
| `reports/Assignment3.md` | Membership changes and scaling measurements. |
| `reports/Assignment4.md` | Three node leaderboard benchmark method and trial results. |
| `results/results.csv` | Raw scaling evidence for one, two, and three active nodes. |
| `results/three-node.csv` | Raw Assignment 4 evidence for five three node trials. |
| `results/grid.csv` | Sweep of client process counts and requests in flight, three trials each. |
| `results/grid-confirm.csv` | The six best settings from the sweep, repeated with ten trials each. |
| `results/throughput.png` | SET and GET throughput by active node count. |
| `results/latency.png` | Average and p99 latency by active node count. |
