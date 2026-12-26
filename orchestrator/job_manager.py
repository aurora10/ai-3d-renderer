"""Render job creation and output-directory safety."""

from __future__ import annotations

import copy
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.config import PROJECT_ROOT

GENERATED_OUTPUTS = (
    "rgb",
    "depth",
    "normals",
    "masks",
    "edges",
    "logs",
    ".work",
    "preview.mp4",
    "manifest.json",
    "revision.json",
    "scene.blend",
    "scene.json",
    "metadata.json",
    "benchmark_report.json",
)


class OutputDirectoryError(RuntimeError):
    """Raised when writing to an output directory would risk user data."""


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip()).strip("._-")
    return slug or "scene"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class RenderJob:
    job_id: str
    scene: dict[str, Any]
    output_dir: Path
    created_at: str
    scene_path: Path | None = None
    base_dir: Path | None = None
    requested_profile: str = "draft"
    profile_override: str | None = None
    engine_override: str | None = None
    cycles_device_override: str | None = None
    status: str = "created"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "created_at": self.created_at,
            "output_dir": str(self.output_dir),
            "scene_path": str(self.scene_path) if self.scene_path else None,
            "base_dir": str(self.base_dir) if self.base_dir else None,
            "requested_profile": self.requested_profile,
            "profile_override": self.profile_override,
            "engine_override": self.engine_override,
            "cycles_device_override": self.cycles_device_override,
            "status": self.status,
            "metadata": self.metadata,
        }


def create_render_job(
    scene: dict[str, Any],
    *,
    output_dir: str | Path | None = None,
    scene_path: str | Path | None = None,
    profile: str | None = None,
    engine: str | None = None,
    cycles_device: str | None = None,
    job_id: str | None = None,
    project_root: str | Path | None = None,
    created_at: str | None = None,
) -> RenderJob:
    """Create a job description without starting a render.

    ``output_dir`` defaults to ``<project>/output/<scene-name>``.  The scene
    dictionary is deep-copied so later mutations cannot change queued work.
    """
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    scene_name = scene.get("scene", {}).get("name", "scene")
    if output_dir is None:
        output = root / "output" / slugify(str(scene_name))
    else:
        output = Path(output_dir).expanduser().resolve()
    if scene_path is None:
        scene_path = getattr(scene, "path", None)
    source_path = Path(scene_path).expanduser().resolve() if scene_path is not None else None
    timestamp = created_at or _utc_now()
    if engine is not None and engine not in ("eevee", "cycles"):
        raise ValueError("engine must be 'eevee', 'cycles', or None")
    if cycles_device is not None and cycles_device not in ("auto", "cpu", "cuda", "optix"):
        raise ValueError("cycles_device must be 'auto', 'cpu', 'cuda', 'optix', or None")
    scene_slug = slugify(str(scene_name))
    identifier = job_id or f"{scene_slug}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    return RenderJob(
        job_id=identifier,
        scene=copy.deepcopy(scene),
        output_dir=output,
        created_at=timestamp,
        scene_path=source_path,
        base_dir=source_path.parent if source_path is not None else root,
        requested_profile=scene.get("scene", {}).get("render_profile", "draft"),
        profile_override=profile,
        engine_override=engine,
        cycles_device_override=cycles_device,
    )


def _forbidden_output_target(output: Path, project_root: Path = PROJECT_ROOT) -> str | None:
    output_resolved = output.resolve()
    forbidden = {Path("/").resolve(), Path.home().resolve(), project_root.resolve()}
    if output_resolved in forbidden:
        return f"Refusing to use protected directory as output: {output_resolved}"
    return None


def prepare_output_directory(
    output_dir: str | Path,
    *,
    overwrite: bool = False,
    project_root: str | Path | None = None,
) -> Path:
    """Create the output directory, optionally clearing only known artifacts.

    Existing unrelated files are never removed.  With ``overwrite=False`` a
    non-empty directory is refused.  With ``overwrite=True`` only names this
    renderer creates are removed from the directory root; everything else is
    left in place.
    """
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    output = Path(output_dir).expanduser().resolve()
    failure = _forbidden_output_target(output, root)
    if failure:
        raise OutputDirectoryError(failure)
    if output.exists() and not output.is_dir():
        raise OutputDirectoryError(f"Output path exists and is not a directory: {output}")
    if output.exists() and any(output.iterdir()):
        if not overwrite:
            raise OutputDirectoryError(
                f"Output directory is not empty: {output}\n"
                "Use --overwrite to replace this tool's previous outputs. "
                "Unrelated files in the directory are preserved."
            )
        for name in GENERATED_OUTPUTS:
            target = output / name
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()
    output.mkdir(parents=True, exist_ok=True)
    return output


def write_render_request(job: RenderJob, plan: dict[str, Any]) -> Path:
    """Write the complete JSON request consumed by Blender's embedded Python."""
    log_dir = job.output_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    request_path = log_dir / "render_request.json"
    request = {
        "job": job.to_dict(),
        "scene": job.scene,
        "plan": plan,
        "request_schema_version": "1.0",
    }
    request_path.write_text(json.dumps(request, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return request_path


def write_job_file(job: RenderJob, plan: dict[str, Any], path: Path | None = None) -> Path:
    target = path or (job.output_dir / "logs" / "job.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"job": job.to_dict(), "plan": plan}, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return target
