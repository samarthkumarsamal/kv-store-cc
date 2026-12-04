# Distributed Key Value Store

Store a JSON value under a key, retrieve it later, or delete it over HTTP. The same storage server runs on its own or as one of three nodes behind a gateway. The gateway uses consistent hashing to choose a node for each key and moves affected data when membership changes.

## 1. Set up Windows Command Prompt

Install Python 3.13 and Docker Desktop. Use **Command Prompt (CMD)** for the commands below. Open it in the folder containing `kv_store.py` and `Dockerfile`.

```cmd
python -m venv venv

venv\Scripts\activate

python -m pip install -r requirements.txt
```

Create the environment once. In each new CMD window, open the same project folder and run `venv\Scripts\activate`. It is expected that pip skips uvloop on Windows. The Linux image installs it for the Docker benchmarks.

## 2. Run the store on Windows

In the first CMD window, start the server with an empty temporary data folder.

```cmd
set "HOST=127.0.0.1"

set "PORT=8080"

set "DATA_DIR=%TEMP%\kvstore_%RANDOM%_%RANDOM%"

python kv_store.py
```

Leave that window open. Open a second CMD window in the project folder, activate the environment, and try the API.

```cmd
venv\Scripts\activate

set "URL=http://127.0.0.1:8080"

curl.exe -i -X PUT -H "Content-Type: application/json" -d "{\"value\":\"hello\"}" %URL%/demo

curl.exe -i %URL%/demo

curl.exe -i -X DELETE %URL%/demo

curl.exe -i %URL%/demo
```

| Request | Expected result |
| --- | --- |
| PUT | HTTP 200. The store saves `hello` under `demo`. |
| First GET | HTTP 200 with `{"value": "hello"}`. |
| DELETE | HTTP 200. The store removes `demo`. |
| Final GET | HTTP 404 because `demo` is absent. |

In the client window, run `python kv_bench.py set get --keys 300 --concurrency 3`. A successful run reports 600 successful operations, zero errors, and zero mismatches. To check persistence, press Ctrl+C in the server window and start `python kv_store.py` again in that same window. In the client window, run `python kv_bench.py get --keys 300 --concurrency 3`. All 300 values should be readable.

## 3. Run one store in Docker

Stop the Windows server with Ctrl+C so Docker can publish port 8080. Start Docker Desktop in Linux container mode. Run these commands from the project folder.

```cmd
docker build -t kv-store .

docker run -d --name kv-server -p 127.0.0.1:8080:8080 -v kv-data:/data kv-store

docker ps --filter name=kv-server
```

Once the container is running, use the same curl commands or the same baseline benchmark from step 2. To check the Docker volume, run the SET and GET benchmark before replacing the container, then run only GET against the replacement.

```cmd
docker stop kv-server

docker run -d --name kv-server-restart -p 127.0.0.1:8080:8080 -v kv-data:/data kv-store

python kv_bench.py get --keys 300 --concurrency 3

docker stop kv-server-restart
```

The replacement should read all 300 values from `kv-data`. If a container name is already taken, use a fresh name and use that name consistently in the remaining commands.

## 4. Verify live membership changes

With port 8080 free, run these commands in the **same CMD window**. Compose starts the three storage containers and the gateway. Only the first storage node is initially active in the gateway's routing table.

```cmd
for /f %i in ('python -c "import secrets; print(secrets.token_hex(24))"') do @set "KV_MEMBERSHIP_TOKEN=%i"
set "INITIAL_BACKENDS=http://kv1:8080"

docker compose -p kv-cluster up --build -d --wait

python verify_membership.py
```

Look for four transition lines and a final `PASS`. The active count changes from one to two, then to three, back to two, and finally to three. The verifier checks stored values, an update, and a deletion. Use a fresh project name for each repeat because membership is stored in a Docker volume. Keep the token out of repository files and shared logs.

```cmd
docker compose -p kv-cluster down

set "KV_MEMBERSHIP_TOKEN="

set "INITIAL_BACKENDS="
```

Compose removes the containers and network and keeps the named volumes.

## 5. Reproduce the performance tests

Start the benchmark stack after the membership stack is down. These commands write to `results\local` so the submitted CSVs and charts stay available. Run them with no custom `BACKENDS` or `COMPOSE_PROJECT_NAME` set in this CMD session.

```cmd
docker compose up --build -d --wait
python run_benchmarks.py --nodes 1 2 3 --keys 12000 --concurrency 8 --runs 5 --uvloop --client protocol --out results\local\scaling.csv

python plot_results.py 

results\local\scaling.csv

docker compose down
```

The client runs inside the Compose network and connects directly to each key's storage node. The scaling test runs five trials per node count, with 12,000 SET and 12,000 GET requests per trial. The CSV has 30 data rows and the plots appear alongside it. Use a new output directory or filename on repeat runs. The benchmark refuses to overwrite a CSV.

To run only the three node test on its own, start Compose again and use:

```cmd
docker compose up --build -d --wait
python run_benchmarks.py --nodes 3 --keys 12000 --concurrency 8 --runs 5 --uvloop --client protocol --out results\local\three-node.csv

docker compose down
```

This produces 10 data rows. The scaling plotter expects data for all three node counts. `verify_results.py` also automates the full scaling run on a fresh Compose project. It writes to `results\results.csv` and requires that path to be free, so use the commands above when running from a submission copy that already contains the evidence.

## Read the results

| File | What to look for |
| --- | --- |
| [Scaling data](results/results.csv) | One row per SET or GET phase for each trial and active node count. |
| [Throughput chart](results/throughput.png) | Mean SET and GET rates across the five trials. |
| [Latency chart](results/latency.png) | Mean trial average latency and mean trial p99 latency, in milliseconds. |
| [Three node data](results/three-node.csv) | Five separate three node trials. The submitted run reached 36,396.8 ops/s median combined throughput and 0.219 ms median trial mean latency. |

The terminal combines SET and GET for each trial, then reports the median trial rate. The charts keep those phases separate and average their trial rates. Timing varies with the machine and Docker load.

## Find the implementation and reports

| File | Role |
| --- | --- |
| `kv_store.py` | Handles requests, logs operations, and saves and restores snapshots. |
| `router.py` | Routes keys to storage nodes and coordinates membership changes. |
| `Dockerfile` and `docker-compose.yml` | Build the image and define the gateway, nodes, and volumes. |
| `kv_bench.py` | Sends requests and checks their results. |
| `verify_membership.py` | Tests adds, removals, and data migration. |
| `run_benchmarks.py`, `verify_results.py`, `plot_results.py` | Run performance tests and generate charts. |

Reports are available for [Assignment 1](reports/Assignment1.md), [Assignment 2](reports/Assignment2.md), [Assignment 3](reports/Assignment3.md), and [Assignment 4](reports/Assignment4.md). Each node stores its own keys in memory and saves snapshots to disk. A sudden stop can lose changes since the last snapshot. The cluster uses one owner per key, so that owner's data is unavailable while it is down unless a planned migration has already moved it.
