# Assignment 4 · Three Node Performance

## Benchmark Design

The benchmark client uses consistent hashing to send each key directly to one of three storage nodes. The client runs inside the Docker network and reuses HTTP connections. I used the lean client with uvloop and concurrency 32 for the submitted run.

Each trial sends 12,000 SET requests, then 12,000 GET requests. The benchmark checks that all three nodes receive requests and that every GET returns the expected value. The [README](../README.md#reproduce-the-three-node-leaderboard-run) includes the exact command.

## Results

| Trial | Combined throughput (ops/s) | Mean latency (ms) | Error rate |
| ---: | ---: | ---: | ---: |
| 1 | 52,002.2 | 0.612 | 0.00% |
| **2** | **55,107.5** | **0.578** | **0.00%** |
| 3 | 52,358.3 | 0.608 | 0.00% |
| 4 | 52,745.4 | 0.602 | 0.00% |
| 5 | 53,494.6 | 0.595 | 0.00% |

**Trial 2 is the leaderboard result.** Median throughput across the five trials was 52,745.4 ops/s. All 120,000 requests completed successfully, with zero value mismatches. [Raw benchmark CSV](../results/three-node.csv)

Combined throughput is the number of successful SET and GET requests divided by the sum of their phase times. Both phases have the same number of requests, so the trial mean latency is the average of the two phase means.

## Assumptions and Future Work

Membership stays fixed during each trial. Throughput varies between runs, so the table includes all five trials alongside the best score. A mixed workload would show how the store behaves when reads and writes run at the same time.
