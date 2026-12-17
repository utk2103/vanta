from __future__ import annotations

import asyncio
import threading
from concurrent.futures import Future

from app.db import session
from app.db.models import Job
from app.exceptions import LifespanStateError, NotFoundError
from app.logger import logger
from app.services.jobs import execute_job


def _kind(job_id: int) -> str:
    with session.SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            raise NotFoundError(f"Job {job_id} not found")
        return job.kind


class JobWorker:
    """Runs jobs in threads (`asyncio.to_thread`) under a concurrency semaphore.

    lean: single-process, in-memory queue. Jobs submitted here run only in this process; a restart fails the running
    ones (recover_on_startup) and leaves unsubmitted queued ones queued. Move to ARQ/Celery if you need >1 process.
    """

    def __init__(self, max_concurrent: int) -> None:
        self._sem = asyncio.Semaphore(max_concurrent)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._events: dict[int, threading.Event] = {}
        self._futures: set[Future[None]] = set()

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()

    async def stop(self) -> None:
        for event in list(self._events.values()):
            event.set()
        await asyncio.gather(*(asyncio.wrap_future(f) for f in list(self._futures)), return_exceptions=True)
        self._loop = None

    def submit(self, job_id: int) -> None:
        """Thread-safe: callable from routes, the loop, or a batch job's worker thread."""
        if self._loop is None:
            raise LifespanStateError("JobWorker is not started")
        self._events[job_id] = threading.Event()
        fut = asyncio.run_coroutine_threadsafe(self._run(job_id), self._loop)
        self._futures.add(fut)
        fut.add_done_callback(self._futures.discard)

    def cancel(self, job_id: int) -> bool:
        event = self._events.get(job_id)
        if event is None:
            return False
        event.set()
        return True

    async def _run(self, job_id: int) -> None:
        cancel = self._events[job_id]
        try:
            if await asyncio.to_thread(_kind, job_id) == "batch":
                # lean: a batch parent only waits on its children, so it must not hold a slot (it would deadlock).
                await asyncio.to_thread(execute_job, job_id, session.SessionLocal, cancel, self.submit)
            else:
                async with self._sem:  # submit: a capture/fetch queues its chained preset job (Ruling 18)
                    await asyncio.to_thread(execute_job, job_id, session.SessionLocal, cancel, self.submit)
        except Exception:
            logger.exception("Worker failed to run job %s", job_id)
        finally:
            self._events.pop(job_id, None)
