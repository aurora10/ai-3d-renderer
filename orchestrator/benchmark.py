"""Benchmark the configured render profiles on the local machine."""

from __future__ import annotations

import copy
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.hardware import hardware_info
from orchestrator.job_manager import create_render_job
from orchestrator.pipeline import export_outputs, render_scene
from orchestrator.validator import validate_scene

DEFAULT_BENCHMARK_SCENE = PROJECT_ROOT / "examples" / "benchmark_scene.json"


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for candidate in path.rglob("*"):
        if candidate.is_file():
            total += candidate.stat().st_size
    return total


def _write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Render profile benchmark",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "| Profile | Resolution | FPS | Frames | Blender render (s) | Total (s) | Peak RSS (MiB) | Output (MiB) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, metrics in report["profiles"].items():
        lines.append(
            "| {profile} | {w}x{h} | {fps} | {frames} | {render:.2f} | {total:.2f} | {rss:.1f} | {size:.1f} |".format(
                profile=name,
                w=metrics["resolution"]["width"],
                h=metrics["resolution"]["height"],
                fps=metrics["fps"],
                frames=metrics["frame_count"],
                render=metrics["blender_render_seconds"],
                total=metrics["total_pipeline_seconds"],
                rss=metrics["peak_rss_mb"] or 0.0,
                size=metrics["output_size_bytes"] / (1024 ** 2),
            )
        )
    lines.extend(
        [
            "",
            "The benchmark scene is `examples/benchmark_scene.json` (1 second, 4 objects, all passes and video export).",
            "Per-frame and profile settings are recorded in `benchmark_report.json`.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_benchmark(
    *,
    scene_path: str | Path | None = None,
    output_root: str | Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Render the benchmark scene with every configured profile.

    The full pipeline is measured, including data passes, edge maps, MP4
    encoding, verification and manifest generation.
    """
    source = Path(scene_path).expanduser().resolve() if scene_path is not None else DEFAULT_BENCHMARK_SCENE
    root = Path(output_root).expanduser().resolve() if output_root is not None else PROJECT_ROOT / "output" / "benchmark"
    profiles = load_profiles()
    defaults = load_defaults()
    base_scene = json.loads(source.read_text(encoding="utf-8"))
    base_dir = source.parent

    if root.exists() and any(root.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Benchmark output directory is not empty: {root}. Use --overwrite to refresh benchmark results."
        )
    root.mkdir(parents=True, exist_ok=True)
    if overwrite:
        for name in profiles:
            profile_dir = root / name
            if profile_dir.exists():
                shutil.rmtree(profile_dir)
        for extra in ("benchmark_report.json", "benchmark.md"):
            target = root / extra
            if target.exists():
                target.unlink()

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": hardware_info(),
        "baseline_scene": str(source),
        "profiles": {},
    }

    for profile_name in profiles:
        scene = copy.deepcopy(base_scene)
        scene["scene"]["name"] = f"benchmark_{profile_name}"
        scene["scene"]["render_profile"] = profile_name
        scene["scene"].pop("fps", None)
        scene["scene"].pop("resolution", None)
        scene = validate_scene(scene, profiles=profiles, defaults=defaults, base_dir=base_dir)
        job = create_render_job(
            scene,
            output_dir=root / profile_name,
            scene_path=source,
        )
        started = time.monotonic()
        result = render_scene(job, overwrite=True, profiles=profiles, defaults=defaults)
        render_seconds = time.monotonic() - started
        export_started = time.monotonic()
        result = export_outputs(result, profiles=profiles, defaults=defaults)
        export_seconds = time.monotonic() - export_started
        total_seconds = time.monotonic() - started
        blender_timing = result.report.get("timing_seconds", {})
        stage_timings = result.report.get("stage_timings_seconds", {})
        metrics = {
            "profile": profile_name,
            "render_profile": result.plan["render_profile"],
            "engine": result.plan["engine"],
            "resolution": result.plan["resolution"],
            "fps": result.plan["fps"],
            "frame_count": result.plan["frame_count"],
            "duration_seconds": result.plan["duration_seconds"],
            "blender_render_seconds": round(float(blender_timing.get("render", 0.0)), 6),
            "blender_total_seconds": round(float(result.blender_run.wall_seconds), 6),
            "external_render_seconds": round(render_seconds, 6),
            "export_seconds": round(export_seconds, 6),
            "total_pipeline_seconds": round(total_seconds, 6),
            "seconds_per_frame": round(total_seconds / max(1, result.plan["frame_count"]), 6),
            "peak_rss_mb": result.report.get("peak_rss_mb"),
            "stage_timings_seconds": stage_timings,
            "fallback_history": result.fallback_history,
            "output_size_bytes": _dir_size_bytes(root / profile_name),
            "video": result.media,
            "output_directory": str(root / profile_name),
        }
        report["profiles"][profile_name] = metrics
        (root / "benchmark_report.json").write_text(
            json.dumps(report, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )

    _write_markdown(root / "benchmark.md", report)
    (root / "benchmark_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return report
