"""Verify frame sequences, EXR headers and the encoded video."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from adapters.generic_video import MediaError, probe_video, verify_video_decodable

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXR_MAGIC = 20000630
EXR_COMPRESSIONS = {
    0: "NO_COMPRESSION",
    1: "RLE",
    2: "ZIPS",
    3: "ZIP",
    4: "PIZ",
    5: "PXR24",
    6: "B44",
    7: "B44A",
    8: "DWAA",
    9: "DWAB",
}


class VerificationError(RuntimeError):
    """An expected render artifact is missing or malformed."""


def png_dimensions(path: str | Path) -> tuple[int, int]:
    target = Path(path)
    with target.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
        raise VerificationError(f"Not a valid PNG file: {target}")
    width, height = struct.unpack(">II", header[16:24])
    return int(width), int(height)


def _read_cstring(data: bytes, offset: int, path: Path) -> tuple[bytes, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        raise VerificationError(f"Malformed EXR header in {path}")
    return data[offset:end], end + 1


def exr_info(path: str | Path) -> dict[str, Any]:
    """Parse the OpenEXR header without needing an external EXR library."""
    target = Path(path)
    data = target.read_bytes()
    if len(data) < 8:
        raise VerificationError(f"EXR file is too short: {target}")
    magic, version = struct.unpack_from("<II", data, 0)
    if magic != EXR_MAGIC:
        raise VerificationError(f"Not a valid EXR file (bad magic): {target}")
    offset = 8
    attributes: dict[str, bytes] = {}
    while True:
        name, offset = _read_cstring(data, offset, target)
        if not name:
            break
        type_name, offset = _read_cstring(data, offset, target)
        if offset + 4 > len(data):
            raise VerificationError(f"Truncated EXR header in {target}")
        size = struct.unpack_from("<i", data, offset)[0]
        offset += 4
        if size < 0 or offset + size > len(data):
            raise VerificationError(f"Truncated EXR attribute in {target}")
        attributes[name.decode("utf-8", "replace")] = data[offset : offset + size]
        offset += size

    def box(name: str) -> tuple[int, int, int, int] | None:
        raw = attributes.get(name)
        if raw is None or len(raw) < 16:
            return None
        return tuple(struct.unpack_from("<iiii", raw, 0))  # type: ignore[return-value]

    data_window = box("dataWindow")
    display_window = box("displayWindow")
    if data_window is None:
        raise VerificationError(f"EXR is missing dataWindow: {target}")
    width = data_window[2] - data_window[0] + 1
    height = data_window[3] - data_window[1] + 1

    channels: list[str] = []
    channel_types: list[str] = []
    raw_channels = attributes.get("channels")
    if raw_channels is not None:
        pixel_type_names = {0: "UINT", 1: "HALF", 2: "FLOAT"}
        pos = 0
        while pos < len(raw_channels) and raw_channels[pos] != 0:
            end = raw_channels.find(b"\x00", pos)
            if end < 0:
                break
            channels.append(raw_channels[pos:end].decode("utf-8", "replace"))
            pixel_type = struct.unpack_from("<i", raw_channels, end + 1)[0]
            channel_types.append(pixel_type_names.get(pixel_type, str(pixel_type)))
            # name, pixel type (int32), pLinear + reserved (4 bytes), x/y sampling (2 int32)
            pos = end + 1 + 4 + 4 + 8
    compression = attributes.get("compression", b"")
    compression_code = compression[0] if compression else None
    return {
        "path": str(target),
        "width": width,
        "height": height,
        "channels": channels,
        "channel_types": channel_types,
        "compression": EXR_COMPRESSIONS.get(compression_code, str(compression_code)),
        "version": int(version),
        "display_window": display_window,
    }


def image_dimensions(path: str | Path) -> tuple[int, int]:
    suffix = Path(path).suffix.lower()
    if suffix == ".png":
        return png_dimensions(path)
    if suffix == ".exr":
        info = exr_info(path)
        return info["width"], info["height"]
    raise VerificationError(f"Unsupported image extension for dimension checks: {path}")


def check_sequence(
    pattern: str,
    *,
    frame_start: int,
    frame_count: int,
    width: int,
    height: int,
    label: str,
) -> dict[str, Any]:
    """Check a frame sequence for completeness and consistent resolution."""
    missing: list[int] = []
    wrong_size: list[dict[str, Any]] = []
    sizes: set[tuple[int, int]] = set()
    frames = list(range(frame_start, frame_start + frame_count))
    for frame in frames:
        path = Path(pattern % frame)
        if not path.is_file():
            missing.append(frame)
            continue
        try:
            dimensions = image_dimensions(path)
        except VerificationError as exc:
            wrong_size.append({"frame": frame, "error": str(exc)})
            continue
        sizes.add(dimensions)
        if dimensions != (width, height):
            wrong_size.append({"frame": frame, "size": dimensions})
    if missing or wrong_size or sizes != {(width, height)}:
        details = []
        if missing:
            details.append(f"missing frames: {missing[:10]}{'...' if len(missing) > 10 else ''}")
        if wrong_size:
            details.append(f"wrong dimensions/files: {wrong_size[:3]}")
        raise VerificationError(f"{label}: " + "; ".join(details))
    return {
        "label": label,
        "pattern": pattern,
        "frames": frame_count,
        "first_frame": frame_start,
        "last_frame": frames[-1],
        "width": width,
        "height": height,
    }


def verify_preview_video(
    path: str | Path,
    *,
    expected_frames: int,
    expected_fps: int,
    width: int,
    height: int,
    expected_codec: str = "h264",
    expected_pixel_format: str = "yuv420p",
) -> dict[str, Any]:
    info = probe_video(path)
    problems = []
    if info["frame_count"] != expected_frames:
        problems.append(f"frame count {info['frame_count']} != {expected_frames}")
    if info["width"] != width or info["height"] != height:
        problems.append(f"resolution {info['width']}x{info['height']} != {width}x{height}")
    if info["codec"] != expected_codec:
        problems.append(f"codec {info['codec']} != {expected_codec}")
    if info["pixel_format"] != expected_pixel_format:
        problems.append(f"pixel format {info['pixel_format']} != {expected_pixel_format}")
    if abs(info["fps"] - expected_fps) > 0.001:
        problems.append(f"fps {info['fps']} != {expected_fps}")
    expected_duration = expected_frames / float(expected_fps)
    if abs(info["duration_seconds"] - expected_duration) > 0.05:
        problems.append(f"duration {info['duration_seconds']} != {expected_duration}")
    if problems:
        raise VerificationError(f"Preview video failed checks: {'; '.join(problems)}")
    try:
        verify_video_decodable(path)
    except MediaError as exc:
        raise VerificationError(str(exc)) from exc
    return info


def verify_render_outputs(plan: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Check every enabled pass for synchronized frame counts and sizes."""
    width = int(plan["resolution"]["width"])
    height = int(plan["resolution"]["height"])
    frame_start = int(plan["frame_start"])
    frame_count = int(plan["frame_count"])
    paths = plan["paths"]
    passes = plan.get("passes", {})
    results: dict[str, Any] = {}

    results["rgb"] = check_sequence(
        paths["rgb_pattern"],
        frame_start=frame_start,
        frame_count=frame_count,
        width=width,
        height=height,
        label="RGB",
    )
    if passes.get("depth", {}).get("enabled"):
        results["depth"] = check_sequence(
            paths["depth_pattern"],
            frame_start=frame_start,
            frame_count=frame_count,
            width=width,
            height=height,
            label="Depth",
        )
    if passes.get("normals", {}).get("enabled"):
        results["normals"] = check_sequence(
            paths["normals_pattern"],
            frame_start=frame_start,
            frame_count=frame_count,
            width=width,
            height=height,
            label="Normals",
        )
    if passes.get("masks", {}).get("enabled"):
        for object_id, mask_info in plan.get("masks", {}).items():
            results[f"mask:{object_id}"] = check_sequence(
                mask_info["pattern"],
                frame_start=frame_start,
                frame_count=frame_count,
                width=width,
                height=height,
                label=f"Mask {object_id}",
            )
        results["object_index"] = check_sequence(
            paths["index_pattern"],
            frame_start=frame_start,
            frame_count=frame_count,
            width=width,
            height=height,
            label="Object index",
        )
    if passes.get("edges", {}).get("enabled"):
        results["edges"] = check_sequence(
            paths["edges_pattern"],
            frame_start=frame_start,
            frame_count=frame_count,
            width=width,
            height=height,
            label="Edges",
        )
    camera_frames = [sample.get("frame") for sample in report.get("camera_samples", [])]
    if camera_frames != list(range(frame_start, frame_start + frame_count)):
        raise VerificationError("Camera sample frames do not match the rendered frame range")
    return results
