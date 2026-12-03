# Distributed Key-Value Store

A Python HTTP key-value store with SQLite persistence and reads served from memory. Run one store locally or run three stores with a gateway in Docker. The cluster uses consistent hashing to assign each key to one store. If a store goes offline, its keys are unavailable until it returns.

## Benchmark results

| Run | Throughput (ops/s) | Mean latency (ms) |
| --- | ---: | ---: |
| Routing rerun, gateway | 2,539.3 | 1.173 |
| Routing rerun, direct | 2,716.3 | 1.095 |
| Pipeline rerun, depth 32 | 114,654.8 | 0.980 |
| Earlier pipeline run, depth 32 | 119,614.2 | 0.914 |

The [routing rerun](reports/routing-rerun-kv-performance.txt) reports medians over five measured trials per route. Each trial used three workers for 300 writes and 300 verified reads. Both routes recorded 0.00% errors. The [pipeline rerun](reports/pipeline-rerun-kv-pipeline.txt) used two connections per store and verified 20,000 reads after 20,000 writes at each depth. Its depth 32 run reused keys from the earlier depths. The two benchmarks use different workloads.

## 1. Set up the project

Install Python 3.11 or newer and Docker with the Compose plugin. The manual membership steps also use `curl.exe`. Run the commands below from the repository root in Windows Command Prompt.

```cmd
python -m venv venv

venv\Scripts\activate.bat

python -m pip install -r requirements.txt
```

## Quick benchmark runs

With Docker running and the Python environment active, use one launcher at a
time from the project root. Both start a fresh cluster on host port 18130,
display the results, and stop the cluster after success. Leave that port
available while running either launcher.

| Launcher | What it runs | Output |
| --- | --- | --- |
| [Routing benchmark](run-benchmark.cmd) | Five paired measurements through the gateway and directly to the stores using Requests | `reports/routing-rerun-kv-performance.txt` |
| [Pipeline benchmark](run-pipeline.cmd) | Direct requests at depths 2, 8, and 32, with two connections per store | `reports/pipeline-rerun-kv-pipeline.txt` |

```cmd
run-benchmark.cmd

run-pipeline.cmd
```

Each successful run replaces its own report with formatted tables. The
remaining sections show how to run the same checks manually, including the
standalone server, container replacement, and live membership changes.

## 2. Check the local store

Start the server in one window. Its default address is `http://127.0.0.1:8080`.

```cmd
python -m kvstore.server --db data/local.sqlite
```

Open a second Command Prompt in the same project folder and activate the environment:

```cmd
venv\Scripts\activate.bat

python kv_bench.py

python -m benchmarks.verify_concurrency
```

The benchmark should report 300 successful writes, 300 verified reads, and zero errors. The concurrency check exercises 80 writes and deletes against the same key. A delete can return 404 if the key is already absent.

For a restart check, stop the server with Ctrl+C, start it again with the same command and database, then run:

```cmd
python kv_bench.py get
```

All 300 values should match before you issue new writes. Stop the local server before using port 8080 for Docker.

## 3. Check one Docker store

Build the image and start a container. Docker maps port 8080 inside the container to port 8080 on the host. The named volume holds the database.

```cmd
docker build -t key-value-store:local -f deploy/Dockerfile .

docker run -d --name kv-demo-store -p 127.0.0.1:8080:8080 -v kv-demo-data:/data key-value-store:local

docker logs kv-demo-store

python kv_bench.py
```

Wait for the server to report that it is listening before benchmarking. To verify that the volume survives container replacement:

```cmd
docker stop kv-demo-store

docker run -d --name kv-demo-restart -p 127.0.0.1:8080:8080 -v kv-demo-data:/data key-value-store:local

docker logs kv-demo-restart

python kv_bench.py get

docker stop kv-demo-restart
```

The read-only run should verify all 300 values. Use new container and volume names for an independent run.

## 4. Scale from one active store to three

Use a new Compose project name for a fresh cluster. If you skipped the Docker image build in step 3, run it first. All three stores listen on port 8080 on the Docker network as `node1:8080`, `node2:8080`, and `node3:8080`. The gateway starts with only `node1` active. Its default host address is `127.0.0.1:18130`. The commands below publish it on host port 8080 so the benchmark can use its default URL.

```cmd
set "KV_GATEWAY_PORT=8080"

set "KV_COMMIT_BATCH_SIZE=1"

set "KV_COMMIT_WINDOW_US=0"

docker compose -p kv-bench-demo -f deploy/compose.yaml up -d --wait

mkdir scaling-results

python kv_bench.py > scaling-results\docker-1-store-benchmark.txt

type scaling-results\docker-1-store-benchmark.txt
```

Add the second store. The token below is the Compose default for local testing. If you set `KV_ADMIN_TOKEN`, use that value in the requests.

```cmd
curl.exe -fsS -X PUT -H "Authorization: Bearer demo-local-token" --json "[\"http://node1:8080\",\"http://node2:8080\"]" http://127.0.0.1:8080/__members

python kv_bench.py get
```

Once all 300 values match, measure two stores and add the third:

```cmd
python kv_bench.py > scaling-results\docker-2-store-benchmark.txt

type scaling-results\docker-2-store-benchmark.txt

curl.exe -fsS -X PUT -H "Authorization: Bearer demo-local-token" --json "[\"http://node1:8080\",\"http://node2:8080\",\"http://node3:8080\"]" http://127.0.0.1:8080/__members

python kv_bench.py get
```

After the second read check passes, measure three stores and plot the three logs:

```cmd
python kv_bench.py > scaling-results\docker-3-store-benchmark.txt

type scaling-results\docker-3-store-benchmark.txt

python -m benchmarks.plot_results --results-dir scaling-results
```

In the recorded run with the client on the host, the gateway moved 158 keys when the second store joined and 106 when the third joined. Each read check verified 300 values before new writes. Each full benchmark completed 600 operations with zero errors.

| Active stores | Recorded throughput (ops/s) | Mean latency (ms) |
| ---: | ---: | ---: |
| 1 | 1,497.6 | 1.99 |
| 2 | 1,681.1 | 1.78 |
| 3 | 1,857.9 | 1.61 |

## 5. Compare gateway and direct routing

Start a client container on the same Docker network as the stores. This lets the client use the Docker service names directly. Keep all three stores active.

```cmd
docker run -d --name kv-bench-client --network kv-bench-demo_default -v "%CD%:/work:ro" -w /work -e PYTHONPATH=/tmp/kv-deps -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python key-value-store:local -c "import time; time.sleep(86400)"

docker exec kv-bench-client python -m pip install --quiet --no-cache-dir --target /tmp/kv-deps requests==2.34.2

docker exec kv-bench-client python -m benchmarks.compare_routing --transport requests

docker exec kv-bench-client python -m benchmarks.compare_routing --transport http-client

docker exec kv-bench-client python -m benchmarks.compare_routing --transport prepared-http
```

Each transport runs five measured pairs after warmup. The table shows medians from the earlier test session, with the client on the Docker network.

| Client | Route | Throughput (ops/s) | Mean latency (ms) | Errors |
| --- | --- | ---: | ---: | ---: |
| Requests | Gateway | 2,529.9 | 1.177 | 0.00% |
| Requests | Direct | 2,689.9 | 1.106 | 0.00% |
| Pooled HTTP | Gateway | 6,264.1 | 0.473 | 0.00% |
| Pooled HTTP | Direct | 9,306.8 | 0.317 | 0.00% |
| Prepared HTTP | Gateway | 8,490.2 | 0.351 | 0.00% |
| Prepared HTTP | Direct | 22,405.5 | 0.132 | 0.00% |

## 6. Reproduce the pipeline run

For a manual run, run the following commands **in order against the same running cluster** from step 5. The batch client routes requests directly to the three stores. It uses two connections per store. Pipeline depth is the maximum number of requests sent together on each connection before reading the replies.

```cmd
docker exec kv-bench-client python -m benchmarks.pipeline_bench --depth 2 --connections 2 --keys 20000 --targets http://node1:8080 http://node2:8080 http://node3:8080

docker exec kv-bench-client python -m benchmarks.pipeline_bench --depth 8 --connections 2 --keys 20000 --targets http://node1:8080 http://node2:8080 http://node3:8080

docker exec kv-bench-client python -m benchmarks.pipeline_bench --depth 32 --connections 2 --keys 20000 --targets http://node1:8080 http://node2:8080 http://node3:8080
```

The first run inserts the 20,000 pipeline keys. The depth 8 and 32 runs rewrite those same keys and verify every returned value. Leave the cluster and its database volumes in place between commands. Keep immediate commits enabled, which is the default. The table records the earlier run that reached 119,614.2 ops/s. The saved rerun appears in the results at the top of this page.

| Pipeline depth | Key state at start | Successful operations | Throughput (ops/s) | Mean latency (ms) |
| ---: | --- | ---: | ---: | ---: |
| 2 | New keys | 40,000 | 11,159.8 | 0.822 |
| 8 | Existing keys | 40,000 | 99,871.5 | 0.313 |
| 32 | Existing keys | 40,000 | **119,614.2** | **0.914** |

The depth 32 run completed 20,000 writes at 99,753.8 ops/s and 20,000 verified reads at 149,348.6 ops/s. It finished with 1.960 ms p99 latency. Combined throughput uses the total number of successful operations divided by the sum of the two measured phase durations. This workload uses more requests in flight and more keys than the routing comparison in step 5.

## 7. Stop the cluster

```cmd
docker rm -f kv-bench-client

docker compose -p kv-bench-demo -f deploy/compose.yaml down
```

Compose keeps the named volumes. Use a new project name for a fresh run. Use a new results directory if you want to preserve the previous manual scaling output.

## Run the tests

```cmd
python -m unittest discover -s tests -v
```

## Project layout

| Component | Contents |
| --- | --- |
| [Store and gateway](kvstore/) | HTTP operations, persistence, consistent hashing, and membership changes |
| [Deployment](deploy/) | Docker image and Compose configuration |
| [Benchmark client](kv_bench.py) | Write and read workloads with value verification |
| [Benchmark tools](benchmarks/) | Concurrency checks, scaling plots, routing comparison, and pipelining |
| [Project manifest](MANIFEST.md) | Source files, benchmark reports, and recorded results |
