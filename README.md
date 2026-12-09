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

Run the commands in the same CMD window. The gateway starts with only `kv1` active, even though Compose starts all three storage containers. Membership changes need the aiohttp storage server, because the hand-written server used for the benchmark does not implement the data migration endpoint, so the commands below select the aiohttp server with `KV_SERVER=aiohttp`.

```cmd
set "KV_CLUSTER=kv-cluster-%RANDOM%"
set "KV_SERVER=aiohttp"
for /f %i in ('python -c "import secrets; print(secrets.token_hex(24))"') do @set "KV_MEMBERSHIP_TOKEN=%i"
set "INITIAL_BACKENDS=http://kv1:8080"
docker compose -p "%KV_CLUSTER%" up --build -d --wait
python verify_membership.py
```

Look for four transitions and a final `PASS`. The verifier checks the original values, an update, and a deletion as nodes leave and rejoin. Keep the token private.

```cmd
docker compose -p "%KV_CLUSTER%" down
set "KV_MEMBERSHIP_TOKEN="
set "KV_SERVER="
set "INITIAL_BACKENDS="
```

## Reproduce the three node leaderboard run

The professor allows direct requests to the storage nodes and scores the best trial. Docker Compose starts the hand-written HTTP server by default (`KV_SERVER=fast`) with operation logging off (`KV_ENABLE_LOGS=0`). The benchmark runs the client in five processes (`--processes 5`) that together keep 64 requests in flight (`--concurrency 64`), which means 64 requests have been sent and are still waiting for a reply, and `run_benchmarks.py` uses the same values by default. Run the commands with port 8080 free.

```cmd
set "COMPOSE_PROJECT_NAME=kv-benchmark-%RANDOM%"
docker compose up --build -d --wait
python run_benchmarks.py --nodes 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results\local\three-node.csv
docker compose down
set "COMPOSE_PROJECT_NAME="
```

Each trial writes 12,000 keys and reads them back. Compare the combined throughput across the five trials and report the mean latency and error rate from the fastest trial. The fastest trial reached 337,052.0 operations per second (ops/s) at a mean latency of 0.172 ms with 0.00% errors. The median trial reached 316,614.0 ops/s at 0.184 ms, and the trials ranged from 268,596 to 337,052 ops/s.

## Reproduce the scaling charts

Start a fresh Compose project for the scaling run. The command below uses the same benchmark settings while varying the number of active storage nodes.

```cmd
set "COMPOSE_PROJECT_NAME=kv-scaling-%RANDOM%"
docker compose up --build -d --wait
python run_benchmarks.py --nodes 1 2 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results\local\scaling.csv
python plot_results.py results\local\scaling.csv
docker compose down
set "COMPOSE_PROJECT_NAME="
```

Both reproduction commands write under `results\local` to preserve the submitted evidence. Choose a new output filename for each repeat. The plotter saves both charts next to the scaling CSV. The terminal reports median combined throughput, while the charts average the five SET and GET trial results separately.

## Linux and macOS commands

The commands above use Windows Command Prompt syntax. On Linux and macOS the same steps work in a bash or zsh terminal, with `export` in place of `set`, `$RANDOM` in place of `%RANDOM%`, forward slashes in paths, and `python3` in place of `python`. Install the Python packages once with `python3 -m venv venv`, then `source venv/bin/activate`, then `python3 -m pip install -r requirements.txt`. The scaling charts also need matplotlib, so run `python3 -m pip install matplotlib==3.10.8` before `plot_results.py` on Linux.

The leaderboard run is the following.

```bash
export COMPOSE_PROJECT_NAME=kv-benchmark-$RANDOM
docker compose up --build -d --wait
python3 run_benchmarks.py --nodes 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results/local/three-node.csv
docker compose down
unset COMPOSE_PROJECT_NAME
```

The scaling run and charts are the following.

```bash
export COMPOSE_PROJECT_NAME=kv-scaling-$RANDOM
docker compose up --build -d --wait
python3 run_benchmarks.py --nodes 1 2 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results/local/scaling.csv
python3 plot_results.py results/local/scaling.csv
docker compose down
unset COMPOSE_PROJECT_NAME
```

The membership check is the following. It selects the aiohttp storage server for the same reason as the Windows steps.

```bash
export KV_CLUSTER=kv-cluster-$RANDOM
export KV_SERVER=aiohttp
export KV_MEMBERSHIP_TOKEN=$(python3 -c "import secrets; print(secrets.token_hex(24))")
export INITIAL_BACKENDS=http://kv1:8080
docker compose -p "$KV_CLUSTER" up --build -d --wait
python3 verify_membership.py
docker compose -p "$KV_CLUSTER" down
unset KV_MEMBERSHIP_TOKEN KV_SERVER INITIAL_BACKENDS
```

## Scaling results

Across five trials, the median combined throughput rose from 132,815.6 ops/s with one active node to 273,304.3 ops/s with two nodes and 347,680.8 ops/s with three nodes, and the median trial mean latency fell from 0.456 ms to 0.216 ms and then 0.166 ms. The three node median in this run is higher than in the separate three node run above, which is within the normal variation between runs on one machine.

We measured the numbers on an Apple Silicon Mac running Docker Desktop, which runs the containers as Linux on ARM. Other machines will give different numbers. The charts, `results/results.csv` and `results/three-node.csv` all come from the hand-written HTTP server with operation logging turned off, run with the `protocol` client in five processes. With logging on (`KV_ENABLE_LOGS=1`, off by default in Compose) the node writes its log in batches and waits 5 ms between batches (`KV_LOG_DELAY`), so after a sudden crash its log can miss the last few milliseconds of lines.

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

## Other client settings we tried

Two client settings change the benchmark results. The first is the number of client processes, and the second is the number of requests in flight, which means the requests the client has sent that are still waiting for a reply. We tested every combination of 2, 3, 4, 5, 6 and 8 processes with 24, 32, 48, 64 and 96 requests in flight on the three node cluster, using the hand-written server with logging off and 3 trials for each combination. The file `results/grid.csv` has all 30 results, and `results/grid-confirm.csv` has the six highest settings repeated with 10 trials each. The leaderboard command above uses 5 processes and 64 requests in flight, because that setting had the highest median throughput.

The table below shows the three best settings by median throughput. The p99 column is the latency that 99% of requests stayed under, so it shows how slow the slowest requests were.

| Processes | Requests in flight | Median ops/s | Slowest trial | Fastest trial | Mean latency | Worst p99 latency |
|---|---|---|---|---|---|---|
| 5 | 64 | 334,110 | 261,215 | 351,546 | 0.173 ms | 6.03 ms |
| 5 | 96 | 331,488 | 306,221 | 343,024 | 0.250 ms | 3.31 ms |
| 5 | 48 | 327,310 | 318,034 | 338,178 | 0.133 ms | 0.88 ms |

The original setting of 3 processes and 32 requests in flight measured 292,420 ops/s at 0.101 ms in the 3 trial sweep. The setting with 5 processes and 48 requests in flight gives up about 2% of the throughput for about 23% lower latency, and you can use it by changing `--concurrency` to 48 in the command.

The three settings are within about 2% of each other, which is smaller than the 5% to 10% variation between runs, so their order could change on another run. More requests in flight raise the throughput only until the nodes are always busy, and after that they only add latency. The best values depend on how many CPU cores are free, so the sweep should be repeated on a different machine before relying on these numbers there. Every request in these runs is a single GET or PUT for one key.
