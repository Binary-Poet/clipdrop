"""Shared test fixtures.

Nothing here touches the network: outbound hosts are resolved through a stub
that returns a public address, and HTTP is served by ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.models.task import InspectRecord, VideoMeta  # noqa: E402
from app.security import ssrf  # noqa: E402
from app.security.net_guard import HostGuard  # noqa: E402
from app.services.remux import CommandResult  # noqa: E402

MEDIA_HOST = "media.test"
MEDIA_URL = f"https://{MEDIA_HOST}/video.mp4"
AUDIO_URL = f"https://{MEDIA_HOST}/audio.m4a"
MP4_HEAD = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        tmp_root=tmp_path / "tmp",
        static_dir=tmp_path / "static",
        rate_limit_per_minute=3,
        max_concurrent_downloads=2,
        queue_maxsize=2,
        worker_count=1,
        max_file_size_mb=1,
        task_ttl_seconds=60,
        inspect_ttl_seconds=60,
        download_timeout_seconds=5,
        trusted_proxy_hops=0,
    )


@pytest.fixture
def guard(monkeypatch: pytest.MonkeyPatch) -> HostGuard:
    """Real host guard whose DNS resolution is stubbed to a public address."""

    monkeypatch.setattr(ssrf, "resolve_addresses", lambda host: ["8.8.8.8"])
    return HostGuard(["*.tiktok.com", "tiktokcdn*.com", MEDIA_HOST])


@pytest.fixture
def record() -> InspectRecord:
    return InspectRecord(
        download_id="download-token",
        video_id="7712855210883829022",
        video_url=MEDIA_URL,
        video_headers={"Referer": "https://www.tiktok.com/"},
        audio_url=None,
        audio_headers=None,
        ext="mp4",
        needs_merge=False,
        watermark_status="unknown",
        meta=VideoMeta(
            title="clip",
            thumbnail=None,
            duration=12.0,
            width=1080,
            height=1920,
            format="mp4",
            watermark_status="unknown",
            vcodec="h264",
            acodec="aac",
            has_audio=True,
            needs_merge=False,
            filesize=1024,
        ),
    )


def media_transport(payload: bytes = MP4_HEAD) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=payload, headers={"content-length": str(len(payload))}
        )

    return httpx.MockTransport(handler)


class FakeMediaRunner:
    """Stands in for the ffmpeg/ffprobe subprocess boundary."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    async def run(self, args: list[str]) -> CommandResult:
        self.commands.append(args)
        if args[0].endswith("ffprobe"):
            payload = {
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
                    {"codec_type": "audio", "codec_name": "aac"},
                ]
            }
            return CommandResult(0, json.dumps(payload), "")
        Path(args[-1]).write_bytes(MP4_HEAD)
        return CommandResult(0, "", "")
