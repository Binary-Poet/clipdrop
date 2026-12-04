"""Task stores, TTL, disk budget, per-IP concurrency and the download worker."""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.models.task import InspectRecord, Task, TaskError, TaskStatus
from app.security.net_guard import HostGuard
from app.services.downloader import StreamDownloader, build_download_filename
from app.services.remux import Remuxer
from app.tasks.queue import DownloadQueue
from app.tasks.store import InspectStore, TaskStore
from tests.conftest import AUDIO_URL, FakeMediaRunner, media_transport


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


async def _wait_for(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition was not reached in time")


def _completed_task(store: TaskStore, record: InspectRecord, *, size: int, clock) -> Task:
    task = store.create(client_ip="1.1.1.1", download_id=record.download_id, record=record)
    path = store.tmp_root / task.task_id / "payload.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    task.status = TaskStatus.COMPLETED
    task.terminal_at = clock()
    task.file_path = path
    task.file_size = size
    return task


def test_inspect_store_expires_records(record: InspectRecord) -> None:
    clock = FakeClock()
    store = InspectStore(max_size=8, ttl_seconds=10, clock=clock)
    stored = store.put(record)
    assert stored.expires_at == clock() + 10
    assert store.get(record.download_id) is stored

    clock.advance(11)
    assert store.get(record.download_id) is None
    assert len(store) == 0


def test_inspect_store_is_a_bounded_lru(record: InspectRecord) -> None:
    clock = FakeClock()
    store = InspectStore(max_size=2, ttl_seconds=100, clock=clock)
    store.put(replace(record, download_id="a"))
    store.put(replace(record, download_id="b"))
    assert store.get("a") is not None
    store.put(replace(record, download_id="c"))

    assert store.get("a") is not None
    assert store.get("b") is None
    assert store.get("c") is not None


def test_completed_task_expires_and_drops_its_file(
    tmp_path: Path, record: InspectRecord
) -> None:
    clock = FakeClock()
    store = TaskStore(
        tmp_root=tmp_path, ttl_seconds=10, disk_budget_bytes=10**9, clock=clock
    )
    task = _completed_task(store, record, size=4, clock=clock)

    assert store.expire_if_due(task) is False
    clock.advance(11)
    assert store.sweep() == 1
    assert task.status is TaskStatus.EXPIRED
    assert task.file_path is None
    assert not (tmp_path / task.task_id).exists()

    clock.advance(11)
    store.sweep()
    assert store.get(task.task_id) is None


def test_active_tasks_are_counted_per_ip(tmp_path: Path, record: InspectRecord) -> None:
    clock = FakeClock()
    store = TaskStore(
        tmp_root=tmp_path, ttl_seconds=10, disk_budget_bytes=10**9, clock=clock
    )
    first = store.create(client_ip="1.1.1.1", download_id="a", record=record)
    store.create(client_ip="1.1.1.1", download_id="b", record=record)
    store.create(client_ip="2.2.2.2", download_id="c", record=record)

    assert store.active_for_ip("1.1.1.1") == 2
    assert store.active_for_ip("2.2.2.2") == 1

    store.mark_failed(first, TaskError(code="CANCELLED", message="任务已取消"))
    assert store.active_for_ip("1.1.1.1") == 1
    assert store.active_for_ip("2.2.2.2") == 1


def test_disk_budget_evicts_oldest_completed_task(
    tmp_path: Path, record: InspectRecord
) -> None:
    clock = FakeClock()
    store = TaskStore(tmp_root=tmp_path, ttl_seconds=1000, disk_budget_bytes=10, clock=clock)
    old = _completed_task(store, record, size=6, clock=clock)
    clock.advance(1)
    new = _completed_task(store, record, size=6, clock=clock)

    assert store.tracked_bytes() == 12
    assert store.enforce_budget() is True
    assert old.status is TaskStatus.EXPIRED
    assert new.status is TaskStatus.COMPLETED
    assert store.tracked_bytes() == 6


def test_disk_budget_refuses_when_nothing_can_be_evicted(
    tmp_path: Path, record: InspectRecord
) -> None:
    clock = FakeClock()
    store = TaskStore(tmp_root=tmp_path, ttl_seconds=1000, disk_budget_bytes=4, clock=clock)
    task = _completed_task(store, record, size=8, clock=clock)
    store.begin_stream(task)

    assert store.enforce_budget() is False
    assert task.status is TaskStatus.COMPLETED


def test_fully_drained_stream_expires_the_task(
    tmp_path: Path, record: InspectRecord
) -> None:
    clock = FakeClock()
    store = TaskStore(
        tmp_root=tmp_path, ttl_seconds=1000, disk_budget_bytes=10**9, clock=clock
    )
    task = _completed_task(store, record, size=4, clock=clock)
    path = task.file_path

    store.begin_stream(task)
    store.finish_stream(task, completed=True)

    assert task.status is TaskStatus.EXPIRED
    assert path is not None and not path.exists()


def test_aborted_stream_keeps_the_file_for_a_retry(
    tmp_path: Path, record: InspectRecord
) -> None:
    clock = FakeClock()
    store = TaskStore(
        tmp_root=tmp_path, ttl_seconds=1000, disk_budget_bytes=10**9, clock=clock
    )
    task = _completed_task(store, record, size=4, clock=clock)
    path = task.file_path

    store.begin_stream(task)
    store.finish_stream(task, completed=False)

    assert task.status is TaskStatus.COMPLETED
    assert path is not None and path.exists()


def test_queue_refuses_when_full(
    settings: Settings, tmp_path: Path, record: InspectRecord, guard: HostGuard
) -> None:
    store = TaskStore(
        tmp_root=tmp_path, ttl_seconds=60, disk_budget_bytes=10**9
    )
    queue = DownloadQueue(
        settings=settings,
        store=store,
        downloader=StreamDownloader(settings, guard),
        remuxer=Remuxer(runner=FakeMediaRunner(), ffmpeg_available=True, ffprobe_available=True),
    )
    tasks = [
        store.create(client_ip="1.1.1.1", download_id=f"d{index}", record=record)
        for index in range(3)
    ]

    assert queue.try_put(tasks[0]) is True
    assert queue.try_put(tasks[1]) is True
    assert queue.try_put(tasks[2]) is False


def _queue(
    settings: Settings,
    guard: HostGuard,
    store: TaskStore,
    *,
    transport: httpx.AsyncBaseTransport,
    monkeypatch: pytest.MonkeyPatch,
) -> DownloadQueue:
    downloader = StreamDownloader(settings, guard)
    create_client = downloader.create_client
    monkeypatch.setattr(downloader, "create_client", lambda: create_client(transport))
    return DownloadQueue(
        settings=settings,
        store=store,
        downloader=downloader,
        remuxer=Remuxer(
            runner=FakeMediaRunner(), ffmpeg_available=True, ffprobe_available=True
        ),
    )


def _store(settings: Settings) -> TaskStore:
    return TaskStore(
        tmp_root=settings.tmp_root,
        ttl_seconds=settings.task_ttl_seconds,
        disk_budget_bytes=settings.temp_disk_budget_bytes,
    )


async def test_worker_downloads_probes_and_completes(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(settings)
    queue = _queue(settings, guard, store, transport=media_transport(), monkeypatch=monkeypatch)
    task = store.create(client_ip="1.1.1.1", download_id="d", record=record)

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.COMPLETED)
    finally:
        await queue.stop()

    assert task.progress == 100
    assert task.error is None
    assert task.file is not None
    assert task.file.ext == "mp4"
    assert task.file.width == 1080
    assert task.file.height == 1920
    assert task.file.vcodec == "h264"
    assert task.file.acodec == "aac"
    assert task.file.filename == "clipdrop-7712855210883829022-1920p.mp4"
    assert task.file_path is not None and task.file_path.exists()


async def test_worker_merges_video_and_audio_without_reencoding(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(settings)
    runner = FakeMediaRunner()
    downloader = StreamDownloader(settings, guard)
    create_client = downloader.create_client
    monkeypatch.setattr(
        downloader, "create_client", lambda: create_client(media_transport())
    )
    queue = DownloadQueue(
        settings=settings,
        store=store,
        downloader=downloader,
        remuxer=Remuxer(runner=runner, ffmpeg_available=True, ffprobe_available=True),
    )
    merging = replace(
        record,
        needs_merge=True,
        audio_url=AUDIO_URL,
        audio_headers={"Referer": "https://www.tiktok.com/"},
    )
    task = store.create(client_ip="1.1.1.1", download_id="d", record=merging)

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.COMPLETED)
    finally:
        await queue.stop()

    merge_command = runner.commands[0]
    assert merge_command[0] == "ffmpeg"
    assert "-c" in merge_command and "copy" in merge_command
    assert "-movflags" in merge_command
    assert not (settings.tmp_root / task.task_id / "source-video").exists()
    assert not (settings.tmp_root / task.task_id / "source-audio").exists()
    assert task.file is not None and task.file.ext == "mp4"


async def test_cancelled_task_fails_and_removes_partial_files(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(settings)
    queue = _queue(settings, guard, store, transport=media_transport(), monkeypatch=monkeypatch)
    task = store.create(client_ip="1.1.1.1", download_id="d", record=record)
    task.cancel_event.set()

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.FAILED)
    finally:
        await queue.stop()

    assert task.error is not None
    assert task.error.code == "CANCELLED"
    assert not (settings.tmp_root / task.task_id).exists()


async def test_oversized_payload_is_rejected(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(settings)
    payload = b"\x00\x00\x00\x18ftypisom" + b"\x00" * (2 * 1024 * 1024)
    queue = _queue(
        settings, guard, store, transport=media_transport(payload), monkeypatch=monkeypatch
    )
    task = store.create(client_ip="1.1.1.1", download_id="d", record=record)

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.FAILED)
    finally:
        await queue.stop()

    assert task.error is not None
    assert task.error.code == "FILE_TOO_LARGE"
    assert not (settings.tmp_root / task.task_id).exists()


async def test_unrecognised_container_fails_the_task(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(settings)
    queue = _queue(
        settings,
        guard,
        store,
        transport=media_transport(b"not-a-container" * 64),
        monkeypatch=monkeypatch,
    )
    task = store.create(client_ip="1.1.1.1", download_id="d", record=record)

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.FAILED)
    finally:
        await queue.stop()

    assert task.error is not None
    assert task.error.code == "DOWNLOAD_FAILED"


async def test_download_timeout_fails_the_task(
    settings: Settings,
    guard: HostGuard,
    record: InspectRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quick = settings.model_copy(update={"download_timeout_seconds": 1})

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, content=b"late")

    store = _store(quick)
    queue = _queue(
        quick, guard, store, transport=httpx.MockTransport(slow_handler), monkeypatch=monkeypatch
    )
    task = store.create(client_ip="1.1.1.1", download_id="d", record=record)

    queue.start()
    try:
        assert queue.try_put(task) is True
        await _wait_for(lambda: task.status is TaskStatus.FAILED)
    finally:
        await queue.stop()

    assert task.error is not None
    assert task.error.code == "DOWNLOAD_TIMEOUT"
    assert not (quick.tmp_root / task.task_id).exists()


@pytest.mark.parametrize(
    ("video_id", "height", "ext", "expected"),
    [
        ("7712855210883829022", 1920, "mp4", "clipdrop-7712855210883829022-1920p.mp4"),
        ("7712/../etc", 1080, "mp4", "clipdrop-7712_.._etc-1080p.mp4"),
        ("id", None, "mkv", "clipdrop-id.mkv"),
    ],
)
def test_download_filename_is_sanitised(
    video_id: str, height: int | None, ext: str, expected: str
) -> None:
    assert build_download_filename(video_id, height, ext) == expected


def test_download_filename_is_length_bounded() -> None:
    name = build_download_filename("9" * 200, 1080, "mp4")
    assert len(name) <= 64
    assert name.endswith(".mp4")
