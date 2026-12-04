"""Error taxonomy: status mapping and exception classification."""

from __future__ import annotations

import httpx
import pytest
from yt_dlp.networking.exceptions import HTTPError as YtdlpHTTPError
from yt_dlp.networking.exceptions import TransportError
from yt_dlp.utils import (
    DownloadError,
    ExtractorError,
    GeoRestrictedError,
    UnavailableVideoError,
)

from app.security.net_guard import BlockedRequestError
from app.services.errors import (
    AppError,
    ErrorCode,
    app_error_for_status,
    classify_download_error,
    classify_extraction_error,
    strip_query,
)
from app.services.remux import RemuxError


class _StubResponse:
    def __init__(self, status: int, reason: str = "reason") -> None:
        self.status = status
        self.reason = reason

    def close(self) -> None:  # pragma: no cover - never used here
        pass


def _wrapped(exc: BaseException) -> DownloadError:
    """Mimic how yt-dlp re-raises extractor failures."""

    return DownloadError(f"ERROR: {exc}", (type(exc), exc, None))


def test_strip_query_removes_credentials_query_and_fragment() -> None:
    assert (
        strip_query("https://www.tiktok.com/@a/video/1?token=secret#frag")
        == "https://www.tiktok.com/@a/video/1"
    )
    assert strip_query("https://user:pw@host/path?a=b") == "https://host/path"
    assert strip_query("https://host:8443/path") == "https://host:8443/path"
    assert strip_query("not a url") == "-"
    assert strip_query(None) == "-"


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (404, ErrorCode.VIDEO_NOT_FOUND),
        (410, ErrorCode.VIDEO_NOT_FOUND),
        (401, ErrorCode.PRIVATE_VIDEO),
        (403, ErrorCode.IP_BLOCKED),
        (429, ErrorCode.NETWORK_ERROR),
        (500, ErrorCode.NETWORK_ERROR),
    ],
)
def test_status_mapping(status: int, code: ErrorCode) -> None:
    assert app_error_for_status(status).code is code


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (404, ErrorCode.VIDEO_NOT_FOUND),
        (401, ErrorCode.PRIVATE_VIDEO),
        (403, ErrorCode.IP_BLOCKED),
        (503, ErrorCode.NETWORK_ERROR),
    ],
)
def test_extraction_http_errors_are_classified_by_status(status: int, code: ErrorCode) -> None:
    error = classify_extraction_error(_wrapped(YtdlpHTTPError(_StubResponse(status))))
    assert error.code is code


def test_transport_failure_is_a_network_error() -> None:
    error = classify_extraction_error(_wrapped(TransportError("connection reset")))
    assert error.code is ErrorCode.NETWORK_ERROR


def test_httpx_failure_is_a_network_error() -> None:
    error = classify_extraction_error(httpx.ConnectError("boom"))
    assert error.code is ErrorCode.NETWORK_ERROR


def test_guard_rejection_is_a_network_error() -> None:
    error = classify_extraction_error(BlockedRequestError("https://evil.test/x", "host"))
    assert error.code is ErrorCode.NETWORK_ERROR


def test_geo_restriction_is_reported_as_ip_blocked() -> None:
    error = classify_extraction_error(_wrapped(GeoRestrictedError("not available")))
    assert error.code is ErrorCode.IP_BLOCKED


def test_unavailable_video_is_not_found() -> None:
    error = classify_extraction_error(_wrapped(UnavailableVideoError("gone")))
    assert error.code is ErrorCode.VIDEO_NOT_FOUND


@pytest.mark.parametrize(
    "message",
    [
        "You do not have permission to view this post. Log into an account that has access",
        "TikTok is requiring login for access to this content",
        "This post may not be comfortable for some audiences. Log in for access",
    ],
)
def test_login_required_messages_map_to_private_video(message: str) -> None:
    error = classify_extraction_error(_wrapped(ExtractorError(message, expected=True)))
    assert error.code is ErrorCode.PRIVATE_VIDEO


def test_blocked_ip_message_is_recognised() -> None:
    error = classify_extraction_error(
        _wrapped(ExtractorError("Your IP address is blocked from accessing this post", expected=True))
    )
    assert error.code is ErrorCode.IP_BLOCKED


def test_missing_video_status_is_not_found() -> None:
    error = classify_extraction_error(
        _wrapped(ExtractorError("Video not available, status code 10215", expected=True))
    )
    assert error.code is ErrorCode.VIDEO_NOT_FOUND


def test_unsupported_url_is_a_parse_failure() -> None:
    error = classify_extraction_error(_wrapped(ExtractorError("Unsupported URL: x", expected=True)))
    assert error.code is ErrorCode.PARSE_FAILED


def test_unknown_extraction_failure_is_internal() -> None:
    error = classify_extraction_error(ValueError("unexpected"))
    assert error.code is ErrorCode.INTERNAL_ERROR


def test_app_errors_pass_through_unchanged() -> None:
    original = AppError(ErrorCode.UNSUPPORTED_HOST)
    assert classify_extraction_error(original) is original


def test_download_timeout_is_classified() -> None:
    assert classify_download_error(TimeoutError()).code is ErrorCode.DOWNLOAD_TIMEOUT
    assert classify_download_error(httpx.ConnectTimeout("slow")).code is ErrorCode.DOWNLOAD_TIMEOUT


def test_download_failures_are_classified() -> None:
    assert classify_download_error(httpx.ConnectError("boom")).code is ErrorCode.DOWNLOAD_FAILED
    assert classify_download_error(RemuxError("ffmpeg")).code is ErrorCode.DOWNLOAD_FAILED
    assert classify_download_error(OSError("disk")).code is ErrorCode.DOWNLOAD_FAILED
    assert (
        classify_download_error(BlockedRequestError("https://x/y", "host")).code
        is ErrorCode.DOWNLOAD_FAILED
    )


def test_unknown_download_failure_is_internal() -> None:
    assert classify_download_error(ValueError("unexpected")).code is ErrorCode.INTERNAL_ERROR


def test_download_app_errors_pass_through() -> None:
    original = AppError(ErrorCode.FILE_TOO_LARGE)
    assert classify_download_error(original) is original


def test_client_payload_never_contains_a_traceback() -> None:
    error = classify_extraction_error(_wrapped(ExtractorError("boom", expected=False)))
    assert "Traceback" not in error.message
    assert error.status_code == 422
