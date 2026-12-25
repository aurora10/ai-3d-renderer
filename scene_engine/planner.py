"""Turn a validated scene plus a render profile into a concrete render plan."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.hardware import recommend_profile
from scene_engine.animation import frame_count
from scene_engine.schema import DEFAULT_PASSES

MAX_FRAMES = 3600


class PlanningError(ValueError):
    """Raised when a valid scene cannot be turned into a render plan."""


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip()).strip("._-")
    return slug or "scene"


def _pattern(directory: str | Path, prefix: str, extension: str) -> str:
    return str(Path(directory) / f"{prefix}_%04d{extension}")


def infer_pass_indices(objects: list[dict[str, Any]]) -> dict[str, int]:
    """Assign deterministic 1-based IDs in scene object order."""
    return {obj["id"]: index for index, obj in enumerate(objects, start=1)}


def build_render_plan(
    scene: dict[str, Any],
    output_dir: str | Path,
    *,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
    available_memory_gb: float | None = None,
    profile_override: str | None = None,
    engine_override: str | None = None,
    cycles_device_override: str | None = None,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build the complete, JSON-serializable render plan.

    Resolution and FPS precedence: values explicitly present in the scene win;
    otherwise the chosen render profile supplies them.  Engine precedence is
    the same: an explicit scene engine overrides the profile engine.  The
    Cycles device comes from ``cycles_device_override`` first, then the
    profile, and defaults to CPU for local compatibility.
    """
    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    scene_spec = scene["scene"]
    requested_profile = profile_override or scene_spec.get("render_profile", defaults.get("default_profile", "draft"))
    selection_reason = "requested by scene"

    if requested_profile == "auto" and profile_override is None:
        requested_profile, selection_reason = recommend_profile(defaults, available_memory_gb)
    if requested_profile == "auto":
        raise PlanningError("The 'auto' profile must be resolved before planning")
    if requested_profile not in profiles:
        raise PlanningError(f"Unknown render profile '{requested_profile}'")

    profile = copy.deepcopy(profiles[requested_profile])
    fps = int(scene_spec.get("fps", profile["fps"]))
    resolution = scene_spec.get("resolution", profile["resolution"])
    width = int(resolution["width"])
    height = int(resolution["height"])
    duration = float(scene_spec["duration"])
    try:
        total_frames = frame_count(duration, fps)
    except ValueError as exc:
        raise PlanningError(str(exc)) from exc
    if total_frames > MAX_FRAMES:
        raise PlanningError(f"Frame count {total_frames} exceeds the limit of {MAX_FRAMES}")
    engine = engine_override or scene_spec.get("engine", profile.get("engine", "eevee"))
    if engine not in ("eevee", "cycles"):
        raise PlanningError(f"Unsupported render engine '{engine}'")
    cycles_device = (cycles_device_override or profile.get("cycles", {}).get("device", "cpu")).lower()
    if cycles_device not in ("auto", "cpu", "cuda", "optix"):
        raise PlanningError(
            f"Unsupported Cycles device '{cycles_device}'; expected one of auto, cpu, cuda, optix"
        )

    frame_padding = int(defaults.get("frame_numbering", {}).get("padding", 4))
    output = Path(output_dir).expanduser().resolve()
    paths: dict[str, Any] = {
        "output_dir": str(output),
        "rgb_dir": str(output / "rgb"),
        "depth_dir": str(output / "depth"),
        "normals_dir": str(output / "normals"),
        "masks_dir": str(output / "masks"),
        "edges_dir": str(output / "edges"),
        "logs_dir": str(output / "logs"),
        "work_dir": str(output / ".work"),
        "scene_blend": str(output / "scene.blend"),
        "scene_copy": str(output / "scene.json"),
        "job_file": str(output / "logs" / "render_request.json"),
        "blender_report": str(output / "logs" / "render_report.json"),
        "cycles_work_rgb": str(output / ".work" / "cycles_rgb" / "rgb_%04d.png"),
        "rgb_pattern": _pattern(output / "rgb", "rgb", ".png"),
        "depth_pattern": _pattern(output / "depth", "depth", ".exr"),
        "normals_pattern": _pattern(output / "normals", "normal", ".exr"),
        "index_pattern": _pattern(output / "masks", "object_index", ".exr"),
        "edges_pattern": _pattern(output / "edges", "edge", ".png"),
    }
    pass_indices = infer_pass_indices(scene.get("objects", []))
    masks: dict[str, dict[str, Any]] = {}
    for object_id, pass_index in pass_indices.items():
        mask_dir = output / "masks" / object_id
        masks[object_id] = {
            "pass_index": pass_index,
            "directory": str(mask_dir),
            "pattern": _pattern(mask_dir, "mask", ".png"),
        }
    paths["mask_directories"] = {object_id: info["directory"] for object_id, info in masks.items()}
    paths["mask_patterns"] = {object_id: info["pattern"] for object_id, info in masks.items()}
    paths["index_sequence"] = paths["index_pattern"]

    structural_requested = any(scene.get("passes", DEFAULT_PASSES).get(key, True) for key in ("depth", "normals", "masks"))
    pass_plan = {
        "rgb": {"enabled": True, "engine": engine, "format": profile["rgb"]},
        "depth": {
            "enabled": bool(scene.get("passes", DEFAULT_PASSES).get("depth", True)),
            "engine": "cycles" if structural_requested else None,
            "format": profile["depth"],
        },
        "normals": {
            "enabled": bool(scene.get("passes", DEFAULT_PASSES).get("normals", True)),
            "engine": "cycles" if structural_requested else None,
            "format": profile["normals"],
        },
        "masks": {
            "enabled": bool(scene.get("passes", DEFAULT_PASSES).get("masks", True)),
            "engine": "cycles" if structural_requested else None,
            "format": profile["masks"],
        },
        "edges": {
            "enabled": bool(scene.get("passes", DEFAULT_PASSES).get("edges", True)),
            "engine": "ffmpeg_canny",
            "source": "rgb",
        },
    }
    visual_passes_enabled = structural_requested
    stages = ["rgb_eevee"] if engine == "eevee" else ["rgb_cycles"]
    if structural_requested and engine == "eevee":
        stages.append("geometry_passes_cycles")
    elif structural_requested and engine == "cycles":
        stages = ["rgb_and_geometry_passes_cycles"]
    if scene.get("passes", DEFAULT_PASSES).get("edges", True):
        stages.append("edges_ffmpeg_canny")

    camera = scene["camera"]
    depth = {
        "engine": "cycles",
        "clip_start": float(camera["clip_start"]),
        "clip_end": float(camera["clip_end"]),
        "normalization": "clamp((depth_m - clip_start) / (clip_end - clip_start), 0, 1)",
        "units": "metres",
        "background_value": 1.0,
        "channels": "RGB, all three channels carry the same normalized depth",
        "color_depth": profile["depth"]["color_depth"],
        "file_format": profile["depth"]["file_format"],
    }
    plan: dict[str, Any] = {
        "schema_version": "1.0",
        "scene_name": scene_spec.get("name", "untitled"),
        "duration_seconds": duration,
        "fps": fps,
        "resolution": {"width": width, "height": height},
        "frame_start": 1,
        "frame_end": total_frames,
        "frame_count": total_frames,
        "frame_padding": frame_padding,
        "render_profile": requested_profile,
        "requested_profile": profile_override or scene_spec.get("render_profile", defaults.get("default_profile", "draft")),
        "profile_reason": selection_reason,
        "engine": engine,
        "pass_engine": profile.get("pass_engine", "cycles"),
        "cycles_device": cycles_device,
        "profile_config": profile,
        "passes": pass_plan,
        "structural_passes_requested": structural_requested,
        "stages": stages,
        "pass_indices": pass_indices,
        "masks": masks,
        "paths": paths,
        "depth": depth,
        "camera": {
            "type": camera["type"],
            "clip_start": float(camera["clip_start"]),
            "clip_end": float(camera["clip_end"]),
            "focal_length_mm": float(camera.get("focal_length", 35.0)),
            "ortho_scale": float(camera.get("ortho_scale", 10.0)),
            "target": copy.deepcopy(camera.get("target")),
        },
        "source_dir": str(Path(base_dir).resolve()) if base_dir is not None else str(PROJECT_ROOT),
        "visual_passes_enabled": visual_passes_enabled,
    }
    return plan


def output_defaults(scene: dict[str, Any], project_root: str | Path | None = None) -> Path:
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    name = _slug(scene.get("scene", {}).get("name", "scene"))
    return root / "output" / name
