"""Environment-driven configuration for the ClipDrop backend.

Every value can be overridden through an environment variable named after the
field (case-insensitive), e.g. ``MAX_FILE_SIZE_MB=200``. An optional
``backend/.env`` file is read as a fallback for local development; process
environment variables always win.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent

DEFAULT_MEDIA_HOST_ALLOWLIST = (
    "*.tiktok.com,tiktokcdn*.com,byteoversea.com,ibytedtos.com,muscdn.com,akamaized.net"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "production"
    app_version: str = "1.0.0"

    rate_limit_per_minute: int = Field(default=8, gt=0)
    max_concurrent_downloads: int = Field(default=2, gt=0)
    download_timeout_seconds: int = Field(default=180, gt=0)
    max_file_size_mb: int = Field(default=300, gt=0)
    max_duration_seconds: int = Field(default=600, gt=0)
    task_ttl_seconds: int = Field(default=1800, gt=0)
    inspect_ttl_seconds: int = Field(default=600, gt=0)
    inspect_cache_size: int = Field(default=512, gt=0)
    queue_maxsize: int = Field(default=32, gt=0)
    worker_count: int = Field(default=4, gt=0)
    temp_disk_budget_mb: int = Field(default=2048, gt=0)

    tmp_root: Path = BACKEND_ROOT / ".tmp"
    static_dir: Path = REPO_ROOT / "frontend" / "dist"

    trusted_proxy_hops: int = Field(default=0, ge=0)
    media_host_allowlist: str = DEFAULT_MEDIA_HOST_ALLOWLIST

    ytdlp_socket_timeout: int = Field(default=30, gt=0)
    ytdlp_retries: int = Field(default=2, ge=0)

    @property
    def media_host_patterns(self) -> tuple[str, ...]:
        return tuple(
            item.strip().lower()
            for item in self.media_host_allowlist.split(",")
            if item.strip()
        )

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def temp_disk_budget_bytes(self) -> int:
        return self.temp_disk_budget_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
