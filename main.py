#!/usr/bin/env python3
"""Command-line entry point for the local 3D video pre-rendering engine."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from adapters.generic_video import MediaError
from orchestrator.assets import AssetCatalogError, load_asset_catalog
from orchestrator.benchmark import DEFAULT_BENCHMARK_SCENE, run_benchmark
from orchestrator.blender_runner import BlenderError, blender_version, discover_blender
from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.hardware import hardware_info
from orchestrator.job_manager import OutputDirectoryError, create_render_job
from orchestrator.pipeline import (
    PipelineError,
    export_outputs,
    load_scene,
    render_scene,
    validate_scene,
)
from orchestrator.production_selection import ProductionSelectionError, select_latest_production
from orchestrator.production import (
    ProductionError,
    preflight_production,
    print_production_summary,
    render_production,
    validate_production_file,
)
from orchestrator.scene_selection import SceneSelectionError, select_latest_scene
from orchestrator.story_plan import StoryPlanError, build_story_plan
from orchestrator.validator import SceneValidationError
from orchestrator.verify import VerificationError
from scene_engine.planner import PlanningError, build_render_plan


def _project_path(value: str | None, default: Path) -> Path:
    return Path(value).expanduser().resolve() if value else default


def _validate_and_plan(
    scene_path: Path,
    profile: str | None = None,
    engine: str | None = None,
    cycles_device: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    scene = load_scene(scene_path)
    validated = validate_scene(scene, base_dir=scene_path.parent)
    job = create_render_job(
        validated,
        output_dir=PROJECT_ROOT / "output" / "_validation_probe",
        scene_path=scene_path,
        profile=profile,
        engine=engine,
        cycles_device=cycles_device,
    )
    plan = build_render_plan(
        validated,
        job.output_dir,
        profile_override=profile,
        engine_override=engine,
        cycles_device_override=cycles_device,
        base_dir=scene_path.parent,
    )
    return validated, plan


def _print_scene_summary(validated: dict[str, Any], plan: dict[str, Any]) -> None:
    print(f"Scene: {plan['scene_name']}")
    print(f"Objects: {len(validated.get('objects', []))}  Lights: {len(validated.get('lights', []))}")
    print(
        f"Render: {plan['resolution']['width']}x{plan['resolution']['height']} at "
        f"{plan['fps']} fps, {plan['frame_count']} frames, {plan['duration_seconds']} s"
    )
    print(
        f"Profile: {plan['render_profile']}  RGB engine: {plan['engine']}  "
        f"Data passes: {plan.get('pass_engine', 'cycles')} "
        f"(requested device: {plan.get('cycles_device', 'cpu')})  "
        f"Requested profile: {plan['requested_profile']}"
    )
    print("Passes: " + ", ".join(name for name, value in plan["passes"].items() if value["enabled"]))
    print(f"Camera: {validated['camera']['type']}  clip {validated['camera']['clip_start']}..{validated['camera']['clip_end']}")


def command_validate(args: argparse.Namespace) -> int:
    scene_path = Path(args.scene).expanduser().resolve()
    validated, plan = _validate_and_plan(
        scene_path,
        args.profile,
        getattr(args, "engine", None),
        getattr(args, "cycles_device", None),
    )
    _print_scene_summary(validated, plan)
    print("Validation: OK")
    return 0


def command_latest_scene(args: argparse.Namespace) -> int:
    repo = _project_path(args.repo, PROJECT_ROOT)
    try:
        selection = select_latest_scene(repo)
    except SceneSelectionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(selection, indent=2))
    return 0


def command_render(args: argparse.Namespace) -> int:
    import time

    wall_started = time.monotonic()
    scene_path = Path(args.scene).expanduser().resolve()
    scene = load_scene(scene_path)
    validated = validate_scene(scene, base_dir=scene_path.parent)
    job = create_render_job(
        validated,
        output_dir=args.output,
        scene_path=scene_path,
        profile=args.profile,
        engine=getattr(args, "engine", None),
        cycles_device=getattr(args, "cycles_device", None),
    )
    print(f"Job: {job.job_id}")
    print(f"Output: {job.output_dir}")
    result = render_scene(job, overwrite=bool(args.overwrite))
    for entry in result.fallback_history:
        if entry.get("outcome") != "success":
            print(
                f"[fallback] attempt {entry['attempt']} {entry['label']} {entry['outcome']}: "
                f"{entry.get('error', '')[:300]}",
                file=sys.stderr,
            )
    print(
        f"Rendered {result.plan['frame_count']} frames at "
        f"{result.plan['resolution']['width']}x{result.plan['resolution']['height']} "
        f"using {result.plan['render_profile']} / {result.plan['engine']}"
    )
    print(f"Blender wall time: {result.blender_run.wall_seconds:.2f} s")
    device_info = result.report.get("cycles_device") or {}
    if device_info:
        names = ", ".join(device_info.get("gpu_names", []))
        detail = f" ({names})" if names else ""
        print(
            f"Cycles device (actual): {device_info.get('actual', '?')} / "
            f"{device_info.get('backend', '?')}{detail}"
        )
        if device_info.get("fallback"):
            print(f"[device fallback] {device_info.get('reason', '')}", file=sys.stderr)
    export_outputs(result)
    manifest = result.manifest or {}
    print(f"Manifest: {job.output_dir / 'manifest.json'}")
    print(
        f"Video: {job.output_dir / 'preview.mp4'} "
        f"({manifest.get('video', {}).get('width')}x{manifest.get('video', {}).get('height')}, "
        f"{manifest.get('video', {}).get('frame_count')} frames, "
        f"{manifest.get('video', {}).get('duration_seconds')} s)"
    )
    print(f"Total pipeline wall time: {time.monotonic() - wall_started:.2f} s")
    return 0


def command_build_story_plan(args: argparse.Namespace) -> int:
    result = build_story_plan(args.plan, output_dir=args.output_dir)
    production = validate_production_file(result.production_path)
    preview_plans = preflight_production(production, "preview")
    final_plans = preflight_production(production, "final")
    print(f"Production: {result.production_path}")
    print_production_summary(production, preview_plans, "preview")
    print(f"Final: {sum(int(item.plan['frame_count']) for item in final_plans)} frames at "
          f"{final_plans[0].plan['resolution']['width']}x{final_plans[0].plan['resolution']['height']} "
          f"and {final_plans[0].plan['fps']} fps in the reference mode.")
    return 0


def command_validate_production(args: argparse.Namespace) -> int:
    production = validate_production_file(args.production)
    plans = preflight_production(production, args.mode)
    print_production_summary(production, plans, args.mode)
    print("Validation: OK")
    return 0


def command_latest_production(args: argparse.Namespace) -> int:
    repo = _project_path(args.repo, PROJECT_ROOT)
    try:
        selection = select_latest_production(repo)
    except ProductionSelectionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(selection, indent=2))
    return 0


def command_render_production(args: argparse.Namespace) -> int:
    render_production(
        args.production,
        mode=args.mode,
        output_dir=args.output,
        overwrite=bool(args.overwrite),
        reuse_shots=bool(args.reuse_shots),
    )
    return 0


def command_demo(args: argparse.Namespace) -> int:
    args.scene = str(PROJECT_ROOT / "examples" / "demo.json")
    args.output = args.output or str(PROJECT_ROOT / "output" / "demo")
    return command_render(args)


def command_assets(args: argparse.Namespace) -> int:
    catalog = load_asset_catalog()
    entries = catalog.search(args.query, kind=args.kind, tag=args.tag)
    if args.json:
        print(
            json.dumps(
                {"count": len(entries), "models": [entry.to_dict() for entry in entries]},
                indent=2,
            )
        )
        return 0
    if not entries:
        print("No matching assets.")
        return 0
    for entry in entries:
        print(f"{entry.id}\t{entry.kind}\t{entry.relative_path}")
        if entry.description:
            print(f"  {entry.description}")
        if entry.tags:
            print("  tags: " + ", ".join(entry.tags))
    return 0


def command_inspect(args: argparse.Namespace) -> int:
    info = hardware_info()
    print("Hardware")
    print(f"  Model: {info['model']}")
    print(f"  System: {info['system']} {info['macos_version']} ({info['machine']})")
    print(f"  CPU: {info['cpu']} ({info['cpu_count']} logical cores)")
    print(f"  Memory: {info['memory_gb']:.1f} GiB")
    print(f"  Free disk: {info['free_disk_gb']:.1f} GiB")
    if info["gpus"]:
        for gpu in info["gpus"]:
            extra = f", Metal support: {gpu['metal']}" if gpu.get("metal") else ""
            vram = f", VRAM {gpu['vram']}" if gpu.get("vram") else ""
            print(f"  GPU: {gpu.get('name')}{vram}{extra}")
    else:
        print("  GPU: not detected")
    print("Software")
    print(f"  Python: {sys.version.split()[0]}")
    try:
        blender = discover_blender()
        label, version = blender_version(blender)
        print(f"  Blender: {label} -> {blender}")
    except BlenderError as exc:
        print(f"  Blender: not usable ({exc})")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, check=False)
        print(f"  FFmpeg: {result.stdout.splitlines()[0] if result.stdout else ffmpeg}")
    else:
        print("  FFmpeg: not found")
    print(f"  Default profile: {load_defaults().get('default_profile')}")
    print(f"  Profiles: {', '.join(load_profiles())}")
    return 0


def command_benchmark(args: argparse.Namespace) -> int:
    report = run_benchmark(
        scene_path=args.scene,
        output_root=args.output,
        overwrite=bool(args.overwrite),
    )
    print(f"Benchmark report: {Path(args.output or (PROJECT_ROOT / 'output' / 'benchmark')).expanduser().resolve() / 'benchmark_report.json'}")
    for name, metrics in report["profiles"].items():
        print(
            f"{name}: {metrics['resolution']['width']}x{metrics['resolution']['height']} "
            f"{metrics['fps']} fps, {metrics['frame_count']} frames, "
            f"render {metrics['blender_render_seconds']:.2f}s, total {metrics['total_pipeline_seconds']:.2f}s, "
            f"peak RSS {metrics['peak_rss_mb']} MiB"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-3d-renderer",
        description="Local Blender-based structural 3D video pre-renderer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("render", help="Validate and render one JSON scene, then export synchronized outputs")
    render.add_argument("scene", help="Scene JSON file")
    render.add_argument("--output", default=None, help="Output directory (default: output/<scene name>)")
    render.add_argument("--profile", default=None, choices=["draft", "reference"], help="Override the scene render profile")
    render.add_argument("--engine", default=None, choices=["eevee", "cycles"], help="Override the RGB render engine")
    render.add_argument(
        "--cycles-device",
        default=None,
        choices=["auto", "cpu", "cuda", "optix"],
        help="Cycles device: auto prefers CUDA then OptiX, with CPU fallback",
    )
    render.add_argument("--overwrite", action="store_true", help="Replace this tool's generated artifacts in the output directory")
    render.set_defaults(func=command_render)

    validate = sub.add_parser("validate", help="Validate a scene JSON without rendering")
    validate.add_argument("scene", help="Scene JSON file")
    validate.add_argument("--profile", default=None, choices=["draft", "reference"], help="Override the scene render profile")
    validate.add_argument("--engine", default=None, choices=["eevee", "cycles"], help="Preview the RGB engine override")
    validate.add_argument(
        "--cycles-device",
        default=None,
        choices=["auto", "cpu", "cuda", "optix"],
        help="Preview the requested Cycles device",
    )
    validate.set_defaults(func=command_validate)

    demo = sub.add_parser("demo", help="Render examples/demo.json to output/demo")
    demo.add_argument("--output", default=None, help="Output directory (default: output/demo)")
    demo.add_argument("--profile", default=None, choices=["draft", "reference"])
    demo.add_argument("--engine", default=None, choices=["eevee", "cycles"], help="Override the RGB render engine")
    demo.add_argument(
        "--cycles-device",
        default=None,
        choices=["auto", "cpu", "cuda", "optix"],
        help="Cycles device (auto prefers CUDA/OptiX, then falls back to CPU)",
    )
    demo.add_argument("--overwrite", action="store_true", help="Replace previous demo outputs")
    demo.set_defaults(func=command_demo)

    build_story_plan_parser = sub.add_parser(
        "build-story-plan",
        help="Expand a structured story plan into production and shot scene files",
    )
    build_story_plan_parser.add_argument("plan", help="Story plan JSON file")
    build_story_plan_parser.add_argument(
        "--output-dir",
        default=None,
        help="Production directory (default: the story plan's directory)",
    )
    build_story_plan_parser.set_defaults(func=command_build_story_plan)

    validate_production_parser = sub.add_parser(
        "validate-production",
        help="Validate a production manifest and all of its shot scenes without rendering",
    )
    validate_production_parser.add_argument("production", help="Production JSON file")
    validate_production_parser.add_argument(
        "--mode",
        default="preview",
        choices=["preview", "final"],
        help="Show the fixed profile used by this production mode",
    )
    validate_production_parser.set_defaults(func=command_validate_production)

    render_production_parser = sub.add_parser(
        "render-production",
        help="Render every shot of a production in order and join the previews",
    )
    render_production_parser.add_argument("production", help="Production JSON file")
    render_production_parser.add_argument(
        "--mode",
        default="preview",
        choices=["preview", "final"],
        help="preview uses the fixed draft profile; final uses the fixed reference profile",
    )
    render_production_parser.add_argument(
        "--output",
        default=None,
        help="Production output directory (default: output/productions/<slug>/<mode>)",
    )
    render_production_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace every previous shot and production output in this mode directory",
    )
    render_production_parser.add_argument(
        "--reuse-shots",
        action="store_true",
        help="Keep finished shots whose scene, assets, plan and renderer are unchanged",
    )
    render_production_parser.set_defaults(func=command_render_production)

    latest_scene = sub.add_parser(
        "latest-scene",
        help="Print the scene changed by the newest scene-changing commit (for the Colab workflow)",
    )
    latest_scene.add_argument("--repo", default=None, help="Git repository (default: project root)")
    latest_scene.set_defaults(func=command_latest_scene)

    latest_production = sub.add_parser(
        "latest-production",
        help="Print the production changed by the newest production-changing commit",
    )
    latest_production.add_argument("--repo", default=None, help="Git repository (default: project root)")
    latest_production.set_defaults(func=command_latest_production)

    assets = sub.add_parser("assets", help="List or search the reusable asset catalog")
    assets.add_argument("query", nargs="?", default=None, help="Words that must all match the catalog entry")
    assets.add_argument("--kind", default=None, help="Filter by asset kind, such as character or vehicle")
    assets.add_argument("--tag", default=None, help="Filter by an exact tag")
    assets.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    assets.set_defaults(func=command_assets)

    inspect = sub.add_parser("inspect", help="Print hardware and software details relevant to rendering")
    inspect.set_defaults(func=command_inspect)

    benchmark = sub.add_parser("benchmark", help="Benchmark every configured render profile")
    benchmark.add_argument("--scene", default=str(DEFAULT_BENCHMARK_SCENE), help="Benchmark scene JSON")
    benchmark.add_argument("--output", default=None, help="Output root (default: output/benchmark)")
    benchmark.add_argument("--overwrite", action="store_true", help="Replace previous benchmark outputs")
    benchmark.set_defaults(func=command_benchmark)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except SceneValidationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (AssetCatalogError, StoryPlanError, ProductionError, ProductionSelectionError, PipelineError, BlenderError, PlanningError, VerificationError, MediaError, OutputDirectoryError, SceneSelectionError, FileExistsError, PermissionError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
