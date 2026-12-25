"""Save the Blender scene and collect reproducible render metadata."""

from __future__ import annotations

import json
import math
import platform
import resource
import sys
from pathlib import Path
from typing import Any

import bpy


def save_blend(path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(target), check_existing=False, compress=False)


def write_json(path: str | Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def peak_rss_mb() -> float:
    """Peak resident memory of this Blender process in MiB."""
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # macOS reports bytes; Linux reports kibibytes.
    if sys.platform == "darwin":
        return round(raw / (1024 ** 2), 3)
    return round(raw / 1024.0, 3)


def collect_camera_samples(
    scene: Any,
    camera_object: Any,
    camera_data: Any,
    frame_start: int,
    frame_end: int,
    fps: int,
    target_samples: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Read camera transforms back from Blender after animation was baked."""
    targets = {sample["frame"]: sample.get("target_position") for sample in (target_samples or [])}
    samples: list[dict[str, Any]] = []
    for frame in range(frame_start, frame_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        world = camera_object.matrix_world
        euler = world.to_euler("XYZ")
        location = world.translation
        samples.append(
            {
                "frame": frame,
                "time_seconds": round((frame - 1) / float(fps), 9),
                "location": [round(float(value), 9) for value in location],
                "rotation_euler_degrees": [
                    round(math.degrees(float(value)), 9) for value in (euler.x, euler.y, euler.z)
                ],
                "camera_type": camera_data.type,
                "focal_length_mm": round(float(camera_data.lens), 9),
                "ortho_scale": round(float(camera_data.ortho_scale), 9),
                "clip_start": round(float(camera_data.clip_start), 9),
                "clip_end": round(float(camera_data.clip_end), 9),
                "target_position": targets.get(frame),
            }
        )
    scene.frame_set(frame_start)
    return samples


def build_render_report(
    plan: dict[str, Any],
    *,
    stage_timings: dict[str, Any],
    build_seconds: float,
    save_seconds: float,
    render_seconds: float,
    camera_samples: list[dict[str, Any]],
    baked_camera_samples: list[dict[str, Any]],
    cycles_device: dict[str, Any] | None = None,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "status": "ok" if not errors else "error",
        "errors": errors or [],
        "blender_version": bpy.app.version_string,
        "blender_build_hash": bpy.app.build_hash.decode("utf-8") if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash),
        "host_platform": platform.platform(),
        "scene_name": plan["scene_name"],
        "render_profile": plan["render_profile"],
        "requested_profile": plan["requested_profile"],
        "engine": plan["engine"],
        "cycles_device": cycles_device,
        "stage_timings_seconds": stage_timings,
        "timing_seconds": {
            "build": round(build_seconds, 6),
            "save_blend": round(save_seconds, 6),
            "render": round(render_seconds, 6),
        },
        "peak_rss_mb": peak_rss_mb(),
        "fps": plan["fps"],
        "frame_start": plan["frame_start"],
        "frame_end": plan["frame_end"],
        "frame_count": plan["frame_count"],
        "resolution": plan["resolution"],
        "pass_indices": plan["pass_indices"],
        "passes": plan["passes"],
        "camera": plan["camera"],
        "depth": plan["depth"],
        "camera_samples": camera_samples,
        "baked_camera_samples": baked_camera_samples,
        "paths": plan["paths"],
        "blender_file": str(plan["paths"]["scene_blend"]),
    }
