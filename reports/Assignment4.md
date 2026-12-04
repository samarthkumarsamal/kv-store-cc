# Assignment 4 · Three Node Performance

## Design Decisions and Justification

The benchmark client uses consistent hashing to send each key directly to its storage node. The client runs inside the Docker network and reuses HTTP connections. The protocol client uses uvloop with eight concurrent requests. This setup measures how the storage nodes serve a fixed workload.

## Implementation Challenges

Throughput varied between trials, so I ran the same workload five times and used the median as the summary. Each trial wrote 12,000 keys and read them back. The runner checked that the expected nodes received requests and that every read returned its expected value.

## Windows CMD Demo

Run these commands from the repository root with Docker Desktop running and the Python environment active. Use a new CSV filename for a repeat run.

```cmd
docker compose up --build -d --wait
python run_benchmarks.py --nodes 3 --keys 12000 --concurrency 8 --runs 5 --uvloop --client protocol --out results\three-node.csv
docker compose down
```

## Verification Results

| Trial | Combined ops/s | Mean latency (ms) |
| ---: | ---: | ---: |
| 1 | 32,999.1 | 0.241 |
| 2 | 37,408.1 | 0.213 |
| 3 | 35,381.9 | 0.225 |
| 4 | 37,550.0 | 0.212 |
| 5 | 36,396.8 | 0.219 |
| Median | 36,396.8 | 0.219 |

All 120,000 operations completed without errors or mismatches. For each trial, combined throughput divides the total successful SET and GET requests by their combined elapsed time. [Raw benchmark CSV](../results/three-node.csv)

## Assumptions

The workload uses equal numbers of SET and GET requests in separate phases. Membership stays fixed throughout each trial. The benchmark measures direct storage access under the reported Docker setup.

## Future Improvements

I would include more trials and measure performance through the gateway alongside direct storage access. A concurrent mix of reads and writes would show how the system performs under a workload with both operations active.
