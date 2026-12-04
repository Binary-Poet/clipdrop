"""In-memory task domain objects.

State lives only in this process: a restart loses every task and the temporary
directory is wiped, so an unknown ``task_id`` is always a 404.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class TaskStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    EXPIRED = "expired"


ACTIVE_STATUSES = frozenset({TaskStatus.QUEUED, TaskStatus.PROCESSING})


@dataclass(frozen=True)
class VideoMeta:
    title: str
    thumbnail: str | None
    duration: float | None
    width: int | None
    height: int | None
    format: str
    watermark_status: str
    vcodec: str | None
    acodec: str | None
    has_audio: bool
    needs_merge: bool
    filesize: int | None


@dataclass(frozen=True)
class InspectRecord:
    """Everything a download task needs, captured at inspect time.

    ``cookies`` holds the anonymous session cookies issued by TikTok while the
    public page was loaded; the video CDN rejects downloads without them.
    ``expires_at`` is a monotonic deadline owned by the inspect store.
    """

    download_id: str
    video_id: str
    video_url: str
    video_headers: dict[str, str]
    audio_url: str | None
    audio_headers: dict[str, str] | None
    ext: str
    needs_merge: bool
    watermark_status: str
    meta: VideoMeta
    expires_at: float = 0.0
    cookies: tuple[tuple[str, str, str, str], ...] = ()


@dataclass(frozen=True)
class TaskError:
    code: str
    message: str


@dataclass(frozen=True)
class TaskFile:
    filename: str
    ext: str
    size_bytes: int
    width: int | None
    height: int | None
    vcodec: str | None
    acodec: str | None
    watermark_status: str


@dataclass
class Task:
    task_id: str
    client_ip: str
    download_id: str
    record: InspectRecord
    created_at: float
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    status: TaskStatus = TaskStatus.QUEUED
    progress: int = 0
    error: TaskError | None = None
    file: TaskFile | None = None
    file_path: Path | None = None
    file_size: int = 0
    terminal_at: float | None = None
    stream_count: int = 0
    stream_started_at: float | None = None
    stream_aborted: bool = False
