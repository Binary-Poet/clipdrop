"""Response bodies. Field order matches the published API contract."""

from __future__ import annotations

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: bool = False
    error: ErrorDetail


class VideoInfo(BaseModel):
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


class InspectResponse(BaseModel):
    success: bool = True
    video: VideoInfo
    download_available: bool
    download_id: str


class CreateDownloadResponse(BaseModel):
    success: bool = True
    task_id: str
    status: str


class TaskErrorInfo(BaseModel):
    code: str
    message: str


class TaskFileInfo(BaseModel):
    filename: str
    ext: str
    size_bytes: int
    width: int | None
    height: int | None
    vcodec: str | None
    acodec: str | None
    watermark_status: str


class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    progress: int
    download_url: str | None
    error: TaskErrorInfo | None
    file: TaskFileInfo | None


class CancelResponse(BaseModel):
    success: bool = True
    task_id: str
    status: str


class HealthResponse(BaseModel):
    status: str
    version: str
