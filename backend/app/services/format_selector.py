"""Pure format selection and container detection.

Everything here is offline and side-effect free so it can be unit tested
without yt-dlp, ffmpeg or the network. The rules are:

* drop formats without a URL, audio-only formats, ``UNPLAYABLE`` streams
  (bytevc2), formats with ``preference <= -100`` and DRM-protected formats;
* rank by ``(height, has_audio, source_preference, tbr, filesize)`` so the
  highest resolution wins and, at equal resolution, a progressive stream beats a
  video-only stream that would need a remux;
* report a watermark only when the chosen format says so explicitly - never
  claim "no watermark";
* merge only when the chosen video stream has no audio, and never re-encode.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.errors import AppError, ErrorCode

WATERMARK_WATERMARKED = "watermarked"
WATERMARK_UNKNOWN = "unknown"

_UNPLAYABLE_MARKER = "UNPLAYABLE"
_BYTEVC2_CODEC = "bytevc2"
_WATERMARK_NOTE_MARKER = "watermark"
_WATERMARK_FORMAT_IDS = frozenset({"download"})

_MP4_VIDEO_CODECS = frozenset({"h264", "avc", "avc1", "h265", "hevc", "hev1", "hvc1", "mpeg4"})
_MP4_AUDIO_CODECS = frozenset({"aac", "mp4a", "mp3", "ac3", "eac3", "alac"})

_EBML_MAGIC = b"\x1a\x45\xdf\xa3"
_FTYP_MAGIC = b"ftyp"
_SNIFF_WINDOW = 4096

Format = dict[str, Any]


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _text(value: Any) -> str:
    return str(value).strip().lower() if value is not None else ""


def has_video(fmt: Format) -> bool:
    return _text(fmt.get("vcodec")) != "none"


def has_audio(fmt: Format) -> bool:
    return _text(fmt.get("acodec")) not in ("", "none")


def _is_usable(fmt: Any) -> bool:
    if not isinstance(fmt, dict) or not fmt.get("url"):
        return False
    if _UNPLAYABLE_MARKER in str(fmt.get("format_note") or "").upper():
        return False
    if _number(fmt.get("preference")) <= -100:
        return False
    if _text(fmt.get("vcodec")) == _BYTEVC2_CODEC:
        return False
    if fmt.get("has_drm"):
        return False
    return True


def filter_playable(formats: list[Format]) -> list[Format]:
    """Return only the video formats we are allowed to download."""

    return [fmt for fmt in formats if _is_usable(fmt) and has_video(fmt)]


def video_sort_key(fmt: Format) -> tuple[float, float, float, float, float]:
    return (
        _number(fmt.get("height")),
        1.0 if has_audio(fmt) else 0.0,
        _number(fmt.get("source_preference")),
        _number(fmt.get("tbr") or fmt.get("vbr")),
        _number(fmt.get("filesize") or fmt.get("filesize_approx")),
    )


def audio_sort_key(fmt: Format) -> tuple[float, float, float]:
    acodec = _text(fmt.get("acodec"))
    return (
        1.0 if acodec.startswith("aac") else 0.0,
        _number(fmt.get("abr") or fmt.get("tbr")),
        _number(fmt.get("filesize") or fmt.get("filesize_approx")),
    )


def _best(candidates: list[Format], key) -> Format | None:
    if not candidates:
        return None
    return sorted(candidates, key=key, reverse=True)[0]


def select_best_video(formats: list[Format]) -> Format | None:
    """Highest resolution playable video format, progressive preferred on ties."""

    return _best(filter_playable(formats), video_sort_key)


def select_best_audio(formats: list[Format]) -> Format | None:
    """Best audio-only format, AAC preferred."""

    candidates = [
        fmt for fmt in formats if _is_usable(fmt) and not has_video(fmt) and has_audio(fmt)
    ]
    return _best(candidates, audio_sort_key)


def detect_watermark(fmt: Format) -> str:
    """``"watermarked"`` only on explicit evidence, otherwise ``"unknown"``."""

    note = str(fmt.get("format_note") or "").lower()
    if _WATERMARK_NOTE_MARKER in note:
        return WATERMARK_WATERMARKED
    if _text(fmt.get("format_id")) in _WATERMARK_FORMAT_IDS:
        return WATERMARK_WATERMARKED
    return WATERMARK_UNKNOWN


def stream_url(fmt: Format) -> str:
    """Absolute stream URL of a format, or a parse failure when it is missing."""

    url = fmt.get("url")
    if isinstance(url, bytes):
        url = url.decode("utf-8", "replace")
    text = str(url or "").strip()
    if not text:
        raise AppError(ErrorCode.PARSE_FAILED, "视频流缺少下载地址")
    return text


def merge_container(vcodec: str | None, acodec: str | None) -> str:
    """Container for a stream copy merge: MP4 when both codecs allow it, else MKV."""

    if _text(vcodec) in _MP4_VIDEO_CODECS and _text(acodec) in _MP4_AUDIO_CODECS:
        return "mp4"
    return "mkv"


def sniff_container(head: bytes) -> str | None:
    """Detect the real container from magic bytes; ``None`` when unrecognised."""

    if len(head) < 12:
        return None
    if head[4:8] == _FTYP_MAGIC:
        return "mov" if head[8:12] == b"qt  " else "mp4"
    if head[:4] == _EBML_MAGIC:
        window = head[:_SNIFF_WINDOW].lower()
        if b"webm" in window:
            return "webm"
        if b"matroska" in window:
            return "mkv"
        return None
    return None


def read_container(path) -> str | None:
    """Sniff the container of a file on disk without loading it into memory."""

    with open(path, "rb") as handle:
        head = handle.read(_SNIFF_WINDOW)
    return sniff_container(head)


@dataclass(frozen=True)
class DownloadPlan:
    video: Format
    audio: Format | None
    needs_merge: bool
    ext: str
    watermark_status: str
    width: int | None
    height: int | None
    vcodec: str | None
    acodec: str | None
    has_audio: bool
    filesize: int | None
    degraded: str | None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _filesize(fmt: Format) -> int | None:
    return _int_or_none(fmt.get("filesize") or fmt.get("filesize_approx"))


def _plan(
    video: Format,
    audio: Format | None,
    *,
    ext: str,
    degraded: str | None = None,
) -> DownloadPlan:
    needs_merge = audio is not None
    video_size = _filesize(video)
    audio_size = _filesize(audio) if audio else None
    if needs_merge and video_size is not None and audio_size is not None:
        total: int | None = video_size + audio_size
    else:
        total = video_size

    return DownloadPlan(
        video=video,
        audio=audio,
        needs_merge=needs_merge,
        ext=ext,
        watermark_status=detect_watermark(video),
        width=_int_or_none(video.get("width")),
        height=_int_or_none(video.get("height")),
        vcodec=video.get("vcodec") or None,
        acodec=(audio.get("acodec") if audio else video.get("acodec")) or None,
        has_audio=has_audio(video) or (audio is not None and has_audio(audio)),
        filesize=total,
        degraded=degraded,
    )


def plan_download(formats: list[Format], *, ffmpeg_available: bool) -> DownloadPlan:
    """Choose the streams to download and whether a remux is required."""

    playable = filter_playable(formats)
    if not playable:
        raise AppError(ErrorCode.PARSE_FAILED, "未找到可下载的视频流")

    best = _best(playable, video_sort_key)
    assert best is not None  # playable is non-empty

    if has_audio(best):
        return _plan(best, None, ext=_text(best.get("ext")) or "unknown")

    audio = select_best_audio(formats)
    if audio is not None and ffmpeg_available:
        container = merge_container(best.get("vcodec"), audio.get("acodec"))
        return _plan(best, audio, ext=container)

    progressive = [fmt for fmt in playable if has_audio(fmt)]
    if progressive:
        fallback = _best(progressive, video_sort_key)
        assert fallback is not None
        reason = "ffmpeg_unavailable" if audio is not None else "no_audio_stream"
        return _plan(fallback, None, ext=_text(fallback.get("ext")) or "unknown", degraded=reason)

    reason = "ffmpeg_unavailable" if audio is not None else "no_audio_stream"
    return _plan(best, None, ext=_text(best.get("ext")) or "unknown", degraded=reason)
