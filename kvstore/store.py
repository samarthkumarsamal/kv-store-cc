import json
import sqlite3
from pathlib import Path


UPSERT = (
    "INSERT INTO kv (key, value) VALUES (?, ?) "
    "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
)
DELETE = "DELETE FROM kv WHERE key = ?"


class Store:
    def __init__(self, database):
        self.values = {}
        self.db = None

        # This mode uses only the dictionary and has no on-disk database.
        if database == ":memory:":
            return

        Path(database).parent.mkdir(parents=True, exist_ok=True)

        # Autocommit makes each SQL write its own transaction.
        self.db = sqlite3.connect(database, isolation_level=None)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS kv "
            "(key TEXT PRIMARY KEY, value BLOB NOT NULL)"
        )

        # Reload saved values once at startup so GET can read from memory.
        self.values.update(self.db.execute("SELECT key, value FROM kv"))

    def get(self, key):
        # A missing key returns None. A stored JSON null is the bytes b"null".
        return self.values.get(key)

    def put(self, key, encoded_value):
        # Write to SQLite first. If it fails, the dictionary stays unchanged.
        if self.db is not None:
            self.db.execute(UPSERT, (key, encoded_value))

        self.values[key] = encoded_value

    def delete(self, key):
        if key not in self.values:
            return False

        if self.db is not None:
            self.db.execute(DELETE, (key,))

        del self.values[key]
        return True

    def apply_batch(self, mutations):
        # Evaluate operations in queue order, including repeated keys. Only
        # publish the final state of a key after the transaction commits.
        staged = {}
        results = []
        statements = []
        for key, value in mutations:
            if value is not None:
                statements.append((UPSERT, (key, value)))
                staged[key] = value
                results.append(True)
            elif staged.get(key, self.values.get(key)) is not None:
                statements.append((DELETE, (key,)))
                staged[key] = None
                results.append(True)
            else:
                results.append(False)

        if not statements:
            return results

        self.db.execute("BEGIN IMMEDIATE")
        try:
            for statement, parameters in statements:
                self.db.execute(statement, parameters)
            self.db.commit()
        except BaseException:
            if self.db.in_transaction:
                self.db.rollback()
            raise

        for key, value in staged.items():
            if value is None:
                self.values.pop(key, None)
            else:
                self.values[key] = value
        return results

    def snapshot(self):
        # The gateway uses these decoded pairs when moving data between stores.
        return [[key, json.loads(value)] for key, value in self.values.items()]

    def close(self):
        if self.db is not None:
            self.db.close()
