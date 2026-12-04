"""Background sweeper: task TTL, stale record cleanup and disk budget."""

from __future__ import annotations

import asyncio
import logging

from app.tasks.store import TaskStore

logger = logging.getLogger("clipdrop.tasks.sweeper")

SWEEP_INTERVAL_SECONDS = 60.0


class Sweeper:
    def __init__(self, store: TaskStore, *, interval_seconds: float = SWEEP_INTERVAL_SECONDS) -> None:
        self._store = store
        self._interval = interval_seconds
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="clipdrop-sweeper")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                self._store.sweep()
            except Exception:
                logger.exception("sweeper iteration failed")
