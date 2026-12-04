# Assignment 1 · Standalone Key Value Store

The store provides an HTTP interface for writing, reading, and deleting values. It was tested on Windows with Python 3.13.

## Design Decisions and Justification

A single aiohttp process serves PUT, GET, and DELETE. It stores values in a dictionary for direct access by key. JSON supports both simple and structured values through the same interface. Periodic snapshots preserve data while keeping disk writes outside the normal request path.

## Implementation Challenges

**Concurrent requests.** Each dictionary mutation completes before the event loop can switch to another request.

**Snapshot integrity.** The server writes a temporary snapshot before replacing the active file, so an interrupted write cannot leave the active file partially written.

## Windows CMD Demo

**Window 1 · Start the server**

Run these commands from the repository root. If `venv` already exists, skip the first command. Leave the server running.

```cmd
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
python kv_store.py
```

**Window 2 · Verify the API**

Run each request in order.

```cmd
set "URL=http://127.0.0.1:8080"
curl.exe -i -X PUT -H "Content-Type: application/json" -d "{\"value\":\"hello\"}" %URL%/demo
curl.exe -i %URL%/demo
curl.exe -i -X DELETE %URL%/demo
curl.exe -i %URL%/demo
```

PUT, GET, and DELETE should each return HTTP 200. The first GET returns `hello`. The GET after deletion returns HTTP 404.

## Verification Results

The API returned HTTP 200 for PUT, GET, and DELETE, followed by HTTP 404 for a read of the deleted key. The benchmark completed 600 requests without errors or mismatches. All eight concurrent writes succeeded, and exactly one of eight concurrent deletes succeeded. After a graceful restart, all 300 benchmark reads returned the expected values.

## Assumptions

One server process owns the dictionary, and the dataset fits in memory. Keys are nonempty URL path segments, values are valid JSON, and the snapshot directory is writable. An abrupt stop can lose changes made since the last completed snapshot.

## Future Improvements

An append only log could recover writes made between snapshots. Key expiration or a configurable memory limit would help control memory use as the dataset grows.
