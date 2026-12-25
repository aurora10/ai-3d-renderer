from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from adapters.generic_video import probe_video, verify_video_decodable
from orchestrator.blender_runner import discover_blender
from orchestrator.job_manager import OutputDirectoryError, create_render_job
from orchestrator.pipeline import export_outputs, render_scene
from orchestrator.verify import check_sequence, exr_info, png_dimensions, verify_render_outputs


@pytest.mark.integration
def test_full_pipeline_creates_synchronized_outputs(
    tmp_path: Path,
    integration_scene: dict,
    integration_path: Path,
    defaults: dict,
):
    job = create_render_job(
        integration_scene,
        output_dir=tmp_path / "render",
        scene_path=integration_path,
    )
    result = render_scene(job, overwrite=True)
    assert result.report["status"] == "ok"
    assert result.plan["frame_count"] == 6
    assert result.plan["resolution"] == {"width": 128, "height": 72}
    assert result.plan["structural_passes_requested"] is True
    result = export_outputs(result)
    root = job.output_dir
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((root / "logs" / "render_report.json").read_text(encoding="utf-8"))

    for path in (
        root / "scene.json",
        root / "scene.blend",
        root / "preview.mp4",
        root / "manifest.json",
        root / "logs" / "render_report.json",
        root / "logs" / "blender_render.log",
        root / "logs" / "render_request.json",
    ):
        assert path.is_file(), path
        assert path.stat().st_size > 0, path
    assert (root / "scene.blend").read_bytes()[:7] == b"BLENDER"
    assert not (root / ".work").exists()

    verification = verify_render_outputs(result.plan, result.report)
    assert set(verification) == {
        "rgb",
        "depth",
        "normals",
        "object_index",
        "mask:ground",
        "mask:box",
        "mask:ball",
        "mask:pyramid",
        "mask:imported",
        "edges",
    }
    assert len(list((root / "rgb").glob("rgb_*.png"))) == 6
    assert len(list((root / "depth").glob("depth_*.exr"))) == 6
    assert len(list((root / "normals").glob("normal_*.exr"))) == 6
    assert len(list((root / "edges").glob("edge_*.png"))) == 6
    for object_id in ("ground", "box", "ball", "pyramid", "imported"):
        assert len(list((root / "masks" / object_id).glob("mask_*.png"))) == 6
    assert len(list((root / "masks").glob("object_index_*.exr"))) == 6

    for rel in ("rgb/rgb_0001.png", "edges/edge_0006.png", "masks/box/mask_0001.png"):
        assert png_dimensions(root / rel) == (128, 72)
    for rel in ("depth/depth_0001.exr", "normals/normal_0001.exr", "masks/object_index_0001.exr"):
        info = exr_info(root / rel)
        assert (info["width"], info["height"]) == (128, 72)
        assert info["channels"]
    assert set(exr_info(root / "depth" / "depth_0001.exr")["channel_types"]) == {"FLOAT"}
    assert set(exr_info(root / "normals" / "normal_0001.exr")["channel_types"]) == {"HALF"}
    assert set(exr_info(root / "masks" / "object_index_0001.exr")["channel_types"]) == {"FLOAT"}

    assert manifest["render"]["frame_count"] == 6
    assert manifest["render"]["fps"] == 12
    assert manifest["render"]["effective_profile"] == "draft"
    assert manifest["render"]["engine"] == "eevee"
    assert manifest["passes"]["depth"]["engine"] == "cycles_cpu"
    assert manifest["passes"]["normals"]["space"] == "world"
    assert manifest["depth_normalization"]["clip_start"] == 0.1
    assert len(manifest["camera"]["samples"]) == 6
    assert manifest["video"]["codec"] == "h264"
    assert manifest["video"]["pixel_format"] == "yuv420p"
    assert manifest["video"]["frame_count"] == 6
    assert manifest["video"]["width"] == 128
    assert manifest["video"]["height"] == 72
    assert manifest["object_id_map"] == {
        "ground": 1,
        "box": 2,
        "ball": 3,
        "pyramid": 4,
        "imported": 5,
    }
    assert manifest["camera"]["samples"][0]["frame"] == 1
    assert manifest["camera"]["samples"][-1]["frame"] == 6
    assert manifest["render"]["fallback_history"][-1]["outcome"] == "success"
    assert manifest["render_settings"]["data_pass_engine"] == "cycles_cpu"
    assert report["timing_seconds"]["render"] > 0
    assert report["peak_rss_mb"] > 0
    assert result.manifest is not None
    assert result.media is not None

    # The target-following camera moves with its animated target.
    first = manifest["camera"]["samples"][0]["target_position"]
    last = manifest["camera"]["samples"][-1]["target_position"]
    assert first != last
    assert result.report["baked_camera_samples"][0]["location"] != result.report["baked_camera_samples"][-1]["location"]

    video = probe_video(root / "preview.mp4")
    assert video["codec"] == "h264"
    assert video["frame_count"] == 6
    assert video["width"] == 128
    assert video["height"] == 72
    verify_video_decodable(root / "preview.mp4")

    # Object masks are valid pixel dimensions and the imported model and
    # custom mesh have consistent top-level filenames.
    assert check_sequence(
        str(root / "masks" / "imported" / "mask_%04d.png"),
        frame_start=1,
        frame_count=6,
        width=128,
        height=72,
        label="imported mask",
    )["frames"] == 6

    with pytest.raises(OutputDirectoryError):
        # A second render without --overwrite refuses to overwrite outputs.
        render_scene(create_render_job(integration_scene, output_dir=root, scene_path=integration_path))


@pytest.mark.integration
def test_cycles_auto_device_records_gpu_or_cpu_fallback(
    tmp_path: Path,
    integration_scene: dict,
    integration_path: Path,
):
    job = create_render_job(
        integration_scene,
        output_dir=tmp_path / "cycles_auto",
        scene_path=integration_path,
        engine="cycles",
        cycles_device="auto",
    )
    result = render_scene(job, overwrite=True)
    assert result.plan["engine"] == "cycles"
    assert result.plan["cycles_device"] == "auto"
    device = result.report["cycles_device"]
    assert device["requested"] == "auto"
    assert device["actual"] in ("CPU", "GPU")
    if device["actual"] == "CPU":
        assert device["fallback"] is True
    else:
        assert device["gpu_names"]
    result = export_outputs(result)
    manifest = json.loads((job.output_dir / "manifest.json").read_text(encoding="utf-8"))
    expected_engine = "cycles_gpu" if device["actual"] == "GPU" else "cycles_cpu"
    assert manifest["render"]["cycles_device"]["actual"] == device["actual"]
    assert manifest["render"]["gpu_fallback"] == bool(device["fallback"])
    assert manifest["passes"]["rgb"]["engine"] == expected_engine
    assert manifest["passes"]["depth"]["engine"] == expected_engine
    assert manifest["render_settings"]["rgb_engine"] == expected_engine
    assert manifest["render_settings"]["data_pass_engine"] == expected_engine
    assert manifest["video"]["frame_count"] == 6


@pytest.mark.integration
def test_colab_device_probe_reports_preflight_selection(project_root: Path):
    blender = discover_blender()
    completed = subprocess.run(
        [
            str(blender),
            "--background",
            "--factory-startup",
            "--python",
            str(project_root / "blender" / "probe_devices.py"),
        ],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    marker = "AI3D_DEVICES_JSON "
    payload = next(
        (line[len(marker) :] for line in completed.stdout.splitlines() if line.startswith(marker)),
        None,
    )
    assert payload is not None, completed.stdout[-2000:]
    report = json.loads(payload)
    assert report["blender_version"]
    assert "NONE" in report["available_compute_types"]
    selection = report["auto_selection"]
    assert selection["requested"] == "auto"
    assert selection["actual"] in ("GPU", "CPU")
    if selection["actual"] == "CPU":
        assert selection["fallback"] is True
    else:
        assert selection["gpu_names"]
    for device in report.get("gpu_devices", []):
        assert {"backend", "name", "type", "use"} <= set(device)
