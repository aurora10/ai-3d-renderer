from __future__ import annotations

import json

from orchestrator.validator import validate_scene
from scene_engine.animation import object_pose
from scene_engine.planner import build_render_plan


def test_monkey_story_scene_validates_and_uses_profile_resolution(
    project_root, profiles, defaults, tmp_path
):
    scene_path = project_root / "examples" / "monkey_motorcycle_story.json"
    raw = json.loads(scene_path.read_text(encoding="utf-8"))
    validated = validate_scene(
        raw,
        profiles=profiles,
        defaults=defaults,
        base_dir=scene_path.parent,
        project_root=project_root,
    )

    assert len(validated["objects"]) == 19
    ids = {obj["id"] for obj in validated["objects"]}
    assert {
        "tree",
        "monkey_a_climb",
        "monkey_a_ground",
        "monkey_a_ride",
        "monkey_b_ride",
        "motorcycle",
        "wheel_front",
        "wheel_rear",
        "cloud_low",
        "cloud_high",
        "bolt_1",
        "bolt_2",
        "bolt_3",
    } <= ids

    for obj in validated["objects"]:
        if obj["type"] == "imported_model":
            asset = project_root / obj["params"]["path"]
            assert asset.is_file(), asset

    ground_monkey = next(obj for obj in validated["objects"] if obj["id"] == "monkey_a_ground")
    before_jump = object_pose(ground_monkey, 9.25)
    mid_jump = object_pose(ground_monkey, 9.75)
    assert before_jump["visible"] is True
    assert before_jump["location"] == [-2.60, -0.55, 0.0]
    assert mid_jump["visible"] is True
    assert mid_jump["location"][0] > -2.60
    assert mid_jump["location"][2] > 0.0
    assert object_pose(ground_monkey, 9.75)["rotation"][2] < 70.0

    draft = build_render_plan(
        validated,
        tmp_path / "draft",
        profiles=profiles,
        defaults=defaults,
        base_dir=scene_path.parent,
    )
    assert draft["duration_seconds"] == 13.0
    assert draft["render_profile"] == "draft"
    assert draft["resolution"] == {"width": 512, "height": 288}
    assert draft["fps"] == 12
    assert draft["frame_count"] == 156

    reference = build_render_plan(
        validated,
        tmp_path / "reference",
        profiles=profiles,
        defaults=defaults,
        profile_override="reference",
        base_dir=scene_path.parent,
    )
    assert reference["resolution"] == {"width": 1280, "height": 720}
    assert reference["fps"] == 24
    assert reference["frame_count"] == 312
