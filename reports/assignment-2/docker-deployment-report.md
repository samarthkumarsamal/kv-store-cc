# Assignment 2 · Dockerized Key-Value Store

## Image design

| Requirement | Implementation |
| --- | --- |
| Lightweight Linux image with Python | `python:3.11-slim` supplies Python in a compact Linux base. |
| Application files | The build uses the repository root as its context. `COPY kvstore/ ./kvstore/` adds the application under `/app`. Build exclusions keep virtual environments, local databases, caches, and reports out of the context. |
| Dependencies | The image installs pinned versions of `aiohttp` and `uvloop` before copying the source, which lets Docker reuse the dependency layer after a source change. |
| Port exposure | The server binds to `0.0.0.0:8080` inside the container and the image declares `EXPOSE 8080`. The recorded run published it at `127.0.0.1:18110` on the host. |
| Automatic startup | The image's `CMD` runs `python -m kvstore.server --db /data/store.sqlite` as the regular user `kv`. |

[Dockerfile](../../deploy/Dockerfile) · [Build exclusions](../../.dockerignore)

## Run and verify

From the project root, build the image and start the server on host port 18110. Run the benchmark once the container log shows that the server is listening.

```cmd
docker build -t key-value-store:local -f deploy/Dockerfile .

docker run -d --name kv-a2-store -p 127.0.0.1:18110:8080 -v kv-a2-data:/data key-value-store:local

docker logs kv-a2-store

python kv_bench.py --url http://127.0.0.1:18110
```

To verify persistence, stop the first container and start a replacement on the same host port with the same volume. Wait for the listening message again before running the read-only phase.

```cmd
docker stop kv-a2-store

docker run -d --name kv-a2-replacement -p 127.0.0.1:18110:8080 -v kv-a2-data:/data key-value-store:local

docker logs kv-a2-replacement

python kv_bench.py get --url http://127.0.0.1:18110

docker stop kv-a2-replacement
```

The named volume addresses the main persistence issue. Replacing the container creates a new writable layer, while mounting the same volume at `/data` gives the replacement access to the existing SQLite database.

## Results

| Phase | Successful operations | Throughput (ops/s) | Mean latency (ms) | p99 (ms) | Error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Write | 300 | 1,117.6 | 2.67 | 4.58 | 0.00% |
| Verified read | 300 | 2,157.9 | 1.38 | 2.10 | 0.00% |
| Combined | 600 | 1,472.6 | 2.026 | Unreported | 0.00% |
| Verified read after replacement | 300 | 2,219.4 | 1.342 | 2.03 | 0.00% |

The replacement verified all 300 values before any new writes. The standalone and container runs each had one measured trial, and their network paths, storage, and runtimes differed. The figures describe those runs.

[Full container benchmark](docker-standalone-benchmark.txt) · [Replacement verification](container-replacement-verification.txt) · [Docker walkthrough](../../README.md#3-check-one-docker-store)
