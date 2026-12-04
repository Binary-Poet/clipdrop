"""Offline tests for download headers and streaming behaviour (no network)."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.config import Settings
from app.services.downloader import StreamDownloader, build_cookie_header


class _StubGuard:
    """Host guard stub: the real one resolves DNS, which tests must not do."""

    def check_url(self, url: str) -> None:  # noqa: D102 - stub
        return None


def _downloader() -> StreamDownloader:
    return StreamDownloader(Settings(), _StubGuard())


def test_cookie_header_matches_domain_and_subdomains():
    cookies = (
        ("ttwid", "abc", ".tiktok.com", "/"),
        ("tt_csrf_token", "def", "tiktok.com", "/"),
        ("other", "zzz", "example.com", "/"),
    )
    assert build_cookie_header(cookies, "v16-webapp-prime.us.tiktok.com") == (
        "ttwid=abc; tt_csrf_token=def"
    )
    assert build_cookie_header(cookies, "tiktok.com") == "ttwid=abc; tt_csrf_token=def"


def test_cookie_header_never_leaks_to_unrelated_hosts():
    cookies = (("ttwid", "abc", ".tiktok.com", "/"),)
    assert build_cookie_header(cookies, "v19.tiktokcdn-us.com") == ""
    assert build_cookie_header(cookies, "tiktok.com.evil.net") == ""
    assert build_cookie_header(cookies, "nottiktok.com") == ""


def test_cookie_header_ignores_malformed_entries():
    cookies = (("", "v", ".tiktok.com", "/"), ("name", "v", "", "/"), ("ok", "v", ".tiktok.com", "/"))
    assert build_cookie_header(cookies, "www.tiktok.com") == "ok=v"


def test_cookie_header_handles_empty_input():
    assert build_cookie_header((), "www.tiktok.com") == ""
    assert build_cookie_header((("a", "b", ".tiktok.com", "/"),), "") == ""


async def test_download_sends_session_cookies_and_keeps_referer(tmp_path):
    captured: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, content=b"x" * 1024, headers={"content-length": "1024"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dest = tmp_path / "payload.mp4"
    cookies = (("ttwid", "abc", ".tiktok.com", "/"), ("other", "zzz", "example.com", "/"))

    written = await _downloader().download_to_file(
        client,
        url="https://v16-webapp-prime.us.tiktok.com/video/1",
        headers={"Referer": "https://www.tiktok.com/"},
        dest=dest,
        cancel=asyncio.Event(),
        on_progress=lambda _value: None,
        cookies=cookies,
    )

    assert written == 1024
    assert captured["headers"]["cookie"] == "ttwid=abc"
    assert captured["headers"]["referer"] == "https://www.tiktok.com/"
    await client.aclose()


async def test_download_omits_cookies_for_unrelated_host(tmp_path):
    captured: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, content=b"y" * 16, headers={"content-length": "16"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dest = tmp_path / "payload.mp3"

    written = await _downloader().download_to_file(
        client,
        url="https://v19.tiktokcdn-us.com/audio/1",
        headers={"Referer": "https://www.tiktok.com/"},
        dest=dest,
        cancel=asyncio.Event(),
        on_progress=lambda _value: None,
        cookies=(("ttwid", "abc", ".tiktok.com", "/"),),
    )

    assert written == 16
    assert "cookie" not in captured["headers"]
    await client.aclose()


async def test_explicit_cookie_header_is_not_overwritten(tmp_path):
    captured: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, content=b"z" * 8, headers={"content-length": "8"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dest = tmp_path / "payload.mp4"

    await _downloader().download_to_file(
        client,
        url="https://www.tiktok.com/video/1",
        headers={"Cookie": "explicit=1"},
        dest=dest,
        cancel=asyncio.Event(),
        on_progress=lambda _value: None,
        cookies=(("ttwid", "abc", ".tiktok.com", "/"),),
    )

    assert captured["headers"]["cookie"] == "explicit=1"
    await client.aclose()


async def test_size_cap_aborts_and_removes_partial_file(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"a" * 4096, headers={"content-length": "4096"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dest = tmp_path / "payload.mp4"

    with pytest.raises(Exception) as excinfo:
        await _downloader().download_to_file(
            client,
            url="https://www.tiktok.com/video/1",
            headers={},
            dest=dest,
            cancel=asyncio.Event(),
            on_progress=lambda _value: None,
            max_bytes=1024,
        )

    assert getattr(excinfo.value, "code", None) is not None
    assert not dest.exists()
    await client.aclose()
