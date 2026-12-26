"""FFmpeg-based video encoding, edge maps and video probing."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence


class MediaError(RuntimeError):
    """FFmpeg or FFprobe failed."""


def find_ffmpeg() -> str:
    explicit = os.environ.get("AI3D_FFMPEG_BIN") or os.environ.get("FFMPEG_BIN")
    if explicit:
        return explicit
    found = shutil.which("ffmpeg")
    if not found:
        raise MediaError("FFmpeg was not found on PATH. Install FFmpeg or set AI3D_FFMPEG_BIN.")
    return found


def find_ffprobe() -> str:
    explicit = os.environ.get("AI3D_FFPROBE_BIN") or os.environ.get("FFPROBE_BIN")
    if explicit:
        return explicit
    found = shutil.which("ffprobe")
    if not found:
        raise MediaError("FFprobe was not found on PATH. Install FFmpeg or set AI3D_FFPROBE_BIN.")
    return found


def _run(command: list[str], log_path: str | Path, label: str) -> subprocess.CompletedProcess[str]:
    log_target = Path(log_path)
    log_target.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=900,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise MediaError(f"{label} could not run: {exc}") from exc
    log_target.write_text(
        f"$ {' '.join(command)}\n\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}\n",
        encoding="utf-8",
    )
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-20:])
        raise MediaError(f"{label} failed with exit code {result.returncode}. See {log_target}\n{tail}")
    return result


def encode_preview_mp4(
    rgb_pattern: str,
    output_path: str | Path,
    *,
    fps: int,
    frame_count: int,
    width: int,
    height: int,
    video_config: dict[str, Any],
    log_path: str | Path,
) -> Path:
    """Encode an image sequence to an H.264 preview with FFmpeg."""
    del width, height  # dimensions are guaranteed by the validated inputs
    ffmpeg = find_ffmpeg()
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        str(int(fps)),
        "-start_number",
        "1",
        "-i",
        rgb_pattern,
        "-frames:v",
        str(int(frame_count)),
        "-an",
        "-c:v",
        str(video_config.get("codec", "libx264")),
        "-preset",
        str(video_config.get("preset", "medium")),
        "-crf",
        str(video_config.get("crf", 18)),
        "-pix_fmt",
        str(video_config.get("pixel_format", "yuv420p")),
        "-movflags",
        str(video_config.get("movflags", "+faststart")),
        str(output),
    ]
    _run(command, log_path, "FFmpeg MP4 encoding")
    return output


def concat_preview_videos(
    video_paths: Sequence[str | Path],
    output_path: str | Path,
    *,
    log_path: str | Path,
) -> Path:
    """Join per-shot MP4 previews in order without re-encoding.

    The callers verify that every shot has the same codec, resolution and
    frame rate before this function is used.
    """
    paths = [Path(path) for path in video_paths]
    if not paths:
        raise MediaError("At least one shot preview is required for assembly.")
    for path in paths:
        if not path.is_file():
            raise MediaError(f"Shot preview is missing: {path}")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    list_path = Path(log_path).with_name(f"{Path(log_path).stem}_inputs.txt")
    lines = []
    for path in paths:
        escaped = str(path.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ffmpeg = find_ffmpeg()
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output),
    ]
    _run(command, log_path, "FFmpeg production assembly")
    return output


def generate_edge_maps(
    rgb_pattern: str,
    edges_dir: str | Path,
    edges_pattern: str,
    *,
    fps: int,
    frame_count: int,
    edges_config: dict[str, Any],
    log_path: str | Path,
) -> Path:
    """Generate grayscale Canny edge maps from the rendered RGB frames."""
    ffmpeg = find_ffmpeg()
    target_dir = Path(edges_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    low = float(edges_config.get("low", 0.1))
    high = float(edges_config.get("high", 0.3))
    mode = str(edges_config.get("mode", "canny"))
    filter_expression = f"edgedetect=low={low}:high={high}:mode={mode},format=gray"
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        str(int(fps)),
        "-start_number",
        "1",
        "-i",
        rgb_pattern,
        "-frames:v",
        str(int(frame_count)),
        "-vf",
        filter_expression,
        "-pix_fmt",
        "gray",
        "-start_number",
        "1",
        edges_pattern,
    ]
    _run(command, log_path, "FFmpeg edge-map generation")
    return target_dir


def _fraction_to_float(value: str) -> float:
    if "/" in value:
        numerator, denominator = value.split("/", 1)
        return float(numerator) / float(denominator) if float(denominator) else 0.0
    return float(value)


def probe_video(path: str | Path) -> dict[str, Any]:
    """Return normalized video stream information from ffprobe."""
    ffprobe = find_ffprobe()
    target = Path(path)
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_read_frames,nb_frames,duration:format=duration,size",
            "-of",
            "json",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        raise MediaError(f"FFprobe failed for {target}: {result.stderr.strip()}")
    payload = json.loads(result.stdout or "{}")
    streams = payload.get("streams") or []
    if not streams:
        raise MediaError(f"No video stream found in {target}")
    stream = streams[0]
    fmt = payload.get("format") or {}
    nb_frames = stream.get("nb_read_frames") or stream.get("nb_frames")
    return {
        "codec": stream.get("codec_name"),
        "width": int(stream.get("width", 0)),
        "height": int(stream.get("height", 0)),
        "pixel_format": stream.get("pix_fmt"),
        "r_frame_rate": stream.get("r_frame_rate"),
        "avg_frame_rate": stream.get("avg_frame_rate"),
        "fps": round(_fraction_to_float(stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"), 6),
        "frame_count": int(nb_frames) if nb_frames and str(nb_frames).isdigit() else None,
        "duration_seconds": round(float(stream.get("duration") or fmt.get("duration") or 0.0), 6),
        "size_bytes": int(fmt.get("size", 0)),
    }


def verify_video_decodable(path: str | Path) -> None:
    """Fully decode the video; raises TypeError-free MediaError on failure."""
    ffmpeg = find_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    if result.returncode != 0 or result.stderr.strip():
        raise MediaError(f"Video failed a full decode check: {path}\n{result.stderr.strip()}")
