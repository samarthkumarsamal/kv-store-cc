# Assignment 4 · Three-Store Benchmark

## Which benchmark to use

| Purpose | Launcher and submission evidence |
| --- | --- |
| **Assignment 4** | Run [`run-benchmark.cmd`](../../run-benchmark.cmd). Use [the routing report](../routing-rerun-kv-performance.txt) as the primary evidence for throughput, average latency, and error rate. |
| **Leaderboard** | Run [`run-pipeline.cmd`](../../run-pipeline.cmd) if the course accepts the pipelined workload and its reported metrics. Use [the pipeline report](../pipeline-rerun-kv-pipeline.txt) for that workload. If the course requires the Assignment 4 workload, use the routing launcher and follow the prescribed route. |

[Assignment 4 routing flow](../../README.md#assignment-4-routing-workflow) · [Leaderboard pipeline flow](../../README.md#leaderboard-pipeline-workflow)

## Cluster and benchmark

Docker Compose runs three stores, each listening on port `8080` on the Docker network. The [adapted benchmark](../../kv_bench.py) retains the supplied SET and verified GET workload. With gateway routing, the gateway finds the owner of each key and forwards the request. With direct routing, the client uses the same consistent hash ring to select the owner and sends the request to that store. All three stores are active during the comparison.

Each trial used the Requests client on the Compose network, three workers, 300 writes, and 300 reads checked against their expected values. The [routing runner](../../benchmarks/compare_routing.py) warmed up both routes and alternated their order across five measured pairs. Throughput counts successful operations per second using the combined SET and GET phase durations. Mean latency averages successful requests. Error rate counts failed requests and value mismatches as a percentage of all attempts.

[Compose configuration](../../deploy/compose.yaml) · [Routing benchmark launcher](../../run-benchmark.cmd) · [Reproduction guide](../../README.md#quick-benchmark-runs)

## Results

| Run | Route | Median throughput (ops/s) | Median mean latency (ms) | Error rate |
| --- | --- | ---: | ---: | ---: |
| Recorded comparison | Gateway | 2,436.0 | 1.223 | 0.00% |
| Recorded comparison | Direct | 2,579.3 | 1.154 | 0.00% |
| Later rerun | Gateway | 2,489.9 | 1.196 | 0.00% |
| Later rerun | Direct | 2,583.7 | 1.150 | 0.00% |

Each route completed 3,000 measured operations per comparison. Direct routing had higher throughput in all five pairs in the later rerun. Its median throughput was 3.8% higher and its median mean latency was 3.8% lower than the gateway route in that rerun. Direct routing removes the gateway hop, while gateway routing centralizes membership and routing.

[Recorded comparison](docker-routing-trials.txt) · [Later routing rerun](../routing-rerun-kv-performance.txt)

## Pipeline experiment

The optional pipeline runner used two connections per store and sent multiple requests before waiting for replies. Each depth ran 20,000 writes followed by 20,000 verified reads. Depth 2 populated the keys. Depths 8 and 32 reused them. The saved depth 32 rerun completed 40,000 operations at **112,880.3 ops/s** and **0.986 ms** mean latency. An earlier run reached **119,614.2 ops/s** at **0.914 ms**.

The pipeline uses a different workload and stops on a failed response or incorrect value. Its output reports successful counts and latency. The routing runs above supply the throughput, average latency, and explicit error rate for the adapted workload. Official leaderboard placement and eligibility of the pipeline workload are unverified.

[Saved pipeline rerun](../pipeline-rerun-kv-pipeline.txt) · [Pipeline setup and earlier run](../../README.md#6-reproduce-the-pipeline-run)

## Availability

A key has one active owner. If that store is unavailable, requests for its keys fail until it returns. The benchmarks used three healthy stores and measured performance under normal operation.

[Submission file index](../../MANIFEST.md)
