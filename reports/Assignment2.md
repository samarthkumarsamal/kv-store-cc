# Assignment 2 · Running the Key Value Store in Docker

## Design

The Docker image uses Python 3.12 on Alpine and installs the dependencies from `requirements.txt`. The container listens on port 8080, which is published on the Windows loopback address. The store saves snapshots in a named volume mounted at `/data`, so a new container can load data written by the previous one.

## Implementation Challenges

I checked the published port with `docker ps` and sent requests from Windows to confirm the store was responding. For the persistence test, I stopped the first container and started a replacement with the same volume. I ran only GET against the replacement so the test could detect missing data.

## Demo and Results

Use the [single container commands](../README.md#run-one-store-in-docker) to reproduce both checks.

| Test | Successful operations | Throughput | Mean latency |
| --- | ---: | ---: | ---: |
| Initial SET and GET | 600 of 600 | 5,771.0 ops/s | 0.516 ms |
| GET after container replacement | 300 of 300 | 5,194.9 ops/s | 0.572 ms |

Both runs reported zero errors and zero value mismatches. The replacement read all 300 values from the original volume.

## Assumptions and Future Work

The test uses a graceful stop and reuses the same named volume. An HTTP health check would make container readiness easier to verify. A separate test could measure how much data survives an abrupt stop.
