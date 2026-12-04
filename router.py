"""Consistent-hash HTTP gateway with explicit, data-preserving membership changes."""

import hmac
import json
import os
import threading
from pathlib import Path
from urllib.parse import quote

import requests
from flask import Flask, Response, jsonify, request
from uhashring import HashRing


def urls(text):
    return tuple(dict.fromkeys(url.strip().rstrip("/") for url in text.split(",") if url.strip()))


ALLOWED = urls(os.getenv("BACKENDS", ""))
TOKEN = os.getenv("KV_MEMBERSHIP_TOKEN", "")
TOKEN_HEADER = "X-Membership-Token"
INTERNAL = "/_internal/migration"
state_path = os.getenv("KV_MEMBERSHIP_FILE")
STATE_FILE = Path(state_path) if state_path else None
app = Flask(__name__)
client = threading.local()
condition = threading.Condition()
migrating = False
active_writes = 0


def valid_members(members):
    return (isinstance(members, (list, tuple)) and bool(members)
            and all(isinstance(node, str) and node in ALLOWED for node in members)
            and len(set(members)) == len(members))


def initial_members():
    if STATE_FILE and STATE_FILE.exists():
        members = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    else:
        members = urls(os.getenv("INITIAL_BACKENDS", "")) or ALLOWED
        if not members:
            return ()
    if not valid_members(members):
        raise ValueError("Invalid initial or persisted membership")
    return tuple(members)


def save_members(members):
    if STATE_FILE is None:
        return
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as out:
        json.dump(members, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temporary, STATE_FILE)


members = initial_members()
ring = HashRing(nodes=list(members))


def backend_session():
    if not hasattr(client, "session"):
        client.session = requests.Session()
        client.session.trust_env = False
    return client.session


def node_request(method, url, **kwargs):
    return backend_session().request(method, url, timeout=(2, 5),
                                     allow_redirects=False, **kwargs)


def forward(key, selected_ring):
    node = selected_ring.get_node(key)
    if node is None:
        return jsonify({"error": "No nodes available"}), 503
    method = "GET" if request.method == "HEAD" else request.method
    headers = {"Content-Type": request.content_type} if request.content_type else {}
    try:
        response = node_request(method, f"{node}/{quote(key, safe='')}",
                                data=request.get_data(), headers=headers)
    except requests.RequestException:
        return jsonify({"error": f"Node {node} unavailable"}), 502
    return Response(response.content, status=response.status_code,
                    content_type=response.headers.get("Content-Type", "application/octet-stream"))


@app.route("/<key>", methods=["GET", "POST", "PUT", "DELETE"])
def proxy(key):
    global active_writes
    if key in {".", ".."}:
        return jsonify({"error": "Invalid key"}), 400
    if request.method in {"GET", "HEAD"}:
        return forward(key, ring)
    with condition:
        if migrating:
            return jsonify({"error": "Membership transition in progress. Retry write."}), 503, {
                "Retry-After": "1",
            }
        selected_ring = ring
        active_writes += 1
    try:
        return forward(key, selected_ring)
    finally:
        with condition:
            active_writes -= 1
            condition.notify_all()


def require_status(response, *accepted):
    if response.status_code not in accepted:
        raise ValueError(f"Unexpected storage response: HTTP {response.status_code}")
    return response


def copy_ownership(old_members, new_members, old_ring, new_ring):
    headers = {TOKEN_HEADER: TOKEN}
    stores = {}
    for node in dict.fromkeys((*old_members, *new_members)):
        response = require_status(node_request("GET", node + INTERNAL, headers=headers), 200)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid storage inventory")
        stores[node] = data

    authoritative = {
        key: value
        for node in old_members
        for key, value in stores[node].items()
        if old_ring.get_node(key) == node
    }
    moved = 0
    for key, value in authoritative.items():
        owner = new_ring.get_node(key)
        if owner != old_ring.get_node(key):
            require_status(node_request("PUT", f"{owner}/{quote(key, safe='')}",
                                        json={"value": value}), 200)
            moved += 1

    # A previously removed node can contain copies of keys deleted while it was away.
    # Remove those copies only when the node is about to acquire ownership.
    for node in new_members:
        for key in stores[node]:
            if (key not in authoritative and new_ring.get_node(key) == node
                    and old_ring.get_node(key) != node):
                require_status(node_request("DELETE", f"{node}/{quote(key, safe='')}"),
                               200, 404)
        require_status(node_request("POST", node + INTERNAL, headers=headers), 204)
    return moved


@app.route("/_admin/membership", methods=["GET", "PUT"])
def membership():
    global members, ring, migrating
    supplied = request.headers.get(TOKEN_HEADER, "")
    if not TOKEN or not hmac.compare_digest(TOKEN.encode(), supplied.encode()):
        return jsonify({"error": "Not found"}), 404
    if request.method == "GET":
        with condition:
            return jsonify({"members": members, "migrating": migrating})

    payload = request.get_json(silent=True)
    desired = payload.get("members") if isinstance(payload, dict) else None
    if not valid_members(desired):
        return jsonify({"error": "Provide a nonempty list of distinct configured backends"}), 400
    desired = tuple(desired)
    next_ring = HashRing(nodes=list(desired))
    with condition:
        if migrating:
            return jsonify({"error": "A transition is already running"}), 409
        if set(desired) == set(members):
            return jsonify({"members": members, "moved": 0})
        migrating = True

    try:
        with condition:
            condition.wait_for(lambda: active_writes == 0)
            old_members, old_ring = members, ring
        moved = copy_ownership(old_members, desired, old_ring, next_ring)
        save_members(desired)
        with condition:
            members, ring = desired, next_ring
        return jsonify({"members": members, "moved": moved})
    except (requests.RequestException, OSError, ValueError):
        app.logger.exception("Membership transition failed")
        return jsonify({"error": "Transition failed; prior membership is still active"}), 503
    finally:
        with condition:
            migrating = False


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8080")),
            threaded=True)
