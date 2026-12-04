"""Offline tests for extraction metadata normalisation (no network access)."""

from __future__ import annotations

from app.services.extractor import _pick_thumbnail, _to_extracted


def _info(**overrides):
    base = {
        "id": "7714103616696667423",
        "title": "example",
        "duration": 39,
        "formats": [{"url": "https://cdn.example/v.mp4", "vcodec": "h264", "acodec": "aac"}],
        "http_headers": {"User-Agent": "ua"},
    }
    base.update(overrides)
    return base


def test_direct_thumbnail_wins():
    info = _info(thumbnail="https://cdn.example/direct.jpg")
    assert _pick_thumbnail(info) == "https://cdn.example/direct.jpg"


def test_origin_cover_preferred_over_plain_and_dynamic():
    info = _info(
        thumbnails=[
            {"id": "cover", "url": "https://cdn.example/cover.jpg", "preference": -1},
            {"id": "dynamicCover", "url": "https://cdn.example/dynamic.webp", "preference": -2},
            {"id": "originCover", "url": "https://cdn.example/origin.jpg", "preference": -1},
        ]
    )
    assert _pick_thumbnail(info) == "https://cdn.example/origin.jpg"


def test_plain_cover_used_when_origin_missing():
    info = _info(
        thumbnails=[
            {"id": "dynamicCover", "url": "https://cdn.example/dynamic.webp", "preference": -2},
            {"id": "cover", "url": "https://cdn.example/cover.jpg", "preference": -1},
        ]
    )
    assert _pick_thumbnail(info) == "https://cdn.example/cover.jpg"


def test_unknown_ids_fall_back_to_highest_preference():
    info = _info(
        thumbnails=[
            {"id": "a", "url": "https://cdn.example/a.jpg", "preference": -5},
            {"id": "b", "url": "https://cdn.example/b.jpg", "preference": 0},
        ]
    )
    assert _pick_thumbnail(info) == "https://cdn.example/b.jpg"


def test_missing_or_malformed_thumbnails_return_none():
    assert _pick_thumbnail(_info()) is None
    assert _pick_thumbnail(_info(thumbnails="not-a-list")) is None
    assert _pick_thumbnail(_info(thumbnails=[{"id": "cover"}, {"url": "   "}])) is None
    assert _pick_thumbnail(_info(thumbnail="   ")) is None


def test_extracted_video_carries_resolved_thumbnail():
    extracted = _to_extracted(
        _info(thumbnails=[{"id": "originCover", "url": "https://cdn.example/origin.jpg"}]),
        "https://www.tiktok.com/@tiktok/video/7714103616696667423",
    )
    assert extracted.thumbnail == "https://cdn.example/origin.jpg"
    assert extracted.video_id == "7714103616696667423"
    assert extracted.duration == 39.0
    assert len(extracted.formats) == 1
