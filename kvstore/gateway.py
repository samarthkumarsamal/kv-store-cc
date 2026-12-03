import argparse
import asyncio
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout, TCPConnector, web
from yarl import URL

from .http_support import (
    add_network_args,
    authorized,
    error,
    read_body,
    request_key,
    run,
    serve,
)
from .ring import Ring


class Gateway:
    def __init__(self, ring, session, state_file, token):
        self.ring = ring
        self.session = session
        self.state_file = state_file
        self.token = token
        self.ready = asyncio.Event()
        self.ready.set()
        self.pending = 0
        self.backend_url = lru_cache(maxsize=1024)(self.make_backend_url)

    def make_backend_url(self, key, raw_path):
        return URL(self.ring.owner(key) + raw_path, encoded=True)

    def save_ring(self, ring):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.state_file.with_suffix(".tmp")
        temp.write_text(json.dumps(ring.members), encoding="utf-8")

        # Replace the saved membership only after the full file is written.
        temp.replace(self.state_file)

    async def backend_request(self, method, address, body=None):
        headers = {"Authorization": f"Bearer {self.token}"}
        async with self.session.request(
            method,
            URL(address, encoded=True),
            data=body,
            headers=headers,
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            return await response.json()

    async def migrate(self, new_ring):
        snapshots = {}
        for node in sorted(set(self.ring.members) | set(new_ring.members)):
            snapshots[node] = await self.backend_request("GET", node + "/__snapshot")

        # Read each key from its current owner. Other stores can hold old copies.
        values = {}
        for node in self.ring.members:
            for key, value in snapshots[node]:
                if self.ring.owner(key) == node:
                    values[key] = value

        # Remove stale copies that could bring back a previously deleted key.
        for node in new_ring.members:
            for key, _ in snapshots[node]:
                if (
                    new_ring.owner(key) == node
                    and self.ring.owner(key) != node
                    and key not in values
                ):
                    await self.backend_request(
                        "DELETE", node + "/" + quote(key, safe="")
                    )

        moved = 0
        for key, value in values.items():
            destination = new_ring.owner(key)
            if destination != self.ring.owner(key):
                body = json.dumps({"value": value}, separators=(",", ":")).encode("utf-8")
                await self.backend_request(
                    "PUT", destination + "/" + quote(key, safe=""), body
                )
                moved += 1

        # Switch routing only after the transfers and state-file write succeed.
        self.save_ring(new_ring)
        self.ring = new_ring
        self.backend_url.cache_clear()
        return moved

    async def membership(self, request):
        if not authorized(request, self.token):
            return error("Membership access denied", 403)
        if request.method == "GET":
            return web.json_response({"members": self.ring.members})
        if request.method != "PUT":
            return error("Use GET or PUT", 405)

        try:
            new_ring = Ring(json.loads(await read_body(request)))
        except web.HTTPRequestEntityTooLarge:
            return error("Request body exceeds 1 MiB", 413)
        except (ValueError, RecursionError) as exc:
            return error(str(exc), 400)

        if not self.ready.is_set():
            return error("Membership change already in progress", 409)

        self.ready.clear()
        try:
            # Let current requests finish before taking snapshots.
            while self.pending:
                await asyncio.sleep(0.005)

            moved = await self.migrate(new_ring)
            return web.json_response({"members": self.ring.members, "moved": moved})
        except (ClientError, TimeoutError, OSError, ValueError):
            logging.exception("Membership change failed")
            return error("Membership change failed", 502)
        finally:
            self.ready.set()

    async def handle(self, request):
        if request.raw_path == "/__members":
            return await self.membership(request)

        key = request_key(request)
        if key is None:
            return error("Expected one valid key in the URL", 400)
        if request.method not in ("GET", "PUT", "POST", "DELETE"):
            return web.json_response(
                {"error": "Method not allowed"},
                status=405,
                headers={"Allow": "GET, PUT, POST, DELETE"},
            )

        # Requests that arrive during migration wait for the active ring.
        while not self.ready.is_set():
            await self.ready.wait()

        self.pending += 1
        try:
            body = None
            if request.method in ("PUT", "POST"):
                body = await read_body(request)

            address = self.backend_url(key, request.raw_path)
            async with self.session.request(
                request.method, address, data=body, allow_redirects=False
            ) as reply:
                return web.Response(
                    body=await reply.read(),
                    status=reply.status,
                    content_type=reply.content_type,
                )
        except web.HTTPRequestEntityTooLarge:
            return error("Request body exceeds 1 MiB", 413)
        except (ClientError, TimeoutError, OSError):
            return error("Backend unavailable", 502)
        finally:
            self.pending -= 1


async def main(args):
    state_file = Path(args.state)
    if state_file.exists():
        members = json.loads(state_file.read_text(encoding="utf-8"))
    else:
        members = args.nodes

    ring = Ring(members)

    # Reuse connections to the stores instead of opening one per request.
    connector = TCPConnector(keepalive_timeout=25)
    timeout = ClientTimeout(total=10)

    async with ClientSession(connector=connector, timeout=timeout) as session:
        gateway = Gateway(ring, session, state_file, os.environ.get("KV_ADMIN_TOKEN"))
        if not state_file.exists():
            gateway.save_ring(ring)
        await serve(gateway.handle, args.host, args.port)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_network_args(parser)
    parser.add_argument("--state", default="data/members.json")
    parser.add_argument("nodes", nargs="*")
    run(main(parser.parse_args()))
