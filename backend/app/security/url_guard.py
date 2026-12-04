"""User-supplied URL validation, normalisation and controlled short-link resolution.

yt-dlp's TikTok extractor only matches ``www.tiktok.com``/``www.tiktokv.com``
video URLs and resolves short links itself with its own redirect handling, so
this module owns the whole pipeline:

1. validate scheme and exact host allowlist (no suffix matching);
2. rewrite ``tiktok.com``/``m.tiktok.com`` video paths to ``https://www.tiktok.com``;
3. resolve ``vm``/``vt``/``/t/`` short links ourselves, re-validating every hop
   (scheme, exact host allowlist, DNS/address policy);
4. hand yt-dlp nothing but a canonical ``https://www.tiktok.com/.../video/<id>`` URL.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.security import ssrf
from app.services.errors import AppError, ErrorCode, app_error_for_status

logger = logging.getLogger("clipdrop.security.url_guard")

SITE_HOSTS = frozenset(
    {
        "tiktok.com",
        "www.tiktok.com",
        "m.tiktok.com",
        "vm.tiktok.com",
        "vt.tiktok.com",
    }
)
SHORT_LINK_HOSTS = frozenset({"vm.tiktok.com", "vt.tiktok.com"})
CANONICAL_HOSTS = frozenset({"tiktok.com", "www.tiktok.com", "m.tiktok.com"})

MAX_URL_LENGTH = 2048
MAX_RESOLVE_HOPS = 5
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
RESOLVE_TIMEOUT_SECONDS = 10.0

_CANONICAL_PATH_PATTERNS = (
    re.compile(r"^/@[\w.\-]+/video/(?P<id>\d+)$"),
    re.compile(r"^/share/video/(?P<id>\d+)$"),
    re.compile(r"^/embed/(?P<id>\d+)$"),
)
_WWW_SHORT_PATH_PATTERN = re.compile(r"^/t/(?P<id>[A-Za-z0-9]+)$")
_SHORT_HOST_PATH_PATTERN = re.compile(r"^/(?P<id>[A-Za-z0-9]+)$")

_RESOLVE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass(frozen=True)
class ParsedUrl:
    """Result of input validation.

    ``kind`` is ``"canonical"`` when the URL can be handed to yt-dlp as-is, or
    ``"short"`` when it must go through :func:`resolve_short_link` first.
    """

    kind: str
    url: str
    video_id: str | None


def _split(raw: str) -> tuple[str, str, str]:
    """Validate scheme/host/port and return ``(scheme, host, path)``."""

    if not isinstance(raw, str):
        raise AppError(ErrorCode.INVALID_URL)
    candidate = raw.strip()
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        raise AppError(ErrorCode.INVALID_URL)
    if any(ord(char) < 32 or ord(char) == 127 for char in candidate):
        raise AppError(ErrorCode.INVALID_URL)

    try:
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError as exc:
        raise AppError(ErrorCode.INVALID_URL) from exc

    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise AppError(ErrorCode.INVALID_URL, "仅支持 http/https 链接")
    if parts.username or parts.password:
        raise AppError(ErrorCode.INVALID_URL, "链接格式不正确")
    if not host:
        raise AppError(ErrorCode.INVALID_URL, "链接缺少主机名")
    if host not in SITE_HOSTS:
        raise AppError(ErrorCode.UNSUPPORTED_HOST)
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        raise AppError(ErrorCode.UNSUPPORTED_HOST)

    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return scheme, host, path


def _match_canonical(path: str) -> str | None:
    for pattern in _CANONICAL_PATH_PATTERNS:
        match = pattern.match(path)
        if match:
            return match.group("id")
    return None


def parse_input(raw: str) -> ParsedUrl:
    """Validate a user-supplied URL and classify it as canonical or short."""

    _scheme, host, path = _split(raw)

    if host in CANONICAL_HOSTS:
        video_id = _match_canonical(path)
        if video_id:
            return ParsedUrl("canonical", f"https://www.tiktok.com{path}", video_id)

    if host in SHORT_LINK_HOSTS:
        match = _SHORT_HOST_PATH_PATTERN.match(path)
        if match:
            return ParsedUrl("short", f"https://{host}{path}", None)

    if host == "www.tiktok.com":
        match = _WWW_SHORT_PATH_PATTERN.match(path)
        if match:
            return ParsedUrl("short", f"https://www.tiktok.com{path}", None)

    raise AppError(ErrorCode.INVALID_URL, "链接不是有效的 TikTok 视频地址")


def _require_canonical(url: str) -> str:
    _scheme, host, path = _split(url)
    if host != "www.tiktok.com" or not _match_canonical(path):
        raise AppError(ErrorCode.PARSE_FAILED, "短链解析失败：未跳转到视频页面")
    return f"https://www.tiktok.com{path}"


async def resolve_short_link(
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    check_host: Callable[[str], None] = ssrf.assert_public_host,
    timeout: float = RESOLVE_TIMEOUT_SECONDS,
) -> str:
    """Follow a TikTok short link without automatic redirects.

    Every hop is re-validated (scheme, exact host allowlist, address policy)
    before it is requested, and a hop that is already canonical is returned
    without a further request. The result is always a canonical video URL.
    """

    current = url
    try:
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=timeout,
            transport=transport,
            headers=_RESOLVE_HEADERS,
        ) as client:
            for _hop in range(MAX_RESOLVE_HOPS):
                _scheme, host, path = _split(current)
                check_host(host)
                if host == "www.tiktok.com" and _match_canonical(path):
                    return f"https://www.tiktok.com{path}"

                async with client.stream("GET", current) as response:
                    status = response.status_code
                    location = response.headers.get("location")

                if status in REDIRECT_STATUSES:
                    if not location:
                        raise AppError(ErrorCode.PARSE_FAILED, "短链解析失败")
                    current = urljoin(current, location)
                    continue
                if status >= 400:
                    raise app_error_for_status(status)
                return _require_canonical(current)
    except httpx.HTTPError as exc:
        raise AppError(ErrorCode.NETWORK_ERROR, "短链解析失败，请检查网络后重试") from exc

    raise AppError(ErrorCode.PARSE_FAILED, "短链跳转次数过多")
