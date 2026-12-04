"""URL validation, normalisation and controlled short-link resolution."""

from __future__ import annotations

import httpx
import pytest

from app.security.url_guard import parse_input, resolve_short_link
from app.services.errors import AppError, ErrorCode

VIDEO_ID = "7712855210883829022"
CANONICAL = f"https://www.tiktok.com/@creator/video/{VIDEO_ID}"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (CANONICAL, CANONICAL),
        (f"https://tiktok.com/@creator/video/{VIDEO_ID}", CANONICAL),
        (f"https://m.tiktok.com/@creator/video/{VIDEO_ID}", CANONICAL),
        (f"http://m.tiktok.com/@creator/video/{VIDEO_ID}", CANONICAL),
        (f"https://tiktok.com/share/video/{VIDEO_ID}", f"https://www.tiktok.com/share/video/{VIDEO_ID}"),
        (f"https://m.tiktok.com/embed/{VIDEO_ID}", f"https://www.tiktok.com/embed/{VIDEO_ID}"),
        (f"{CANONICAL}?is_from_webapp=1&sender_device=pc#fragment", CANONICAL),
        (f"{CANONICAL}/", CANONICAL),
    ],
)
def test_canonical_urls_are_normalised(raw: str, expected: str) -> None:
    parsed = parse_input(raw)
    assert parsed.kind == "canonical"
    assert parsed.url == expected
    assert parsed.video_id == VIDEO_ID


@pytest.mark.parametrize(
    "raw",
    [
        "https://tiktok.com.evil.com/@a/video/1",
        "https://www.tiktok.com.evil.com/@a/video/1",
        "https://evil.tiktok.com/@a/video/1",
        "https://nottiktok.com/@a/video/1",
        "https://www.tiktok.com:8443/@a/video/1",
        "http://169.254.169.254/",
        "http://127.0.0.1:8000/@a/video/1",
    ],
)
def test_only_exact_hosts_are_accepted(raw: str) -> None:
    with pytest.raises(AppError) as excinfo:
        parse_input(raw)
    assert excinfo.value.code is ErrorCode.UNSUPPORTED_HOST


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not a url",
        "file:///etc/passwd",
        "ftp://www.tiktok.com/@a/video/1",
        "javascript:alert(1)",
        "https://user:pass@www.tiktok.com/@a/video/1",
        "https://www.tiktok.com/@creator",
        "https://www.tiktok.com/explore",
        "https://www.tiktok.com/@creator/photo/1",
        "https://www.tiktok.com/@creator/video/abc",
        "https://vm.tiktok.com/",
        "https://www.tiktok.com/t/",
        "https://www.tiktok.com/@creator/video/1\nhttps://evil.com",
    ],
)
def test_malformed_or_non_video_urls_are_rejected(raw: str) -> None:
    with pytest.raises(AppError) as excinfo:
        parse_input(raw)
    assert excinfo.value.code is ErrorCode.INVALID_URL


def test_overlong_url_is_rejected() -> None:
    with pytest.raises(AppError) as excinfo:
        parse_input("https://www.tiktok.com/@a/video/" + "1" * 4096)
    assert excinfo.value.code is ErrorCode.INVALID_URL


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://vm.tiktok.com/ZMrAbCdEf", "https://vm.tiktok.com/ZMrAbCdEf"),
        ("https://vt.tiktok.com/ZS8xYz/", "https://vt.tiktok.com/ZS8xYz"),
        ("https://www.tiktok.com/t/ZMrAbCdEf", "https://www.tiktok.com/t/ZMrAbCdEf"),
    ],
)
def test_short_links_are_classified(raw: str, expected: str) -> None:
    parsed = parse_input(raw)
    assert parsed.kind == "short"
    assert parsed.url == expected
    assert parsed.video_id is None


def _transport(routes: dict[str, tuple[int, dict[str, str]]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        status, headers = routes.get(str(request.url), (404, {}))
        return httpx.Response(status, headers=headers)

    return httpx.MockTransport(handler)


async def test_short_link_resolves_to_canonical_url() -> None:
    transport = _transport(
        {
            "https://vm.tiktok.com/abc123": (
                302,
                {"location": f"{CANONICAL}?is_from_webapp=1"},
            )
        }
    )
    resolved = await resolve_short_link(
        "https://vm.tiktok.com/abc123",
        transport=transport,
        check_host=lambda host: None,
    )
    assert resolved == CANONICAL


async def test_short_link_follows_relative_redirects_and_validates_every_hop() -> None:
    checked: list[str] = []
    transport = _transport(
        {
            "https://vm.tiktok.com/abc123": (301, {"location": "/t/second"}),
            "https://vm.tiktok.com/t/second": (302, {"location": CANONICAL}),
        }
    )

    def check_host(host: str) -> None:
        checked.append(host)

    resolved = await resolve_short_link(
        "https://vm.tiktok.com/abc123", transport=transport, check_host=check_host
    )
    assert resolved == CANONICAL
    assert checked == ["vm.tiktok.com", "vm.tiktok.com", "www.tiktok.com"]


async def test_redirect_to_foreign_host_is_rejected() -> None:
    transport = _transport(
        {"https://vm.tiktok.com/abc123": (302, {"location": "https://evil.example.com/x"})}
    )
    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/abc123",
            transport=transport,
            check_host=lambda host: None,
        )
    assert excinfo.value.code is ErrorCode.UNSUPPORTED_HOST


async def test_redirect_to_metadata_address_is_rejected() -> None:
    transport = _transport(
        {"https://vm.tiktok.com/abc123": (302, {"location": "http://169.254.169.254/"})}
    )
    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/abc123",
            transport=transport,
            check_host=lambda host: None,
        )
    assert excinfo.value.code is ErrorCode.UNSUPPORTED_HOST


async def test_address_policy_rejection_propagates() -> None:
    transport = _transport(
        {"https://vm.tiktok.com/abc123": (302, {"location": CANONICAL})}
    )

    def check_host(host: str) -> None:
        raise AppError(ErrorCode.NETWORK_ERROR, "目标地址被安全策略拒绝")

    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/abc123", transport=transport, check_host=check_host
        )
    assert excinfo.value.code is ErrorCode.NETWORK_ERROR


async def test_redirect_loop_is_bounded() -> None:
    routes = {
        f"https://vm.tiktok.com/hop{index}": (
            302,
            {"location": f"https://vm.tiktok.com/hop{index + 1}"},
        )
        for index in range(10)
    }
    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/hop0",
            transport=_transport(routes),
            check_host=lambda host: None,
        )
    assert excinfo.value.code is ErrorCode.PARSE_FAILED


async def test_missing_short_link_is_not_found() -> None:
    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/gone",
            transport=_transport({}),
            check_host=lambda host: None,
        )
    assert excinfo.value.code is ErrorCode.VIDEO_NOT_FOUND


async def test_non_canonical_landing_page_fails() -> None:
    transport = _transport({"https://vm.tiktok.com/abc123": (200, {})})
    with pytest.raises(AppError) as excinfo:
        await resolve_short_link(
            "https://vm.tiktok.com/abc123",
            transport=transport,
            check_host=lambda host: None,
        )
    assert excinfo.value.code is ErrorCode.PARSE_FAILED
