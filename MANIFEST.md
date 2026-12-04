# Submission Manifest

Start with [README.md](README.md). For Assignment 4, `kv_bench.py` is the adapted benchmark client, `run_benchmarks.py` runs it against three storage nodes, and [Assignment4.md](reports/Assignment4.md) reports throughput, average latency, and error rate.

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
| `verify_results.py` | Runs and plots the full scaling benchmark in a fresh Compose project. |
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
| `results/throughput.png` | SET and GET throughput by active node count. |
| `results/latency.png` | Average and p99 latency by active node count. |

The benchmark measures direct requests to the owners selected by consistent hashing. The gateway supports planned membership changes. Data has one owner at a time, so unexpected loss of an owner does not have automatic failover.
