"""Request bodies."""

from __future__ import annotations

from pydantic import BaseModel, Field


class InspectRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class CreateDownloadRequest(BaseModel):
    download_id: str = Field(min_length=1, max_length=128)
