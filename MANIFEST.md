# Project Manifest

Start with the [run guide](README.md) for setup, local usage, Docker deployment, and benchmark commands.

## Application and deployment

| Component | Purpose |
| --- | --- |
| [Store server](kvstore/server.py) | Handles HTTP reads, writes, and deletes and logs their outcomes. |
| [Persistent storage](kvstore/store.py) | Serves reads from memory, commits changes to SQLite, and reloads values at startup. |
| [Commit queue](kvstore/commit_queue.py) | Groups durable mutations when batch commits are enabled. |
| [HTTP support](kvstore/http_support.py) | Parses request keys and bodies and manages server startup and shutdown. |
| [Consistent hash ring](kvstore/ring.py) | Finds the store that owns each key. |
| [Cluster gateway](kvstore/gateway.py) | Routes requests and transfers keys when store membership changes. |
| [Python dependencies](requirements.txt) | Pins the application, benchmark, and plotting libraries. |
| [Docker image](deploy/Dockerfile) | Builds the image used by the standalone store and the cluster. |
| [Docker Compose configuration](deploy/compose.yaml) | Runs three stores and a gateway with named volumes. |
| [Docker exclusions](.dockerignore) · [Git exclusions](.gitignore) | Keep local environments, databases, and caches out of build contexts and version control as configured. |

## Benchmark launchers

Both launchers create a fresh cluster and stop it after a successful run.
They format results inside the launcher and save one report each.

| Launcher | Workload | Generated report |
| --- | --- | --- |
| [Routing launcher](run-benchmark.cmd) | Five measured gateway and direct pairs with the Requests client | `reports/routing-rerun-kv-performance.txt` |
| [Pipeline launcher](run-pipeline.cmd) | Direct requests at depths 2, 8, and 32 with two connections per store | `reports/pipeline-rerun-kv-pipeline.txt` |

## Benchmarks and verification

| Component | Purpose |
| --- | --- |
| [Benchmark client](kv_bench.py) | Writes values, verifies reads, and reports throughput, latency, and errors. |
| [Concurrency check](benchmarks/verify_concurrency.py) | Exercises concurrent writes and deletes against one key. |
| [Scaling runner](benchmarks/run_scaling.py) | Measures one, two, and three active stores and verifies existing values after each membership change. |
| [Plot generator](benchmarks/plot_results.py) | Reads scaling logs and produces one summary CSV and two charts. |
| [Routing comparison](benchmarks/compare_routing.py) | Runs paired gateway and direct measurements using the same workload. |
| [Prepared HTTP client](benchmarks/prepared_http.py) | Builds benchmark requests and reuses HTTP connections. |
| [Pipeline benchmark](benchmarks/pipeline_bench.py) | Sends batches to the three stores and verifies each read. See the [pipeline run and recorded results](README.md#6-reproduce-the-pipeline-run). |
| [Commit queue tests](tests/test_commit_queue.py) | Check mutation ordering, batch flushes, and rollback. |

## Recorded reports and evidence

| Topic | Report | Evidence |
| --- | --- | --- |
| Standalone store | [Design and verification](reports/assignment-1/single-server-report.md) | [Benchmark](reports/assignment-1/standalone-benchmark.txt) · [Restart check](reports/assignment-1/restart-verification.txt) · [Concurrent operations](reports/assignment-1/same-key-concurrency-test.txt) · [Invalid payload response](reports/assignment-1/invalid-payload-response.txt) |
| Docker deployment | [Container design and persistence](reports/assignment-2/docker-deployment-report.md) | [Container benchmark](reports/assignment-2/docker-standalone-benchmark.txt) · [Container replacement check](reports/assignment-2/container-replacement-verification.txt) |
| Cluster scaling | [Hashing, migration, and scaling](reports/assignment-3/cluster-scaling-report.md) | [Scaling summary](reports/assignment-3/scaling-summary.csv) · [Benchmark logs and migration checks](reports/assignment-3/) · [Throughput and latency charts](reports/assignment-3/plots/) |
| Routing performance | [Gateway and direct routing](reports/assignment-4/routing-performance-report.md) | [Five measured routing pairs](reports/assignment-4/docker-routing-trials.txt) |
