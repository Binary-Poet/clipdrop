"""yt-dlp extraction behind the outbound host guard.

Only canonical ``https://www.tiktok.com/.../video/<id>`` URLs reach this module,
extraction runs in a worker thread, no cookies are ever used and yt-dlp's own
format selection is bypassed (``process=False``) so that this application owns
format choice and no format is silently dropped by the library.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.security.net_guard import GuardedYoutubeDL, HostGuard
from app.services.errors import AppError, ErrorCode

logger = logging.getLogger("clipdrop.services.extractor")

_REJECTED_TYPES = frozenset({"url", "url_transparent", "playlist", "multi_video", "compat_list"})
_THUMBNAIL_ID_PRIORITY = ("origincover", "cover")


@dataclass(frozen=True)
class ExtractedVideo:
    video_id: str
    title: str
    thumbnail: str | None
    duration: float | None
    formats: list[dict[str, Any]]
    http_headers: dict[str, str]
    canonical_url: str
    cookies: tuple[tuple[str, str, str, str], ...] = ()


class _YdlLogger:
    """Routes yt-dlp output into our logger instead of stdout/stderr."""

    def debug(self, message: str) -> None:
        logger.debug("yt-dlp: %s", message)

    def warning(self, message: str) -> None:
        logger.warning("yt-dlp: %s", message)

    def error(self, message: str) -> None:
        logger.error("yt-dlp: %s", message)


class ExtractionService:
    def __init__(self, settings: Settings, guard: HostGuard) -> None:
        self._settings = settings
        self._guard = guard

    async def extract(self, canonical_url: str) -> ExtractedVideo:
        return await asyncio.to_thread(self._extract_sync, canonical_url)

    def _params(self) -> dict[str, Any]:
        return {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "no_color": True,
            "consoletitle": False,
            "skip_download": True,
            "noplaylist": True,
            "extract_flat": False,
            "cachedir": False,
            "enable_file_urls": False,
            "ignoreerrors": False,
            "cookiefile": None,
            "cookiesfrombrowser": None,
            "socket_timeout": self._settings.ytdlp_socket_timeout,
            "retries": self._settings.ytdlp_retries,
            "allowed_extractors": ["tiktok"],
            "logger": _YdlLogger(),
        }

    def _extract_sync(self, url: str) -> ExtractedVideo:
        with GuardedYoutubeDL(self._params(), guard=self._guard) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
            cookies = _capture_cookies(ydl)
        return _to_extracted(info, url, cookies)


def _capture_cookies(ydl: yt_dlp.YoutubeDL) -> tuple[tuple[str, str, str, str], ...]:
    """Anonymous session cookies of this extraction.

    TikTok's video CDN rejects requests that do not carry the session cookies
    issued while loading the public page (403 "Access Denied" otherwise), so
    they must travel with the download. Only cookies set by TikTok itself during
    this anonymous extraction are captured - no user credentials are ever used.
    """

    captured: list[tuple[str, str, str, str]] = []
    for cookie in ydl.cookiejar:
        name = str(cookie.name or "").strip()
        if not name:
            continue
        captured.append(
            (name, str(cookie.value or ""), str(cookie.domain or ""), str(cookie.path or "/"))
        )
    return tuple(captured)


def _pick_thumbnail(info: dict[str, Any]) -> str | None:
    """Best still cover image.

    With ``process=False`` yt-dlp does not derive ``thumbnail`` from the
    ``thumbnails`` list, so it is resolved here: the original cover wins over the
    plain cover, and the animated ``dynamicCover`` is never used because it is
    not a still image.
    """

    direct = info.get("thumbnail")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    thumbnails = info.get("thumbnails")
    if not isinstance(thumbnails, list):
        return None

    candidates = [
        item
        for item in thumbnails
        if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"].strip()
    ]
    if not candidates:
        return None

    for wanted in _THUMBNAIL_ID_PRIORITY:
        for item in candidates:
            if str(item.get("id") or "").strip().lower() == wanted:
                return item["url"].strip()

    def preference(item: dict[str, Any]) -> float:
        value = item.get("preference")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return float("-inf")
        return float(value)

    return max(candidates, key=preference)["url"].strip()


def _to_extracted(
    info: Any,
    url: str,
    cookies: tuple[tuple[str, str, str, str], ...] = (),
) -> ExtractedVideo:
    if not isinstance(info, dict):
        raise AppError(ErrorCode.PARSE_FAILED, "解析结果异常")
    result_type = info.get("_type")
    if result_type is not None and (result_type in _REJECTED_TYPES or result_type != "video"):
        raise AppError(ErrorCode.PARSE_FAILED, "解析结果不是单个视频")

    formats = [fmt for fmt in (info.get("formats") or []) if isinstance(fmt, dict)]
    if not formats:
        raise AppError(ErrorCode.PARSE_FAILED, "未找到可下载的视频流")

    video_id = str(info.get("id") or "").strip()
    if not video_id:
        raise AppError(ErrorCode.PARSE_FAILED, "解析结果缺少视频 ID")

    duration = info.get("duration")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        duration = None

    thumbnail = _pick_thumbnail(info)
    headers = {
        str(key): str(value)
        for key, value in (info.get("http_headers") or {}).items()
        if key and value is not None
    }

    return ExtractedVideo(
        video_id=video_id,
        title=str(info.get("title") or ""),
        thumbnail=thumbnail,
        duration=float(duration) if duration is not None else None,
        formats=formats,
        http_headers=headers,
        canonical_url=url,
        cookies=cookies,
    )
