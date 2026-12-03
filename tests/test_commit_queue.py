import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from kvstore.commit_queue import CommitQueue
from kvstore.store import Store


class CommitQueueTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.database = Path(folder) / "store.sqlite"
        self.store = Store(self.database)
        self.addCleanup(self.store.close)

    async def test_duplicate_keys_and_null_keep_their_order(self):
        self.store.put("delete", b"1")
        queue = CommitQueue(self.store, batch_size=16, window=0)
        results = await asyncio.gather(
            queue.submit("delete", None),
            queue.submit("delete", None),
            queue.submit("null", b"null"),
            queue.submit("null", None),
            queue.submit("null", b"null"),
        )
        self.assertEqual(results, [True, False, True, True, True])
        self.assertIsNone(self.store.get("delete"))
        self.assertEqual(self.store.get("null"), b"null")
        with closing(sqlite3.connect(self.database)) as reader:
            self.assertEqual(reader.execute("SELECT key, value FROM kv").fetchall(),
                             [("null", b"null")])

    async def test_sql_error_rolls_back_the_batch_and_next_batch_can_commit(self):
        self.store.put("original", b"1")
        self.store.db.execute(
            "CREATE TRIGGER reject_key BEFORE INSERT ON kv WHEN NEW.key = 'reject' "
            "BEGIN SELECT RAISE(ABORT, 'test failure'); END"
        )
        queue = CommitQueue(self.store, batch_size=16, window=0)
        results = await asyncio.gather(
            queue.submit("original", None),
            queue.submit("new", b"2"),
            queue.submit("reject", b"3"),
            return_exceptions=True,
        )
        self.assertTrue(all(isinstance(result, sqlite3.IntegrityError) for result in results))
        self.assertEqual(self.store.get("original"), b"1")
        self.assertIsNone(self.store.get("new"))
        with closing(sqlite3.connect(self.database)) as reader:
            self.assertEqual(reader.execute("SELECT key, value FROM kv").fetchall(),
                             [("original", b"1")])
        self.assertEqual(await asyncio.gather(queue.submit("one", b"1"),
                                              queue.submit("two", b"2")), [True, True])

    async def test_timer_flushes_with_a_single_waiting_request(self):
        queue = CommitQueue(self.store, batch_size=16, window=0.00025)
        self.assertTrue(await asyncio.wait_for(queue.submit("key", b"1"), timeout=1))
        self.assertEqual(self.store.get("key"), b"1")

    async def test_full_batch_flushes_before_timer(self):
        queue = CommitQueue(self.store, batch_size=2, window=2)
        result = await asyncio.wait_for(
            asyncio.gather(queue.submit("a", b"1"), queue.submit("b", b"2")), timeout=1
        )
        self.assertEqual(result, [True, True])
        self.assertIsNone(queue.timer)


if __name__ == "__main__":
    unittest.main()
