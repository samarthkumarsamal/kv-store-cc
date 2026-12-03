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

1. **Find the cluster configuration.** [Docker Compose](deploy/compose.yaml) starts three stores and a gateway. The stores listen at `node1:8080`, `node2:8080`, and `node3:8080` on the Docker network. The gateway is available on the host at `127.0.0.1:18130` by default. The gateway initially routes to node1. The routing launcher adds node2 and node3 before measuring performance.
2. **Find the adapted benchmark.** [The benchmark client](kv_bench.py) writes 300 values and then reads and verifies all 300 using three workers by default. With gateway routing, the gateway forwards requests to the store that owns the key. With direct routing, the benchmark uses the same hash ring to select the owner.
3. **Check the evidence.** Open the [routing rerun](reports/routing-rerun-kv-performance.txt). The top table gives medians over five measured trials per route. The table below it shows each pair. Look for throughput in operations per second, mean latency in milliseconds, and the percentage of failed requests or value mismatches.
4. **Reproduce the results.** Follow the [README setup](README.md#1-set-up-the-project), then run the launchers below from the project root in Windows Command Prompt. Keep Docker running and the Python environment active. Run one launcher at a time because both use host port 18130.

```cmd
run-benchmark.cmd

run-pipeline.cmd
```

| Launcher | What it measures | Where to check |
| --- | --- | --- |
| [Routing launcher](run-benchmark.cmd) | Five measured gateway and direct pairs after warmup, with 600 operations per trial | [Routing rerun](reports/routing-rerun-kv-performance.txt). Expect five complete pairs and check the error rate for each route. |
| [Pipeline launcher](run-pipeline.cmd) | Direct requests to all three stores at depths 2, 8, and 32 with two connections per store | [Pipeline rerun](reports/pipeline-rerun-kv-pipeline.txt). Expect three depth rows, each with 20,000 successful writes and 20,000 verified reads. |

Each launcher builds the image, starts a fresh Compose project, and stops it after a successful run. It replaces its own result file. Copy the saved report elsewhere first if you want to keep it for comparison. For a failed run, use the [README troubleshooting steps](README.md#troubleshooting).

### Read the saved results

| Run | Throughput (ops/s) | Mean latency (ms) | Completion |
| --- | ---: | ---: | --- |
| Gateway routing | 2,539.3 | 1.173 | 0.00% errors |
| Direct routing | 2,716.3 | 1.095 | 0.00% errors |
| Pipeline at depth 32 | 114,654.8 | 0.980 | 40,000 successful operations |

The routing trials use the three-worker workload. The pipeline experiment sends multiple requests before waiting for replies. Depth 2 inserts the keys. Depths 8 and 32 reuse those keys and verify the returned values. The pipeline stops if a request fails or a value differs. The [earlier pipeline run in the README](README.md#6-reproduce-the-pipeline-run) reached 119,614.2 ops/s at 0.914 ms under that workload.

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
