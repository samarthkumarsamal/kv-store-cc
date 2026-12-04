"""Verify that gateway data survives adding, removing, and re-adding shards."""

import argparse
import os
from uuid import uuid4

import requests
from uhashring import HashRing


def verify(gateway, backends, token, keys):
    gateway = gateway.rstrip("/")
    admin = gateway + "/_admin/membership"
    prefix = f"membership-{uuid4().hex}-"
    values = {f"{prefix}{i}": {"index": i} for i in range(keys)}
    with requests.Session() as client:
        client.trust_env = False

        def call(method, url, expected=200, **kwargs):
            response = client.request(method, url, timeout=(2, 120), **kwargs)
            if response.status_code != expected:
                raise RuntimeError(f"{method} {url}: HTTP {response.status_code}: {response.text}")
            return response

        headers = {"X-Membership-Token": token}
        initial = call("GET", admin, headers=headers).json()
        if initial["members"] != backends[:1] or initial["migrating"]:
            raise RuntimeError("Start with only the first shard active in a fresh Compose project")

        def verify_values():
            for key, value in values.items():
                if call("GET", f"{gateway}/{key}").json() != {"value": value}:
                    raise RuntimeError(f"Unexpected value for {key}")

        for key, value in values.items():
            call("PUT", f"{gateway}/{key}", json={"value": value})
        verify_values()
        full_ring = HashRing(nodes=backends)
        removed_key = None
        for index, count in enumerate((2, 3, 2, 3), start=1):
            selected = backends[:count]
            result = call("PUT", admin, headers=headers, json={"members": selected}).json()
            if result["members"] != selected:
                raise RuntimeError(f"Unexpected membership: {result}")
            verify_values()
            if removed_key is not None:
                call("GET", f"{gateway}/{removed_key}", expected=404)
            print(f"Transition {index}: active={count}, moved={result['moved']}, "
                  f"verified={len(values)}", flush=True)
            if index == 1:
                key = next(iter(values))
                values[key] = {"index": -1}
                call("PUT", f"{gateway}/{key}", json={"value": values[key]})
            if index == 3:
                removed_key = next(key for key in values if full_ring.get_node(key) == backends[2])
                call("DELETE", f"{gateway}/{removed_key}")
                del values[removed_key]

        for key in values:
            call("DELETE", f"{gateway}/{key}")
    print("PASS: existing values, the update and the deletion survived membership changes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="http://127.0.0.1:8080")
    parser.add_argument("--backends", nargs=3,
                        default=["http://kv1:8080", "http://kv2:8080", "http://kv3:8080"])
    parser.add_argument("--keys", type=int, default=300)
    args = parser.parse_args()
    token = os.getenv("KV_MEMBERSHIP_TOKEN")
    if not token or args.keys < 2:
        parser.error("Set KV_MEMBERSHIP_TOKEN and use at least two keys")
    verify(args.gateway, args.backends, token, args.keys)
