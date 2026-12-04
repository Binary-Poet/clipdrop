"""Deployment configuration guards for security-critical runtime flags."""

from __future__ import annotations

from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = BACKEND_ROOT / "Dockerfile"


def test_dockerfile_disables_uvicorn_proxy_headers():
    """Without this flag a forged X-Forwarded-For bypasses the per-IP limits."""

    content = DOCKERFILE.read_text(encoding="utf-8")
    assert "--no-proxy-headers" in content, "uvicorn must not rewrite scope['client']"


def test_dockerfile_serves_static_bundle_and_ffmpeg():
    content = DOCKERFILE.read_text(encoding="utf-8")
    assert "ffmpeg" in content
    assert "COPY --from=frontend /build/dist ./static" in content
    assert "STATIC_DIR=/app/static" in content
