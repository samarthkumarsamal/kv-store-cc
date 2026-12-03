# Project Manifest

This project runs a persistent HTTP key-value store on its own or as a Docker cluster with three stores. A client writes a value with SET, reads it with GET, and can delete it. In the cluster, consistent hashing assigns each key to one of the three stores. A client can send a request through the gateway or calculate the owner and send it directly.

## Start here

| If you want to… | Open this first |
| --- | --- |
| Install the dependencies and run the project | [README setup](README.md#1-set-up-the-project) |
| Verify the three-store deployment and benchmark | [Review the cluster benchmark](#review-the-cluster-benchmark) |
| Reproduce the pipeline experiment | [README pipeline walkthrough](README.md#6-reproduce-the-pipeline-run) |
| Find the evidence for persistence, migration, or performance | [Reports and evidence](#reports-and-evidence) |
| Read the implementation | [Source file guide](#source-file-guide) |

## Review the cluster benchmark

1. Inspect the [Compose configuration](deploy/compose.yaml). It starts three stores and a gateway. Each store listens on port `8080` inside the Docker network. The gateway is available on the host at `127.0.0.1:18130` by default.
2. Read the [Assignment 4 report](reports/assignment-4/routing-performance-report.md) for the benchmark method and measured results.
3. Follow the [README setup](README.md#1-set-up-the-project), then choose the launcher below. Both launchers are Windows batch files and run one at a time from the project root.

| Use case | Launcher | Saved evidence | Workflow |
| --- | --- | --- | --- |
| **Assignment 4** | [`run-benchmark.cmd`](run-benchmark.cmd) | [Routing report](reports/routing-rerun-kv-performance.txt). Five gateway/direct pairs and medians for throughput, average latency, and error rate. | [Routing workflow](README.md#assignment-4-routing-workflow) |
| **Leaderboard, if the pipeline workload is accepted** | [`run-pipeline.cmd`](run-pipeline.cmd) | [Pipeline report](reports/pipeline-rerun-kv-pipeline.txt). Throughput, mean and p99 latency, and successful operations for depths 2, 8, and 32. | [Pipeline workflow](README.md#leaderboard-pipeline-workflow) |
| **Leaderboard, if the Assignment 4 workload is required** | [`run-benchmark.cmd`](run-benchmark.cmd) | Use the routing report and follow the course's routing and reporting rules. | [Routing workflow](README.md#assignment-4-routing-workflow) |

The routing benchmark writes 300 values and verifies 300 reads per trial. The pipeline benchmark writes 20,000 values and verifies 20,000 reads per depth. It reuses keys at depths 8 and 32 and stops if a request fails or a value differs. Its report omits an explicit error-rate field.

## Reports and evidence

| What to verify | Report | Evidence to open |
| --- | --- | --- |
| The local server can write and read values, reload data after restart, and handle invalid requests. | [Standalone design and verification](reports/assignment-1/single-server-report.md) | [Benchmark](reports/assignment-1/standalone-benchmark.txt) · [Restart check](reports/assignment-1/restart-verification.txt) · [Concurrent operations](reports/assignment-1/same-key-concurrency-test.txt) · [Invalid payload response](reports/assignment-1/invalid-payload-response.txt) |
| The SQLite database persists when a container is replaced and the same volume is mounted. | [Container deployment and persistence](reports/assignment-2/docker-deployment-report.md) | [Container benchmark](reports/assignment-2/docker-standalone-benchmark.txt) · [Replacement read check](reports/assignment-2/container-replacement-verification.txt) |
| The gateway moves keys as active membership grows, and the existing values remain readable. | [Cluster design and scaling](reports/assignment-3/cluster-scaling-report.md) | [One to two stores](reports/assignment-3/docker-1-to-2-migration-check.txt) · [Two to three stores](reports/assignment-3/docker-2-to-3-migration-check.txt) · [Scaling summary](reports/assignment-3/scaling-summary.csv) · [Throughput chart](reports/assignment-3/plots/throughput.png) · [Latency chart](reports/assignment-3/plots/latency.png) |
| The same SET and GET workload can run through the gateway and directly against the stores. | [Routing methods and results](reports/assignment-4/routing-performance-report.md) | [Five paired trials from the report](reports/assignment-4/docker-routing-trials.txt) · [Later routing rerun](reports/routing-rerun-kv-performance.txt) |
| Write batching changes throughput and response time. | [Commit tuning notes](reports/assignment-4/commit-tuning-results.md) | [Tuning trial CSVs](reports/assignment-4/tuning/) |

Each key has one owner. If a store goes offline, its keys are unavailable until it returns.

## Source file guide

### Store and deployment

| File | What it does |
| --- | --- |
| [Store server](kvstore/server.py) | Accepts HTTP reads, writes, and deletes. Validates input and logs operation results. |
| [SQLite storage](kvstore/store.py) | Serves reads from memory, persists changes in SQLite, and loads values at startup. |
| [Gateway](kvstore/gateway.py) | Finds the owner of each key, forwards requests, and moves keys when active membership changes. |
| [Consistent hash ring](kvstore/ring.py) | Maps a key to the same store in the gateway and the direct benchmark client. |
| [HTTP support](kvstore/http_support.py) | Parses keys and request bodies and handles server startup and shutdown. |
| [Commit queue](kvstore/commit_queue.py) | Groups writes and deletes when batch commits are enabled. |
| [Docker image](deploy/Dockerfile) · [Compose configuration](deploy/compose.yaml) | Build the application image and define the store containers, gateway, ports, and named volumes. |
| [Python dependencies](requirements.txt) | Pins libraries used by the server, benchmarks, and plotting tools. |
| [Docker exclusions](.dockerignore) · [Git exclusions](.gitignore) | Keep generated files out of builds and commits according to their respective rules. |

### Benchmarks, plots, and tests

| File | What it does |
| --- | --- |
| [Benchmark client](kv_bench.py) | Runs SET and verified GET against one endpoint or three stores. Reports throughput, latency, and errors. |
| [Routing comparison](benchmarks/compare_routing.py) | Runs gateway and direct routing with the same workload and alternates their order across five measured pairs. |
| [Pipeline benchmark](benchmarks/pipeline_bench.py) · [Prepared HTTP helper](benchmarks/prepared_http.py) | Prepare HTTP requests, send them on persistent connections, and verify the read responses. |
| [Concurrency check](benchmarks/verify_concurrency.py) | Interleaves writes and deletes to one key and checks the operation results. |
| [Native scaling runner](benchmarks/run_scaling.py) · [Plot generator](benchmarks/plot_results.py) | Run scaling checks with local Python processes or read Docker measurement logs to produce a summary CSV and charts. |
| [Commit tuner](benchmarks/tune.py) · [Commit queue tests](tests/test_commit_queue.py) | Compare commit settings and test batch ordering, flushing, and rollback. |
