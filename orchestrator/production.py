"""Prompt-agnostic, ordered production rendering.

A production is a small manifest that lists shots in playback order. Each shot
points at an ordinary scene JSON file. The existing renderer still renders one
scene at a time; this module only sequences those renders, keeps their outputs
separate, and joins the shot previews into one video.

The format deliberately has no vehicle, character, environment or licence
fields. Content belongs in the shot scenes and their assets.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adapters.generic_video import (
    concat_preview_videos,
    probe_video,
    verify_video_decodable,
)
from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.job_manager import OutputDirectoryError, create_render_job, slugify
from orchestrator.pipeline import (
    RenderResult,
    export_outputs,
    load_scene,
    render_scene,
)
from orchestrator.revision import (
    ShotRevision,
    build_shot_revision,
    check_cached_shot,
    renderer_code_sha256,
    write_shot_revision,
)
from orchestrator.validator import SceneValidationError, validate_scene
from scene_engine.schema import ID_PATTERN
from scene_engine.planner import build_render_plan

PRODUCTION_SCHEMA_VERSION = "1.0"
PRODUCTION_FIELDS = {"version", "metadata", "shots"}
SHOT_FIELDS = {"id", "scene", "title", "description"}
PRODUCTION_OUTPUT_MARKER = ".ai3d-production"
PRODUCTION_MODES: dict[str, dict[str, str]] = {
    "preview": {"profile": "draft", "engine": "cycles", "cycles_device": "auto"},
    "final": {"profile": "reference", "engine": "cycles", "cycles_device": "auto"},
}
FORBIDDEN_SHOT_SETTINGS = ("fps", "resolution", "render_profile", "engine")


class ProductionError(RuntimeError):
    """The production file or its shot plan is not valid."""


@dataclass(frozen=True)
class ProductionShot:
    id: str
    scene: str
    scene_path: Path
    title: str | None
    description: str | None


@dataclass(frozen=True)
class Production:
    path: Path
    root_dir: Path
    slug: str
    metadata: dict[str, Any]
    shots: tuple[ProductionShot, ...]


@dataclass
class ProductionShotPlan:
    index: int
    shot: ProductionShot
    validated_scene: dict[str, Any]
    output_dir: Path
    plan: dict[str, Any]


@dataclass
class RenderedShot:
    index: int
    shot: ProductionShot
    result: RenderResult | None
    output_dir: Path
    plan: dict[str, Any]
    reused: bool = False
    cached_manifest: dict[str, Any] | None = None
    revision: ShotRevision | None = None


@dataclass
class ProductionResult:
    production: Production
    mode: str
    output_dir: Path
    shots: list[RenderedShot]
    manifest: dict[str, Any]
    video: dict[str, Any]


def mode_settings(mode: str) -> dict[str, str]:
    if mode not in PRODUCTION_MODES:
        raise ProductionError(
            f"Unknown production mode '{mode}'. Expected one of: {', '.join(PRODUCTION_MODES)}"
        )
    return dict(PRODUCTION_MODES[mode])


def production_output_dir(
    production: Production,
    mode: str,
    output_dir: str | Path | None = None,
) -> Path:
    mode_settings(mode)
    if output_dir is not None:
        return Path(output_dir).expanduser().resolve()
    return (PROJECT_ROOT / "output" / "productions" / production.slug / mode).resolve()


def validate_production_file(
    path: str | Path,
    *,
    project_root: str | Path | None = None,
) -> Production:
    """Load and validate a production manifest without inspection of scenes."""
    source = Path(path).expanduser().resolve()
    try:
        raw_text = source.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ProductionError(f"Production file not found: {source}") from exc
    except OSError as exc:
        raise ProductionError(f"Could not read production file {source}: {exc}") from exc
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProductionError(
            f"Production file is not valid JSON: {source} ({exc.msg} at line {exc.lineno}, column {exc.colno})"
        ) from exc
    if not isinstance(data, dict):
        raise ProductionError("Production file: top-level JSON value must be an object")
    return validate_production(data, source, project_root=project_root)


def validate_production(
    data: dict[str, Any],
    path: str | Path,
    *,
    project_root: str | Path | None = None,
) -> Production:
    """Validate the production manifest and resolve its shot paths."""
    del project_root  # reserved for callers that validate inside another checkout
    source = Path(path).expanduser().resolve()
    root = source.parent
    errors: list[str] = []

    unknown = sorted(set(data) - PRODUCTION_FIELDS)
    if unknown:
        errors.append("production: unknown field(s): " + ", ".join(unknown))

    version = data.get("version", PRODUCTION_SCHEMA_VERSION)
    if version != PRODUCTION_SCHEMA_VERSION:
        errors.append(
            f"production.version: must be '{PRODUCTION_SCHEMA_VERSION}' (got {version!r})"
        )

    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        errors.append("production.metadata: expected an object")
        metadata = {}

    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots:
        errors.append("production.shots: expected a non-empty list")
        raw_shots = []

    shots: list[ProductionShot] = []
    seen_ids: set[str] = set()
    for shot_index, raw_shot in enumerate(raw_shots, start=1):
        prefix = f"production.shots[{shot_index - 1}]"
        errors_before_shot = len(errors)
        if not isinstance(raw_shot, dict):
            errors.append(f"{prefix}: expected an object")
            continue
        unknown = sorted(set(raw_shot) - SHOT_FIELDS)
        if unknown:
            errors.append(f"{prefix}: unknown field(s): {', '.join(unknown)}")

        shot_id = raw_shot.get("id")
        if not isinstance(shot_id, str) or not re.fullmatch(ID_PATTERN, shot_id):
            errors.append(f"{prefix}.id: expected a valid identifier")
            shot_id = f"shot_{shot_index:02d}"
        elif shot_id in seen_ids:
            errors.append(f"{prefix}.id: duplicate shot id '{shot_id}'")
        else:
            seen_ids.add(shot_id)

        scene_relative = raw_shot.get("scene")
        scene_path: Path | None = None
        if not isinstance(scene_relative, str) or not scene_relative.strip():
            errors.append(f"{prefix}.scene: expected a relative scene JSON path")
        else:
            relative = Path(scene_relative)
            if relative.is_absolute():
                errors.append(f"{prefix}.scene: absolute paths are not allowed")
            elif ".." in relative.parts:
                errors.append(f"{prefix}.scene: '..' path components are not allowed")
            else:
                candidate = (root / relative).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    errors.append(f"{prefix}.scene: path must stay inside the production directory")
                else:
                    if not candidate.is_file():
                        errors.append(f"{prefix}.scene: file not found: {scene_relative}")
                    elif candidate.suffix.lower() != ".json":
                        errors.append(f"{prefix}.scene: expected a .json scene file")
                    else:
                        scene_path = candidate

        title = raw_shot.get("title")
        description = raw_shot.get("description")
        if title is not None and not isinstance(title, str):
            errors.append(f"{prefix}.title: expected a string")
        if description is not None and not isinstance(description, str):
            errors.append(f"{prefix}.description: expected a string")

        if len(errors) > errors_before_shot:
            # Keep scanning so one validation pass reports all structural issues.
            continue
        if scene_path is None:
            continue
        shots.append(
            ProductionShot(
                id=shot_id,
                scene=scene_relative,
                scene_path=scene_path,
                title=title or None,
                description=description or None,
            )
        )

    if errors:
        raise ProductionError("Production validation failed:\n- " + "\n- ".join(errors))

    slug = slugify(root.name)
    return Production(
        path=source,
        root_dir=root,
        slug=slug,
        metadata=copy.deepcopy(metadata),
        shots=tuple(shots),
    )


def preflight_production(
    production: Production,
    mode: str,
    *,
    output_dir: str | Path | None = None,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
) -> list[ProductionShotPlan]:
    """Validate every shot and build its plan before any output is touched."""
    settings = mode_settings(mode)
    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    output_root = production_output_dir(production, mode, output_dir)

    plans: list[ProductionShotPlan] = []
    for index, shot in enumerate(production.shots, start=1):
        raw = load_scene(shot.scene_path)
        scene_spec = raw.get("scene", {})
        conflicts = [key for key in FORBIDDEN_SHOT_SETTINGS if key in scene_spec]
        if conflicts:
            raise ProductionError(
                f"Shot '{shot.id}' sets render setting(s) {', '.join(conflicts)}. "
                "Production shots must not set fps, resolution, render_profile or engine; "
                "the production mode supplies those fixed settings."
            )
        try:
            validated = validate_scene(
                raw,
                profiles=profiles,
                defaults=defaults,
                base_dir=shot.scene_path.parent,
                project_root=PROJECT_ROOT,
            )
        except SceneValidationError as exc:
            raise ProductionError(f"Shot '{shot.id}' failed scene validation:\n{exc}") from exc

        shot_output = output_root / "shots" / shot.id
        plan = build_render_plan(
            validated,
            shot_output,
            profiles=profiles,
            defaults=defaults,
            profile_override=settings["profile"],
            engine_override=settings["engine"],
            cycles_device_override=settings["cycles_device"],
            base_dir=shot.scene_path.parent,
        )
        plans.append(
            ProductionShotPlan(
                index=index,
                shot=shot,
                validated_scene=validated,
                output_dir=shot_output,
                plan=plan,
            )
        )

    if not plans:
        raise ProductionError("A production needs at least one shot.")
    first = plans[0].plan
    for item in plans[1:]:
        plan = item.plan
        if plan["fps"] != first["fps"] or plan["resolution"] != first["resolution"]:
            raise ProductionError(
                "All shots in a production must use the same resolution and frame rate. "
                f"Shot '{plans[0].shot.id}' is {first['resolution']['width']}x{first['resolution']['height']} "
                f"at {first['fps']} fps, but shot '{item.shot.id}' is "
                f"{plan['resolution']['width']}x{plan['resolution']['height']} at {plan['fps']} fps."
            )
    return plans


def _safe_output_root(production: Production, output: Path) -> Path:
    resolved = output.resolve()
    forbidden = {Path("/").resolve(), Path.home().resolve(), PROJECT_ROOT.resolve()}
    if resolved in forbidden:
        raise OutputDirectoryError(f"Refusing to use protected directory as output: {resolved}")
    source = production.root_dir.resolve()
    if source == resolved or source.is_relative_to(resolved) or resolved.is_relative_to(source):
        raise OutputDirectoryError(
            f"Refusing to use {resolved}: output must stay outside the production source directory."
        )
    return resolved


def _prepare_production_output(output: Path, *, overwrite: bool, reuse_shots: bool = False) -> Path:
    if output.exists() and not output.is_dir():
        raise OutputDirectoryError(f"Output path exists and is not a directory: {output}")
    if output.exists() and any(output.iterdir()):
        marked = (
            (output / PRODUCTION_OUTPUT_MARKER).is_file()
            or (output / "production_manifest.json").is_file()
        )
        if reuse_shots:
            if not marked:
                raise OutputDirectoryError(
                    f"Refusing to reuse {output}: it is not marked as a previous production output."
                )
        elif not overwrite:
            raise OutputDirectoryError(
                f"Production output directory is not empty: {output}\n"
                "Use --reuse-shots to keep unchanged shots or --overwrite to replace all outputs."
            )
        elif not marked:
            raise OutputDirectoryError(
                f"Refusing to clear {output}: it is not marked as a previous production output."
            )
        else:
            shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)
    marker = output / PRODUCTION_OUTPUT_MARKER
    if not marker.is_file():
        marker.write_text("ai3d-production\n", encoding="utf-8")
    return output


def _relative_to_project(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path.resolve())


def _require_successful_shot_plan(
    shot: ProductionShot,
    expected: dict[str, Any],
    actual: dict[str, Any],
) -> None:
    if actual["render_profile"] != expected["render_profile"]:
        raise ProductionError(
            f"Shot '{shot.id}' fell back from profile '{expected['render_profile']}' "
            f"to '{actual['render_profile']}'."
        )
    if actual["engine"] != expected["engine"]:
        raise ProductionError(
            f"Shot '{shot.id}' fell back from engine '{expected['engine']}' "
            f"to '{actual['engine']}'."
        )


def _production_identity(production: Production) -> str:
    return _relative_to_project(production.path)


def _runtime_records(item: RenderedShot) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if item.result is not None:
        return (
            copy.deepcopy(item.result.report.get("cycles_device") or {}),
            copy.deepcopy(item.result.fallback_history),
        )
    cached = item.cached_manifest or {}
    render = cached.get("render") if isinstance(cached.get("render"), dict) else {}
    return (
        copy.deepcopy(render.get("cycles_device") or {}),
        copy.deepcopy(render.get("fallback_history") or []),
    )


def _remove_stale_shots(output_root: Path, shot_ids: set[str]) -> None:
    shots_dir = output_root / "shots"
    if not shots_dir.is_dir():
        return
    for child in sorted(shots_dir.iterdir()):
        if child.name in shot_ids:
            continue
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)


def render_production(
    production_path: str | Path,
    *,
    mode: str = "preview",
    output_dir: str | Path | None = None,
    overwrite: bool = False,
    reuse_shots: bool = False,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
) -> ProductionResult:
    """Render every shot in order, assemble the preview, and write a manifest.

    With ``reuse_shots`` a finished shot is reused only when its complete
    revision fingerprint matches. Changed shots are rendered normally and all
    shots are joined again.
    """
    if reuse_shots and overwrite:
        raise ProductionError(
            "--reuse-shots and --overwrite cannot be combined: reuse keeps unchanged shots, "
            "overwrite replaces every shot."
        )
    production = validate_production_file(production_path)
    settings = mode_settings(mode)
    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    root = production_output_dir(production, mode, output_dir)
    root = _safe_output_root(production, root)

    plans = preflight_production(
        production,
        mode,
        output_dir=root,
        profiles=profiles,
        defaults=defaults,
    )

    prepared_root = _prepare_production_output(root, overwrite=overwrite, reuse_shots=reuse_shots)
    production_identity = _production_identity(production)
    code_sha256 = renderer_code_sha256()
    rendered: list[RenderedShot] = []
    for item in plans:
        revision = build_shot_revision(
            production=production_identity,
            shot_id=item.shot.id,
            scene_path=item.shot.scene_path,
            scene=item.validated_scene,
            plan=item.plan,
            mode=mode,
            project_root=PROJECT_ROOT,
            code_sha256=code_sha256,
        )
        if reuse_shots:
            cached_manifest, reason = check_cached_shot(item.output_dir, revision, item.plan)
            if cached_manifest is not None:
                print(
                    f"[{item.index}/{len(plans)}] Reusing shot '{item.shot.id}' (unchanged) ...",
                    flush=True,
                )
                rendered.append(
                    RenderedShot(
                        index=item.index,
                        shot=item.shot,
                        result=None,
                        output_dir=item.output_dir,
                        plan=item.plan,
                        reused=True,
                        cached_manifest=cached_manifest,
                        revision=revision,
                    )
                )
                continue
            print(
                f"[{item.index}/{len(plans)}] Rendering shot '{item.shot.id}' "
                f"({item.plan['duration_seconds']} s, {item.plan['frame_count']} frames; "
                f"cache miss: {reason}) ...",
                flush=True,
            )
        else:
            print(
                f"[{item.index}/{len(plans)}] Rendering shot '{item.shot.id}' "
                f"({item.plan['duration_seconds']} s, {item.plan['frame_count']} frames) ...",
                flush=True,
            )
        job = create_render_job(
            item.validated_scene,
            output_dir=item.output_dir,
            scene_path=item.shot.scene_path,
            profile=settings["profile"],
            engine=settings["engine"],
            cycles_device=settings["cycles_device"],
            job_id=f"{production.slug}-{item.shot.id}-{mode}",
        )
        result = render_scene(
            job,
            overwrite=True,
            profiles=profiles,
            defaults=defaults,
        )
        _require_successful_shot_plan(item.shot, item.plan, result.plan)
        result = export_outputs(result, profiles=profiles, defaults=defaults)
        write_shot_revision(item.output_dir, revision)
        rendered.append(
            RenderedShot(
                index=item.index,
                shot=item.shot,
                result=result,
                output_dir=item.output_dir,
                plan=item.plan,
                reused=False,
                revision=revision,
            )
        )
        device = result.report.get("cycles_device") or {}
        print(
            f"  Shot '{item.shot.id}' complete: "
            f"{result.plan['frame_count']} frames, {result.plan['resolution']['width']}x"
            f"{result.plan['resolution']['height']}, profile {result.plan['render_profile']}, "
            f"device {device.get('actual', '?')} / {device.get('backend', '?')}",
            flush=True,
        )

    preview_paths = [item.output_dir / "preview.mp4" for item in rendered]
    assembled = prepared_root / "preview.mp4"
    log_dir = prepared_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    concat_preview_videos(
        preview_paths,
        assembled,
        log_path=log_dir / "ffmpeg_production_concat.log",
    )

    total_frames = sum(int(item.plan["frame_count"]) for item in rendered)
    planned_duration = sum(float(item.plan["duration_seconds"]) for item in rendered)
    width = int(rendered[0].plan["resolution"]["width"])
    height = int(rendered[0].plan["resolution"]["height"])
    fps = int(rendered[0].plan["fps"])
    total_duration = total_frames / float(fps)
    try:
        assembled_info = probe_video(assembled)
        expected_codec = "h264"
        if assembled_info["codec"] != expected_codec:
            raise ProductionError(
                f"Assembled video codec is {assembled_info['codec']}; expected {expected_codec}."
            )
        if assembled_info["frame_count"] != total_frames:
            raise ProductionError(
                f"Assembled video has {assembled_info['frame_count']} frames; expected {total_frames}."
            )
        if assembled_info["width"] != width or assembled_info["height"] != height:
            raise ProductionError(
                "Assembled video resolution does not match the shot resolution."
            )
        if abs(assembled_info["fps"] - fps) > 0.001:
            raise ProductionError(
                f"Assembled video is {assembled_info['fps']} fps; expected {fps}."
            )
        expected_duration = total_frames / float(fps)
        if abs(assembled_info["duration_seconds"] - expected_duration) > 0.05:
            raise ProductionError(
                f"Assembled video lasts {assembled_info['duration_seconds']} s; "
                f"expected {expected_duration} s."
            )
        verify_video_decodable(assembled)
    except ProductionError:
        raise
    except Exception as exc:
        raise ProductionError(f"Assembled video verification failed: {exc}") from exc

    manifest_shots = []
    for item in rendered:
        cycles_device, fallback_history = _runtime_records(item)
        manifest_shots.append(
            {
                "index": item.index,
                "id": item.shot.id,
                "title": item.shot.title,
                "description": item.shot.description,
                "source_scene": item.shot.scene,
                "output_directory": f"shots/{item.shot.id}",
                "duration_seconds": round(
                    int(item.plan["frame_count"]) / float(item.plan["fps"]), 6
                ),
                "planned_duration_seconds": round(float(item.plan["duration_seconds"]), 6),
                "frame_count": int(item.plan["frame_count"]),
                "fps": int(item.plan["fps"]),
                "resolution": copy.deepcopy(item.plan["resolution"]),
                "render_profile": item.plan["render_profile"],
                "engine": item.plan["engine"],
                "cycles_device": cycles_device,
                "reused": item.reused,
                "revision_fingerprint": item.revision.fingerprint if item.revision else None,
                "preview": f"shots/{item.shot.id}/preview.mp4",
                "manifest": f"shots/{item.shot.id}/manifest.json",
                "revision": f"shots/{item.shot.id}/revision.json",
                "fallback_history": fallback_history,
            }
        )

    manifest = {
        "version": PRODUCTION_SCHEMA_VERSION,
        "production": {
            "slug": production.slug,
            "path": _relative_to_project(production.path),
            "metadata": production.metadata,
        },
        "mode": mode,
        "render_settings": {
            "profile": settings["profile"],
            "engine": settings["engine"],
            "cycles_device_requested": settings["cycles_device"],
        },
        "revision": {
            "enabled": reuse_shots,
            "renderer_code_sha256": code_sha256,
            "reused_shots": [item.shot.id for item in rendered if item.reused],
            "rendered_shots": [item.shot.id for item in rendered if not item.reused],
        },
        "output": {
            "directory": ".",
            "preview": "preview.mp4",
            "manifest": "production_manifest.json",
        },
        "duration_seconds": round(total_duration, 6),
        "planned_duration_seconds": round(planned_duration, 6),
        "frame_count": total_frames,
        "fps": fps,
        "resolution": {"width": width, "height": height},
        "shots": manifest_shots,
        "video": copy.deepcopy(assembled_info),
        "complete": True,
    }
    manifest_path = prepared_root / "production_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    _remove_stale_shots(prepared_root, {item.shot.id for item in rendered})

    print(
        f"Production video: {assembled}\n"
        f"  {total_frames} frames, {total_duration:g} s, {width}x{height}, {fps} fps, "
        f"mode {mode}\n"
        f"  Manifest: {manifest_path}",
        flush=True,
    )
    return ProductionResult(
        production=production,
        mode=mode,
        output_dir=prepared_root,
        shots=rendered,
        manifest=manifest,
        video=assembled_info,
    )


def print_production_summary(
    production: Production,
    plans: list[ProductionShotPlan],
    mode: str,
) -> None:
    settings = mode_settings(mode)
    print(f"Production: {production.metadata.get('title', production.slug)}")
    print(f"Slug: {production.slug}  Shots: {len(plans)}")
    print(f"Mode: {mode} (profile {settings['profile']}, engine {settings['engine']}, device {settings['cycles_device']})")
    total_frames = 0
    total_duration = 0.0
    for item in plans:
        plan = item.plan
        shot_frames = int(plan["frame_count"])
        shot_duration = shot_frames / float(plan["fps"])
        total_frames += shot_frames
        total_duration += shot_duration
        print(
            f"  {item.index:02d} {item.shot.id}: {item.shot.scene} "
            f"({shot_frames} frames, {shot_duration:g} s, "
            f"{plan['resolution']['width']}x{plan['resolution']['height']} at {plan['fps']} fps)"
        )
    print(f"Total: {total_frames} frames, {total_duration:g} s")
