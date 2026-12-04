# Assignment 3 · Distributed Key Value Store

## Design

Docker Compose runs one gateway and three storage nodes. The gateway uses consistent hashing to find the owner of each key. When membership changes, it copies keys whose owners change before switching to the new routing table.

## Implementation Challenges

A write could change a value after it was copied. The gateway waits for writes already in progress and asks new writers to retry during migration. Reads continue through the previous routing table until the change is ready. The gateway also removes stale copies that could make a deleted key reappear when a node rejoins.

## Membership Test

The [membership demo](../README.md#verify-changes-to-cluster-membership) started with 300 keys on one active node. Adding and removing nodes changed the active count from one to two, then to three, back to two, and finally to three. The four transitions moved 137, 87, 87, and 86 keys. The verifier checked 300 values after each of the first three changes and 299 after the last because the test deliberately deleted one key. The update remained correct and the deleted key remained absent.

## Scaling Results

I ran five trials per node count using the lean client, uvloop, and concurrency 32. Each trial sent 12,000 SET requests and 12,000 GET requests directly to the assigned storage nodes. All 360,000 operations completed without errors or value mismatches.

| Active nodes | SET ops/s | GET ops/s | SET mean ms | GET mean ms | SET p99 ms | GET p99 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 21,018 | 24,434 | 1.518 | 1.308 | 3.428 | 3.026 |
| 2 | 36,708 | 43,266 | 0.868 | 0.738 | 2.574 | 2.116 |
| 3 | 47,228 | 58,527 | 0.676 | 0.545 | 2.019 | 1.603 |

The table averages each metric across five trials. Median combined throughput rose from 22,668.7 to 52,135.7 ops/s between one and three nodes.

[Raw CSV](../results/results.csv) · [Throughput chart](../results/throughput.png) · [Latency chart](../results/latency.png)

## Assumptions and Future Work

The membership test keeps the old nodes reachable during migration. Each key has one owner, so an unexpected loss of that node can make its keys unavailable. Replication would let another node serve those keys.
