from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from orchestrator.pipeline import validate_scene
from orchestrator.production import preflight_production, validate_production_file
from orchestrator.story_plan import (
    StoryPlanError,
    build_story_plan,
    load_lighting_presets,
    load_story_plan,
)
from scene_engine.animation import object_pose


def _plan() -> dict:
    return {
        "version": "1.0",
        "metadata": {
            "title": "Monkey plan test",
            "description": "Two shots built from a structured plan.",
            "style": "low-poly",
        },
        "materials": {"grass": {"base_color": "#3F6D3B", "roughness": 1.0}},
        "environment": {
            "lighting": "storm",
            "ground": {"size": 18, "material": "grass"},
        },
        "shots": [
            {
                "id": "shot_01",
                "title": "Climb",
                "duration": 3.0,
                "objects": [
                    {"id": "tree", "asset": "tree", "position": [-3.0, 0.0, 0.0]},
                    {
                        "id": "monkey",
                        "asset": "monkey_a_climb",
                        "position": [-3.3, -0.55, 0.0],
                        "actions": [
                            {
                                "type": "move",
                                "start": 0.0,
                                "end": 2.0,
                                "to": [-3.3, -0.55, 2.2],
                                "easing": "ease_in_out",
                            },
                            {"type": "disappear", "time": 2.8},
                        ],
                    },
                ],
                "camera": {
                    "type": "perspective",
                    "position": [0.0, -12.0, 3.5],
                    "focal_length": 35.0,
                    "target": {"type": "point", "position": [-2.0, 0.0, 2.0]},
                },
            },
            {
                "id": "shot_02",
                "title": "Leap",
                "duration": 2.0,
                "environment": {"lighting": "day"},
                "objects": [
                    {"id": "tree", "asset": "tree", "position": [-3.0, 0.0, 0.0]},
                    {
                        "id": "monkey",
                        "asset": "monkey_a_ground",
                        "position": [-2.6, -0.55, 0.0],
                        "visible": False,
                        "actions": [
                            {"type": "appear", "time": 0.2},
                            {
                                "type": "jump",
                                "start": 0.2,
                                "end": 1.4,
                                "to": [-1.0, -0.55, 0.0],
                                "height": 1.2,
                                "easing": "ease_in_out",
                            },
                            {
                                "type": "rotate",
                                "start": 0.2,
                                "end": 1.4,
                                "to": [0.0, 0.0, 90.0],
                                "easing": "ease_in_out",
                            },
                        ],
                    },
                ],
                "camera": {
                    "type": "perspective",
                    "position": [0.0, -11.0, 2.5],
                    "focal_length": 38.0,
                    "target": {"type": "point", "position": [-2.0, 0.0, 1.0]},
                },
            },
        ],
    }


def _write_plan(tmp_path: Path, plan: dict | None = None) -> Path:
    production_dir = tmp_path / "plan_demo"
    production_dir.mkdir(parents=True, exist_ok=True)
    path = production_dir / "story_plan.json"
    path.write_text(json.dumps(plan or _plan(), indent=2) + "\n", encoding="utf-8")
    return path


def test_lighting_presets_are_available(project_root: Path):
    presets = load_lighting_presets(project_root=project_root)
    assert {"day", "sunset", "storm", "night", "studio"} <= set(presets)
    assert presets["storm"]["world"]["color"] == "#303A48"
    assert presets["studio"]["lights"]


def test_build_story_plan_resolves_assets_actions_and_environment(tmp_path: Path):
    plan_path = _write_plan(tmp_path)
    result = build_story_plan(plan_path)
    assert result.production_path.is_file()
    assert len(result.scene_paths) == 2
    assert result.output_dir == plan_path.parent

    production = validate_production_file(result.production_path)
    preflight_production(production, "preview")
    preflight_production(production, "final")
    assert [shot.id for shot in production.shots] == ["shot_01", "shot_02"]
    assert production.metadata["title"] == "Monkey plan test"
    assert production.metadata["story_plan"] == "story_plan.json"

    shot_one = json.loads((plan_path.parent / "shots" / "shot_01.json").read_text(encoding="utf-8"))
    assert "fps" not in shot_one["scene"]
    assert "resolution" not in shot_one["scene"]
    assert "render_profile" not in shot_one["scene"]
    assert shot_one["scene"]["world"] == {"color": "#303A48", "strength": 0.65}
    ground = shot_one["objects"][0]
    assert ground["id"] == "ground" and ground["type"] == "plane"
    assert ground["material"] == "grass"
    monkey_one = next(obj for obj in shot_one["objects"] if obj["id"] == "monkey")
    assert monkey_one["type"] == "imported_model"
    assert monkey_one["params"]["path"] == "assets/models/story/monkey_a_climb.glb"

    validated_one = validate_scene(shot_one, base_dir=plan_path.parent / "shots")
    monkey_one = next(obj for obj in validated_one["objects"] if obj["id"] == "monkey")
    assert object_pose(monkey_one, 1.0)["location"][2] == pytest.approx(1.1)
    assert object_pose(monkey_one, 2.0)["location"][2] == pytest.approx(2.2)
    assert object_pose(monkey_one, 2.9)["visible"] is False

    shot_two = json.loads((plan_path.parent / "shots" / "shot_02.json").read_text(encoding="utf-8"))
    assert shot_two["scene"]["world"] == {"color": "#6B8FB8", "strength": 0.55}
    validated_two = validate_scene(shot_two, base_dir=plan_path.parent / "shots")
    monkey_two = next(obj for obj in validated_two["objects"] if obj["id"] == "monkey")
    assert object_pose(monkey_two, 0.0)["visible"] is False
    assert object_pose(monkey_two, 0.2)["visible"] is True
    assert object_pose(monkey_two, 0.8)["location"][2] > 0.5
    assert object_pose(monkey_two, 1.4)["rotation"][2] == pytest.approx(90.0)
    assert object_pose(monkey_two, 1.9)["visible"] is True

    # Rebuilding is deterministic.
    first = result.scene_paths[0].read_bytes()
    build_story_plan(plan_path)
    assert result.scene_paths[0].read_bytes() == first


def test_story_plan_rejects_bad_assets_actions_and_environment(tmp_path: Path):
    plan = _plan()
    plan["shots"][0]["objects"][0]["asset"] = "does_not_exist"
    plan["shots"][0]["objects"][1]["actions"].append({"type": "teleport", "time": 1.0})
    plan["environment"]["lighting"] = "no_such_preset"
    plan["shots"][1]["objects"][1]["actions"] = [
        {"type": "appear", "time": 0.2},
        {"type": "disappear", "time": 0.5},
    ]
    plan["shots"][1]["objects"][1]["animation"] = []
    plan["shots"][0]["objects"].append(
        {
            "id": "bad_type",
            "type": "imported_model",
            "params": {"path": "assets/models/story/tree.glb"},
        }
    )
    plan_path = _write_plan(tmp_path, plan)
    with pytest.raises(StoryPlanError) as exc_info:
        load_story_plan(plan_path)
    message = str(exc_info.value)
    assert "does_not_exist" in message
    assert "teleport" in message
    assert "no_such_preset" in message
    assert "either 'actions' or 'animation'" in message
    assert "use 'asset' with a catalog id" in message


def test_story_plan_uses_rigged_catalog_asset_and_clip(tmp_path: Path):
    plan = {
        "version": "1.0",
        "metadata": {"title": "Rigged character plan"},
        "shots": [
            {
                "id": "shot_01",
                "duration": 1.0,
                "objects": [
                    {
                        "id": "hero",
                        "asset": "rigged_robot",
                        "position": [0.0, 0.0, 0.0],
                        "import": {"animation": "Wave", "loop": True},
                    }
                ],
            }
        ],
    }
    plan_path = _write_plan(tmp_path, plan)
    result = build_story_plan(plan_path)
    production = validate_production_file(result.production_path)
    preflight_production(production, "preview")
    preflight_production(production, "final")
    shot = json.loads((plan_path.parent / "shots" / "shot_01.json").read_text(encoding="utf-8"))
    hero = shot["objects"][0]
    assert hero["type"] == "imported_model"
    assert hero["params"] == {
        "path": "assets/models/rigged_robot.glb",
        "preserve_hierarchy": True,
        "animation": "Wave",
        "loop": True,
    }

    plan["shots"][0]["objects"][0]["import"]["animation"] = "NotAClip"
    bad_path = _write_plan(tmp_path / "bad", plan)
    with pytest.raises(StoryPlanError, match="not listed for asset 'rigged_robot'"):
        load_story_plan(bad_path)


def test_story_plan_rejects_environment_ground_id_conflict(tmp_path: Path):
    plan = _plan()
    plan["shots"][0]["objects"].append(
        {"id": "ground", "type": "plane", "params": {"size": 10.0}}
    )
    plan_path = _write_plan(tmp_path, plan)
    with pytest.raises(StoryPlanError, match="duplicate id 'ground'"):
        build_story_plan(plan_path)
