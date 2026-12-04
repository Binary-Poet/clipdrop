"""Application factory and composition root.

The product is single-origin: the API and the built frontend are served by the
same process, so there is no CORS middleware. The static bundle is mounted at
``/`` only when it exists; the API keeps working without it.
"""

from __future__ import annotations

import logging
import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1 import api_router
from app.config import Settings, get_settings
from app.security.net_guard import HostGuard
from app.security.ratelimit import RateLimiter
from app.services.downloader import StreamDownloader
from app.services.errors import AppError, ErrorCode
from app.services.extractor import ExtractionService
from app.services.remux import Remuxer
from app.tasks.queue import DownloadQueue
from app.tasks.store import InspectStore, TaskStore
from app.tasks.sweeper import Sweeper

logger = logging.getLogger("clipdrop")


def _configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    # httpx/httpcore log full request URLs at INFO, and media URLs carry signed
    # query parameters (signature, chain token). Never let them reach the log.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Runtime:
    """Owns every long-lived object of the process."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.guard = HostGuard(settings.media_host_patterns)
        self.inspect_limiter = RateLimiter(settings.rate_limit_per_minute)
        self.inspect_store = InspectStore(
            max_size=settings.inspect_cache_size,
            ttl_seconds=settings.inspect_ttl_seconds,
        )
        self.task_store = TaskStore(
            tmp_root=settings.tmp_root,
            ttl_seconds=settings.task_ttl_seconds,
            disk_budget_bytes=settings.temp_disk_budget_bytes,
        )
        self.extractor = ExtractionService(settings, self.guard)
        self.remuxer = Remuxer()
        self.downloader = StreamDownloader(settings, self.guard)
        self.queue = DownloadQueue(
            settings=settings,
            store=self.task_store,
            downloader=self.downloader,
            remuxer=self.remuxer,
        )
        self.sweeper = Sweeper(self.task_store)

    async def start(self) -> None:
        self.settings.tmp_root.mkdir(parents=True, exist_ok=True)
        self._wipe_orphans()
        self.queue.start()
        self.sweeper.start()

    async def stop(self) -> None:
        await self.sweeper.stop()
        await self.queue.stop()
        self.task_store.wipe()

    def _wipe_orphans(self) -> None:
        """All task state is in memory, so leftover files belong to a dead run."""

        root = self.settings.tmp_root
        for child in root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)


def _error_response(error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={
            "success": False,
            "error": {"code": error.code.value, "message": error.message},
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    _configure_logging()
    resolved = settings or get_settings()
    runtime = Runtime(resolved)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await app.state.runtime.start()
        try:
            yield
        finally:
            await app.state.runtime.stop()

    app = FastAPI(
        title="ClipDrop",
        version=resolved.app_version,
        lifespan=lifespan,
    )
    app.state.runtime = runtime

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        path = request.url.path
        if path.endswith("/videos/inspect"):
            error = AppError(ErrorCode.INVALID_URL)
        elif path.endswith("/downloads"):
            error = AppError(ErrorCode.DOWNLOAD_NOT_FOUND)
        else:
            error = AppError(ErrorCode.INTERNAL_ERROR, status_code=400)
        logger.warning("request validation failed path=%s detail=%s", path, exc.errors())
        return _error_response(error)

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        error = AppError(
            ErrorCode.INTERNAL_ERROR,
            "请求的接口不存在或方法不被允许",
            status_code=exc.status_code,
        )
        return _error_response(error)

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error path=%s", request.url.path)
        return _error_response(AppError(ErrorCode.INTERNAL_ERROR))

    app.include_router(api_router, prefix="/api/v1")

    static_dir = resolved.static_dir
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
    else:
        logger.warning("static directory %s not found; serving API only", static_dir)

    return app


app = create_app()
