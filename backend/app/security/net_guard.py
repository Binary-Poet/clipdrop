"""Defense in depth for every request yt-dlp issues during extraction.

``GuardedYoutubeDL`` swaps yt-dlp's request director for one that validates the
scheme, the host (exact TikTok site hosts or the configured media CDN
allowlist) and every resolved address before the request is handed to the
underlying handler. Rejections fail closed by raising ``BlockedRequestError``;
only the host is logged, never query strings.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.networking.common import RequestDirector

from app.security import ssrf
from app.security.url_guard import SITE_HOSTS

logger = logging.getLogger("clipdrop.security.net_guard")


class BlockedRequestError(Exception):
    """Raised when an outbound request targets a host or address we refuse."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"blocked outbound request ({reason})")
        self.url = url
        self.reason = reason


def compile_host_pattern(pattern: str) -> re.Pattern[str]:
    """Compile one allowlist entry.

    ``*.example.com`` matches one or more labels below ``example.com``;
    ``prefix*.example.com`` matches ``*`` inside a single label; anything else
    is an exact host match. Patterns are anchored, so ``example.com.evil.net``
    never matches.
    """

    cleaned = pattern.strip().lower().rstrip(".")
    if not cleaned:
        raise ValueError("empty host pattern")
    if cleaned.startswith("*."):
        suffix = re.escape(cleaned[2:])
        return re.compile(rf"^(?:[a-z0-9-]+\.)+{suffix}$")
    escaped = re.escape(cleaned).replace(r"\*", r"[^.]*")
    return re.compile(rf"^{escaped}$")


class HostGuard:
    """Validates outbound URLs against the site and media host allowlists."""

    def __init__(self, media_patterns: Iterable[str]) -> None:
        self._media_patterns = tuple(compile_host_pattern(p) for p in media_patterns)

    def is_allowed_host(self, host: str) -> bool:
        if host in SITE_HOSTS:
            return True
        return any(pattern.match(host) for pattern in self._media_patterns)

    def check_url(self, url: str) -> None:
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower().rstrip(".")
            scheme = parts.scheme.lower()
        except ValueError as exc:
            raise BlockedRequestError(url, "malformed") from exc

        if scheme not in ("http", "https"):
            raise BlockedRequestError(url, "scheme")
        if not host:
            raise BlockedRequestError(url, "missing_host")
        if parts.username or parts.password:
            raise BlockedRequestError(url, "userinfo")
        if not self.is_allowed_host(host):
            logger.warning("blocked outbound request host=%s reason=not_allowlisted", host)
            raise BlockedRequestError(url, "host_not_allowlisted")

        try:
            addresses = ssrf.resolve_addresses(host)
        except Exception as exc:  # AppError from the resolver: fail closed.
            logger.warning("blocked outbound request host=%s reason=dns", host)
            raise BlockedRequestError(url, "dns") from exc
        if not addresses:
            logger.warning("blocked outbound request host=%s reason=dns", host)
            raise BlockedRequestError(url, "dns")
        for address in addresses:
            reason = ssrf.blocked_reason(address)
            if reason:
                logger.warning(
                    "blocked outbound request host=%s reason=address_%s", host, reason
                )
                raise BlockedRequestError(url, f"address_{reason}")


class GuardedRequestDirector(RequestDirector):
    """yt-dlp request director that validates every request before sending it."""

    def __init__(self, logger, verbose: bool = False, *, guard: HostGuard) -> None:
        super().__init__(logger, verbose)
        self._guard = guard

    def send(self, request):
        self._guard.check_url(request.url)
        return super().send(request)


class GuardedYoutubeDL(yt_dlp.YoutubeDL):
    """``YoutubeDL`` whose request director is guarded."""

    def __init__(self, params=None, *, guard: HostGuard) -> None:
        self._host_guard = guard
        super().__init__(params)

    def build_request_director(self, handlers, preferences=None):
        base = super().build_request_director(handlers, preferences)
        guarded = GuardedRequestDirector(base.logger, base.verbose, guard=self._host_guard)
        for handler in base.handlers.values():
            guarded.add_handler(handler)
        guarded.preferences.update(base.preferences)
        return guarded
