"""Streaming download of a single media URL to disk.

The file is never loaded into memory: bytes are written chunk by chunk
(64 KiB), the cancel flag is checked on every chunk and the size cap is
enforced both from ``Content-Length`` and from the byte counter. A partial file
is always removed when the transfer does not complete.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import httpx

from app.config import Settings
from app.security.net_guard import BlockedRequestError, HostGuard
from app.services.errors import AppError, ErrorCode

CHUNK_SIZE = 64 * 1024
MAX_FILENAME_LENGTH = 64
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9_.-]")

CookieEntry = tuple[str, str, str, str]  # name, value, domain, path


def build_cookie_header(cookies: Sequence[CookieEntry], host: str) -> str:
    """``Cookie`` header for ``host`` from captured session cookies.

    Only cookies whose domain covers ``host`` are included, so a session cookie
    issued for ``.tiktok.com`` is never sent to an unrelated allowlisted host.
    """

    if not cookies or not host:
        return ""
    target = host.strip().lower().rstrip(".")
    pairs: list[str] = []
    for name, value, domain, _path in cookies:
        cookie_name = str(name or "").strip()
        if not cookie_name:
            continue
        cookie_domain = str(domain or "").strip().lower().lstrip(".")
        if not cookie_domain:
            continue
        if target != cookie_domain and not target.endswith("." + cookie_domain):
            continue
        pairs.append(f"{cookie_name}={value}")
    return "; ".join(pairs)


def build_download_filename(video_id: str, height: int | None, ext: str) -> str:
    """``clipdrop-<video_id>-<height>p.<ext>`` restricted to ``[A-Za-z0-9_.-]``."""

    stem = f"clipdrop-{video_id}"
    if height:
        stem = f"{stem}-{int(height)}p"
    stem = _UNSAFE_FILENAME_CHARS.sub("_", stem)
    safe_ext = _UNSAFE_FILENAME_CHARS.sub("", ext or "") or "bin"
    budget = MAX_FILENAME_LENGTH - len(safe_ext) - 1
    if budget < 1:
        safe_ext = safe_ext[: MAX_FILENAME_LENGTH - 2]
        budget = MAX_FILENAME_LENGTH - len(safe_ext) - 1
    return f"{stem[:budget]}.{safe_ext}"


def _content_length(response: httpx.Response) -> int | None:
    raw = response.headers.get("content-length")
    if raw and raw.isdigit():
        return int(raw)
    return None


class StreamDownloader:
    def __init__(self, settings: Settings, guard: HostGuard) -> None:
        self._guard = guard
        self._default_max_bytes = settings.max_file_size_bytes
        self._timeout = httpx.Timeout(connect=15.0, read=30.0, write=30.0, pool=15.0)

    def create_client(self, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
        """Client that re-validates every request, including redirect targets."""

        async def validate(request: httpx.Request) -> None:
            self._check(str(request.url))

        return httpx.AsyncClient(
            follow_redirects=True,
            max_redirects=5,
            timeout=self._timeout,
            transport=transport,
            event_hooks={"request": [validate]},
        )

    def _check(self, url: str) -> None:
        try:
            self._guard.check_url(url)
        except BlockedRequestError as exc:
            raise AppError(ErrorCode.DOWNLOAD_FAILED, "下载源地址被安全策略拒绝") from exc

    async def download_to_file(
        self,
        client: httpx.AsyncClient,
        *,
        url: str,
        headers: Mapping[str, str] | None,
        dest: Path,
        cancel,
        on_progress: Callable[[int], None],
        progress_start: int = 0,
        progress_end: int = 100,
        max_bytes: int | None = None,
        cookies: Sequence[CookieEntry] | None = None,
    ) -> int:
        """Stream ``url`` into ``dest`` and return the number of bytes written."""

        limit = self._default_max_bytes if max_bytes is None else max_bytes
        self._check(url)

        request_headers = dict(headers or {})
        if cookies and not any(key.lower() == "cookie" for key in request_headers):
            cookie_header = build_cookie_header(cookies, httpx.URL(url).host)
            if cookie_header:
                request_headers["Cookie"] = cookie_header

        downloaded = 0
        completed = False
        try:
            async with client.stream("GET", url, headers=request_headers) as response:
                if response.status_code >= 400:
                    raise AppError(
                        ErrorCode.DOWNLOAD_FAILED,
                        f"下载失败（上游返回 {response.status_code}）",
                    )
                total = _content_length(response)
                if total is not None and total > limit:
                    raise AppError(ErrorCode.FILE_TOO_LARGE)

                with dest.open("wb") as handle:
                    async for chunk in response.aiter_bytes(CHUNK_SIZE):
                        if cancel.is_set():
                            raise AppError(ErrorCode.CANCELLED)
                        downloaded += len(chunk)
                        if downloaded > limit:
                            raise AppError(ErrorCode.FILE_TOO_LARGE)
                        handle.write(chunk)
                        if total:
                            ratio = min(1.0, downloaded / total)
                            span = progress_end - progress_start
                            on_progress(int(progress_start + span * ratio))
            completed = True
            return downloaded
        except httpx.HTTPError as exc:
            raise AppError(ErrorCode.DOWNLOAD_FAILED, "下载失败，请检查网络后重试") from exc
        finally:
            if not completed:
                dest.unlink(missing_ok=True)
