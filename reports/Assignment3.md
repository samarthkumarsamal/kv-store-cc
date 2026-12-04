# Assignment 3 · Distributed Key Value Store

## Design Decisions and Justification

Docker Compose runs one gateway and three storage nodes. Clients use one gateway address while consistent hashing assigns each key to a storage node. When membership changes, the gateway copies keys whose owners change before switching to the new routing table. This limits migration to the affected keys.

## Implementation Challenges

A write during migration could change a value after it was copied. The gateway waits for active writes to finish and asks new writers to retry while migration runs. Reads continue through the previous routing table until the new membership is ready. The migration also clears stale copies that could otherwise bring a deleted key back when a node rejoins.

## Windows CMD Demo

From the project folder, run the following in Windows CMD with Docker Desktop running and port 8080 available. Use a fresh Compose project name for a repeat test.

```cmd
for /f %i in ('python -c "import secrets; print(secrets.token_hex(24))"') do @set "KV_MEMBERSHIP_TOKEN=%i"
set "INITIAL_BACKENDS=http://kv1:8080"
docker compose -p kv-cluster up --build -d --wait
python verify_membership.py
docker compose -p kv-cluster down
set "KV_MEMBERSHIP_TOKEN="
set "INITIAL_BACKENDS="
```

## Membership Results

The test started with 300 keys on one active member. The transitions to two, three, two, and three active members moved 144, 98, 98, and 97 keys, respectively. The verifier checked 300 values after each of the first three transitions and 299 after the final transition because one key had been deliberately deleted. The updated value remained correct, and the deleted key remained absent.

## Performance by Active Node Count

After stopping the membership test stack, I ran `python verify_results.py`. The client sent requests directly to the assigned storage nodes. Each configuration ran five trials with 12,000 SET requests and 12,000 GET requests per trial, eight concurrent requests, and uvloop. All 360,000 requests succeeded with zero errors and zero value mismatches.

| Active nodes | SET ops/s | GET ops/s | SET mean ms | GET mean ms | SET p99 ms | GET p99 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19,632 | 23,291 | 0.406 | 0.343 | 1.480 | 1.306 |
| 2 | 29,385 | 33,212 | 0.271 | 0.240 | 0.767 | 0.697 |
| 3 | 33,699 | 35,638 | 0.236 | 0.224 | 0.631 | 0.573 |

The table averages the five trial measurements for each operation. The p99 columns average the individual trial percentiles. From one to three nodes, SET throughput rose 71.7% and GET throughput rose 53.0%. Both mean and p99 latency fell.

[Raw CSV](../results/results.csv) · [Throughput chart](../results/throughput.png) · [Latency chart](../results/latency.png)

## Assumptions

Membership changes are planned, and the old storage nodes remain reachable during migration. The gateway receives client writes during the membership test. The performance runs use fixed membership and measure direct storage access under the stated workload.

## Future Improvements

Replication could preserve access after an unexpected node failure. Tests that interrupt migration could measure recovery behavior and verify that the gateway continues serving the previous membership.
