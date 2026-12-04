"""Stable error taxonomy, HTTP status mapping and exception classification.

Classification order is deliberate: our own errors pass through, then exception
types and HTTP status codes decide, and message substrings are only consulted
for yt-dlp ``ExtractorError``/``DownloadError`` instances whose upstream
semantics cannot be derived from a type (login required, blocked IP, missing
video). Tracebacks never leave the process; the client only sees
``{"success": false, "error": {"code", "message"}}``.
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from yt_dlp.networking.exceptions import HTTPError as YtdlpHTTPError
from yt_dlp.networking.exceptions import RequestError as YtdlpRequestError
from yt_dlp.utils import (
    DownloadError,
    ExtractorError,
    GeoRestrictedError,
    UnavailableVideoError,
)

logger = logging.getLogger("clipdrop.errors")


class ErrorCode(str, Enum):
    INVALID_URL = "INVALID_URL"
    UNSUPPORTED_HOST = "UNSUPPORTED_HOST"
    VIDEO_NOT_FOUND = "VIDEO_NOT_FOUND"
    PRIVATE_VIDEO = "PRIVATE_VIDEO"
    IP_BLOCKED = "IP_BLOCKED"
    PARSE_FAILED = "PARSE_FAILED"
    NETWORK_ERROR = "NETWORK_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    CONCURRENCY_LIMIT = "CONCURRENCY_LIMIT"
    SERVER_BUSY = "SERVER_BUSY"
    TASK_NOT_FOUND = "TASK_NOT_FOUND"
    TASK_EXPIRED = "TASK_EXPIRED"
    TASK_NOT_READY = "TASK_NOT_READY"
    TASK_NOT_CANCELLABLE = "TASK_NOT_CANCELLABLE"
    DOWNLOAD_NOT_FOUND = "DOWNLOAD_NOT_FOUND"
    DOWNLOAD_TIMEOUT = "DOWNLOAD_TIMEOUT"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
    CANCELLED = "CANCELLED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.INVALID_URL: "链接格式不正确，请粘贴完整的 TikTok 视频链接",
    ErrorCode.UNSUPPORTED_HOST: "仅支持 TikTok 视频链接",
    ErrorCode.VIDEO_NOT_FOUND: "视频不存在或已被删除",
    ErrorCode.PRIVATE_VIDEO: "该视频为私密内容，需要登录才能访问",
    ErrorCode.IP_BLOCKED: "当前 IP 被 TikTok 限制访问，无法解析该视频",
    ErrorCode.PARSE_FAILED: "视频解析失败，请稍后重试",
    ErrorCode.NETWORK_ERROR: "网络请求失败，请检查网络后重试",
    ErrorCode.RATE_LIMITED: "请求过于频繁，请稍后再试",
    ErrorCode.CONCURRENCY_LIMIT: "同时进行的下载任务过多，请等待当前任务完成",
    ErrorCode.SERVER_BUSY: "服务器繁忙，请稍后再试",
    ErrorCode.TASK_NOT_FOUND: "任务不存在",
    ErrorCode.TASK_EXPIRED: "任务已过期，文件已被清理",
    ErrorCode.TASK_NOT_READY: "任务尚未完成",
    ErrorCode.TASK_NOT_CANCELLABLE: "该任务无法取消",
    ErrorCode.DOWNLOAD_NOT_FOUND: "解析结果不存在或已过期，请重新解析",
    ErrorCode.DOWNLOAD_TIMEOUT: "下载超时，请重试",
    ErrorCode.FILE_TOO_LARGE: "视频文件超过大小上限",
    ErrorCode.DOWNLOAD_FAILED: "下载失败，请稍后重试",
    ErrorCode.CANCELLED: "任务已取消",
    ErrorCode.INTERNAL_ERROR: "服务器内部错误",
}

_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_URL: 400,
    ErrorCode.UNSUPPORTED_HOST: 400,
    ErrorCode.VIDEO_NOT_FOUND: 404,
    ErrorCode.PRIVATE_VIDEO: 403,
    ErrorCode.IP_BLOCKED: 403,
    ErrorCode.PARSE_FAILED: 422,
    ErrorCode.NETWORK_ERROR: 502,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.CONCURRENCY_LIMIT: 429,
    ErrorCode.SERVER_BUSY: 503,
    ErrorCode.TASK_NOT_FOUND: 404,
    ErrorCode.TASK_EXPIRED: 410,
    ErrorCode.TASK_NOT_READY: 409,
    ErrorCode.TASK_NOT_CANCELLABLE: 409,
    ErrorCode.DOWNLOAD_NOT_FOUND: 404,
    ErrorCode.DOWNLOAD_TIMEOUT: 504,
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.DOWNLOAD_FAILED: 502,
    ErrorCode.CANCELLED: 409,
    ErrorCode.INTERNAL_ERROR: 500,
}


class AppError(Exception):
    """Product error carrying a stable code, a client message and an HTTP status."""

    def __init__(
        self,
        code: ErrorCode,
        message: str | None = None,
        *,
        status_code: int | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES[code]
        self.status_code = status_code or _HTTP_STATUS[code]
        super().__init__(self.message)


def strip_query(url: str | None) -> str:
    """Return a log-safe URL: no userinfo, no query string, no fragment."""

    if not url:
        return "-"
    try:
        parts = urlsplit(url)
    except ValueError:
        return "-"
    if not parts.scheme or not parts.hostname:
        return "-"
    netloc = parts.hostname
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _log(code: ErrorCode, exc: BaseException, url: str | None) -> None:
    logger.warning(
        "failure code=%s exc=%s url=%s",
        code.value,
        type(exc).__name__,
        strip_query(url),
    )


def app_error_for_status(status: int) -> AppError:
    """Map an upstream HTTP status to a product error."""

    if status in (404, 410):
        return AppError(ErrorCode.VIDEO_NOT_FOUND)
    if status == 401:
        return AppError(ErrorCode.PRIVATE_VIDEO)
    if status == 403:
        return AppError(ErrorCode.IP_BLOCKED)
    return AppError(ErrorCode.NETWORK_ERROR)


def _exception_chain(exc: BaseException) -> list[BaseException]:
    """Breadth-first walk over wrapped exceptions (yt-dlp exc_info/cause, __cause__)."""

    chain: list[BaseException] = []
    seen: set[int] = set()
    pending: list[Any] = [exc]
    while pending:
        current = pending.pop(0)
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        chain.append(current)
        info = getattr(current, "exc_info", None)
        if isinstance(info, tuple) and len(info) == 3:
            pending.append(info[1])
        pending.append(getattr(current, "cause", None))
        pending.append(current.__cause__)
    return chain


def _message_text(exc: BaseException) -> str:
    parts = [str(exc)]
    orig = getattr(exc, "orig_msg", None)
    if isinstance(orig, str):
        parts.append(orig)
    return " ".join(parts).lower()


_LOGIN_MARKERS = (
    "requiring login",
    "log into an account",
    "log in for access",
    "only available for registered users",
    "do not have permission to view this post",
)
_IP_BLOCKED_MARKERS = ("ip address is blocked",)
_NOT_FOUND_MARKERS = ("video not available", "video is not available", "no video formats")
_UNSUPPORTED_MARKERS = ("unsupported url", "no suitable extractor")


def _classify_extractor_message(exc: BaseException) -> ErrorCode:
    text = _message_text(exc)
    if any(marker in text for marker in _LOGIN_MARKERS):
        return ErrorCode.PRIVATE_VIDEO
    if any(marker in text for marker in _IP_BLOCKED_MARKERS):
        return ErrorCode.IP_BLOCKED
    if any(marker in text for marker in _NOT_FOUND_MARKERS):
        return ErrorCode.VIDEO_NOT_FOUND
    if any(marker in text for marker in _UNSUPPORTED_MARKERS):
        return ErrorCode.PARSE_FAILED
    return ErrorCode.PARSE_FAILED


def classify_extraction_error(exc: BaseException, *, url: str | None = None) -> AppError:
    """Translate any inspect-stage exception into a product error."""

    from app.security.net_guard import BlockedRequestError

    chain = _exception_chain(exc)

    for item in chain:
        if isinstance(item, AppError):
            _log(item.code, exc, url)
            return item

    code = ErrorCode.INTERNAL_ERROR
    for item in chain:
        if isinstance(item, BlockedRequestError):
            code = ErrorCode.NETWORK_ERROR
            break
        if isinstance(item, YtdlpHTTPError):
            code = app_error_for_status(int(item.status or 0)).code
            break
        if isinstance(item, (YtdlpRequestError, httpx.HTTPError, OSError)):
            code = ErrorCode.NETWORK_ERROR
            break
        if isinstance(item, GeoRestrictedError):
            code = ErrorCode.IP_BLOCKED
            break
        if isinstance(item, UnavailableVideoError):
            code = ErrorCode.VIDEO_NOT_FOUND
            break
    else:
        for item in chain:
            if isinstance(item, (ExtractorError, DownloadError)):
                code = _classify_extractor_message(item)
                break

    _log(code, exc, url)
    return AppError(code)


def classify_download_error(exc: BaseException, *, url: str | None = None) -> AppError:
    """Translate any download-stage exception into a product error."""

    from app.security.net_guard import BlockedRequestError
    from app.services.remux import RemuxError

    chain = _exception_chain(exc)

    for item in chain:
        if isinstance(item, AppError):
            _log(item.code, exc, url)
            return item

    code = ErrorCode.INTERNAL_ERROR
    for item in chain:
        if isinstance(item, (TimeoutError, httpx.TimeoutException)):
            code = ErrorCode.DOWNLOAD_TIMEOUT
            break
        if isinstance(item, BlockedRequestError):
            code = ErrorCode.DOWNLOAD_FAILED
            break
        if isinstance(item, RemuxError):
            code = ErrorCode.DOWNLOAD_FAILED
            break
        if isinstance(item, (httpx.HTTPError, YtdlpRequestError, OSError)):
            code = ErrorCode.DOWNLOAD_FAILED
            break

    _log(code, exc, url)
    return AppError(code)
