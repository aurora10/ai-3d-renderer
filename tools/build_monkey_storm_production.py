#!/usr/bin/env python3
"""Build the first two-shot production from the existing monkey assets.

Run from the project root:

    python3 tools/build_monkey_storm_production.py

The shot scenes are derived from examples/monkey_motorcycle_story.json. The
first shot covers 0.0-6.5 seconds. The second shot starts at 6.5 seconds with
a closer side camera. Every object pose in the second shot is sampled from the
existing story at 24 frames per second, so the cut preserves the original
timing and action. No new models or assets are created.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from orchestrator.pipeline import load_scene, validate_scene  # noqa: E402
from orchestrator.production import preflight_production, validate_production_file  # noqa: E402
from scene_engine.animation import object_pose  # noqa: E402

STORY_SCENE = PROJECT_ROOT / "examples" / "monkey_motorcycle_story.json"
PRODUCTION_DIR = PROJECT_ROOT / "productions" / "monkey_storm_two_shot"
SHOTS_DIR = PRODUCTION_DIR / "shots"
SAMPLE_FPS = 24
SHOT_DURATION = 6.5
SHOT_2_START = 6.5

SHOT_2_CAMERA = {
    "position": [-2.0, -14.5, 3.4],
    "focal_length": 38.0,
    "target": {"type": "point", "position": [-2.0, 0.0, 1.8]},
}


def _rounded_vector(values: list[float]) -> list[float]:
    return [round(float(value), 9) for value in values]


def _all_same(values: list[Any]) -> bool:
    first = values[0]
    if isinstance(first, (list, tuple)):
        return all(
            all(abs(float(a) - float(b)) <= 1e-9 for a, b in zip(first, value))
            for value in values[1:]
        )
    return all(value == first for value in values[1:])


def _sample_times(duration: float) -> list[float]:
    frame_total = round(duration * SAMPLE_FPS)
    return [round(index / SAMPLE_FPS, 9) for index in range(frame_total + 1)]


def _slice_object(
    source_object: dict[str, Any],
    source_time: float,
    duration: float,
    times: list[float],
) -> dict[str, Any] | None:
    poses = [object_pose(source_object, source_time + t) for t in times]
    if not any(pose["visible"] for pose in poses):
        return None

    shot_object = copy.deepcopy(source_object)
    shot_object["animation"] = []
    first = poses[0]
    shot_object["position"] = _rounded_vector(first["location"])
    shot_object["rotation"] = _rounded_vector(first["rotation"])
    shot_object["scale"] = _rounded_vector(first["scale"])
    shot_object["visible"] = bool(first["visible"])

    property_values = {
        "location": [pose["location"] for pose in poses],
        "rotation": [pose["rotation"] for pose in poses],
        "scale": [pose["scale"] for pose in poses],
    }
    for property_name, values in property_values.items():
        if _all_same(values):
            continue
        shot_object["animation"].append(
            {
                "property": property_name,
                "easing": "linear",
                "keyframes": [
                    {"time": time, "value": _rounded_vector(value)}
                    for time, value in zip(times, values)
                ],
            }
        )

    visibility_values = [bool(pose["visible"]) for pose in poses]
    if not _all_same(visibility_values):
        changes = [(times[0], visibility_values[0])]
        for time, value in zip(times[1:], visibility_values[1:]):
            if value != changes[-1][1]:
                changes.append((time, value))
        shot_object["animation"].append(
            {
                "property": "visibility",
                "easing": "step",
                "keyframes": [
                    {"time": time, "value": value} for time, value in changes
                ],
            }
        )
    return shot_object


def _shot_scene(
    source_scene: dict[str, Any],
    *,
    scene_name: str,
    start: float,
    duration: float,
    title: str,
    description: str,
    storyboard: list[str],
    camera: dict[str, Any],
) -> dict[str, Any]:
    times = _sample_times(duration)
    shot = copy.deepcopy(source_scene)
    shot["metadata"] = {
        "title": title,
        "description": description,
        "storyboard": storyboard,
    }
    shot["scene"]["name"] = scene_name
    shot["scene"]["duration"] = duration
    for key in ("fps", "resolution", "render_profile", "engine"):
        shot["scene"].pop(key, None)

    objects = []
    for source_object in source_scene.get("objects", []):
        sliced = _slice_object(source_object, start, duration, times)
        if sliced is not None:
            objects.append(sliced)
    shot["objects"] = objects
    shot["camera"] = copy.deepcopy(camera)
    shot["camera"]["animation"] = []
    return shot


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def build() -> None:
    story_raw = load_scene(STORY_SCENE)
    story = validate_scene(story_raw, base_dir=STORY_SCENE.parent, project_root=PROJECT_ROOT)

    camera_1 = copy.deepcopy(story["camera"])
    camera_2 = copy.deepcopy(story["camera"])
    for key, value in SHOT_2_CAMERA.items():
        camera_2[key] = copy.deepcopy(value)

    shot_01 = _shot_scene(
        story,
        scene_name="monkey_storm_shot_01",
        start=0.0,
        duration=SHOT_DURATION,
        title="Shot 01 - Climb and storm",
        description=(
            "Wide view: the first monkey climbs the tree, eats the four bananas, "
            "and the storm clouds move in with the first lightning."
        ),
        storyboard=[
            "0.00-2.75: monkey A climbs the tree",
            "2.75-4.35: monkey A eats the four bananas",
            "4.50-6.50: storm clouds arrive and lightning begins",
        ],
        camera=camera_1,
    )
    shot_02 = _shot_scene(
        story,
        scene_name="monkey_storm_shot_02",
        start=SHOT_2_START,
        duration=SHOT_DURATION,
        title="Shot 02 - Leap and escape",
        description=(
            "Closer side view: the storm drives monkey A to leap down, monkey B "
            "arrives on the motorcycle, monkey A jumps onto the back seat, and "
            "they ride away."
        ),
        storyboard=[
            "0.00-1.25: monkey A leaps from the tree to the ground",
            "1.25-2.75: monkey B arrives on the motorcycle",
            "3.00-3.75: monkey A jumps onto the back seat",
            "4.00-6.50: both monkeys ride away",
        ],
        camera=camera_2,
    )

    production = {
        "version": "1.0",
        "metadata": {
            "title": "Monkey and the storm - two-shot production",
            "description": (
                "A first production-layer test using only the existing monkey, "
                "tree, banana, storm and motorcycle assets. The existing monkey "
                "story is split at 6.5 seconds into two camera shots."
            ),
            "source_story": "examples/monkey_motorcycle_story.json",
        },
        "shots": [
            {
                "id": "shot_01",
                "title": "Climb and storm",
                "description": "Wide shot of the climb, banana eating and storm arrival.",
                "scene": "shots/shot_01.json",
            },
            {
                "id": "shot_02",
                "title": "Leap and escape",
                "description": "Closer side shot of the leap, motorcycle arrival and escape.",
                "scene": "shots/shot_02.json",
            },
        ],
    }

    _write_json(SHOTS_DIR / "shot_01.json", shot_01)
    _write_json(SHOTS_DIR / "shot_02.json", shot_02)
    _write_json(PRODUCTION_DIR / "production.json", production)

    validated = validate_production_file(PRODUCTION_DIR / "production.json")
    plans = preflight_production(validated, "preview")
    print(
        f"Wrote {PRODUCTION_DIR} with {len(validated.shots)} shots; "
        f"preview plan: {sum(int(item.plan['frame_count']) for item in plans)} frames, "
        f"{sum(float(item.plan['duration_seconds']) for item in plans):g} s."
    )
    print(f"Production: {PRODUCTION_DIR / 'production.json'}")


if __name__ == "__main__":
    build()
