"""API v1 router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import downloads, health, inspect

api_router = APIRouter()
api_router.include_router(inspect.router)
api_router.include_router(downloads.router)
api_router.include_router(health.router)

__all__ = ["api_router"]
