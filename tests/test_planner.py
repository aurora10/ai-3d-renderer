from __future__ import annotations

import copy

import pytest

from orchestrator.blender_runner import blender_version, discover_blender
from orchestrator.pipeline import load_scene, validate_scene as pipeline_validate_scene
from scene_engine.schema import SceneDocument
from orchestrator.hardware import memory_gb, recommend_profile
from orchestrator.job_manager import (
    OutputDirectoryError,
    create_render_job,
    prepare_output_directory,
)
from orchestrator.validator import validate_scene
from orchestrator.pipeline import _fallback_attempts
from scene_engine.planner import PlanningError, build_render_plan


def test_plan_has_expected_timeline_paths_and_ids(demo_scene, tmp_path, profiles, defaults):
    plan = build_render_plan(demo_scene, tmp_path, profiles=profiles, defaults=defaults)
    assert plan["frame_start"] == 1
    assert plan["frame_count"] == 60
    assert plan["frame_end"] == 60
    assert plan["fps"] == 12
    assert plan["resolution"] == {"width": 512, "height": 288}
    assert plan["render_profile"] == "draft"
    assert plan["engine"] == "eevee"
    assert plan["pass_indices"] == {"ground": 1, "cube": 2, "sphere": 3, "cylinder": 4}
    assert plan["stages"][0] == "rgb_eevee"
    assert "geometry_passes_cycles" in plan["stages"]
    assert "edges_ffmpeg_canny" in plan["stages"]
    assert plan["cycles_device"] == "cpu"
    assert plan["paths"]["rgb_pattern"].endswith("rgb_%04d.png")
    assert plan["paths"]["depth_pattern"].endswith("depth_%04d.exr")
    assert plan["depth"]["clip_start"] == 0.1
    assert plan["depth"]["clip_end"] == 100.0
    assert plan["masks"]["ground"]["pass_index"] == 1


def test_scene_resolution_and_fps_override_profile(demo_scene, tmp_path, profiles, defaults):
    scene = copy.deepcopy(demo_scene)
    scene["scene"]["resolution"] = {"width": 320, "height": 180}
    scene["scene"]["fps"] = 6
    plan = build_render_plan(scene, tmp_path, profiles=profiles, defaults=defaults)
    assert plan["resolution"] == {"width": 320, "height": 180}
    assert plan["fps"] == 6
    assert plan["frame_count"] == 30


def test_profile_override_changes_defaults(demo_scene, tmp_path, profiles, defaults):
    scene = copy.deepcopy(demo_scene)
    scene["scene"].pop("resolution")
    scene["scene"].pop("fps")
    plan = build_render_plan(
        scene,
        tmp_path,
        profiles=profiles,
        defaults=defaults,
        profile_override="reference",
    )
    assert plan["render_profile"] == "reference"
    assert plan["resolution"] == {"width": 1280, "height": 720}
    assert plan["fps"] == 24
    assert plan["frame_count"] == 120


def test_auto_profile_uses_memory_threshold(demo_raw, tmp_path, profiles, defaults):
    raw = copy.deepcopy(demo_raw)
    raw["scene"]["render_profile"] = "auto"
    raw["scene"].pop("resolution")
    raw["scene"].pop("fps")
    scene = validate_scene(raw, profiles=profiles, defaults=defaults)
    low = build_render_plan(scene, tmp_path, profiles=profiles, defaults=defaults, available_memory_gb=8.0)
    high = build_render_plan(scene, tmp_path, profiles=profiles, defaults=defaults, available_memory_gb=32.0)
    assert low["render_profile"] == "draft"
    assert "below" in low["profile_reason"]
    assert low["requested_profile"] == "auto"
    assert high["render_profile"] == "reference"
    assert "at or above" in high["profile_reason"]


def test_hardware_memory_probe_and_recommendation(defaults):
    assert memory_gb() > 0
    profile, reason = recommend_profile(defaults, available_memory_gb=4.0)
    assert profile == "draft"
    assert "4.0 GiB" in reason


def test_cycles_engine_override_uses_single_render_stage(demo_scene, tmp_path, profiles, defaults):
    scene = copy.deepcopy(demo_scene)
    scene["scene"]["engine"] = "cycles"
    plan = build_render_plan(scene, tmp_path, profiles=profiles, defaults=defaults)
    assert plan["engine"] == "cycles"
    assert plan["stages"][0] == "rgb_and_geometry_passes_cycles"


def test_disabling_structural_passes_skips_cycles_stage(demo_scene, tmp_path, profiles, defaults):
    scene = copy.deepcopy(demo_scene)
    scene["passes"]["depth"] = False
    scene["passes"]["normals"] = False
    scene["passes"]["masks"] = False
    plan = build_render_plan(scene, tmp_path, profiles=profiles, defaults=defaults)
    assert plan["structural_passes_requested"] is False
    assert plan["stages"] == ["rgb_eevee", "edges_ffmpeg_canny"]


def test_fallback_chain_moves_to_cycles_then_draft(demo_scene, tmp_path, profiles, defaults):
    plan = build_render_plan(
        demo_scene, tmp_path, profiles=profiles, defaults=defaults, profile_override="reference"
    )
    attempts = _fallback_attempts(plan)
    assert [(item["label"], item["profile_override"], item["engine_override"]) for item in attempts] == [
        ("primary", None, None),
        ("gpu_compatibility_fallback", "reference", "cycles"),
        ("lighter_profile_fallback", "draft", "cycles"),
    ]


def test_cycles_device_override_and_cpu_retry_attempt(demo_scene, tmp_path, profiles, defaults):
    plan = build_render_plan(
        demo_scene,
        tmp_path,
        profiles=profiles,
        defaults=defaults,
        profile_override="reference",
        engine_override="cycles",
        cycles_device_override="auto",
    )
    assert plan["engine"] == "cycles"
    assert plan["cycles_device"] == "auto"
    assert plan["passes"]["depth"]["engine"] == "cycles"
    labels = [item["label"] for item in _fallback_attempts(plan)]
    assert labels == ["primary", "cpu_device_fallback", "lighter_profile_fallback"]
    cpu_attempt = _fallback_attempts(plan)[1]
    assert cpu_attempt["cycles_device_override"] == "cpu"
    assert cpu_attempt["engine_override"] == "cycles"


def test_invalid_cycles_device_is_a_planning_error(demo_scene, tmp_path, profiles, defaults):
    with pytest.raises(PlanningError):
        build_render_plan(
            demo_scene,
            tmp_path,
            profiles=profiles,
            defaults=defaults,
            cycles_device_override="quantum",
        )


def test_job_can_carry_engine_and_cycles_device_overrides(demo_scene, tmp_path):
    job = create_render_job(
        demo_scene,
        output_dir=tmp_path / "gpu_job",
        engine="cycles",
        cycles_device="auto",
    )
    assert job.engine_override == "cycles"
    assert job.cycles_device_override == "auto"


def test_unknown_profile_is_a_planning_error(demo_scene, tmp_path, profiles, defaults):
    with pytest.raises(PlanningError):
        build_render_plan(demo_scene, tmp_path, profiles=profiles, defaults=defaults, profile_override="ultra")


def test_job_defaults_to_output_folder(demo_scene, tmp_path):
    job = create_render_job(demo_scene, project_root=tmp_path)
    assert job.output_dir == tmp_path / "output" / "demo"
    assert job.requested_profile == "draft"
    assert job.scene is not demo_scene


def test_output_directory_refuses_non_empty_and_preserves_unrelated_files(tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    unrelated = output / "notes.txt"
    unrelated.write_text("keep me", encoding="utf-8")
    generated = output / "rgb"
    generated.mkdir()
    (generated / "old.png").write_bytes(b"old")
    with pytest.raises(OutputDirectoryError):
        prepare_output_directory(output, overwrite=False)
    assert unrelated.read_text(encoding="utf-8") == "keep me"
    assert (generated / "old.png").exists()
    prepare_output_directory(output, overwrite=True)
    assert not generated.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep me"


def test_output_directory_refuses_protected_targets(tmp_path):
    with pytest.raises(OutputDirectoryError):
        prepare_output_directory(tmp_path, overwrite=True, project_root=tmp_path)


def test_public_load_validate_create_interface_keeps_source_directory(integration_path, tmp_path):
    scene = load_scene(integration_path)
    assert isinstance(scene, SceneDocument)
    validated = pipeline_validate_scene(scene)
    assert isinstance(validated, SceneDocument)
    job = create_render_job(validated, output_dir=tmp_path / "api_output")
    assert job.base_dir == integration_path.parent
    assert job.scene_path == integration_path


def test_blender_is_discoverable_and_reports_version():
    executable = discover_blender()
    label, version = blender_version(executable)
    assert "Blender 3.6" in label
    assert version is not None and version >= (3, 6, 0)
