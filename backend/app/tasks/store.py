"""In-memory stores for inspect results and download tasks.

Both stores are plain synchronous containers: every caller runs on the single
event loop and none of these methods awaits, so each call is atomic and no lock
is needed. Both are bounded - the inspect store is an LRU with a TTL, and task
records are dropped one TTL after they reach a terminal state.
"""

from __future__ import annotations

import logging
import secrets
import shutil
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from app.models.task import (
    ACTIVE_STATUSES,
    InspectRecord,
    Task,
    TaskError,
    TaskStatus,
)

logger = logging.getLogger("clipdrop.tasks.store")


class InspectStore:
    """Bounded LRU of inspect results keyed by ``download_id``."""

    def __init__(
        self,
        *,
        max_size: int,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_size = max_size
        self._ttl = ttl_seconds
        self._clock = clock
        self._items: OrderedDict[str, InspectRecord] = OrderedDict()

    def put(self, record: InspectRecord) -> InspectRecord:
        now = self._clock()
        self._prune(now)
        stored = replace(record, expires_at=now + self._ttl)
        self._items[stored.download_id] = stored
        self._items.move_to_end(stored.download_id)
        while len(self._items) > self._max_size:
            self._items.popitem(last=False)
        return stored

    def get(self, download_id: str) -> InspectRecord | None:
        self._prune(self._clock())
        record = self._items.get(download_id)
        if record is not None:
            self._items.move_to_end(download_id)
        return record

    def _prune(self, now: float) -> None:
        expired = [key for key, record in self._items.items() if record.expires_at <= now]
        for key in expired:
            del self._items[key]

    def __len__(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        self._items.clear()


class TaskStore:
    def __init__(
        self,
        *,
        tmp_root: Path,
        ttl_seconds: float,
        disk_budget_bytes: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._tmp_root = tmp_root
        self._ttl = ttl_seconds
        self._budget = disk_budget_bytes
        self._clock = clock
        self._tasks: dict[str, Task] = {}

    @property
    def tmp_root(self) -> Path:
        return self._tmp_root

    def create(self, *, client_ip: str, download_id: str, record: InspectRecord) -> Task:
        task = Task(
            task_id=secrets.token_hex(16),
            client_ip=client_ip,
            download_id=download_id,
            record=record,
            created_at=self._clock(),
        )
        self._tasks[task.task_id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def discard(self, task: Task) -> None:
        self._tasks.pop(task.task_id, None)

    def active_for_ip(self, client_ip: str) -> int:
        return sum(
            1
            for task in self._tasks.values()
            if task.client_ip == client_ip and task.status in ACTIVE_STATUSES
        )

    def tracked_bytes(self) -> int:
        return sum(task.file_size for task in self._tasks.values() if task.file_path is not None)

    def remove_workdir(self, task_id: str) -> None:
        shutil.rmtree(self._tmp_root / task_id, ignore_errors=True)

    def delete_files(self, task: Task) -> None:
        self.remove_workdir(task.task_id)
        task.file_path = None
        task.file_size = 0

    def expire(self, task: Task) -> None:
        self.delete_files(task)
        task.file = None
        task.status = TaskStatus.EXPIRED
        task.terminal_at = self._clock()

    def mark_failed(self, task: Task, error: TaskError) -> None:
        task.status = TaskStatus.FAILED
        task.error = error
        task.terminal_at = self._clock()
        self.delete_files(task)

    def expire_if_due(self, task: Task) -> bool:
        """Expire a completed task whose TTL has passed; ``True`` when it expired."""

        if task.status is not TaskStatus.COMPLETED or task.terminal_at is None:
            return False
        now = self._clock()
        if task.stream_count > 0 and now - (task.stream_started_at or now) < self._ttl:
            return False
        if now - task.terminal_at < self._ttl:
            return False
        self.expire(task)
        return True

    def begin_stream(self, task: Task) -> None:
        if task.stream_count == 0:
            task.stream_started_at = self._clock()
        task.stream_count += 1

    def finish_stream(self, task: Task, *, completed: bool) -> None:
        """Release a response stream; delete the payload only when it fully drained."""

        task.stream_count = max(0, task.stream_count - 1)
        if not completed:
            task.stream_aborted = True
            return
        if task.stream_count == 0 and not task.stream_aborted:
            self.expire(task)

    def enforce_budget(self) -> bool:
        """Evict the oldest completed tasks until the disk budget fits.

        Returns ``False`` when the budget is still exceeded, in which case new
        tasks must be refused.
        """

        total = self.tracked_bytes()
        if total <= self._budget:
            return True

        evictable = sorted(
            (
                task
                for task in self._tasks.values()
                if task.status is TaskStatus.COMPLETED
                and task.file_path is not None
                and task.stream_count == 0
            ),
            key=lambda task: task.terminal_at or 0.0,
        )
        for task in evictable:
            if total <= self._budget:
                break
            total -= task.file_size
            logger.info("evicting task %s to reclaim disk budget", task.task_id)
            self.expire(task)
        return total <= self._budget

    def sweep(self) -> int:
        """Expire due tasks, drop stale terminal records and enforce the budget."""

        now = self._clock()
        expired = 0
        for task in list(self._tasks.values()):
            if self.expire_if_due(task):
                expired += 1

        for task_id, task in list(self._tasks.items()):
            if task.status in (TaskStatus.FAILED, TaskStatus.EXPIRED):
                if task.terminal_at is not None and now - task.terminal_at >= self._ttl:
                    del self._tasks[task_id]

        self.enforce_budget()
        return expired

    def wipe(self) -> None:
        self._tasks.clear()
        shutil.rmtree(self._tmp_root, ignore_errors=True)
