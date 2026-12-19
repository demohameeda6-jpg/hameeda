import asyncio
import logging
import time
from dataclasses import dataclass, field

_log = logging.getLogger(__name__)


@dataclass
class _Job:
    items: list
    future: asyncio.Future
    enqueued: float = field(default_factory=time.perf_counter)


class MicroBatcher:
    def __init__(self, fn, max_batch: int = 64, max_wait_ms: int = 8, name: str = "batch"):
        self.fn = fn
        self.max_batch = max_batch
        self.max_wait = max_wait_ms / 1000.0
        self.name = name
        self.queue: asyncio.Queue = None
        self._task = None
        self.batches = 0
        self.items = 0

    def start(self):
        if self._task is None:
            self.queue = asyncio.Queue()
            self._task = asyncio.get_event_loop().create_task(self._loop())

    async def submit(self, items):
        self.start()
        fut = asyncio.get_event_loop().create_future()
        await self.queue.put(_Job(list(items), fut))
        return await fut

    async def _loop(self):
        loop = asyncio.get_event_loop()
        while True:
            job = await self.queue.get()
            jobs = [job]
            count = len(job.items)
            deadline = time.perf_counter() + self.max_wait
            while count < self.max_batch:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    break
                try:
                    nxt = await asyncio.wait_for(self.queue.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                jobs.append(nxt)
                count += len(nxt.items)
            flat = [x for j in jobs for x in j.items]
            try:
                results = await loop.run_in_executor(None, self.fn, flat)
            except Exception as exc:
                _log.debug("suppressed %s", "error", exc_info=True)
                for j in jobs:
                    if not j.future.done():
                        j.future.set_exception(exc)
                continue
            self.batches += 1
            self.items += len(flat)
            i = 0
            for j in jobs:
                n = len(j.items)
                if not j.future.done():
                    j.future.set_result(results[i:i + n])
                i += n
