# Assignment 2 · Dockerized Key Value Store

## Image and startup

The image starts from `python:3.11-slim`. It installs pinned versions of `aiohttp` and `uvloop` before copying the source, which lets Docker reuse the dependency layer when the application changes. The build context excludes local environments, caches, databases, and reports.

The container starts the server automatically under a regular user account. Inside the container, the server listens on port `8080` and writes the SQLite database to `/data/store.sqlite`. The host client connected to `127.0.0.1:18110`, which Docker mapped to port `8080` in the container.

## Container replacement

I ran the full benchmark against the first container, then stopped it and started a new container with the same named volume mounted at `/data`. The replacement had a different name and container ID. I ran the read phase before issuing any new writes. All 300 values matched, confirming that the data survived container replacement.

## Benchmark results

| Phase | Successful operations | Throughput (ops/s) | Mean (ms) | p99 (ms) | Error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Write | 300 | 1,117.6 | 2.67 | 4.58 | 0.00% |
| Read | 300 | 2,157.9 | 1.38 | 2.10 | 0.00% |
| Combined | 600 | 1,472.6 | 2.026 | Unreported | 0.00% |
| Read after replacement | 300 | 2,219.4 | 1.342 | 2.03 | 0.00% |

The standalone Assignment 1 run reached 2,348.8 ops/s at 1.270 ms mean latency. This Docker run reached 1,472.6 ops/s at 2.026 ms. Each setup was measured once. The network path, storage, and runtime differed together. The combined benchmark log reports the mean and the phase p99 values.

**Evidence.** [Image build definition](../../deploy/Dockerfile) · [Full container benchmark](docker-standalone-benchmark.txt) · [Read verification after container replacement](container-replacement-verification.txt)
