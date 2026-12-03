# Assignment 1 · Single-Server Key-Value Store

## Design and implementation

The standalone server listens on `127.0.0.1:8080` by default. It uses Python and `aiohttp` so one event loop can serve other connections while a request body arrives. GET retrieves a value, PUT writes it, and HTTP DELETE implements DEL. POST accepts the same JSON payload as PUT to support the supplied benchmark.

The server reads values from a dictionary and persists changes in SQLite. It uses write-ahead logging and `synchronous=FULL`, then reloads the dictionary from SQLite at startup. With the default immediate-commit setting, the event loop commits a PUT or DEL and updates the dictionary without yielding between those steps. This addresses the risk of concurrent requests leaving memory and disk out of sync. A missing key returns HTTP 404, and a write without a `value` field returns HTTP 400. The operation log records the UTC timestamp, operation, key, and response status.

## Verification

Three workers wrote 300 values and read them back. After restarting with the same database, the client verified all 300 values before any new writes.

| Run | Successful operations | Throughput (ops/s) | Mean latency (ms) | Errors |
| --- | ---: | ---: | ---: | ---: |
| Write and verified read | 600 | 2,348.8 | 1.270 | 0 |
| Read after restart | 300 | 2,302.2 | 1.294 | 0 |

In the same-key test, all 40 PUTs succeeded. Of the 40 DELETEs, 26 removed the key and 14 returned HTTP 404 because it was already absent. The invalid payload test returned HTTP 400.

## Assumptions and future work

One server process owns the database, and the active dataset fits in memory. Synchronous commits can delay other requests. A future experiment could compare larger values and more workers, then test whether moving commits off the event loop improves p99 latency while preserving write order.

[Benchmark](standalone-benchmark.txt) · [Restart check](restart-verification.txt) · [Concurrency check](same-key-concurrency-test.txt) · [Invalid payload](invalid-payload-response.txt) · [Run and demo guide](../../README.md#2-check-the-local-store)
