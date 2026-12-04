# Assignment 2 · Running the Key Value Store in Docker

## Design Decisions and Justification

The Docker image uses Python 3.12 on Alpine and installs the dependencies listed in `requirements.txt`. The container starts `kv_store.py` and listens on port 8080. Publishing the port on the Windows loopback address allows the benchmark client to reach the store locally. A named volume mounted at `/data` holds the snapshots so a replacement container can load them.

## Implementation Challenges

A running container does not prove that the store responds to requests. The startup logs were initially empty, so I checked the container status and sent actual requests from Windows. To test persistence, I stopped the first container, started a replacement with the same volume, and ran only GET requests to check the values written earlier.

## Windows CMD Demo

Run these commands from the project root with Docker Desktop running, port 8080 available, and the project virtual environment active.

```cmd
docker build -t kv-store .
docker run -d --name kv-server -p 127.0.0.1:8080:8080 -v kv-data:/data kv-store
python kv_bench.py set get --keys 300 --concurrency 3

docker stop kv-server
docker run -d --name kv-server-restart -p 127.0.0.1:8080:8080 -v kv-data:/data kv-store
python kv_bench.py get --keys 300 --concurrency 3
```

## Verification Results

The first container completed 600 of 600 operations at 5,589.8 operations per second and a mean latency of 0.532 ms. The replacement container returned the expected values for all 300 keys at 5,345.2 operations per second and a mean latency of 0.555 ms. Both runs had zero errors and zero value mismatches.

## Assumptions

The replacement uses the same image and volume. The first container stops gracefully so the store can finish saving its snapshot.

## Future Improvements

An HTTP health check would let Docker report when the store is ready. A separate recovery test could measure how many writes survive an abrupt stop.
