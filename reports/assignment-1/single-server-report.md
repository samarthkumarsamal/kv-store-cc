# Assignment 1 · Single Server Key Value Store

## Design

The standalone server uses Python and `aiohttp`. An asynchronous HTTP handler lets the server work on other connections while it waits for a request body. GET retrieves a value, PUT stores it, and HTTP DELETE removes it. POST accepts the same write payload as PUT so the course benchmark can use its supplied workload.

The server serves reads from a dictionary and saves values to SQLite. It uses write ahead logging with `synchronous=FULL`. With the default immediate commit setting, a handler commits a write or delete and updates the dictionary without yielding between those steps. This keeps the two copies in sync when requests modify the same key. The server reloads the dictionary from SQLite at startup.

A missing key returns HTTP 404. A write without a `value` field returns HTTP 400. The operation log records the UTC timestamp, operation, key, and response status. It records deletes as DEL.

## Test results

The server and client ran on the same machine using Python 3.13 and aiohttp 3.14.5. Three workers wrote 300 values and then checked all 300 reads.

| Phase | Successful operations | Throughput (ops/s) | Mean (ms) | p99 (ms) | Error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Write | 300 | 2,185.6 | 1.36 | 2.47 | 0.00% |
| Read | 300 | 2,538.4 | 1.18 | 1.80 | 0.00% |
| Combined | 600 | 2,348.8 | 1.270 | Unreported | 0.00% |
| Read after restart | 300 | 2,302.2 | 1.294 | 2.32 | 0.00% |

After restart, every value matched before any new writes. In the concurrency check, all 40 writes succeeded. Of the 40 deletes, 26 removed the key and 14 found it already absent. The invalid payload returned HTTP 400 with a JSON error. The combined benchmark log reports the mean and the phase p99 values.

## Assumptions and future work

One process owns the database, and the active data fits in memory. Synchronous SQLite commits can delay other requests. A future test could vary the value size and worker count to measure that effect on p99 latency.

**Evidence.** [Standalone benchmark](standalone-benchmark.txt) · [Restart verification](restart-verification.txt) · [Same key concurrency test](same-key-concurrency-test.txt) · [Invalid payload response](invalid-payload-response.txt)
