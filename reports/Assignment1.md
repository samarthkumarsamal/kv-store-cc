# Assignment 1 · Standalone Key Value Store

## Design

I used one aiohttp process and a Python dictionary. The dictionary gives the server direct access to each key, and the HTTP interface accepts JSON values through PUT, GET, and DELETE. Periodic snapshots let the store recover data after a restart without writing a snapshot for every request.

## Implementation Challenges

Each dictionary mutation completes without yielding to the event loop. This matters when two requests target the same key. To avoid leaving a partial snapshot, the server writes to a temporary file and then replaces the active snapshot.

## Demo and Results

Follow the [standalone commands](../README.md#run-the-standalone-store) to start the server and test the API. PUT, GET, and DELETE each returned HTTP 200. The final GET returned HTTP 404 because the key had been deleted.

On Windows with Python 3.13, the benchmark completed **600 of 600 operations** at **11,272.6 ops/s** with **0.263 ms** mean latency. After a graceful restart, all **300 values** were readable at **11,025.7 ops/s** with **0.268 ms** mean latency. Both runs had zero errors and zero value mismatches.

In a separate concurrency check, eight PUT requests to one key succeeded. Exactly one of eight DELETE requests succeeded, and the final GET returned HTTP 404.

## Assumptions and Future Work

The data fits in memory, one process owns it, and the data directory is writable. A sudden stop can lose writes made since the last snapshot. A write log could recover those changes, and key expiration could help limit memory use.
