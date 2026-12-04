"""API contract: validation, limits, error shape and payload streaming.

No test performs a real parse; every inspect request is rejected before any
network call, and task state is set up directly in the stores.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models.task import InspectRecord, TaskFile, TaskStatus
from app.services.downloader import build_download_filename

BASE_URL = "http://testserver"
PAYLOAD = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http:
        yield http


def assert_error(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"success", "error"}
    assert body["success"] is False
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    assert "Traceback" not in response.text


async def test_health_returns_exactly_two_keys(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.0.0"}


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("https://tiktok.com.evil.com/x", "UNSUPPORTED_HOST"),
        ("https://evil.tiktok.com/@a/video/1", "UNSUPPORTED_HOST"),
        ("http://169.254.169.254/", "UNSUPPORTED_HOST"),
        ("file:///etc/passwd", "INVALID_URL"),
        ("not a url", "INVALID_URL"),
        ("https://www.tiktok.com/explore", "INVALID_URL"),
    ],
)
async def test_inspect_rejects_unsupported_input(
    client: httpx.AsyncClient, url: str, code: str
) -> None:
    response = await client.post("/api/v1/videos/inspect", json={"url": url})
    assert_error(response, 400, code)


async def test_inspect_body_validation_is_reported_as_invalid_url(
    client: httpx.AsyncClient,
) -> None:
    assert_error(await client.post("/api/v1/videos/inspect", json={}), 400, "INVALID_URL")
    assert_error(
        await client.post("/api/v1/videos/inspect", json={"url": 123}), 400, "INVALID_URL"
    )
    assert_error(
        await client.post(
            "/api/v1/videos/inspect",
            content=b"{not json",
            headers={"content-type": "application/json"},
        ),
        400,
        "INVALID_URL",
    )


async def test_inspect_is_rate_limited_per_ip(client: httpx.AsyncClient) -> None:
    for _ in range(3):
        response = await client.post("/api/v1/videos/inspect", json={"url": "not a url"})
        assert response.status_code == 400
    assert_error(
        await client.post("/api/v1/videos/inspect", json={"url": "not a url"}),
        429,
        "RATE_LIMITED",
    )


async def test_unknown_task_is_not_found(client: httpx.AsyncClient) -> None:
    assert_error(await client.get("/api/v1/downloads/missing"), 404, "TASK_NOT_FOUND")
    assert_error(await client.get("/api/v1/downloads/missing/file"), 404, "TASK_NOT_FOUND")
    assert_error(await client.post("/api/v1/downloads/missing/cancel"), 404, "TASK_NOT_FOUND")


async def test_unknown_download_id_is_rejected(client: httpx.AsyncClient) -> None:
    assert_error(
        await client.post("/api/v1/downloads", json={"download_id": "nope"}),
        404,
        "DOWNLOAD_NOT_FOUND",
    )
    assert_error(await client.post("/api/v1/downloads", json={}), 404, "DOWNLOAD_NOT_FOUND")


async def test_per_ip_concurrency_limit(
    client: httpx.AsyncClient, app, record: InspectRecord
) -> None:
    runtime = app.state.runtime
    runtime.inspect_store.put(record)
    for _ in range(2):
        runtime.task_store.create(
            client_ip="127.0.0.1", download_id=record.download_id, record=record
        )

    assert_error(
        await client.post("/api/v1/downloads", json={"download_id": record.download_id}),
        429,
        "CONCURRENCY_LIMIT",
    )


async def test_full_queue_returns_server_busy(
    client: httpx.AsyncClient, app, record: InspectRecord
) -> None:
    runtime = app.state.runtime
    runtime.inspect_store.put(record)
    for index in range(2):
        task = runtime.task_store.create(
            client_ip=f"10.0.0.{index}", download_id=record.download_id, record=record
        )
        assert runtime.queue.try_put(task) is True

    assert_error(
        await client.post("/api/v1/downloads", json={"download_id": record.download_id}),
        503,
        "SERVER_BUSY",
    )


async def test_task_lifecycle_status_and_cancel(
    client: httpx.AsyncClient, app, record: InspectRecord
) -> None:
    runtime = app.state.runtime
    runtime.inspect_store.put(record)

    created = await client.post("/api/v1/downloads", json={"download_id": record.download_id})
    assert created.status_code == 200
    body = created.json()
    assert set(body) == {"success", "task_id", "status"}
    assert body["success"] is True
    assert body["status"] in ("queued", "processing")
    task_id = body["task_id"]

    status = await client.get(f"/api/v1/downloads/{task_id}")
    assert status.status_code == 200
    payload = status.json()
    assert set(payload) == {
        "task_id",
        "status",
        "progress",
        "download_url",
        "error",
        "file",
    }
    assert payload["task_id"] == task_id
    assert payload["status"] == "queued"
    assert payload["progress"] == 0
    assert payload["download_url"] is None
    assert payload["error"] is None
    assert payload["file"] is None

    assert_error(
        await client.get(f"/api/v1/downloads/{task_id}/file"), 409, "TASK_NOT_READY"
    )

    cancelled = await client.post(f"/api/v1/downloads/{task_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json() == {"success": True, "task_id": task_id, "status": "failed"}

    after = await client.get(f"/api/v1/downloads/{task_id}")
    assert after.json()["error"]["code"] == "CANCELLED"

    assert_error(
        await client.post(f"/api/v1/downloads/{task_id}/cancel"),
        409,
        "TASK_NOT_CANCELLABLE",
    )


async def test_completed_payload_is_streamed_then_expired(
    client: httpx.AsyncClient, app, record: InspectRecord
) -> None:
    runtime = app.state.runtime
    task = runtime.task_store.create(
        client_ip="127.0.0.1", download_id=record.download_id, record=record
    )
    path = runtime.task_store.tmp_root / task.task_id / "payload.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PAYLOAD)
    filename = build_download_filename(record.video_id, 1920, "mp4")
    task.file = TaskFile(
        filename=filename,
        ext="mp4",
        size_bytes=len(PAYLOAD),
        width=1080,
        height=1920,
        vcodec="h264",
        acodec="aac",
        watermark_status="unknown",
    )
    task.file_path = path
    task.file_size = len(PAYLOAD)
    task.status = TaskStatus.COMPLETED
    task.progress = 100

    status = await client.get(f"/api/v1/downloads/{task.task_id}")
    assert status.json()["download_url"] == f"/api/v1/downloads/{task.task_id}/file"
    assert status.json()["file"]["filename"] == filename

    response = await client.get(f"/api/v1/downloads/{task.task_id}/file")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.headers["content-disposition"] == f'attachment; filename="{filename}"'
    assert response.headers["cache-control"] == "no-store"
    assert int(response.headers["content-length"]) == len(PAYLOAD)
    assert response.content == PAYLOAD

    assert task.status is TaskStatus.EXPIRED
    assert not path.exists()
    assert_error(
        await client.get(f"/api/v1/downloads/{task.task_id}/file"), 410, "TASK_EXPIRED"
    )


def test_lifespan_starts_workers_and_wipes_temp_root(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok", "version": "1.0.0"}
        assert settings.tmp_root.is_dir()
        (settings.tmp_root / "leftover").mkdir(parents=True, exist_ok=True)
    assert not settings.tmp_root.exists()


def test_static_bundle_is_served_when_present(settings: Settings, tmp_path: Path) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html>clipdrop</html>", encoding="utf-8")
    app = create_app(settings.model_copy(update={"static_dir": static_dir}))

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/v1/health").status_code == 200
        assert_error(
            client.post("/api/v1/videos/inspect", json={"url": "not a url"}),
            400,
            "INVALID_URL",
        )
