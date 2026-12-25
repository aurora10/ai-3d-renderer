from __future__ import annotations

import copy
import math

import pytest

from orchestrator.validator import validate_scene
from scene_engine.animation import (
    camera_pose,
    ease,
    evaluate_tracks,
    frame_count,
    frame_time,
    frames,
    look_at_euler_degrees,
    object_pose,
    rotate_vector,
)


def test_frame_count_and_sampling_times():
    assert frame_count(5.0, 12) == 60
    assert frame_count(0.5, 12) == 6
    assert frame_time(1, 12) == 0.0
    assert frame_time(60, 12) == pytest.approx(59 / 12)
    assert list(frames(0.5, 12))[-1] == (6, pytest.approx(5 / 12))


def test_too_short_clip_has_no_frames():
    with pytest.raises(ValueError):
        frame_count(0.01, 12)


def test_linear_object_position():
    scene = validate_scene(
        {
            "scene": {"duration": 4.0, "fps": 12},
            "objects": [
                {
                    "id": "cube",
                    "type": "cube",
                    "position": [0, 0, 0],
                    "animation": [
                        {"property": "location", "start": 0, "end": 4, "from": [0, 0, 0], "to": [8, 0, 0], "easing": "linear"}
                    ],
                }
            ],
            "camera": {
                "type": "perspective",
                "position": [0, -5, 2],
                "target": {"type": "point", "position": [0, 0, 0]},
            },
        }
    )
    spec = scene["objects"][0]
    assert object_pose(spec, 0.0)["location"] == [0.0, 0.0, 0.0]
    assert object_pose(spec, 2.0)["location"] == [4.0, 0.0, 0.0]
    assert object_pose(spec, 8.0)["location"] == [8.0, 0.0, 0.0]


def test_easing_shapes_are_distinct():
    assert ease(0.25, "linear") == pytest.approx(0.25)
    assert ease(0.25, "ease_in") == pytest.approx(0.0625)
    assert ease(0.25, "ease_out") == pytest.approx(0.4375)
    assert ease(0.25, "ease_in_out") == pytest.approx(0.15625)
    assert ease(0.5, "ease_in_out") == pytest.approx(0.5)
    assert ease(0.99, "step") == 0.0
    assert ease(1.0, "step") == 1.0


def test_rotation_and_scale_animation():
    scene = validate_scene(
        {
            "scene": {"duration": 2.0, "fps": 12},
            "objects": [
                {
                    "id": "cube",
                    "type": "cube",
                    "position": [0, 0, 0],
                    "rotation": [0, 0, 0],
                    "scale": [1, 1, 1],
                    "animation": [
                        {"property": "rotation", "start": 0, "end": 2, "from": [0, 0, 0], "to": [0, 0, 180], "easing": "linear"},
                        {"property": "scale", "start": 0, "end": 2, "from": [1, 1, 1], "to": [2, 2, 2], "easing": "linear"},
                    ],
                }
            ],
            "camera": {"type": "perspective", "position": [0, -5, 2]},
        }
    )
    pose = object_pose(scene["objects"][0], 1.0)
    assert pose["rotation"] == [0.0, 0.0, 90.0]
    assert pose["scale"] == [1.5, 1.5, 1.5]


def test_keyframes_use_piecewise_easing():
    tracks = [
        {
            "property": "location",
            "easing": "linear",
            "keyframes": [
                {"time": 0.0, "value": [0, 0, 0]},
                {"time": 1.0, "value": [2, 0, 0]},
                {"time": 2.0, "value": [2, 2, 0]},
            ],
        }
    ]
    assert evaluate_tracks([0, 0, 0], tracks, "location", 0.5) == [1.0, 0.0, 0.0]
    assert evaluate_tracks([0, 0, 0], tracks, "location", 1.5) == [2.0, 1.0, 0.0]
    assert evaluate_tracks([0, 0, 0], tracks, "location", 3.0) == [2.0, 2.0, 0.0]


def test_multiple_sequences_hold_and_latest_start_wins():
    tracks = [
        {"property": "location", "start": 0.0, "end": 1.0, "from": [0, 0, 0], "to": [1, 0, 0], "easing": "linear"},
        {"property": "location", "start": 2.0, "end": 3.0, "from": [1, 0, 0], "to": [3, 0, 0], "easing": "linear"},
    ]
    assert evaluate_tracks([-1, 0, 0], tracks, "location", 0.0) == [0.0, 0.0, 0.0]
    assert evaluate_tracks([-1, 0, 0], tracks, "location", 1.0) == [1.0, 0.0, 0.0]
    assert evaluate_tracks([-1, 0, 0], tracks, "location", 1.5) == [1.0, 0.0, 0.0]
    assert evaluate_tracks([-1, 0, 0], tracks, "location", 2.5) == [2.0, 0.0, 0.0]
    assert evaluate_tracks([-1, 0, 0], tracks, "location", 5.0) == [3.0, 0.0, 0.0]


def test_overlapping_cue_uses_later_start():
    tracks = [
        {"property": "location", "start": 0.0, "end": 10.0, "from": [0, 0, 0], "to": [10, 0, 0], "easing": "linear"},
        {"property": "location", "start": 5.0, "end": 6.0, "from": [99, 0, 0], "to": [99, 0, 0], "easing": "linear"},
    ]
    assert evaluate_tracks([0, 0, 0], tracks, "location", 4.0) == [4.0, 0.0, 0.0]
    assert evaluate_tracks([0, 0, 0], tracks, "location", 5.5) == [99.0, 0.0, 0.0]


def test_visibility_switches_with_step_semantics():
    scene = validate_scene(
        {
            "scene": {"duration": 2.0, "fps": 12},
            "objects": [
                {
                    "id": "ball",
                    "type": "sphere",
                    "visible": True,
                    "position": [0, 0, 0],
                    "animation": [
                        {"property": "visibility", "start": 0, "end": 1, "from": False, "to": True, "easing": "step"}
                    ],
                }
            ],
            "camera": {"type": "perspective", "position": [0, -5, 2]},
        }
    )
    spec = scene["objects"][0]
    assert object_pose(spec, 0.0)["visible"] is False
    assert object_pose(spec, 0.999)["visible"] is False
    assert object_pose(spec, 1.0)["visible"] is True
    assert object_pose(spec, 2.0)["visible"] is True


def test_look_at_known_value_and_direction():
    position = [0.0, -6.0, 2.5]
    target = [0.0, 0.0, 0.5]
    euler = look_at_euler_degrees(position, target)
    assert euler == pytest.approx([71.565051177, 0.0, 0.0], abs=1e-6)
    forward = rotate_vector(euler, [0.0, 0.0, -1.0])
    direction = [target[i] - position[i] for i in range(3)]
    norm = math.sqrt(sum(value * value for value in direction))
    assert forward == pytest.approx([value / norm for value in direction], abs=1e-6)


def test_camera_target_and_dolly_follow_object():
    scene = validate_scene(
        {
            "scene": {"duration": 2.0, "fps": 12},
            "objects": [
                {
                    "id": "subject",
                    "type": "cube",
                    "position": [0, 0, 1],
                    "animation": [
                        {"property": "location", "start": 0, "end": 2, "from": [0, 0, 1], "to": [2, 0, 1], "easing": "linear"}
                    ],
                }
            ],
            "camera": {
                "type": "perspective",
                "position": [0, -6, 2],
                "target": {"type": "object", "object": "subject", "offset": [0, 0, 0.2]},
                "animation": [
                    {"property": "dolly", "start": 0, "end": 2, "from": 0, "to": 1.0, "easing": "linear"}
                ],
            },
        }
    )
    objects = {obj["id"]: obj for obj in scene["objects"]}
    first = camera_pose(scene["camera"], objects, 0.0)
    last = camera_pose(scene["camera"], objects, 2.0)
    assert first["target_position"] == [0.0, 0.0, 1.2]
    assert last["target_position"] == [2.0, 0.0, 1.2]
    assert last["location"][1] > first["location"][1]
    # The camera still aims exactly at the moving target after the dolly.
    direction = [last["target_position"][i] - last["location"][i] for i in range(3)]
    length = math.sqrt(sum(value * value for value in direction))
    forward = rotate_vector(last["rotation"], [0.0, 0.0, -1.0])
    assert forward == pytest.approx([value / length for value in direction], abs=1e-6)


def test_camera_rotation_without_target_and_focal_length_track():
    scene = validate_scene(
        {
            "scene": {"duration": 2.0, "fps": 12},
            "objects": [{"id": "cube", "type": "cube", "position": [0, 0, 0]}],
            "camera": {
                "type": "perspective",
                "position": [0, -5, 1],
                "rotation": [90, 0, 0],
                "focal_length": 35,
                "animation": [
                    {"property": "rotation", "start": 0, "end": 2, "from": [90, 0, 0], "to": [90, 90, 0], "easing": "linear"},
                    {"property": "focal_length", "start": 0, "end": 2, "from": 35, "to": 70, "easing": "linear"},
                ],
            },
        }
    )
    pose = camera_pose(scene["camera"], {}, 1.0)
    assert pose["rotation"] == [90.0, 45.0, 0.0]
    assert pose["focal_length"] == pytest.approx(52.5)
    assert pose["location"] == [0.0, -5.0, 1.0]


def test_camera_orthographic_scale_track():
    scene = validate_scene(
        {
            "scene": {"duration": 1.0, "fps": 12},
            "objects": [{"id": "cube", "type": "cube", "position": [0, 0, 0]}],
            "camera": {
                "type": "orthographic",
                "ortho_scale": 4,
                "position": [0, -5, 1],
                "animation": [
                    {"property": "ortho_scale", "start": 0, "end": 1, "from": 4, "to": 8, "easing": "linear"}
                ],
            },
        }
    )
    pose = camera_pose(scene["camera"], {}, 0.5)
    assert pose["ortho_scale"] == pytest.approx(6.0)
