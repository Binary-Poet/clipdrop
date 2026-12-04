"""Download task endpoints: create, poll, stream the payload, cancel."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.models.requests import CreateDownloadRequest
from app.models.responses import (
    CancelResponse,
    CreateDownloadResponse,
    TaskErrorInfo,
    TaskFileInfo,
    TaskStatusResponse,
)
from app.models.task import ACTIVE_STATUSES, Task, TaskError, TaskStatus
from app.security.client_ip import resolve_client_ip
from app.services.errors import AppError, ErrorCode
from app.tasks.store import TaskStore

router = APIRouter(prefix="/downloads", tags=["downloads"])

CHUNK_SIZE = 64 * 1024
MEDIA_TYPES = {
    "mp4": "video/mp4",
    "mkv": "video/x-matroska",
    "webm": "video/webm",
    "mov": "video/quicktime",
}


def _status_response(task: Task) -> TaskStatusResponse:
    file_info = task.file
    return TaskStatusResponse(
        task_id=task.task_id,
        status=task.status.value,
        progress=task.progress,
        download_url=(
            f"/api/v1/downloads/{task.task_id}/file"
            if task.status is TaskStatus.COMPLETED and task.file_path is not None
            else None
        ),
        error=(
            TaskErrorInfo(code=task.error.code, message=task.error.message)
            if task.error is not None
            else None
        ),
        file=(
            TaskFileInfo(
                filename=file_info.filename,
                ext=file_info.ext,
                size_bytes=file_info.size_bytes,
                width=file_info.width,
                height=file_info.height,
                vcodec=file_info.vcodec,
                acodec=file_info.acodec,
                watermark_status=file_info.watermark_status,
            )
            if file_info is not None
            else None
        ),
    )


async def _stream_payload(store: TaskStore, task: Task, path: Path):
    """Stream the payload; the store decides whether it may be deleted."""

    finished = False
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(CHUNK_SIZE)
                if not chunk:
                    break
                yield chunk
        finished = True
    finally:
        store.finish_stream(task, completed=finished)


@router.post("", response_model=CreateDownloadResponse)
async def create_download(body: CreateDownloadRequest, request: Request) -> CreateDownloadResponse:
    runtime = request.app.state.runtime
    settings = runtime.settings

    record = runtime.inspect_store.get(body.download_id)
    if record is None:
        raise AppError(ErrorCode.DOWNLOAD_NOT_FOUND)

    client_ip = resolve_client_ip(request, settings.trusted_proxy_hops)
    if runtime.task_store.active_for_ip(client_ip) >= settings.max_concurrent_downloads:
        raise AppError(ErrorCode.CONCURRENCY_LIMIT)
    if not runtime.task_store.enforce_budget():
        raise AppError(ErrorCode.SERVER_BUSY)

    task = runtime.task_store.create(
        client_ip=client_ip, download_id=body.download_id, record=record
    )
    if not runtime.queue.try_put(task):
        runtime.task_store.discard(task)
        raise AppError(ErrorCode.SERVER_BUSY)

    return CreateDownloadResponse(task_id=task.task_id, status=task.status.value)


@router.get("/{task_id}", response_model=TaskStatusResponse)
async def get_task(task_id: str, request: Request) -> TaskStatusResponse:
    store = request.app.state.runtime.task_store
    task = store.get(task_id)
    if task is None:
        raise AppError(ErrorCode.TASK_NOT_FOUND)
    store.expire_if_due(task)
    return _status_response(task)


@router.get("/{task_id}/file")
async def download_file(task_id: str, request: Request) -> StreamingResponse:
    store = request.app.state.runtime.task_store
    task = store.get(task_id)
    if task is None:
        raise AppError(ErrorCode.TASK_NOT_FOUND)
    if store.expire_if_due(task) or task.status is TaskStatus.EXPIRED:
        raise AppError(ErrorCode.TASK_EXPIRED)
    if task.status is not TaskStatus.COMPLETED or task.file_path is None or task.file is None:
        raise AppError(ErrorCode.TASK_NOT_READY)

    path = task.file_path
    try:
        size = path.stat().st_size
    except OSError:
        store.expire(task)
        raise AppError(ErrorCode.TASK_EXPIRED) from None

    store.begin_stream(task)
    headers = {
        "Content-Disposition": f'attachment; filename="{task.file.filename}"',
        "Content-Length": str(size),
        "Cache-Control": "no-store",
    }
    return StreamingResponse(
        _stream_payload(store, task, path),
        media_type=MEDIA_TYPES.get(task.file.ext, "application/octet-stream"),
        headers=headers,
    )


@router.post("/{task_id}/cancel", response_model=CancelResponse)
async def cancel_task(task_id: str, request: Request) -> CancelResponse:
    store = request.app.state.runtime.task_store
    task = store.get(task_id)
    if task is None:
        raise AppError(ErrorCode.TASK_NOT_FOUND)
    if task.status not in ACTIVE_STATUSES:
        raise AppError(ErrorCode.TASK_NOT_CANCELLABLE)

    task.cancel_event.set()
    if task.status is TaskStatus.QUEUED:
        cancelled = AppError(ErrorCode.CANCELLED)
        store.mark_failed(
            task, TaskError(code=cancelled.code.value, message=cancelled.message)
        )

    return CancelResponse(task_id=task.task_id, status=task.status.value)
