from bisect import bisect_left
from hashlib import blake2s
from urllib.parse import urlsplit


VIRTUAL_NODES = 256


def hash_point(text):
    # A stable hash gives the same ring position in every Python process.
    digest = blake2s(text.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


class Ring:
    def __init__(self, nodes):
        if not isinstance(nodes, list) or not nodes:
            raise ValueError("Supply a list of at least one backend URL")

        members = []
        positions = []

        for node in nodes:
            if not isinstance(node, str):
                raise ValueError("Backend URLs must be strings")

            address = node.rstrip("/")
            parsed = urlsplit(address)
            if (
                parsed.scheme != "http"
                or not parsed.hostname
                or not parsed.port
                or parsed.username is not None
                or address != f"http://{parsed.netloc}"
            ):
                raise ValueError(
                    "Use a backend URL such as http://127.0.0.1:8081"
                )

            if address in members:
                raise ValueError(f"Duplicate backend URL: {address}")
            members.append(address)

            # Spread each store across the ring to balance key ownership.
            for index in range(VIRTUAL_NODES):
                point = hash_point(f"{address}#{index}")
                positions.append((point, address))

        positions.sort()
        self.members = tuple(members)
        self.points = [point for point, _ in positions]
        self.owners = [owner for _, owner in positions]

    def owner(self, key):
        if len(self.members) == 1:
            return self.members[0]

        # Binary search finds the first clockwise position.
        # The modulo wraps around for keys past the last position.
        index = bisect_left(self.points, hash_point(key))
        return self.owners[index % len(self.owners)]