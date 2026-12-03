# Assignment 4 · Three Store Benchmark

## Benchmark design

The benchmark exercises the three store cluster in two ways. With gateway routing, the client sends requests to the gateway, which forwards each request to the key owner. With direct routing, the client calculates ownership using the same consistent hash ring and sends the request to that store. Membership stayed fixed throughout the comparison.

Both routes used the Requests client from the same container on the Compose network. Each trial used three workers to write 300 values and then read and verify all 300. The runner warmed up each route, then measured five pairs and alternated the order. Throughput counts successful operations per second. Mean latency uses successful requests. Error rate counts failed requests and value mismatches as a share of attempts.

## Measured performance

| Route | Median throughput (ops/s) | Median mean latency (ms) | Error rate |
| --- | ---: | ---: | ---: |
| Gateway | 2,436.0 | 1.223 | 0.00% |
| Direct to key owner | 2,579.3 | 1.154 | 0.00% |

Direct routing had higher throughput in all five pairs. Its median throughput was 5.9% higher and its median mean latency was 5.6% lower. Each route completed 3,000 measured operations. The result applies to the three worker workload and the single host configuration used here.

**Evidence.** [Five measured routing pairs](docker-routing-trials.txt)
