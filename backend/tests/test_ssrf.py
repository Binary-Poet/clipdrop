"""Address policy: every non-public destination must be refused."""

from __future__ import annotations

import pytest

from app.security import ssrf
from app.services.errors import AppError, ErrorCode


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.5.5.5",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",
    ],
)
def test_internal_addresses_are_blocked(address: str) -> None:
    assert ssrf.blocked_reason(address) is not None


@pytest.mark.parametrize(
    "address",
    ["8.8.8.8", "1.1.1.1", "2001:4860:4860::8888", "::ffff:8.8.8.8"],
)
def test_public_addresses_are_allowed(address: str) -> None:
    assert ssrf.blocked_reason(address) is None


def test_non_address_input_is_blocked() -> None:
    assert ssrf.blocked_reason("not-an-ip") == "invalid"


def test_assert_public_host_rejects_loopback() -> None:
    with pytest.raises(AppError) as excinfo:
        ssrf.assert_public_host("127.0.0.1")
    assert excinfo.value.code is ErrorCode.NETWORK_ERROR


def test_assert_public_host_rejects_metadata_address() -> None:
    with pytest.raises(AppError) as excinfo:
        ssrf.assert_public_host("169.254.169.254")
    assert excinfo.value.code is ErrorCode.NETWORK_ERROR


def test_assert_public_host_allows_public_literal() -> None:
    ssrf.assert_public_host("8.8.8.8")


def test_assert_public_host_requires_a_host() -> None:
    with pytest.raises(AppError) as excinfo:
        ssrf.assert_public_host("")
    assert excinfo.value.code is ErrorCode.INVALID_URL
