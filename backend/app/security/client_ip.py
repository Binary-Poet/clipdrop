"""Client address resolution.

By default only the socket peer address is trusted and ``X-Forwarded-For`` is
ignored entirely, because a spoofed header would otherwise let a caller bypass
the per-IP rate limit and the per-IP concurrency limit. The header is parsed
only when ``TRUSTED_PROXY_HOPS`` is greater than zero, taking the entry that
many hops from the right.
"""

from __future__ import annotations

import ipaddress

from starlette.requests import Request

UNKNOWN_CLIENT = "unknown"


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def resolve_client_ip(request: Request, trusted_proxy_hops: int) -> str:
    peer = request.client.host if request.client and request.client.host else UNKNOWN_CLIENT
    if trusted_proxy_hops <= 0:
        return peer

    header = request.headers.get("x-forwarded-for")
    if not header:
        return peer

    entries = [item.strip() for item in header.split(",") if item.strip()]
    index = len(entries) - trusted_proxy_hops
    if index < 0:
        return peer

    candidate = _valid_ip(entries[index])
    return candidate if candidate else peer
