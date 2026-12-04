"""Logging must never leak signed media URLs."""

from __future__ import annotations

import logging

from app.main import create_app


def test_http_client_loggers_do_not_log_request_urls():
    create_app()
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).level >= logging.WARNING, name


def test_error_urls_are_logged_without_query_or_userinfo():
    from app.services.errors import strip_query

    signed = "https://v16.tiktok.com/video/1?signature=abc&tk=tt_chain_token"
    assert strip_query(signed) == "https://v16.tiktok.com/video/1"
    assert strip_query("https://user:pass@v16.tiktok.com/video/1?x=1") == (
        "https://v16.tiktok.com/video/1"
    )
    assert strip_query(None) == "-"
