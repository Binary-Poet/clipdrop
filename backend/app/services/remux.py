"""Stream-copy merging and post-download probing through ffmpeg/ffprobe.

Merging never re-encodes: the video and audio streams are copied into a new
container. ``ffprobe`` provides the values reported for a finished task; when
ffprobe is unavailable the probe result is empty and the caller reports
``null`` instead of planned values.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("clipdrop.services.remux")


class RemuxError(Exception):
    """Raised when ffmpeg/ffprobe cannot be executed or fails."""


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class ProbeResult:
    width: int | None
    height: int | None
    vcodec: str | None
    acodec: str | None


EMPTY_PROBE = ProbeResult(None, None, None, None)


class SubprocessRunner:
    """Runs a media tool, killing the process if the await is cancelled."""

    async def run(self, args: list[str]) -> CommandResult:
        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError) as exc:
            raise RemuxError("媒体处理工具不可用") from exc

        try:
            stdout, stderr = await process.communicate()
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            with contextlib.suppress(Exception):
                await process.wait()
            raise

        return CommandResult(
            returncode=process.returncode or 0,
            stdout=stdout.decode("utf-8", "replace"),
            stderr=stderr.decode("utf-8", "replace"),
        )


def build_merge_command(
    video: Path,
    audio: Path,
    output: Path,
    container: str,
    *,
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    args = [
        ffmpeg,
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(video),
        "-i",
        str(audio),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c",
        "copy",
    ]
    if container == "mp4":
        args += ["-movflags", "+faststart"]
    args.append(str(output))
    return args


def build_probe_command(path: Path, *, ffprobe: str = "ffprobe") -> list[str]:
    return [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]


class Remuxer:
    def __init__(
        self,
        *,
        runner=None,
        ffmpeg: str = "ffmpeg",
        ffprobe: str = "ffprobe",
        ffmpeg_available: bool | None = None,
        ffprobe_available: bool | None = None,
    ) -> None:
        self._runner = runner or SubprocessRunner()
        self._ffmpeg = ffmpeg
        self._ffprobe = ffprobe
        self._ffmpeg_available = (
            shutil.which(ffmpeg) is not None if ffmpeg_available is None else ffmpeg_available
        )
        self._ffprobe_available = (
            shutil.which(ffprobe) is not None if ffprobe_available is None else ffprobe_available
        )

    @property
    def ffmpeg_available(self) -> bool:
        return self._ffmpeg_available

    @property
    def ffprobe_available(self) -> bool:
        return self._ffprobe_available

    async def merge(self, video: Path, audio: Path, output: Path, container: str) -> None:
        if not self._ffmpeg_available:
            raise RemuxError("ffmpeg 不可用，无法合并音视频流")
        args = build_merge_command(video, audio, output, container, ffmpeg=self._ffmpeg)
        result = await self._runner.run(args)
        if result.returncode != 0:
            raise RemuxError(f"ffmpeg 退出码 {result.returncode}")
        if not output.exists() or output.stat().st_size == 0:
            raise RemuxError("ffmpeg 未生成输出文件")

    async def probe(self, path: Path) -> ProbeResult:
        if not self._ffprobe_available:
            logger.warning("ffprobe unavailable; reporting empty probe for %s", path.name)
            return EMPTY_PROBE
        try:
            result = await self._runner.run(build_probe_command(path, ffprobe=self._ffprobe))
        except RemuxError as exc:
            logger.warning("ffprobe failed for %s: %s", path.name, exc)
            return EMPTY_PROBE
        if result.returncode != 0:
            logger.warning("ffprobe exit %s for %s", result.returncode, path.name)
            return EMPTY_PROBE
        try:
            payload = json.loads(result.stdout or "{}")
        except ValueError:
            logger.warning("ffprobe returned invalid JSON for %s", path.name)
            return EMPTY_PROBE
        return _parse_probe(payload)


def _parse_probe(payload: dict) -> ProbeResult:
    width = height = vcodec = acodec = None
    for stream in payload.get("streams") or []:
        if not isinstance(stream, dict):
            continue
        kind = stream.get("codec_type")
        if kind == "video" and vcodec is None:
            vcodec = stream.get("codec_name") or None
            width = _int_or_none(stream.get("width"))
            height = _int_or_none(stream.get("height"))
        elif kind == "audio" and acodec is None:
            acodec = stream.get("codec_name") or None
    return ProbeResult(width=width, height=height, vcodec=vcodec, acodec=acodec)


def _int_or_none(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
