from __future__ import annotations

import copy

import pytest

from orchestrator.validator import SceneValidationError, validate_scene


def _invalid(raw: dict, fragment: str, **kwargs) -> None:
    with pytest.raises(SceneValidationError) as excinfo:
        validate_scene(raw, **kwargs)
    assert fragment in str(excinfo.value)


def test_demo_scene_is_valid_and_normalized(demo_raw, profiles, defaults):
    scene = validate_scene(copy.deepcopy(demo_raw), profiles=profiles, defaults=defaults)
    assert scene["version"] == "1.0"
    assert scene["scene"]["name"] == "demo"
    assert [obj["id"] for obj in scene["objects"]] == ["ground", "cube", "sphere", "cylinder"]
    assert scene["passes"] == {"rgb": True, "depth": True, "normals": True, "masks": True, "edges": True}
    assert scene["camera"]["target"]["type"] == "point"
    assert scene["objects"][0]["visible"] is True
    assert scene["objects"][0]["shading"] == "auto"


def test_invalid_object_type_is_rejected(demo_raw):
    demo_raw["objects"][1]["type"] = "teapot"
    _invalid(demo_raw, "unsupported object type")


def test_missing_camera_is_rejected(demo_raw):
    del demo_raw["camera"]
    _invalid(demo_raw, "missing required camera")


def test_animation_end_before_start_is_rejected(demo_raw):
    demo_raw["objects"][1]["animation"][0]["start"] = 2.0
    demo_raw["objects"][1]["animation"][0]["end"] = 1.0
    _invalid(demo_raw, "end must be greater than or equal to start")


def test_animation_time_outside_clip_is_rejected(demo_raw):
    demo_raw["objects"][1]["animation"][0]["end"] = 8.0
    _invalid(demo_raw, "between 0 and scene duration")


def test_animation_value_shape_is_rejected(demo_raw):
    demo_raw["objects"][1]["animation"][0]["from"] = [0.0, 1.0]
    _invalid(demo_raw, "expected a list of three numbers")


def test_invalid_animation_property_is_rejected(demo_raw):
    demo_raw["objects"][1]["animation"][0]["property"] = "teleport"
    _invalid(demo_raw, "expected one of")


def test_invalid_easing_is_rejected(demo_raw):
    demo_raw["objects"][1]["animation"][0]["easing"] = "bounce"
    _invalid(demo_raw, "expected one of")


def test_interpolation_alias_is_accepted(demo_raw):
    track = demo_raw["objects"][1]["animation"][0]
    del track["easing"]
    track["interpolation"] = "linear"
    scene = validate_scene(demo_raw)
    assert scene["objects"][1]["animation"][0]["easing"] == "linear"


def test_keyframes_must_be_increasing(demo_raw):
    demo_raw["objects"][1]["animation"] = [
        {
            "property": "location",
            "keyframes": [
                {"time": 0.0, "value": [-1.0, 0.0, 0.5]},
                {"time": 0.0, "value": [1.0, 0.0, 0.5]},
            ],
        }
    ]
    _invalid(demo_raw, "strictly increasing")


def test_duplicate_object_ids_are_rejected(demo_raw):
    demo_raw["objects"][1]["id"] = "ground"
    _invalid(demo_raw, "duplicate object id")


def test_unknown_material_is_rejected(demo_raw):
    demo_raw["objects"][1]["material"] = "not_a_material"
    _invalid(demo_raw, "unknown material")


def test_invalid_visibility_value_is_rejected(demo_raw):
    demo_raw["objects"][1]["visible"] = "yes"
    _invalid(demo_raw, "expected true or false")


def test_invalid_custom_mesh_index_is_rejected(demo_raw):
    demo_raw["objects"][1] = {
        "id": "mesh",
        "type": "custom_mesh",
        "params": {
            "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
            "faces": [[0, 1, 9]],
        },
    }
    _invalid(demo_raw, "vertex index out of range")


def test_odd_resolution_is_rejected_for_h264(demo_raw):
    demo_raw["scene"]["resolution"]["width"] = 513
    _invalid(demo_raw, "even value")


def test_rgb_pass_cannot_be_disabled(demo_raw):
    demo_raw["passes"] = {"rgb": False}
    _invalid(demo_raw, "cannot be disabled")


def test_camera_target_must_reference_an_object(demo_raw):
    demo_raw["camera"]["target"] = {"type": "object", "object": "ghost"}
    _invalid(demo_raw, "unknown object 'ghost'")


def test_imported_model_path_cannot_escape(demo_raw):
    demo_raw["objects"][1] = {
        "id": "evil",
        "type": "imported_model",
        "params": {"path": "../outside.obj"},
    }
    _invalid(demo_raw, "absolute paths and '..' are not allowed")


def test_imported_model_must_exist_when_base_dir_given(demo_raw, project_root):
    demo_raw["objects"][1] = {
        "id": "missing",
        "type": "imported_model",
        "params": {"path": "does_not_exist.obj"},
    }
    _invalid(demo_raw, "model not found", base_dir=project_root)


def test_material_requires_known_fields(demo_raw):
    demo_raw["materials"]["cube"]["shininess"] = 4.0
    _invalid(demo_raw, "unknown field 'shininess'")


def test_unknown_top_level_field_is_rejected(demo_raw):
    demo_raw["surprise"] = True
    _invalid(demo_raw, "unknown field 'surprise'")


def test_spot_light_defaults_are_normalized(demo_raw):
    demo_raw["lights"] = [{"id": "spot", "type": "spot", "rotation": [20, 0, 0]}]
    scene = validate_scene(demo_raw)
    light = scene["lights"][0]
    assert light["type"] == "spot"
    assert 0 < light["spot_size"] <= 180
    assert light["shadow"] is True


def test_visibility_animation_bool_is_required(demo_raw):
    demo_raw["objects"][1]["animation"] = [
        {"property": "visibility", "start": 0.0, "end": 1.0, "from": 0.0, "to": 1.0}
    ]
    _invalid(demo_raw, "expected true or false")


def test_keyframe_tracks_survive_validation_twice():
    scene = {
        "scene": {"duration": 2.5, "fps": 24},
        "objects": [
            {
                "id": "box",
                "type": "cube",
                "animation": [
                    {
                        "property": "location",
                        "easing": "linear",
                        "keyframes": [
                            {"time": 0.0, "value": [0.0, 0.0, 0.5]},
                            {"time": 2.5, "value": [4.0, 0.0, 0.5]},
                        ],
                    }
                ],
            }
        ],
        "camera": {
            "type": "perspective",
            "position": [0.0, -6.0, 2.0],
            "animation": [
                {
                    "property": "location",
                    "easing": "linear",
                    "keyframes": [
                        {"time": 0.0, "value": [0.0, -6.0, 2.0]},
                        {"time": 2.5, "value": [0.0, -5.0, 2.0]},
                    ],
                }
            ],
            "target": {"type": "object", "object": "box"},
        },
    }
    first = validate_scene(scene)
    second = validate_scene(first)
    assert "start" not in second["camera"]["animation"][0]
    assert second["camera"]["animation"][0]["keyframes"][-1]["value"] == [0.0, -5.0, 2.0]
