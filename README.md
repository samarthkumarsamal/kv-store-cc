# Distributed Key Value Store

The store accepts JSON values over HTTP. It runs on its own or as one of three storage nodes in Docker Compose. The gateway routes requests by consistent hashing and moves data during planned membership changes. The performance benchmark uses the same hashing approach to send requests directly to the storage nodes.

## Windows setup

Open Command Prompt in the folder containing `kv_store.py` and `Dockerfile`. The standalone tests used Python 3.13. Start Docker Desktop in Linux container mode before running the Docker examples.

```cmd
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
```

Create the environment once. In each new CMD window, open the project folder and activate it again. The Docker image supplies uvloop for the benchmark.

The same install also adds matplotlib, which only the chart script uses. It is left out of the Docker image because it doesn't build there on Apple Silicon, and the containers don't need it. On a Linux computer the install skips it too, so run `python -m pip install matplotlib==3.10.8` before `plot_results.py`.

## Run the standalone store

Start the server in the first CMD window. The temporary data folder starts the test with an empty store.

```cmd
set "HOST=127.0.0.1"
set "PORT=8080"
set "DATA_DIR=%TEMP%\kvstore_%RANDOM%_%RANDOM%"
python kv_store.py
```

Leave the server running. In a second CMD window, activate the environment and try the API.

```cmd
venv\Scripts\activate
set "URL=http://127.0.0.1:8080"
curl.exe -i -X PUT -H "Content-Type: application/json" -d "{\"value\":\"hello\"}" %URL%/demo
curl.exe -i %URL%/demo
curl.exe -i -X DELETE %URL%/demo
curl.exe -i %URL%/demo
python kv_bench.py set get --keys 300 --concurrency 3
```

The four HTTP responses should be 200, 200, 200, and 404. The first GET returns `hello`. The benchmark should complete 600 operations with zero errors and zero mismatches.

To check persistence, press Ctrl+C in the server window and run `python kv_store.py` again in that same window. In the client window, run:

```cmd
python kv_bench.py get --keys 300 --concurrency 3
```

All 300 values should be readable. Stop the server with Ctrl+C before moving to Docker.

## Run one store in Docker

In the project CMD window, run:

```cmd
docker build -t kv-store .
set "KV_CONTAINER=kv-server-%RANDOM%"
docker run -d --name "%KV_CONTAINER%" -p 127.0.0.1:8080:8080 -v "%KV_CONTAINER%-data:/data" kv-store
docker ps --filter "name=%KV_CONTAINER%"
```

Once the container is up, write and read the benchmark keys. Then start a replacement using the same volume.

```cmd
python kv_bench.py set get --keys 300 --concurrency 3
docker stop "%KV_CONTAINER%"
docker run -d --name "%KV_CONTAINER%-restart" -p 127.0.0.1:8080:8080 -v "%KV_CONTAINER%-data:/data" kv-store
```

Once the replacement is up, run only GET. It should read all 300 values.

```cmd
python kv_bench.py get --keys 300 --concurrency 3
docker stop "%KV_CONTAINER%-restart"
```

## Verify changes to cluster membership

Run the commands in the same CMD window. The gateway starts with only `kv1` active, even though Compose starts all three storage containers.

```cmd
set "KV_CLUSTER=kv-cluster-%RANDOM%"
for /f %i in ('python -c "import secrets; print(secrets.token_hex(24))"') do @set "KV_MEMBERSHIP_TOKEN=%i"
set "INITIAL_BACKENDS=http://kv1:8080"
docker compose -p "%KV_CLUSTER%" up --build -d --wait
python verify_membership.py
```

Look for four transitions and a final `PASS`. The verifier checks the original values, an update, and a deletion as nodes leave and rejoin. Keep the token private.

```cmd
docker compose -p "%KV_CLUSTER%" down
set "KV_MEMBERSHIP_TOKEN="
set "INITIAL_BACKENDS="
```

## Reproduce the three node leaderboard run

The professor allows direct requests to the storage nodes and scores the best trial. The commands below reproduce the submitted Docker setup. Run them with port 8080 free.

```cmd
set "COMPOSE_PROJECT_NAME=kv-benchmark-%RANDOM%"
docker compose up --build -d --wait
python run_benchmarks.py --nodes 3 --keys 12000 --concurrency 32 --runs 5 --uvloop --client protocol --out results\local\three-node.csv
docker compose down
set "COMPOSE_PROJECT_NAME="
```

Each trial writes 12,000 keys and reads them back. Compare the combined throughput across the five trials and report the mean latency and error rate from the fastest trial. The fastest trial of the optimized node reached **122,159.4 ops/s** at **0.260 ms** mean latency with **0.00%** errors.

## Reproduce the scaling charts

Start a fresh Compose project for the scaling run. This command uses the same benchmark settings while varying the number of active storage nodes.

```cmd
set "COMPOSE_PROJECT_NAME=kv-scaling-%RANDOM%"
docker compose up --build -d --wait
python run_benchmarks.py --nodes 1 2 3 --keys 12000 --concurrency 32 --runs 5 --uvloop --client protocol --out results\local\scaling.csv
python plot_results.py results\local\scaling.csv
docker compose down
set "COMPOSE_PROJECT_NAME="
```

Both reproduction commands write under `results\local` to preserve the submitted evidence. Choose a new output filename for each repeat. The plotter saves both charts next to the scaling CSV. The terminal reports median combined throughput, while the charts average the five SET and GET trial results separately.

## Scaling results

Across five trials, median combined throughput rose from **47,163.4 ops/s** with one active node to **120,457.8 ops/s** with three. Median trial mean latency fell from **0.676 ms** to **0.264 ms**.

These numbers were measured on an Apple Silicon Mac running Docker Desktop, which runs the containers as Linux on ARM. Other machines will give different numbers. The charts, `results/results.csv` and `results/three-node.csv` all come from the optimized node, run with the `protocol` client. The node writes its log in batches and waits 5 ms between batches (`KV_LOG_DELAY`), so after a sudden crash its log can miss the last few milliseconds of lines.

### Throughput

![SET and GET throughput for one, two, and three active nodes](results/throughput.png)

### Latency

![Mean and p99 latency for SET and GET across one, two, and three active nodes](results/latency.png)

## Reports and evidence

| Report | What it covers |
| --- | --- |
| [Assignment 1](reports/Assignment1.md) | Standalone API, concurrency, and restart |
| [Assignment 2](reports/Assignment2.md) | One Docker container and volume persistence |
| [Assignment 3](reports/Assignment3.md) | Membership changes and scaling |
| [Assignment 4](reports/Assignment4.md) | Three node leaderboard trials |

Results are in the [scaling CSV](results/results.csv), [throughput chart](results/throughput.png), [latency chart](results/latency.png), and [leaderboard CSV](results/three-node.csv). See [MANIFEST.md](MANIFEST.md) for the full file list.
