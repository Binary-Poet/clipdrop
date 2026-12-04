"""Address policy for outbound requests.

Every host that the backend contacts is resolved and every resolved address is
checked before the request is made. Loopback, private, link-local (including the
cloud metadata address 169.254.169.254), CGNAT, multicast and reserved ranges are
rejected, as are IPv4-mapped and NAT64-embedded variants of those ranges.
"""

from __future__ import annotations

import ipaddress
import logging
import socket

from app.services.errors import AppError, ErrorCode

logger = logging.getLogger("clipdrop.security.ssrf")

_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def _embedded_ipv4(address: IPAddress) -> ipaddress.IPv4Address | None:
    if not isinstance(address, ipaddress.IPv6Address):
        return None
    if address.ipv4_mapped is not None:
        return address.ipv4_mapped
    if address in _NAT64_PREFIX:
        return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return None


def blocked_reason(address: str) -> str | None:
    """Return a rejection reason for a literal address, or ``None`` when allowed."""

    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return "invalid"

    embedded = _embedded_ipv4(parsed)
    if embedded is not None:
        return blocked_reason(str(embedded))

    if parsed.is_loopback:
        return "loopback"
    if parsed.is_link_local:
        return "link_local"
    if parsed.is_multicast:
        return "multicast"
    if parsed.is_reserved:
        return "reserved"
    if parsed.is_private:
        return "private"
    if not parsed.is_global:
        return "not_global"
    return None


def resolve_addresses(host: str) -> list[str]:
    """Resolve a host name (or literal) to its addresses."""

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, ValueError) as exc:
        raise AppError(ErrorCode.NETWORK_ERROR, "无法解析目标主机，请检查网络后重试") from exc
    return sorted({str(info[4][0]) for info in infos})


def assert_public_host(host: str) -> None:
    """Resolve ``host`` and reject it when any address is not publicly routable."""

    if not host:
        raise AppError(ErrorCode.INVALID_URL, "链接缺少主机名")
    addresses = resolve_addresses(host)
    if not addresses:
        raise AppError(ErrorCode.NETWORK_ERROR, "无法解析目标主机，请检查网络后重试")
    for address in addresses:
        reason = blocked_reason(address)
        if reason:
            logger.warning("blocked outbound host=%s reason=%s", host, reason)
            raise AppError(ErrorCode.NETWORK_ERROR, "目标地址被安全策略拒绝")
