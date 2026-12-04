"""Fixed worker pool that owns every download.

``WORKER_COUNT`` coroutines consume a bounded ``asyncio.Queue``; nothing else
starts downloads, so concurrency is capped and there are no threads. Each task
runs download + remux inside a single ``asyncio.timeout`` budget.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from pathlib import Path

from app.config import Settings
from app.models.task import Task, TaskError, TaskFile, TaskStatus
from app.services.downloader import StreamDownloader, build_download_filename
from app.services.errors import AppError, ErrorCode, classify_download_error
from app.services.format_selector import read_container
from app.services.remux import Remuxer
from app.tasks.store import TaskStore

logger = logging.getLogger("clipdrop.tasks.queue")

VIDEO_PROGRESS_END = 90
AUDIO_PROGRESS_END = 95
REMUX_PROGRESS = 95


class DownloadQueue:
    def __init__(
        self,
        *,
        settings: Settings,
        store: TaskStore,
        downloader: StreamDownloader,
        remuxer: Remuxer,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._store = store
        self._downloader = downloader
        self._remuxer = remuxer
        self._clock = clock
        self._queue: asyncio.Queue[Task] = asyncio.Queue(maxsize=settings.queue_maxsize)
        self._workers: list[asyncio.Task] = []

    def try_put(self, task: Task) -> bool:
        if self._queue.full():
            return False
        self._queue.put_nowait(task)
        return True

    def start(self) -> None:
        if self._workers:
            return
        self._workers = [
            asyncio.create_task(self._worker(), name=f"clipdrop-worker-{index}")
            for index in range(self._settings.worker_count)
        ]

    async def stop(self) -> None:
        workers, self._workers = self._workers, []
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)

    async def _worker(self) -> None:
        while True:
            task = await self._queue.get()
            try:
                await self._process(task)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("download worker failed for task %s", task.task_id)
            finally:
                self._queue.task_done()

    async def _process(self, task: Task) -> None:
        if task.status is not TaskStatus.QUEUED:
            return
        task.status = TaskStatus.PROCESSING
        task.progress = 0
        workdir = self._store.tmp_root / task.task_id
        try:
            workdir.mkdir(parents=True, exist_ok=True)
            async with asyncio.timeout(self._settings.download_timeout_seconds):
                await self._pipeline(task, workdir)
        except asyncio.CancelledError:
            self._store.delete_files(task)
            raise
        except Exception as exc:
            self._fail(task, classify_download_error(exc, url=task.record.video_url))
        finally:
            if task.status is not TaskStatus.COMPLETED:
                self._store.remove_workdir(task.task_id)

    async def _pipeline(self, task: Task, workdir: Path) -> None:
        record = task.record
        merging = record.needs_merge and record.audio_url is not None
        payload = workdir / f"payload.{record.ext}"
        budget = self._settings.max_file_size_bytes

        client = self._downloader.create_client()
        try:
            if merging:
                video_path = workdir / "source-video"
                audio_path = workdir / "source-audio"
                used = await self._downloader.download_to_file(
                    client,
                    url=record.video_url,
                    headers=record.video_headers,
                    dest=video_path,
                    cancel=task.cancel_event,
                    on_progress=lambda value: self._set_progress(task, value),
                    progress_start=0,
                    progress_end=VIDEO_PROGRESS_END,
                    max_bytes=budget,
                    cookies=record.cookies,
                )
                await self._downloader.download_to_file(
                    client,
                    url=str(record.audio_url),
                    headers=record.audio_headers,
                    dest=audio_path,
                    cancel=task.cancel_event,
                    on_progress=lambda value: self._set_progress(task, value),
                    progress_start=VIDEO_PROGRESS_END,
                    progress_end=AUDIO_PROGRESS_END,
                    max_bytes=budget - used,
                    cookies=record.cookies,
                )
                self._set_progress(task, REMUX_PROGRESS)
                await self._remuxer.merge(video_path, audio_path, payload, record.ext)
                video_path.unlink(missing_ok=True)
                audio_path.unlink(missing_ok=True)
            else:
                await self._downloader.download_to_file(
                    client,
                    url=record.video_url,
                    headers=record.video_headers,
                    dest=payload,
                    cancel=task.cancel_event,
                    on_progress=lambda value: self._set_progress(task, value),
                    progress_start=0,
                    progress_end=100,
                    max_bytes=budget,
                    cookies=record.cookies,
                )
        finally:
            await client.aclose()

        container = read_container(payload)
        if container is None:
            raise AppError(ErrorCode.DOWNLOAD_FAILED, "下载到的文件不是可识别的视频容器")
        if container != record.ext:
            target = workdir / f"payload.{container}"
            payload.replace(target)
            payload = target

        probe = await self._remuxer.probe(payload)
        size = payload.stat().st_size
        task.file = TaskFile(
            filename=build_download_filename(
                record.video_id, probe.height or record.meta.height, container
            ),
            ext=container,
            size_bytes=size,
            width=probe.width,
            height=probe.height,
            vcodec=probe.vcodec,
            acodec=probe.acodec,
            watermark_status=record.watermark_status,
        )
        task.file_path = payload
        task.file_size = size
        task.status = TaskStatus.COMPLETED
        task.progress = 100
        task.terminal_at = self._clock()

    def _set_progress(self, task: Task, value: int) -> None:
        clamped = min(100, max(0, int(value)))
        if clamped > task.progress:
            task.progress = clamped

    def _fail(self, task: Task, error: AppError) -> None:
        self._store.mark_failed(
            task, TaskError(code=error.code.value, message=error.message)
        )
