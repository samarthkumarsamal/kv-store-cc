# Assignment 3 · Consistent Hashing and Cluster Scaling

## Implementation

The cluster builds on the standalone SQLite store. Docker Compose runs three store containers and one HTTP gateway. Each store has its own database volume. The gateway initially uses node1 and adds node2 and node3 through the membership API.

Consistent hashing places 256 virtual positions for each store on a ring. The gateway hashes the key and uses a binary search to find the next position clockwise. Adding a store changes ownership only for keys whose new owner is the added store. Using the same three service URLs and 300 benchmark keys, the hash ring assigns 87 keys to node1, 107 to node2, and 106 to node3. These are ownership counts for this workload.

[Hash ring](../../kvstore/ring.py) · [Gateway](../../kvstore/gateway.py) · [Compose configuration](../../deploy/compose.yaml)

## Membership changes and verification

To keep writes from racing with a migration, the gateway lets active requests finish and holds new requests while it copies keys to their new owners. It saves the new membership and clears the routing cache before resuming requests. Planned changes depend on access to the participating stores. Each key has one active owner, so a store outage can make its keys unavailable.

| Planned change | Keys moved in the controlled run | Values verified before new writes |
| --- | ---: | ---: |
| One to two stores | 158 | 300 |
| Two to three stores | 106 | 300 |

The initial one-to-two change reported zero moves even though the read check passed. A controlled retest returned to one active store, then added the second without new writes. It reported 158 moves in each direction. The initial zero count remains unexplained. The saved GET-only logs verify value availability after the membership changes.

[Read check after adding node2](docker-1-to-2-migration-check.txt) · [Read check after adding node3](docker-2-to-3-migration-check.txt)

## Scaling results

A client on the host reached the cluster through the published gateway port. At each membership size, three workers completed 300 writes and 300 verified reads in one measured run.

| Active stores | Combined throughput (ops/s) | Combined mean latency (ms) | GET p99 (ms) | Error rate |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1,334.8 | 2.232 | 2.23 | 0.00% |
| 2 | 1,700.2 | 1.753 | 2.41 | 0.00% |
| 3 | 1,623.1 | 1.839 | 2.67 | 0.00% |

Three stores delivered 21.6% more throughput and 17.6% lower mean latency than one. Two stores achieved the best combined throughput and mean latency. From two to three stores, throughput fell 4.5%, and mean latency rose from 1.753 to 1.839 ms. GET p99 increased at each stage. The gateway and stores shared one machine, and each stage had one measured run. More trials under heavier workloads would help establish whether the two-store peak repeats.

![Throughput by active store count](plots/throughput.png)

![Mean and p99 latency by active store count](plots/latency.png)

[Summary CSV](scaling-summary.csv) · [One store log](docker-1-store-benchmark.txt) · [Two store log](docker-2-store-benchmark.txt) · [Three store log](docker-3-store-benchmark.txt) · [Run the scaling experiment](../../README.md#4-scale-from-one-active-store-to-three)
