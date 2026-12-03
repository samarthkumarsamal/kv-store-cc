# Distributed Key-Value Store

A Python HTTP key-value store with SQLite persistence and reads served from memory. Run one store locally or run three stores with a gateway in Docker. The cluster uses consistent hashing to assign each key to one store. If a store goes offline, its keys are unavailable until it returns.

## Choose a starting point

| Goal | Where to start |
| --- | --- |
| Try the API and verify persistence | [Check the local store](#2-check-the-local-store) |
| Choose a benchmark for Assignment 4 or the leaderboard | [Quick benchmark runs](#quick-benchmark-runs) |
| Reproduce the cluster setup and measurements manually | [Scale from one active store to three](#4-scale-from-one-active-store-to-three) |
| Inspect a result or fix a failed run | [Read the metrics](#read-the-metrics) · [Troubleshooting](#troubleshooting) |

## Benchmark results

| Run | Throughput (ops/s) | Mean latency (ms) |
| --- | ---: | ---: |
| Routing rerun, gateway | 2,489.9 | 1.196 |
| Routing rerun, direct | 2,583.7 | 1.150 |
| Pipeline rerun, depth 32 | 112,880.3 | 0.986 |
| Earlier pipeline run, depth 32 | 119,614.2 | 0.914 |

The [routing rerun](reports/routing-rerun-kv-performance.txt) reports medians over five measured trials per route. Each trial used three workers for 300 writes and 300 verified reads. Both routes recorded 0.00% errors. The [pipeline rerun](reports/pipeline-rerun-kv-pipeline.txt) used two connections per store and verified 20,000 reads after 20,000 writes at each depth. Its depth 32 run reused keys from the earlier depths. The two benchmarks use different workloads.

## 1. Set up the project

Clone the repository or download **Code → Download ZIP** on GitHub and extract it. Open Windows Command Prompt in the folder containing this README, the two launchers, and the deployment directory. Check your tools before installing the project dependencies.

```cmd
python --version

docker version

docker compose version

curl.exe --version
```

Use Python 3.11 or newer. Start Docker before running Docker commands and check that the version output includes the server. The local Python server and unit tests can run without Docker. The routing launcher and manual membership changes use a version of curl that supports the JSON option.

Create the virtual environment once. Activate it in every new Command Prompt you use for this guide.

```cmd
python -m venv venv

venv\Scripts\activate.bat

python -m pip install -r requirements.txt
```

On macOS or Linux, the Python setup is similar. The two launchers are Windows batch files. Use the Python commands directly for the local checks and the optional native experiments.

```sh
python3 -m venv venv

source venv/bin/activate

python -m pip install -r requirements.txt
```

## Quick benchmark runs

Both launchers are Windows Command Prompt batch files. Run them from the project root with Docker running and Python available. Run one at a time because both publish the gateway on host port 18130. Each starts a fresh Compose project, stops it after success, and replaces its own report. Copy the existing report first if you want to keep it.

| Purpose | Which launcher to run | Which evidence to use |
| --- | --- | --- |
| **Assignment 4** | [`run-benchmark.cmd`](run-benchmark.cmd) | [Routing report](reports/routing-rerun-kv-performance.txt). It exercises SET and verified GET across three stores and reports throughput, average latency, and error rate. |
| **Leaderboard, if it accepts the pipeline workload** | [`run-pipeline.cmd`](run-pipeline.cmd) | [Pipeline report](reports/pipeline-rerun-kv-pipeline.txt). It measures throughput and latency with multiple requests in flight and records successful operation counts. |
| **Leaderboard, if it requires the Assignment 4 workload** | [`run-benchmark.cmd`](run-benchmark.cmd) | [Routing report](reports/routing-rerun-kv-performance.txt), using the route and metrics specified by the course. |

The pipeline workload uses direct routing, two connections per store, and 20,000 operations per phase. Its results apply to that workload. The launcher has no explicit error-rate column and stops on a failed request or incorrect value. Use its figures for leaderboard scoring only if the course accepts the workload and its reported metrics. The [Assignment 4 write-up](reports/assignment-4/routing-performance-report.md) explains the measurements and records the results.

### Assignment 4 routing workflow

```cmd
run-benchmark.cmd
```

```mermaid
flowchart TD
    A["Build the image and start three stores and the gateway"]
    B["Activate all three stores in gateway membership"]
    C["Warm up gateway and direct routing"]
    D["Run five paired trials, alternating route order"]
    E["Write median throughput, mean latency, and error rate"]
    F["Save the routing report and stop Compose"]
    A --> B --> C --> D --> E --> F
```

Each route completes 300 writes and 300 verified reads per trial with three workers. The client uses the same workload for both routes. The gateway forwards requests to their owners. The direct client uses the same consistent hash ring to contact each owner itself. The report shows five pairs and the median for each metric.

### Leaderboard pipeline workflow

```cmd
run-pipeline.cmd
```

```mermaid
flowchart TD
    A["Build the image and start three stores and the gateway"]
    B["Connect directly to the stores using consistent hashing"]
    C["Depth 2: populate 20,000 keys and verify the reads"]
    D["Depth 8: rewrite the same keys and verify the reads"]
    E["Depth 32: rewrite the same keys and verify the reads"]
    F["Save the depth and phase results and stop Compose"]
    A --> B --> C --> D --> E --> F
```

The pipeline client bypasses the gateway, so this launcher can run without activating all three nodes in gateway membership. Each depth measures 20,000 writes and 20,000 verified reads. Depth limits the number of requests sent together on a connection before reading responses. The report separates the first run that populates keys from the runs that reuse them.

If either launcher fails during a run, check its console output. The launcher prints the Compose status and cleanup commands for that project. See [troubleshooting](#troubleshooting) for port conflicts and startup failures.

## 2. Check the local store

This walkthrough covers the first stage of the project. One Python process runs on your computer and answers HTTP requests. A *key* is a name such as `example-key`. A *value* is the piece of data stored under that name. The server reads values from memory and saves changes to a SQLite file so they survive a restart. This stage runs without Docker.

### 2.1 Start the server

Complete [the Python setup](#1-set-up-the-project). In your first Command Prompt, open the repository root, activate the virtual environment if needed, and run the server.

```cmd
venv\Scripts\activate.bat

python -m kvstore.server --host 127.0.0.1 --port 8080 --db data/local.sqlite --log-file data/local-operations.log
```

`127.0.0.1` is the address for your own computer. `8080` is the port the client connects to. The server creates the database and operation log under `data` if needed. Wait for **Listening on 127.0.0.1:8080**, then leave this window open.

### 2.2 Try one key by hand

Open a second Command Prompt in the same repository folder and run the commands below, one at a time. Each command prints the HTTP status and response body.

```cmd
curl.exe -si -X PUT --json "{\"value\":\"hello\"}" http://127.0.0.1:8080/example-key

curl.exe -si http://127.0.0.1:8080/example-key

curl.exe -si -X DELETE http://127.0.0.1:8080/example-key

curl.exe -si http://127.0.0.1:8080/example-key

curl.exe -si -X PUT --json "{}" http://127.0.0.1:8080/example-key
```

| Request | Expected result |
| --- | --- |
| PUT a value | `200 OK` with `{"ok":true}`, ignoring whitespace |
| GET the value | `200 OK` with `{"value":"hello"}` |
| DELETE the key | `200 OK` with `{"ok":true}` |
| GET the deleted key | `404 Not Found` with a JSON error |
| PUT without a value | `400 Bad Request` with a JSON error |

HTTP DELETE is the operation called DEL in the logs. The benchmark uses POST for its writes, which the server handles the same way as PUT.

### 2.3 Run the benchmark and concurrency check

In the second window, activate the Python environment and run both checks while the server is still running.

```cmd
venv\Scripts\activate.bat

python kv_bench.py

python -m benchmarks.verify_concurrency
```

The benchmark uses three workers. SET writes 300 keys, then GET reads all 300 and compares every response with the expected value. A passing run shows `600 successful ops`, zero mismatches, and zero errors.

The concurrency check sends 80 PUT and DELETE requests against one separate key. Some deletes can return 404 if a previous request already removed it. Look for `PASS: all 80 concurrent operations returned valid results`. The exact order of requests can vary.

### 2.4 Verify persistence after restart

1. In the server window, press **Ctrl+C** and wait for the command prompt to return.
2. Restart the server with the same database and log paths from [step 2.1](#21-start-the-server). Wait for the listening message again.
3. In the client window, run only the read phase before writing any new values.

```cmd
python kv_bench.py get
```

A passing restart check shows **300 successful reads** with zero mismatches and zero errors. Running the full benchmark first would rewrite the keys and could hide a persistence problem.

### 2.5 Check the operation log and stop the server

In the client window, find the log entries for the example key.

```cmd
findstr /C:"example-key" data\local-operations.log
```

Each matching line shows the UTC timestamp, operation, key, and status. Look for successful PUT, GET, and DEL entries and the failed GET and PUT entries from the demo. Stop the server with **Ctrl+C** when finished, especially before using host port 8080 for Docker.

The [standalone report](reports/assignment-1/single-server-report.md) explains the design and links the saved test results.

## 3. Check one Docker store

Build the image and start a container. Docker maps port 8080 inside the container to port 8080 on the host. The named volume holds the database.

```cmd
docker build -t key-value-store:local -f deploy/Dockerfile .

docker run -d --name kv-demo-store -p 127.0.0.1:8080:8080 -v kv-demo-data:/data key-value-store:local

docker logs kv-demo-store

python kv_bench.py
```

The log should show **Listening on 0.0.0.0:8080**. If it has yet to appear, run the logs command again before benchmarking. Look for 600 successful operations and zero errors before moving on.

### Replace the container

Stop the first container to free the host port. Start a second container with a different name and the same volume. Check its log for the listening message before running the read-only benchmark.

```cmd
docker stop kv-demo-store

docker run -d --name kv-demo-restart -p 127.0.0.1:8080:8080 -v kv-demo-data:/data key-value-store:local

docker logs kv-demo-restart

python kv_bench.py get

docker stop kv-demo-restart
```

The read-only run should verify all 300 values. Use new container and volume names for an independent run.

After both containers have stopped, you can remove the containers and keep the named volume for later.

```cmd
docker rm kv-demo-store kv-demo-restart
```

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

The health checks confirm that the containers answer HTTP. The first SET and GET run should complete 600 operations through the gateway. To confirm active membership, query the gateway before making changes.

```cmd
curl.exe -fsS -H "Authorization: Bearer demo-local-token" http://127.0.0.1:8080/__members
```

The response should list only node1. If it lists more stores, the project is using an existing membership volume. Stop that Compose project and repeat with a new project name.

### Add node2 and verify the existing keys

Add the second store. The token below is the Compose default for local testing. If you set `KV_ADMIN_TOKEN`, use that value in the requests.

```cmd
curl.exe -fsS -X PUT -H "Authorization: Bearer demo-local-token" --json "[\"http://node1:8080\",\"http://node2:8080\"]" http://127.0.0.1:8080/__members

python kv_bench.py get
```

The membership response lists two stores and the number of keys moved. The GET-only run must verify all 300 existing values. Check the result before running the next write benchmark, since fresh writes could hide a migration problem.

### Add node3 and verify again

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

The plot command reads the three full benchmark logs. It checks that each contains 300 successful SETs and 300 successful GETs. Look in the results folder for the summary CSV and two PNG charts in its plots subfolder.

### Read the scaling results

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

The client container mounts your checkout read-only so it can run the benchmark code in the same network as the stores. Keep it running if you plan to do the manual pipeline run next.

| Transport | How it sends requests |
| --- | --- |
| Requests | Uses the Requests client. This is the mode used by the routing launcher. |
| Pooled HTTP | Reuses standard-library HTTP connections. |
| Prepared HTTP | Builds HTTP requests ahead of time and sends them on persistent connections. |

The gateway route forwards requests to the key owner. The direct route computes the owner in the client and connects to that store. Within a pair the route changes while the transport and workload stay the same.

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

Check that each command completes 40,000 successful operations and verifies all reads before continuing. Keep the target URLs in the same order and keep the store processes and volumes in place for all three runs.

The first run inserts the 20,000 pipeline keys. The depth 8 and 32 runs rewrite those same keys and verify every returned value. Keep immediate commits enabled, which is the default. The table records the earlier run that reached 119,614.2 ops/s. The saved rerun appears in the results at the top of this page.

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

## Read the metrics

| Metric | Meaning |
| --- | --- |
| Throughput | Successful operations divided by elapsed time. A combined rate uses the sum of the SET and GET phase durations. |
| Mean latency | Average elapsed time for the measured requests. In the pipeline run, timing starts when the client begins sending a batch and ends when it receives the individual response. |
| p99 latency | Time within which about 99% of measured requests completed. |
| Error rate | Share of attempted operations that fail or return the wrong value. The routing benchmark reports this explicitly. The pipeline benchmark stops on a failed response or value check. |

When comparing runs, keep the client, workload, route, storage settings, and starting data the same. The pipeline can send several requests before waiting for responses. Increasing depth can raise throughput while also increasing the time individual requests spend in a batch.

## Optional native experiments

With the Python environment active, run the scaling experiment without Docker. The runner starts its own stores and gateway on available local ports, checks membership changes, and writes results and charts to a new output folder.

```cmd
python -m benchmarks.run_scaling --runs 5 --output results\native-scaling
```

The commit tuner starts a separate local cluster and compares immediate writes with grouped commits under several settings. It writes trial results to a CSV and summarizes throughput, mean latency, and p99. Run it as a separate experiment from the Docker benchmarks.

```cmd
python -m benchmarks.tune --route direct --transport prepared-http --workers 24 --keys 6000 --runs 5 --output results\commit-tuning.csv
```

Choose a new output path for each native rerun.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Python or a package cannot be found | Activate the environment in the current window and rerun the dependency install from the repository root. |
| Docker cannot connect to its engine | Start Docker and rerun the Docker version check. |
| The host port is in use | Stop the previous local server or container. The launchers use host port 18130. The manual examples use host port 8080. |
| A container name is already in use | Inspect it with Docker. Use a new name for a fresh run or remove the old container after stopping it. |
| The client sees connection refused | Confirm the server is listening and the client uses the correct host port. Inside Docker, use the service names and port 8080. |
| The membership request returns 403 | Use the same admin token that Compose passed to the gateway. The examples use the local demo token. |
| Read verification fails after a restart | Check that the replacement reused the same database path or Docker volume. Run GET before another write. |
| Plotting rejects the logs | Check the three expected filenames and confirm each file contains both successful phases. Use a fresh results folder for a repeat run. |
| A launcher fails or leaves the cluster running | Use the status and cleanup commands printed by that launcher. They include the exact Compose project name for the run. |

For the manual cluster, inspect service status and logs from the repository root.

```cmd
docker compose -p kv-bench-demo -f deploy/compose.yaml ps

docker compose -p kv-bench-demo -f deploy/compose.yaml logs --tail 30
```

## Project layout

| Component | Contents |
| --- | --- |
| [Store and gateway](kvstore/) | HTTP operations, persistence, consistent hashing, and membership changes |
| [Deployment](deploy/) | Docker image and Compose configuration |
| [Benchmark client](kv_bench.py) | Write and read workloads with value verification |
| [Benchmark tools](benchmarks/) | Concurrency checks, scaling plots, routing comparison, and pipelining |
| [Project manifest](MANIFEST.md) | Source files, benchmark reports, and recorded results |
