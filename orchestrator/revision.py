"""Per-shot production revision fingerprints.

A preview revision reuses a finished shot only when every input that can change
its pixels or video is unchanged. The fingerprint covers the shot scene, its
referenced files (models, textures and glTF/OBJ sidecars), the fixed mode and
render plan, and the renderer code and profiles. It never relies on file
modification times.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import unquote

from orchestrator.config import PROJECT_ROOT
from scene_engine.schema import IMAGE_EXTENSIONS

REVISION_SCHEMA_VERSION = "1.0"
SHOT_REVISION_KIND = "ai3d.production_shot_revision"
SHOT_REVISION_FILENAME = "revision.json"
SHOT_MANIFEST_KIND = "ai3d.render_manifest"

PLAN_EXCLUDED_FIELDS = {"paths", "masks", "source_dir"}

CODE_SOURCES = (
    "adapters/generic_video.py",
    "blender",
    "configs/defaults.json",
    "configs/profiles.json",
    "orchestrator/blender_runner.py",
    "orchestrator/config.py",
    "orchestrator/job_manager.py",
    "orchestrator/pipeline.py",
    "orchestrator/production.py",
    "orchestrator/revision.py",
    "orchestrator/validator.py",
    "orchestrator/verify.py",
    "scene_engine",
)


@dataclass(frozen=True)
class ShotRevision:
    mode: str
    production: str
    shot_id: str
    fingerprint: str
    plan: dict[str, Any]
    scene: dict[str, Any]
    dependencies: tuple[dict[str, Any], ...]
    code_sha256: str
    schema_version: str = REVISION_SCHEMA_VERSION
    kind: str = SHOT_REVISION_KIND

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _display_path(path: Path, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def renderer_code_sha256(project_root: str | Path | None = None) -> str:
    """Hash the code and configuration that decide what a shot render contains."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    files: list[Path] = []
    for source in CODE_SOURCES:
        target = root / source
        if target.is_dir():
            files.extend(sorted(path for path in target.glob("*.py") if path.is_file()))
        elif target.is_file():
            files.append(target)
    digest = hashlib.sha256()
    for path in sorted(set(files), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _resolve_asset(value: str, scene_path: Path, project_root: Path) -> Path | None:
    represented = Path(value)
    if represented.is_absolute():
        return represented if represented.is_file() else None
    for base in (scene_path.parent, project_root):
        candidate = (base / represented).resolve()
        if candidate.is_file():
            return candidate
    return None


def _add_dependency(
    resolved: Path | None,
    value: str,
    role: str,
    *,
    dependencies: dict[tuple[str, str], dict[str, Any]],
    project_root: Path,
) -> None:
    if resolved is None or not resolved.is_file():
        dependencies[(value, role)] = {
            "path": value,
            "role": role,
            "missing": True,
        }
        return
    dependencies[(_display_path(resolved, project_root), role)] = {
        "path": _display_path(resolved, project_root),
        "role": role,
        "sha256": sha256_file(resolved),
        "size": resolved.stat().st_size,
    }


def _gltf_sidecars(
    model_path: Path,
    *,
    root: Path,
    dependencies: dict[tuple[str, str], dict[str, Any]],
) -> None:
    try:
        payload = json.loads(model_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(payload, dict):
        return
    for role, key in (("gltf-buffer", "buffers"), ("gltf-image", "images")):
        items = payload.get(key, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            uri = item.get("uri")
            if not isinstance(uri, str) or not uri or uri.startswith("data:"):
                continue
            if "://" in uri:
                continue
            decoded = unquote(uri)
            candidate = (model_path.parent / decoded).resolve()
            _add_dependency(
                candidate if candidate.is_file() else None,
                decoded,
                role,
                dependencies=dependencies,
                project_root=root,
            )


def _mtl_texture_paths(mtl_path: Path) -> list[str]:
    textures: list[str] = []
    try:
        text = mtl_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return textures
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lowered = stripped.lower()
        if not (lowered.startswith("map_") or lowered.split(maxsplit=1)[0] in {"bump", "norm", "disp", "decal", "refl"}):
            continue
        parts = stripped.split()
        if len(parts) >= 2:
            textures.append(parts[-1].replace("\\", "/"))
    return textures


def _obj_sidecars(
    model_path: Path,
    *,
    root: Path,
    dependencies: dict[tuple[str, str], dict[str, Any]],
) -> None:
    try:
        text = model_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.lower().startswith("mtllib "):
            continue
        for name in stripped.split(maxsplit=1)[1].split():
            mtl = (model_path.parent / name.replace("\\", "/")).resolve()
            _add_dependency(
                mtl if mtl.is_file() else None,
                name,
                "obj-material-library",
                dependencies=dependencies,
                project_root=root,
            )
            if mtl.is_file():
                for texture in _mtl_texture_paths(mtl):
                    for base in (mtl.parent, model_path.parent):
                        candidate = (base / texture).resolve()
                        if candidate.is_file():
                            _add_dependency(
                                candidate,
                                texture,
                                "obj-texture",
                                dependencies=dependencies,
                                project_root=root,
                            )
                            break
                    else:
                        _add_dependency(
                            None,
                            texture,
                            "obj-texture",
                            dependencies=dependencies,
                            project_root=root,
                        )


def _model_sidecars(
    model_path: Path,
    *,
    root: Path,
    dependencies: dict[tuple[str, str], dict[str, Any]],
) -> None:
    suffix = model_path.suffix.lower()
    if suffix == ".gltf":
        _gltf_sidecars(model_path, root=root, dependencies=dependencies)
    elif suffix == ".obj":
        _obj_sidecars(model_path, root=root, dependencies=dependencies)
    elif suffix == ".fbx":
        # FBX has no reliable portable parser for external image references.
        # Include image files below the model folder, which is conservative.
        for candidate in sorted(model_path.parent.rglob("*")):
            if candidate.is_file() and candidate.suffix.lower() in IMAGE_EXTENSIONS:
                _add_dependency(
                    candidate,
                    _display_path(candidate, root),
                    "fbx-image",
                    dependencies=dependencies,
                    project_root=root,
                )


def collect_scene_dependencies(
    scene: dict[str, Any],
    scene_path: str | Path,
    *,
    project_root: str | Path | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return content hashes for files the scene references outside itself."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    source = Path(scene_path).expanduser().resolve()
    dependencies: dict[tuple[str, str], dict[str, Any]] = {}

    def add_texture(value: str, role: str) -> None:
        _add_dependency(
            _resolve_asset(value, source, root),
            value,
            role,
            dependencies=dependencies,
            project_root=root,
        )

    for material in scene.get("materials", {}).values():
        if not isinstance(material, dict):
            continue
        for channel, value in (material.get("textures") or {}).items():
            if isinstance(value, str):
                add_texture(value, f"texture:{channel}")
    for object_spec in scene.get("objects", []):
        if not isinstance(object_spec, dict):
            continue
        if object_spec.get("type") == "imported_model":
            model_path = (object_spec.get("params") or {}).get("path")
            if isinstance(model_path, str):
                resolved = _resolve_asset(model_path, source, root)
                _add_dependency(
                    resolved,
                    model_path,
                    "imported-model",
                    dependencies=dependencies,
                    project_root=root,
                )
                if resolved is not None and resolved.is_file():
                    _model_sidecars(resolved, root=root, dependencies=dependencies)
        material = object_spec.get("material")
        if isinstance(material, dict):
            for channel, value in (material.get("textures") or {}).items():
                if isinstance(value, str):
                    add_texture(value, f"texture:{channel}")
    world = scene.get("scene", {}).get("world", {})
    if isinstance(world, dict) and isinstance(world.get("image"), str):
        add_texture(world["image"], "world-image")

    return tuple(sorted(dependencies.values(), key=lambda item: (item["role"], item["path"])))


def _stable_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        key: copy.deepcopy(value)
        for key, value in plan.items()
        if key not in PLAN_EXCLUDED_FIELDS
    }


def build_shot_revision(
    *,
    production: str,
    shot_id: str,
    scene_path: str | Path,
    scene: dict[str, Any],
    plan: dict[str, Any],
    mode: str,
    project_root: str | Path | None = None,
    code_sha256: str | None = None,
) -> ShotRevision:
    """Build the complete revision identity for one planned shot."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    source = Path(scene_path).expanduser().resolve()
    scene_bytes = source.read_bytes()
    scene_sha = _sha256_bytes(scene_bytes)
    dependencies = collect_scene_dependencies(scene, source, project_root=root)
    code_sha = code_sha256 if code_sha256 is not None else renderer_code_sha256(root)
    plan_key = _stable_plan(plan)
    fingerprint_payload = {
        "schema_version": REVISION_SCHEMA_VERSION,
        "mode": mode,
        "production": production,
        "shot_id": shot_id,
        "plan": plan_key,
        "scene_sha256": scene_sha,
        "dependencies": list(dependencies),
        "renderer_code_sha256": code_sha,
    }
    fingerprint = _sha256_bytes(_canonical(fingerprint_payload).encode("utf-8"))
    return ShotRevision(
        mode=mode,
        production=production,
        shot_id=shot_id,
        fingerprint=fingerprint,
        plan=plan_key,
        scene={
            "path": _display_path(source, root),
            "sha256": scene_sha,
        },
        dependencies=dependencies,
        code_sha256=code_sha,
    )


def write_shot_revision(shot_output_dir: str | Path, revision: ShotRevision) -> Path:
    target = Path(shot_output_dir) / SHOT_REVISION_FILENAME
    record = revision.to_dict()
    record["created_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return target


def check_cached_shot(
    shot_output_dir: str | Path,
    revision: ShotRevision,
    plan: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    """Return a complete cached shot manifest, or a reason it cannot be reused."""
    output = Path(shot_output_dir)
    revision_path = output / SHOT_REVISION_FILENAME
    manifest_path = output / "manifest.json"
    preview_path = output / "preview.mp4"
    if not revision_path.is_file():
        return None, "no revision record"
    if not manifest_path.is_file():
        return None, "no shot manifest"
    if not preview_path.is_file() or preview_path.stat().st_size <= 0:
        return None, "no shot preview video"
    try:
        record = json.loads(revision_path.read_text(encoding="utf-8"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"unreadable revision or manifest ({exc})"
    if not isinstance(record, dict) or not isinstance(manifest, dict):
        return None, "revision or manifest is not an object"
    expected = {
        "kind": SHOT_REVISION_KIND,
        "schema_version": REVISION_SCHEMA_VERSION,
        "mode": revision.mode,
        "production": revision.production,
        "shot_id": revision.shot_id,
        "fingerprint": revision.fingerprint,
    }
    for key, value in expected.items():
        if record.get(key) != value:
            return None, f"revision {key} changed"
    if manifest.get("kind") != SHOT_MANIFEST_KIND:
        return None, "shot manifest has the wrong kind"
    render = manifest.get("render")
    if not isinstance(render, dict):
        return None, "shot manifest has no render data"
    expected_render = {
        "frame_count": int(plan["frame_count"]),
        "fps": int(plan["fps"]),
        "resolution": plan["resolution"],
        "engine": plan["engine"],
        "effective_profile": plan["render_profile"],
    }
    for key, value in expected_render.items():
        if render.get(key) != value:
            return None, f"render {key} does not match the current plan"
    video = manifest.get("video")
    if not isinstance(video, dict) or video.get("frame_count") != int(plan["frame_count"]):
        return None, "shot video metadata does not match the current plan"
    if not isinstance(manifest.get("verification"), dict):
        return None, "shot verification data is missing"
    return manifest, "unchanged"
