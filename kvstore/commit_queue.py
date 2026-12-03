import asyncio
import sqlite3


class CommitQueue:
    def __init__(self, store, batch_size, window):
        self.store = store
        self.batch_size = batch_size
        self.window = window
        self.pending = []
        self.timer = None
        self.loop = asyncio.get_running_loop()

    async def submit(self, key, value):
        result = self.loop.create_future()
        self.pending.append((key, value, result))
        if len(self.pending) == self.batch_size:
            self.flush()
        elif self.timer is None:
            if self.window:
                self.timer = self.loop.call_later(self.window, self.flush)
            else:
                self.timer = self.loop.call_soon(self.flush)
        return await result

    def flush(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        pending, self.pending = self.pending, []
        if not pending:
            return

        try:
            if len(pending) == 1:
                key, value, _ = pending[0]
                if value is None:
                    results = [self.store.delete(key)]
                else:
                    self.store.put(key, value)
                    results = [True]
            else:
                results = self.store.apply_batch((key, value) for key, value, _ in pending)
        except sqlite3.Error as exc:
            for _, _, result in pending:
                if not result.done():
                    result.set_exception(exc)
            return

        for (_, _, result), applied in zip(pending, results, strict=True):
            if not result.done():
                result.set_result(applied)
