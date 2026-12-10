# Assignment 4, three node performance

## Cluster setup

The cluster runs in Docker Compose as three storage nodes (`kv1`, `kv2` and `kv3`) and a router container that also hosts the benchmark client. Each node is a separate key value store, and each one owns a share of the keys. The client hashes every key with a consistent hash ring built from the three node addresses and sends the request straight to the node that owns the key. By default Compose starts the nodes with the hand-written HTTP server (`KV_SERVER=fast`) and with operation logging off (`KV_ENABLE_LOGS=0`), so a plain `docker compose up` gives the configuration we measured.

## Benchmark adaptation

The script `kv_bench.py` is the provided benchmark adapted for the cluster. Each trial sends 12,000 SET requests (HTTP POST) and then 12,000 GET requests for the same keys, each one directly to the node that owns the key, and it checks every GET reply against the stored value. The runner `run_benchmarks.py` repeats the trials, runs the client inside the router container, checks that all three nodes received requests, and writes a CSV file. To raise throughput, the client sends pre-built HTTP requests (`--client protocol`) and splits the work across several processes (`--processes`). Every request is still a single GET or POST for one key, and nothing is batched.

## Metrics and results

Throughput is the number of successful requests divided by the time the SET and GET phases took. Mean latency is the average time from sending a request to receiving the full reply. The error rate is the percentage of requests that failed or returned a wrong value. The table shows the five trials of the submitted run, which used 5 client processes and 64 concurrent requests, meaning 64 requests are sent and waiting for a reply at the same time.

| Trial | Throughput (ops/s) | Mean latency (ms) | Error rate |
| ---: | ---: | ---: | ---: |
| 1 | 268,595.6 | 0.221 | 0.00% |
| 2 | 330,330.7 | 0.172 | 0.00% |
| 3 | 290,322.4 | 0.204 | 0.00% |
| 4 | 316,614.0 | 0.184 | 0.00% |
| **5** | **337,052.0** | **0.172** | **0.00%** |

Trial 5 is the leaderboard result, and the median throughput was 316,614.0 ops/s. All 120,000 requests completed with zero wrong values, and the raw numbers are in [results/three-node.csv](../results/three-node.csv). We ran the trials on an Apple Silicon Mac with Docker Desktop, so other machines will give different numbers, and results on one machine vary by 5% to 15% between runs. In this run the slowest trial was about 20% below the fastest.

## How to run it

You need Docker with Docker Compose and Python 3, and port 8080 must be free. On Windows, run the following in Command Prompt.

```cmd
set "COMPOSE_PROJECT_NAME=kv-benchmark-%RANDOM%"
docker compose up --build -d --wait
python run_benchmarks.py --nodes 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results\local\three-node.csv
docker compose down
set "COMPOSE_PROJECT_NAME="
```

On Linux and macOS, run the following in a terminal.

```bash
export COMPOSE_PROJECT_NAME=kv-benchmark-$RANDOM
docker compose up --build -d --wait
python3 run_benchmarks.py --nodes 3 --keys 12000 --concurrency 64 --runs 5 --uvloop --client protocol --processes 5 --out results/local/three-node.csv
docker compose down
unset COMPOSE_PROJECT_NAME
```

If the output file already exists, the runner writes to a new file with the time in its name and prints that name, so earlier results are never overwritten.

## Notes

We chose 5 processes and 64 concurrent requests by testing 2 to 8 processes with 24 to 96 concurrent requests, and the results are in [results/grid.csv](../results/grid.csv) and [results/grid-confirm.csv](../results/grid-confirm.csv). Operation logging is off during the benchmark, and `KV_ENABLE_LOGS=1` turns it back on. Membership stays fixed during each trial, and membership changes need the aiohttp server (`KV_SERVER=aiohttp`), because the hand-written server has no data migration endpoint.
