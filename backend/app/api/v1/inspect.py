"""Inspect endpoint: validate a link, parse it and hand back a download token."""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Request

from app.models.requests import InspectRequest
from app.models.responses import InspectResponse, VideoInfo
from app.models.task import InspectRecord, VideoMeta
from app.security.client_ip import resolve_client_ip
from app.security.url_guard import parse_input, resolve_short_link
from app.services.errors import AppError, ErrorCode, classify_extraction_error
from app.services.format_selector import plan_download, stream_url

router = APIRouter(prefix="/videos", tags=["videos"])


def _merged_headers(base: dict[str, str], fmt: dict[str, Any]) -> dict[str, str]:
    merged = dict(base)
    for key, value in (fmt.get("http_headers") or {}).items():
        if key and value is not None:
            merged[str(key)] = str(value)
    return merged


@router.post("/inspect", response_model=InspectResponse)
async def inspect_video(body: InspectRequest, request: Request) -> InspectResponse:
    runtime = request.app.state.runtime
    settings = runtime.settings

    client_ip = resolve_client_ip(request, settings.trusted_proxy_hops)
    if not runtime.inspect_limiter.allow(client_ip):
        raise AppError(ErrorCode.RATE_LIMITED)

    try:
        parsed = parse_input(body.url)
        canonical = (
            parsed.url
            if parsed.kind == "canonical"
            else await resolve_short_link(parsed.url)
        )
        extracted = await runtime.extractor.extract(canonical)
        if extracted.duration is not None and extracted.duration > settings.max_duration_seconds:
            raise AppError(ErrorCode.PARSE_FAILED, "视频时长超过上限")
        plan = plan_download(
            extracted.formats, ffmpeg_available=runtime.remuxer.ffmpeg_available
        )
        video_url = stream_url(plan.video)
        audio_url = stream_url(plan.audio) if plan.audio else None
    except Exception as exc:
        raise classify_extraction_error(exc, url=body.url) from exc

    meta = VideoMeta(
        title=extracted.title,
        thumbnail=extracted.thumbnail,
        duration=extracted.duration,
        width=plan.width,
        height=plan.height,
        format=plan.ext,
        watermark_status=plan.watermark_status,
        vcodec=plan.vcodec,
        acodec=plan.acodec,
        has_audio=plan.has_audio,
        needs_merge=plan.needs_merge,
        filesize=plan.filesize,
    )
    download_id = secrets.token_urlsafe(32)
    runtime.inspect_store.put(
        InspectRecord(
            download_id=download_id,
            video_id=extracted.video_id,
            video_url=video_url,
            video_headers=_merged_headers(extracted.http_headers, plan.video),
            audio_url=audio_url,
            audio_headers=(
                _merged_headers(extracted.http_headers, plan.audio) if plan.audio else None
            ),
            ext=plan.ext,
            needs_merge=plan.needs_merge,
            watermark_status=plan.watermark_status,
            meta=meta,
            cookies=extracted.cookies,
        )
    )

    return InspectResponse(
        video=VideoInfo(
            title=meta.title,
            thumbnail=meta.thumbnail,
            duration=meta.duration,
            width=meta.width,
            height=meta.height,
            format=meta.format,
            watermark_status=meta.watermark_status,
            vcodec=meta.vcodec,
            acodec=meta.acodec,
            has_audio=meta.has_audio,
            needs_merge=meta.needs_merge,
            filesize=meta.filesize,
        ),
        download_available=True,
        download_id=download_id,
    )
