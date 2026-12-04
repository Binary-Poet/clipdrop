"""Liveness endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.models.responses import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return HealthResponse(status="ok", version=request.app.state.runtime.settings.app_version)
