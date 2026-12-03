# Assignment 3 · Distributed Key Value Store

## Cluster design

Three independent SQLite stores run behind an HTTP gateway. The gateway uses consistent hashing to route requests. It gives each store 256 positions on the ring, hashes each key, and finds the first position clockwise with a binary search.

When membership changes, the gateway waits for requests in progress and holds new requests while it copies keys to their new owners. It saves the new membership before resuming routing. Each key has one active owner, so a failed store can make its keys unavailable.

## Migration checks

After adding each store, I verified all 300 stored values before issuing new writes. A new write phase could otherwise recreate a value missing after migration.

| Membership change | Keys moved | Verified reads |
| --- | ---: | ---: |
| One to two stores | 158 | 300 |
| Two to three stores | 106 | 300 |

The initial change from one store to two reported zero moves even though all reads passed. I returned to one active store and added the second without issuing new writes. The controlled retest reported 158 moves in each direction. The cause of the initial zero was unresolved. The linked logs verify the reads after the membership checks.

**Evidence.** [Reads after adding the second store](docker-1-to-2-migration-check.txt) · [Reads after adding the third store](docker-2-to-3-migration-check.txt)

## Throughput and latency

The host client reached the cluster through the published gateway port. Each store count had one measured run with three workers, 300 writes, and 300 verified reads.

| Active stores | Throughput (ops/s) | Mean latency (ms) | GET p99 (ms) | Error rate |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1,334.8 | 2.232 | 2.23 | 0.00% |
| 2 | 1,700.2 | 1.753 | 2.41 | 0.00% |
| 3 | 1,623.1 | 1.839 | 2.67 | 0.00% |

Two active stores had the highest throughput and lowest combined mean latency. Three stores were 21.6% faster than one and 4.5% slower than two. GET p99 increased from 2.23 ms to 2.67 ms, even though combined mean latency fell from one store to three.

![Throughput by active store count](plots/throughput.png)

![SET and GET mean and p99 latency by active store count](plots/latency.png)

**Evidence.** [Scaling summary](scaling-summary.csv) · [One store benchmark](docker-1-store-benchmark.txt) · [Two store benchmark](docker-2-store-benchmark.txt) · [Three store benchmark](docker-3-store-benchmark.txt)

## Limits

The stores and gateway shared one machine. The migration checks establish that all 300 test values stayed readable after each change. Repeated runs with a larger workload would help show how reliably the throughput changes at each store count.
