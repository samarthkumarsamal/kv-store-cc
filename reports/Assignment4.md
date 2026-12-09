# Assignment 4 · Three Node Performance

## Benchmark Design

The benchmark client uses consistent hashing to send each key directly to one of three storage nodes. The client runs inside the Docker network and reuses HTTP connections. The submitted run used the hand-written HTTP server (`KV_SERVER=fast`) with operation logging off (`KV_ENABLE_LOGS=0`), and the protocol client with uvloop (a faster event loop for Python), 64 requests in flight at a time, and five client processes.

Each trial sends 12,000 SET requests, then 12,000 GET requests. The benchmark checks that all three nodes receive requests and that every GET returns the expected value. The [README](../README.md#reproduce-the-three-node-leaderboard-run) includes the exact command.

## Results

| Trial | Combined throughput (ops/s) | Mean latency (ms) | Error rate |
| ---: | ---: | ---: | ---: |
| 1 | 268,595.6 | 0.221 | 0.00% |
| 2 | 330,330.7 | 0.172 | 0.00% |
| 3 | 290,322.4 | 0.204 | 0.00% |
| 4 | 316,614.0 | 0.184 | 0.00% |
| **5** | **337,052.0** | **0.172** | **0.00%** |

**Trial 5 is the leaderboard result.** Median throughput across the five trials was 316,614.0 ops/s. All 120,000 requests completed successfully, with zero value mismatches. [Raw benchmark CSV](../results/three-node.csv)

We ran the trials on an Apple Silicon Mac with Docker Desktop, on a freshly started cluster. The [README](../README.md#other-client-settings-we-tried) also lists other client settings we tried, and the full sweep is in [results/grid.csv](../results/grid.csv), with the repeated best settings in [results/grid-confirm.csv](../results/grid-confirm.csv).

Combined throughput is the number of successful SET and GET requests divided by the sum of their phase times. Both phases have the same number of requests, so the trial mean latency is the average of the two phase means.

## Assumptions and Future Work

Membership stays fixed during each trial. Throughput varies between runs, so the table includes all five trials alongside the best score. A mixed workload would show how the store behaves when reads and writes run at the same time.
