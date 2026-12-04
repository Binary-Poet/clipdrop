"""Format selection, watermark reporting, merge planning and container sniffing."""

from __future__ import annotations

from typing import Any

import pytest

from app.services.errors import AppError, ErrorCode
from app.services.format_selector import (
    detect_watermark,
    filter_playable,
    merge_container,
    plan_download,
    select_best_audio,
    select_best_video,
    sniff_container,
    stream_url,
)


def fmt(**overrides: Any) -> dict[str, Any]:
    base = {
        "format_id": "play",
        "url": "https://media.test/stream",
        "ext": "mp4",
        "vcodec": "h264",
        "acodec": "aac",
        "height": 720,
        "width": 1280,
        "tbr": 1000,
        "filesize": 1_000_000,
        "source_preference": -1,
        "preference": -1,
    }
    base.update(overrides)
    return base


def test_unplayable_and_broken_formats_are_dropped() -> None:
    formats = [
        fmt(format_id="ok"),
        fmt(format_id="no-url", url=None),
        fmt(format_id="audio-only", vcodec="none"),
        fmt(format_id="bytevc2", vcodec="bytevc2", format_note="(UNPLAYABLE)", preference=-100),
        fmt(format_id="unplayable-note", format_note="UNPLAYABLE"),
        fmt(format_id="low-preference", preference=-100),
        fmt(format_id="drm", has_drm=True),
    ]
    assert [item["format_id"] for item in filter_playable(formats)] == ["ok"]


def test_highest_resolution_wins_over_progressive() -> None:
    formats = [
        fmt(format_id="progressive-720", height=720, acodec="aac"),
        fmt(format_id="video-only-1080", height=1080, acodec="none"),
    ]
    best = select_best_video(formats)
    assert best is not None
    assert best["format_id"] == "video-only-1080"


def test_progressive_wins_at_equal_resolution() -> None:
    formats = [
        fmt(format_id="video-only", height=1080, acodec="none", tbr=2000),
        fmt(format_id="progressive", height=1080, acodec="aac", tbr=1000),
    ]
    best = select_best_video(formats)
    assert best is not None
    assert best["format_id"] == "progressive"


def test_source_preference_and_bitrate_break_ties() -> None:
    formats = [
        fmt(format_id="api", height=1080, source_preference=-2, tbr=3000),
        fmt(format_id="direct", height=1080, source_preference=-1, tbr=1500),
    ]
    best = select_best_video(formats)
    assert best is not None
    assert best["format_id"] == "direct"


def test_watermark_is_only_reported_on_explicit_evidence() -> None:
    assert detect_watermark(fmt(format_note="watermarked")) == "watermarked"
    assert detect_watermark(fmt(format_note="Download video, watermarked")) == "watermarked"
    assert detect_watermark(fmt(format_id="download")) == "watermarked"
    assert detect_watermark(fmt(format_note="Direct video")) == "unknown"
    assert detect_watermark(fmt(format_id="download_addr", format_note="Download video")) == "unknown"


def test_audio_selection_prefers_aac() -> None:
    formats = [
        fmt(format_id="opus", vcodec="none", acodec="opus", ext="webm", abr=160),
        fmt(format_id="aac", vcodec="none", acodec="aac", ext="m4a", abr=128),
    ]
    best = select_best_audio(formats)
    assert best is not None
    assert best["format_id"] == "aac"


def test_merge_is_planned_only_for_video_without_audio() -> None:
    formats = [
        fmt(format_id="video", height=1080, acodec="none", vcodec="h264"),
        fmt(format_id="audio", vcodec="none", acodec="aac", ext="m4a", height=None, width=None),
    ]
    plan = plan_download(formats, ffmpeg_available=True)
    assert plan.needs_merge is True
    assert plan.ext == "mp4"
    assert plan.has_audio is True
    assert plan.acodec == "aac"
    assert plan.video["format_id"] == "video"
    assert plan.audio is not None and plan.audio["format_id"] == "audio"


def test_progressive_stream_never_needs_a_merge() -> None:
    plan = plan_download([fmt()], ffmpeg_available=True)
    assert plan.needs_merge is False
    assert plan.audio is None
    assert plan.ext == "mp4"
    assert plan.has_audio is True


def test_incompatible_codec_pair_uses_mkv() -> None:
    assert merge_container("h264", "aac") == "mp4"
    assert merge_container("h265", "aac") == "mp4"
    assert merge_container("vp9", "opus") == "mkv"
    assert merge_container("av1", "opus") == "mkv"


def test_missing_ffmpeg_falls_back_to_progressive() -> None:
    formats = [
        fmt(format_id="video-1080", height=1080, acodec="none"),
        fmt(format_id="progressive-720", height=720, acodec="aac"),
        fmt(format_id="audio", vcodec="none", acodec="aac", ext="m4a", height=None, width=None),
    ]
    plan = plan_download(formats, ffmpeg_available=False)
    assert plan.needs_merge is False
    assert plan.video["format_id"] == "progressive-720"
    assert plan.height == 720
    assert plan.degraded == "ffmpeg_unavailable"


def test_video_only_without_audio_stream_is_reported_honestly() -> None:
    plan = plan_download([fmt(acodec="none")], ffmpeg_available=True)
    assert plan.needs_merge is False
    assert plan.has_audio is False
    assert plan.degraded == "no_audio_stream"


def test_no_playable_format_is_a_parse_failure() -> None:
    with pytest.raises(AppError) as excinfo:
        plan_download([fmt(vcodec="none")], ffmpeg_available=True)
    assert excinfo.value.code is ErrorCode.PARSE_FAILED


def test_stream_url_requires_a_url() -> None:
    assert stream_url(fmt(url="https://media.test/a")) == "https://media.test/a"
    with pytest.raises(AppError) as excinfo:
        stream_url(fmt(url=""))
    assert excinfo.value.code is ErrorCode.PARSE_FAILED


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\x00\x00\x00\x18ftypisom" + b"\x00" * 16, "mp4"),
        (b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 16, "mov"),
        (b"\x1a\x45\xdf\xa3" + b"\x00" * 8 + b"webm" + b"\x00" * 8, "webm"),
        (b"\x1a\x45\xdf\xa3" + b"\x00" * 8 + b"matroska" + b"\x00" * 8, "mkv"),
        (b"\x1a\x45\xdf\xa3" + b"\x00" * 16, None),
        (b"not a container at all", None),
        (b"short", None),
    ],
)
def test_container_sniffing(head: bytes, expected: str | None) -> None:
    assert sniff_container(head) == expected
