"""Blender entry point: build a scene from JSON and render it in background."""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import bpy  # noqa: E402

from blender import export as exporter  # noqa: E402
from blender import render_passes  # noqa: E402
from scene_engine import camera as camera_module  # noqa: E402
from scene_engine import geometry, lighting  # noqa: E402
from scene_engine.animation import bake_object_animation  # noqa: E402
from scene_engine.materials import MaterialLibrary  # noqa: E402


def _load_request(path: str) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _error_report(path: str | Path, message: str) -> None:
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                {
                    "status": "error",
                    "errors": [message],
                    "traceback": traceback.format_exc(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def _run(request_path: str) -> None:
    request = _load_request(request_path)
    scene_spec = request["scene"]
    plan = request["plan"]
    job = request["job"]
    report_path = Path(plan["paths"]["blender_report"])
    started = time.monotonic()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    blender_scene = bpy.context.scene
    blender_scene.name = str(plan["scene_name"])[:60] or "ai3d_scene"
    scene_settings = scene_spec.get("scene", {})
    units = scene_settings.get("units", {"system": "metric", "scale_length": 1.0})
    blender_scene.unit_settings.system = "METRIC"
    blender_scene.unit_settings.scale_length = float(units.get("scale_length", 1.0))
    # glTF and other importers convert animation time to frames using the
    # scene's current frame rate. Set the target rate before importing.
    blender_scene.render.fps = int(plan["fps"])
    blender_scene.render.fps_base = 1.0
    try:
        blender_scene.unit_settings.length_unit = "METERS"
    except Exception:
        pass

    build_started = time.monotonic()
    base_dir = job.get("base_dir")
    library = MaterialLibrary(scene_spec, base_dir=base_dir)
    built = geometry.build_objects(
        scene_spec,
        library,
        base_dir=base_dir,
        project_root=PROJECT_ROOT,
        frame_end=int(plan["frame_end"]),
    )
    lighting.build_world(scene_spec, base_dir=base_dir)
    lighting.build_lights(scene_spec)
    camera_object, camera_data = camera_module.create_camera(scene_spec)

    fps = int(plan["fps"])
    frame_end = int(plan["frame_end"])
    for object_spec in scene_spec.get("objects", []):
        baked_object = built[object_spec["id"]]
        bake_object_animation(
            baked_object.root,
            object_spec,
            fps,
            frame_end,
            visibility_objects=baked_object.meshes,
        )
    baked_camera_samples = camera_module.bake_camera(
        camera_object,
        camera_data,
        scene_spec,
        {obj["id"]: obj for obj in scene_spec.get("objects", [])},
        fps,
        frame_end,
    )
    blender_scene.frame_set(int(plan["frame_start"]))
    build_seconds = time.monotonic() - build_started

    render_passes.configure_scene_for_save(blender_scene, plan)
    save_started = time.monotonic()
    exporter.save_blend(plan["paths"]["scene_blend"])
    save_seconds = time.monotonic() - save_started

    stage_timings: dict[str, float] = {}
    cycles_device_info: dict | None = None
    render_started = time.monotonic()
    if plan["engine"] == "eevee":
        rgb_started = time.monotonic()
        render_passes.render_rgb_eevee(blender_scene, plan)
        stage_timings["render_rgb_eevee_seconds"] = round(time.monotonic() - rgb_started, 6)
        if plan.get("structural_passes_requested"):
            passes_started = time.monotonic()
            cycles_device_info = render_passes.render_geometry_passes_cycles(blender_scene, plan)
            stage_timings["render_geometry_passes_cycles_seconds"] = round(
                time.monotonic() - passes_started, 6
            )
    else:
        cycles_started = time.monotonic()
        cycles_device_info = render_passes.render_cycles_all(blender_scene, plan)
        stage_timings["render_cycles_all_seconds"] = round(time.monotonic() - cycles_started, 6)
    render_seconds = time.monotonic() - render_started

    camera_samples = exporter.collect_camera_samples(
        blender_scene,
        camera_object,
        camera_data,
        int(plan["frame_start"]),
        int(plan["frame_end"]),
        fps,
        baked_camera_samples,
    )
    report = exporter.build_render_report(
        plan,
        stage_timings=stage_timings,
        build_seconds=build_seconds,
        save_seconds=save_seconds,
        render_seconds=render_seconds,
        camera_samples=camera_samples,
        baked_camera_samples=baked_camera_samples,
        cycles_device=cycles_device_info,
    )
    report["timing_seconds"]["total"] = round(time.monotonic() - started, 6)
    exporter.write_json(report_path, report)

    # The Cycles geometry-pass stage writes a throwaway combined sequence.
    work_dir = Path(plan["paths"]["work_dir"])
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)


def main() -> None:
    argv = sys.argv
    request_path = None
    if "--" in argv:
        args = argv[argv.index("--") + 1 :]
        if args:
            request_path = args[0]
    if not request_path:
        raise SystemExit("render_scene.py requires a render request path after '--'")

    try:
        _run(request_path)
    except Exception as exc:  # Blender can otherwise swallow Python failures.
        traceback.print_exc()
        try:
            request = _load_request(request_path)
            _error_report(request["plan"]["paths"]["blender_report"], repr(exc))
        except Exception:
            pass
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)


if __name__ == "__main__":
    main()
