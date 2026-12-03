# Durable Commit Tuning

## Setup

The client and three stores ran on one machine. Every store used SQLite in write ahead logging mode with `synchronous=FULL`. Immediate mode commits each write or delete on its own. Grouped mode commits up to 16 mutations in order at the next event loop turn. The timed profile uses the same limit and requests a 250 microsecond scheduling window. A mutation receives a successful reply after the database commits it.

Each workload and commit setting had one warmup and five measured runs. The client verified values in the read phases. Each setting used its own databases and local ports, so key ownership could differ across settings.

## Results

The table shows medians across five trials for each workload and setting. Every run completed its expected operations.

| Workload | Commit setting | Throughput (ops/s) | Mean (ms) | p99 (ms) |
| --- | --- | ---: | ---: | ---: |
| Requests through gateway, 3 workers | Immediate | 1,598.3 | 1.864 | 4.448 |
| Requests through gateway, 3 workers | Grouped | 1,536.2 | 1.940 | 4.140 |
| Requests through gateway, 3 workers | Grouped with timer | 1,363.1 | 2.188 | 4.454 |
| Prepared HTTP direct, 3 workers | Immediate | 12,878.1 | 0.225 | 0.867 |
| Prepared HTTP direct, 3 workers | Grouped | 13,358.8 | 0.220 | 1.009 |
| Prepared HTTP direct, 3 workers | Grouped with timer | 3,724.6 | 0.802 | 2.172 |
| Prepared HTTP through gateway, 24 workers | Immediate | 5,899.5 | 4.052 | 8.033 |
| Prepared HTTP through gateway, 24 workers | Grouped | 5,966.7 | 4.003 | 9.118 |
| Prepared HTTP through gateway, 24 workers | Grouped with timer | 6,126.5 | 3.903 | 8.020 |
| Prepared HTTP direct, 24 workers | Immediate | 41,439.2 | 0.573 | 2.407 |
| Prepared HTTP direct, 24 workers | Grouped | 32,949.4 | 0.721 | 2.428 |
| Prepared HTTP direct, 24 workers | Grouped with timer | 35,140.8 | 0.677 | 2.254 |
| Direct writes only, 24 workers | Immediate | 45,325.7 | 0.523 | 1.897 |
| Direct writes only, 24 workers | Grouped | 35,984.8 | 0.660 | 2.500 |
| Direct writes only, 24 workers | Grouped with timer | 35,625.5 | 0.667 | 1.753 |
| Direct pipeline, depth 32 | Immediate | 67,718.8 | 2.076 | 4.680 |
| Direct pipeline, depth 32 | Grouped | 63,116.8 | 2.113 | 5.681 |
| Direct pipeline, depth 32 | Grouped with timer | 8,414.2 | 11.694 | 41.636 |

## Interpretation

Immediate commits gave the highest throughput for the three worker Requests gateway workload. In the 24 worker direct workload, grouped commits with a timer had a lower p99, while immediate commits completed more operations per second. With a pipeline depth of 32 and two connections per store, the immediate setting led throughput, mean latency, and p99 among the tested settings.

**Evidence.** [Requests gateway trials](tuning/gateway-requests.csv) · [Three worker direct trials](tuning/direct-three-workers.csv) · [Concurrent gateway trials](tuning/gateway-concurrent.csv) · [Concurrent direct trials](tuning/direct-concurrent.csv) · [Write only trials](tuning/direct-write-only.csv) · [Pipeline trials](tuning/direct-pipeline.csv)
