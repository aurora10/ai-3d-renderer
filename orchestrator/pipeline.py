"""End-to-end orchestration and the public Python interface.

The public flow is intentionally small::

    scene = load_scene("scene.json")
    validate_scene(scene)
    job = create_render_job(scene)
    result = render_scene(job)
    export_outputs(result)

No AI provider is involved here.  An LLM can produce JSON later without being
given access to Blender or to Python execution.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adapters.generic_video import (
    MediaError,
    encode_preview_mp4,
    generate_edge_maps,
)
from orchestrator.blender_runner import BlenderError, BlenderRun, discover_blender, read_render_report, run_blender_script
from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.job_manager import (
    GENERATED_OUTPUTS,
    RenderJob,
    create_render_job,
    prepare_output_directory,
    write_render_request,
)
from orchestrator.validator import SceneValidationError, validate_scene
from orchestrator.verify import VerificationError, verify_preview_video, verify_render_outputs
from scene_engine.planner import PlanningError, build_render_plan
from scene_engine.schema import SceneDocument

__all__ = [
    "RenderJob",
    "RenderResult",
    "PipelineError",
    "load_scene",
    "validate_scene",
    "create_render_job",
    "render_scene",
    "export_outputs",
    "run_pipeline",
    "SceneValidationError",
    "PlanningError",
]


class PipelineError(RuntimeError):
    """The pipeline failed after all applicable fallbacks were exhausted."""


@dataclass
class RenderResult:
    job: RenderJob
    plan: dict[str, Any]
    report: dict[str, Any]
    blender_run: BlenderRun
    requested_profile: str
    fallback_history: list[dict[str, Any]]
    scene_request: dict[str, Any]
    external_wall_seconds: float
    manifest: dict[str, Any] | None = field(default=None)
    verification: dict[str, Any] | None = field(default=None)
    media: dict[str, Any] | None = field(default=None)


def load_scene(path: str | Path) -> dict[str, Any]:
    """Load a scene JSON file without executing any of its content."""
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8") as handle:
            scene = json.load(handle)
    except FileNotFoundError as exc:
        raise SceneValidationError([f"Scene file not found: {source}"]) from exc
    except json.JSONDecodeError as exc:
        raise SceneValidationError(
            [f"Scene file is not valid JSON: {source} ({exc.msg} at line {exc.lineno}, column {exc.colno})"]
        ) from exc
    if not isinstance(scene, dict):
        raise SceneValidationError(["scene: top-level JSON value must be an object"])
    return SceneDocument(scene, source)


def _scene_copy(scene: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(scene, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _clean_for_retry(output_dir: Path) -> None:
    """Remove generated render artifacts while keeping logs and the scene copy."""
    for name in GENERATED_OUTPUTS:
        if name in ("logs", "scene.json"):
            continue
        target = output_dir / name
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()


def _fallback_attempts(primary_plan: dict[str, Any]) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = [
        {
            "label": "primary",
            "profile_override": None,
            "engine_override": None,
            "cycles_device_override": None,
        }
    ]
    primary_device = primary_plan.get("cycles_device", "cpu")
    seen = {(primary_plan["render_profile"], primary_plan["engine"], primary_device)}
    if primary_plan["engine"] == "cycles" and primary_device != "cpu":
        candidate = (primary_plan["render_profile"], "cycles", "cpu")
        if candidate not in seen:
            attempts.append(
                {
                    "label": "cpu_device_fallback",
                    "profile_override": primary_plan["render_profile"],
                    "engine_override": "cycles",
                    "cycles_device_override": "cpu",
                }
            )
            seen.add(candidate)
    if primary_plan["engine"] == "eevee":
        candidate = (primary_plan["render_profile"], "cycles", primary_device)
        if candidate not in seen:
            attempts.append(
                {
                    "label": "gpu_compatibility_fallback",
                    "profile_override": primary_plan["render_profile"],
                    "engine_override": "cycles",
                    "cycles_device_override": primary_device,
                }
            )
            seen.add(candidate)
    if primary_plan["render_profile"] != "draft":
        candidate = ("draft", "cycles", primary_device)
        if candidate not in seen:
            attempts.append(
                {
                    "label": "lighter_profile_fallback",
                    "profile_override": "draft",
                    "engine_override": "cycles",
                    "cycles_device_override": primary_device,
                }
            )
            seen.add(candidate)
    return attempts


def _should_retry(exc: Exception, plan: dict[str, Any]) -> bool:
    """Retry for render-stage or timeout failures, not scene-building bugs."""
    if "timed out" in str(exc):
        return True
    report_path = Path(plan["paths"]["blender_report"])
    traceback_text = ""
    if report_path.exists():
        try:
            traceback_text = str(json.loads(report_path.read_text(encoding="utf-8")).get("traceback", ""))
        except (OSError, json.JSONDecodeError):
            traceback_text = ""
    render_markers = (
        "render_rgb_eevee",
        "render_geometry_passes_cycles",
        "render_cycles_all",
        "bpy.ops.render.render",
    )
    if any(marker in traceback_text for marker in render_markers):
        return True
    log_path = getattr(exc, "log_path", None)
    if log_path:
        try:
            log_text = Path(log_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            log_text = ""
        for marker in ("Segmentation fault", "GPU", "OpenGL", "Metal", "out of memory", "CUDA"):
            if marker.lower() in log_text.lower():
                return True
    return False


def _attempt_summary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "render_profile": plan["render_profile"],
        "engine": plan["engine"],
        "cycles_device": plan.get("cycles_device", "cpu"),
        "resolution": plan["resolution"],
        "fps": plan["fps"],
        "frame_count": plan["frame_count"],
        "stages": plan["stages"],
    }


def render_scene(
    job: RenderJob,
    *,
    overwrite: bool = False,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
    available_memory_gb: float | None = None,
) -> RenderResult:
    """Validate, plan and render a job.  Does not encode video or manifest."""
    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    try:
        scene = validate_scene(
            job.scene,
            profiles=profiles,
            defaults=defaults,
            base_dir=job.base_dir,
            project_root=PROJECT_ROOT,
        )
    except SceneValidationError:
        raise

    job.scene = scene
    job.requested_profile = scene["scene"].get("render_profile", defaults.get("default_profile", "draft"))
    primary_plan = build_render_plan(
        scene,
        job.output_dir,
        profiles=profiles,
        defaults=defaults,
        available_memory_gb=available_memory_gb,
        profile_override=job.profile_override,
        engine_override=job.engine_override,
        cycles_device_override=job.cycles_device_override,
        base_dir=job.base_dir,
    )

    executable = discover_blender(defaults=defaults)
    output_dir = prepare_output_directory(job.output_dir, overwrite=overwrite, project_root=PROJECT_ROOT)
    _scene_copy(scene, output_dir / "scene.json")
    script = PROJECT_ROOT / "blender" / "render_scene.py"
    max_render_seconds = float(defaults.get("render", {}).get("max_render_seconds", 1800))
    timeout = max_render_seconds if max_render_seconds > 0 else None

    attempts = _fallback_attempts(primary_plan)
    history: list[dict[str, Any]] = []
    last_error: Exception | None = None
    final_plan: dict[str, Any] | None = None
    final_run: BlenderRun | None = None
    final_report: dict[str, Any] | None = None
    wall_started = datetime.now(timezone.utc)

    for index, attempt in enumerate(attempts, start=1):
        if index == 1:
            plan = primary_plan
        else:
            _clean_for_retry(output_dir)
            try:
                plan = build_render_plan(
                    scene,
                    job.output_dir,
                    profiles=profiles,
                    defaults=defaults,
                    available_memory_gb=available_memory_gb,
                    profile_override=attempt["profile_override"],
                    engine_override=attempt["engine_override"],
                    cycles_device_override=attempt.get("cycles_device_override"),
                    base_dir=job.base_dir,
                )
            except PlanningError as exc:
                last_error = exc
                history.append(
                    {
                        "attempt": index,
                        "label": attempt["label"],
                        "outcome": "planning_failed",
                        "error": str(exc),
                    }
                )
                continue
        job.status = "rendering"
        write_render_request(job, plan)
        log_path = output_dir / "logs" / f"blender_render_attempt_{index}.log"
        try:
            run = run_blender_script(
                executable,
                script,
                output_dir / "logs" / "render_request.json",
                log_path,
                timeout_seconds=timeout,
                cwd=PROJECT_ROOT,
            )
            report = read_render_report(plan["paths"]["blender_report"])
            if report.get("status") != "ok":
                raise BlenderError(
                    "Blender report status is not ok: " + "; ".join(report.get("errors", [])),
                    returncode=run.returncode,
                    log_path=str(log_path),
                )
            final_plan, final_run, final_report = plan, run, report
            history.append(
                {
                    "attempt": index,
                    "label": attempt["label"],
                    "outcome": "success",
                    **_attempt_summary(plan),
                }
            )
            shutil.copyfile(log_path, output_dir / "logs" / "blender_render.log")
            break
        except (BlenderError, VerificationError, OSError, ValueError) as exc:
            last_error = exc
            history.append(
                {
                    "attempt": index,
                    "label": attempt["label"],
                    "outcome": "timed_out" if "timed out" in str(exc) else "failed",
                    **_attempt_summary(plan),
                    "error": str(exc)[:4000],
                    "log": str(log_path.relative_to(output_dir)),
                }
            )
            report_path = Path(plan["paths"]["blender_report"])
            if report_path.exists():
                try:
                    shutil.copyfile(report_path, output_dir / "logs" / f"blender_report_attempt_{index}.json")
                except OSError:
                    pass
            if not _should_retry(exc, plan):
                break
            continue

    if final_plan is None or final_run is None or final_report is None:
        details = "\n".join(
            f"  attempt {entry['attempt']} ({entry['label']}): {entry['outcome']} — {entry.get('error', '')}"
            for entry in history
        )
        raise PipelineError(f"Rendering failed after {len(history)} attempt(s).\n{details}") from last_error

    job.status = "rendered"
    job.metadata["fallback_history"] = history
    wall_seconds = (datetime.now(timezone.utc) - wall_started).total_seconds()
    return RenderResult(
        job=job,
        plan=final_plan,
        report=final_report,
        blender_run=final_run,
        requested_profile=primary_plan["requested_profile"],
        fallback_history=history,
        scene_request=job.scene["scene"],
        external_wall_seconds=wall_seconds,
    )


def _relative_pattern(pattern: str, output_dir: Path) -> str:
    path = Path(pattern)
    try:
        return str(path.relative_to(output_dir))
    except ValueError:
        return str(path)


def _build_manifest(result: RenderResult, verification: dict[str, Any], video_info: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    plan = result.plan
    report = result.report
    scene = result.job.scene
    output_dir = result.job.output_dir
    profile = plan["profile_config"]
    scene_spec = scene["scene"]
    camera_spec = scene["camera"]
    relative = lambda key: _relative_pattern(plan["paths"][key], output_dir)  # noqa: E731
    pass_map = plan["passes"]
    cycles_device = report.get("cycles_device") or {}
    cycles_actual = cycles_device.get("actual")
    cycles_label = "cycles_gpu" if cycles_actual == "GPU" else "cycles_cpu" if cycles_actual == "CPU" else "cycles"
    rgb_engine_label = plan["engine"] if plan["engine"] == "eevee" else cycles_label
    data_pass_engine = cycles_label if plan.get("structural_passes_requested") else None

    objects = []
    for object_spec in scene.get("objects", []):
        objects.append(
            {
                "id": object_spec["id"],
                "type": object_spec["type"],
                "pass_index": plan["pass_indices"].get(object_spec["id"]),
                "material": object_spec.get("material") if isinstance(object_spec.get("material"), str) else (
                    "inline" if isinstance(object_spec.get("material"), dict) else None
                ),
                "directory": f"masks/{object_spec['id']}" if pass_map["masks"]["enabled"] else None,
            }
        )

    return {
        "schema_version": "1.0",
        "kind": "ai3d.render_manifest",
        "job_id": result.job.job_id,
        "created_at": result.job.created_at,
        "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scene": {
            "name": plan["scene_name"],
            "scene_json": "scene.json",
            "scene_blend": "scene.blend",
            "source_scene_path": str(result.job.scene_path) if result.job.scene_path else None,
            "metadata": scene.get("metadata", {}),
        },
        "render": {
            "requested_profile": result.requested_profile,
            "effective_profile": plan["render_profile"],
            "profile_reason": plan["profile_reason"],
            "engine": plan["engine"],
            "pass_engine": plan["pass_engine"],
            "cycles_device": cycles_device,
            "gpu_fallback": bool(cycles_device.get("fallback", False)),
            "resolution": plan["resolution"],
            "fps": plan["fps"],
            "frame_start": plan["frame_start"],
            "frame_end": plan["frame_end"],
            "frame_count": plan["frame_count"],
            "duration_seconds": round(plan["frame_count"] / float(plan["fps"]), 9),
            "scene_requested_duration_seconds": plan["duration_seconds"],
            "scene_requested_fps": scene_spec.get("fps"),
            "scene_requested_resolution": scene_spec.get("resolution"),
            "profile_fps": profile.get("fps"),
            "profile_resolution": profile.get("resolution"),
            "stages": plan["stages"],
            "fallback_history": result.fallback_history,
        },
        "scene_settings": {
            "world": scene_spec.get("world"),
            "units": scene_spec.get("units"),
            "coordinate_system": scene_spec.get("coordinate_system"),
        },
        "camera": {
            "type": camera_spec["type"],
            "position": camera_spec["position"],
            "rotation_degrees": camera_spec["rotation"],
            "focal_length_mm": camera_spec.get("focal_length"),
            "ortho_scale": camera_spec.get("ortho_scale"),
            "sensor_width_mm": camera_spec.get("sensor_width_mm"),
            "clip_start": camera_spec.get("clip_start"),
            "clip_end": camera_spec.get("clip_end"),
            "target": camera_spec.get("target"),
            "animation": camera_spec.get("animation", []),
            "samples": report.get("camera_samples", []),
            "note": "Camera transforms are baked per frame. Samples are read back from the rendered Blender scene.",
        },
        "objects": objects,
        "object_id_map": plan["pass_indices"],
        "passes": {
            "rgb": {
                "enabled": True,
                "engine": rgb_engine_label,
                "format": "PNG RGB 8-bit",
                "directory": "rgb",
                "pattern": "rgb_%04d.png",
                "frame_count": plan["frame_count"],
                "resolution": plan["resolution"],
            },
            "depth": {
                "enabled": pass_map["depth"]["enabled"],
                "engine": data_pass_engine,
                "format": (f"{profile['depth']['file_format']} RGB float {profile['depth']['color_depth']}-bit"),
                "directory": "depth",
                "pattern": "depth_%04d.exr",
                "frame_count": plan["frame_count"] if pass_map["depth"]["enabled"] else 0,
                "depth": plan["depth"],
            },
            "normals": {
                "enabled": pass_map["normals"]["enabled"],
                "engine": data_pass_engine,
                "format": (f"{profile['normals']['file_format']} RGB float {profile['normals']['color_depth']}-bit"),
                "directory": "normals",
                "pattern": "normal_%04d.exr",
                "frame_count": plan["frame_count"] if pass_map["normals"]["enabled"] else 0,
                "space": "world",
                "channels": "RGB = world-space surface normal (x, y, z), each in [-1, 1]",
                "background": [0.0, 0.0, 0.0],
            },
            "masks": {
                "enabled": pass_map["masks"]["enabled"],
                "engine": data_pass_engine,
                "method": "object index pass + compositor ID Mask",
                "object_index": {
                    "directory": "masks",
                    "pattern": "object_index_%04d.exr",
                    "format": "OpenEXR float 32-bit RGB carrying the raw pass_index",
                    "frame_count": plan["frame_count"] if pass_map["masks"]["enabled"] else 0,
                },
                "individual": {
                    "directory": "masks/<object_id>",
                    "pattern": "mask_%04d.png",
                    "format": "PNG RGB 8-bit, white inside object, black outside",
                    "frame_count": plan["frame_count"] if pass_map["masks"]["enabled"] else 0,
                },
                "object_ids": plan["pass_indices"],
            },
            "edges": {
                "enabled": pass_map["edges"]["enabled"],
                "engine": "ffmpeg",
                "source": "rgb",
                "algorithm": "FFmpeg edgedetect",
                "mode": defaults.get("edges", {}).get("mode", "canny"),
                "low_threshold": defaults.get("edges", {}).get("low", 0.1),
                "high_threshold": defaults.get("edges", {}).get("high", 0.3),
                "directory": "edges",
                "pattern": "edge_%04d.png",
                "format": "PNG grayscale 8-bit",
                "frame_count": plan["frame_count"] if pass_map["edges"]["enabled"] else 0,
            },
        },
        "depth_normalization": plan["depth"],
        "coordinate_conventions": {
            "coordinate_system": "right_handed_z_up",
            "units": "metres (1 Blender unit = 1 metre)",
            "camera_forward_axis": "local -Z",
            "camera_up_axis": "local +Y",
            "rotation_units": "degrees (Euler XYZ) in scene JSON and manifest",
            "color_inputs": "sRGB hex strings or sRGB channel arrays; converted to linear before shading",
            "frame_numbering": "1-based, contiguous; frame 1 is at t=0",
            "animation_timing": "t = (frame - 1) / fps; rendered duration = frame_count / fps",
        },
        "render_settings": {
            "profile": plan["render_profile"],
            "profile_config": profile,
            "blender_version": report.get("blender_version"),
            "color_management": profile.get("color_management"),
            "rgb_engine": rgb_engine_label,
            "data_pass_engine": data_pass_engine,
            "cycles_device": cycles_device,
        },
        "timing": {
            "external_wall_seconds": round(result.external_wall_seconds, 6),
            "blender_wall_seconds": round(result.blender_run.wall_seconds, 6),
            "blender": report.get("timing_seconds"),
            "stages": report.get("stage_timings_seconds"),
        },
        "memory": {
            "blender_peak_rss_mb": report.get("peak_rss_mb"),
            "host_memory_gb": None,
        },
        "blender_process": {
            "executable": str(result.blender_run.executable),
            "command": result.blender_run.command,
            "log": "logs/blender_render.log",
            "report": "logs/render_report.json",
        },
        "video": {
            "path": "preview.mp4",
            "container": "MP4",
            "codec": video_info.get("codec"),
            "pixel_format": video_info.get("pixel_format"),
            "width": video_info.get("width"),
            "height": video_info.get("height"),
            "fps": video_info.get("fps"),
            "frame_count": video_info.get("frame_count"),
            "duration_seconds": video_info.get("duration_seconds"),
            "size_bytes": video_info.get("size_bytes"),
            "decode_check": "passed (ffmpeg full decode)",
        },
        "outputs": {
            "output_directory": str(output_dir),
            "rgb": {"directory": "rgb", "pattern": "rgb_%04d.png"},
            "depth": {"directory": "depth", "pattern": "depth_%04d.exr"},
            "normals": {"directory": "normals", "pattern": "normal_%04d.exr"},
            "mask_object_index": {"directory": "masks", "pattern": "object_index_%04d.exr"},
            "masks": {"directory": "masks/<object_id>", "pattern": "mask_%04d.png"},
            "edges": {"directory": "edges", "pattern": "edge_%04d.png"},
            "preview": "preview.mp4",
            "scene_json": "scene.json",
            "scene_blend": "scene.blend",
            "manifest": "manifest.json",
            "rgb_pattern_relative": relative("rgb_pattern"),
            "depth_pattern_relative": relative("depth_pattern"),
            "normals_pattern_relative": relative("normals_pattern"),
            "index_pattern_relative": relative("index_pattern"),
            "edges_pattern_relative": relative("edges_pattern"),
        },
        "verification": {
            "checks": "enabled passes have contiguous frames, expected resolution, and matching camera sample frames",
            "camera_sample_count": len(report.get("camera_samples", [])),
            "sequences": verification,
        },
    }


def export_outputs(
    result: RenderResult,
    *,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
) -> RenderResult:
    """Generate edges, encode the preview, verify outputs and write manifest."""
    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    plan = result.plan
    output_dir = result.job.output_dir
    log_dir = output_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    passes = plan["passes"]

    if passes.get("edges", {}).get("enabled") is not True:
        # Keep the directory absent rather than creating an empty one.
        pass
    else:
        generate_edge_maps(
            plan["paths"]["rgb_pattern"],
            plan["paths"]["edges_dir"],
            plan["paths"]["edges_pattern"],
            fps=plan["fps"],
            frame_count=plan["frame_count"],
            edges_config=defaults.get("edges", {}),
            log_path=log_dir / "ffmpeg_edges.log",
        )

    verification = verify_render_outputs(plan, result.report)

    video_config = defaults.get("video", {})
    preview_path = output_dir / "preview.mp4"
    encode_preview_mp4(
        plan["paths"]["rgb_pattern"],
        preview_path,
        fps=plan["fps"],
        frame_count=plan["frame_count"],
        width=plan["resolution"]["width"],
        height=plan["resolution"]["height"],
        video_config=video_config,
        log_path=log_dir / "ffmpeg_encode.log",
    )
    expected_codec = "h264" if video_config.get("codec", "libx264") == "libx264" else video_config.get("codec", "libx264")
    video_info = verify_preview_video(
        preview_path,
        expected_frames=plan["frame_count"],
        expected_fps=plan["fps"],
        width=plan["resolution"]["width"],
        height=plan["resolution"]["height"],
        expected_codec=str(expected_codec),
        expected_pixel_format=str(video_config.get("pixel_format", "yuv420p")),
    )

    manifest = _build_manifest(result, verification, video_info, defaults)
    manifest["memory"]["host_memory_gb"] = _host_memory_gb()
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    result.manifest = manifest
    result.verification = verification
    result.media = video_info
    result.job.status = "complete"
    result.job.metadata["fallback_history"] = result.fallback_history
    return result


def _host_memory_gb() -> float | None:
    try:
        from orchestrator.hardware import memory_gb

        return round(memory_gb(), 3)
    except Exception:
        return None


def run_pipeline(
    scene_path: str | Path,
    *,
    output_dir: str | Path | None = None,
    overwrite: bool = False,
    profile: str | None = None,
    engine: str | None = None,
    cycles_device: str | None = None,
) -> RenderResult:
    """Convenience wrapper: JSON file in, synchronized outputs out."""
    source = Path(scene_path).expanduser().resolve()
    scene = load_scene(source)
    validated = validate_scene(scene, base_dir=source.parent)
    job = create_render_job(
        validated,
        output_dir=output_dir,
        scene_path=source,
        profile=profile,
        engine=engine,
        cycles_device=cycles_device,
    )
    result = render_scene(job, overwrite=overwrite)
    return export_outputs(result)
