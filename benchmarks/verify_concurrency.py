import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import requests


BASE_URL = "http://127.0.0.1:8080"
WORKERS = 8
OPERATIONS = 80


def change_key(url, index):
    # Even indexes write a value. Odd indexes attempt to delete the same key.
    if index % 2 == 0:
        response = requests.put(url, json={"value": index}, timeout=5)
        response.raise_for_status()
        assert response.json() == {"ok": True}, response.text
        return "PUT 200"

    # A DELETE can find the key absent if another worker already removed it.
    response = requests.delete(url, timeout=5)
    assert response.status_code in (200, 404), response.text
    return f"DELETE {response.status_code}"


def main():
    parser = argparse.ArgumentParser(
        description="Check concurrent writes and deletes against one key."
    )
    parser.add_argument("--url", default=BASE_URL, help="KV server or gateway URL")
    args = parser.parse_args()

    # A fresh key keeps this test separate from the 300 benchmark keys.
    url = f"{args.url.rstrip('/')}/race_{uuid4().hex}"

    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            outcomes = Counter(
                pool.map(lambda index: change_key(url, index), range(OPERATIONS))
            )

        response = requests.get(url, timeout=5)

        # After the workers finish, the key can be absent or hold a valid PUT value.
        if response.status_code == 404:
            print("Final state: key is absent")
        else:
            response.raise_for_status()
            value = response.json()["value"]
            assert value in range(0, OPERATIONS, 2), response.text
            print(f"Final state: key contains {value}")

        for outcome, count in sorted(outcomes.items()):
            print(f"{outcome}: {count}")

        print(f"PASS: all {OPERATIONS} concurrent operations returned valid results")
    finally:
        requests.delete(url, timeout=5)


if __name__ == "__main__":
    main()