"""Generate the five-shot Porsche rain/tunnel/sun production."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.porsche_route import (
    SHOT_COUNT,
    SHOT_DURATION,
    car_state,
    route_point,
    route_right,
    route_tangent,
)

OUTPUT_DIR = PROJECT_ROOT / "productions" / "porsche_gt3_rain_tunnel"
FPS = 24
CAMERA_CLIP_END = 2500.0
CAR_Z = 0.35

SHOTS = [
    ("shot_01", "Approach in the storm", "Wide aerial establishing shot of the mountain road and the approaching car in heavy rain."),
    ("shot_02", "Low front tracking", "Low three-quarter front tracking shot through the rain."),
    ("shot_03", "Wheel and spray", "Close-up of the rotating rear wheel, wet road and tyre spray."),
    ("shot_04", "Tunnel run", "Rear tracking shot as the car enters and drives through the illuminated tunnel."),
    ("shot_05", "Exit and corner", "Side tracking shot as the car exits into sunlight and takes the sweeping corner."),
]


def _unwrap_heading(values):
    result = []
    previous = None
    for raw in values:
        if previous is None:
            adjusted = raw
        else:
            adjusted = raw
            while adjusted - previous > 180.0:
                adjusted -= 360.0
            while adjusted - previous < -180.0:
                adjusted += 360.0
        result.append(adjusted)
        previous = adjusted
    return result


def _times():
    return [index / FPS for index in range(int(round(SHOT_DURATION * FPS)) + 1)]


def _track(property_name, values, times):
    return {
        "property": property_name,
        "easing": "linear",
        "keyframes": [
            {"time": round(time, 9), "value": [round(float(value), 6) for value in item]}
            for time, item in zip(times, values)
        ],
    }


def _heading_rotation(states):
    headings = _unwrap_heading([state.heading_deg for state in states])
    return [[state.pitch_deg, 0.0, heading] for state, heading in zip(states, headings)]


def _car_object(shot_index, start_time, times, states):
    initial = states[0]
    headings = _unwrap_heading([state.heading_deg for state in states])
    object_spec = {
        "id": "car",
        "type": "imported_model",
        "params": {
            "path": "assets/models/porsche_911_gt3.glb",
            "preserve_hierarchy": True,
            "animation": f"Shot{shot_index + 1:02d}",
        },
        "position": list(initial.position),
        "rotation": [initial.pitch_deg, 0.0, headings[0]],
        "animation": [
            _track("location", [state.position for state in states], times),
            _track(
                "rotation",
                [[state.pitch_deg, 0.0, heading] for state, heading in zip(states, headings)],
                times,
            ),
        ],
    }
    return object_spec


def _camera_track(shot_index, times, states):
    positions = []
    for state in states:
        base = state.position
        forward = state.forward
        right = state.right
        if shot_index == 4:
            # Side tracking. The forward lead keeps the camera outside the
            # tunnel wall at the start of the exit shot.
            x = base[0] + right[0] * 4.0 + forward[0] * 2.0
            y = base[1] + right[1] * 4.0 + forward[1] * 2.0
            z = base[2] + 1.4
        elif shot_index == 3:
            x = base[0] - forward[0] * 6.5
            y = base[1] - forward[1] * 6.5
            z = base[2] + 1.55
        elif shot_index == 2:
            x = base[0] + right[0] * 3.4 - forward[0] * 2.4
            y = base[1] + right[1] * 3.4 - forward[1] * 2.4
            z = base[2] + 0.95
        elif shot_index == 1:
            x = base[0] + forward[0] * 6.5 + right[0] * 2.6
            y = base[1] + forward[1] * 6.5 + right[1] * 2.6
            z = base[2] + 0.85
        else:
            x = None
            y = None
            z = None
        positions.append((x, y, z))
    return positions


def _camera_spec(shot_index, times, states):
    if shot_index == 0:
        point = route_point(94.0)
        right = route_right(94.0)
        position = [
            point[0] + right[0] * 20.0,
            point[1] + right[1] * 20.0,
            point[2] + 22.0,
        ]
        camera = {
            "type": "perspective",
            "position": position,
            "focal_length": 25.0,
            "clip_start": 0.1,
            "clip_end": CAMERA_CLIP_END,
            "target": {"type": "object", "object": "car", "offset": [0.0, 0.0, 0.8]},
        }
    else:
        positions = _camera_track(shot_index, times, states)
        target_id = "focus" if shot_index == 2 else "car"
        offset = [0.0, 0.0, 0.0] if shot_index == 2 else [0.0, 0.0, 0.68]
        camera = {
            "type": "perspective",
            "position": list(positions[0]),
            "focal_length": {1: 42.0, 2: 50.0, 3: 36.0, 4: 40.0}[shot_index],
            "clip_start": 0.1,
            "clip_end": CAMERA_CLIP_END,
            "target": {"type": "object", "object": target_id, "offset": offset},
            "animation": [_track("location", positions, times)],
        }
    return camera


def _focus_object(times, states):
    positions = []
    for state in states:
        base = state.position
        forward = state.forward
        right = state.right
        positions.append(
            [
                base[0] + right[0] * 0.766 - forward[0] * 1.209,
                base[1] + right[1] * 0.766 - forward[1] * 1.209,
                base[2] + 0.35,
            ]
        )
    return {
        "id": "focus",
        "type": "sphere",
        "params": {"radius": 0.02},
        "position": positions[0],
        "visible": False,
        "animation": [_track("location", positions, times)],
    }


def _rain_object(shot_index, times, states):
    # Rain volume centred so its 100 m length ends at this shot's local end.
    car_end = states[-1].distance
    s_centre = car_end - 50.0
    point = route_point(s_centre)
    tangent = route_tangent(s_centre)
    yaw = math.degrees(math.atan2(-tangent[0], tangent[1]))
    start = [point[0], point[1], point[2] - 2.0]
    end = [point[0], point[1], point[2] - 26.0]
    return {
        "id": "rain",
        "type": "imported_model",
        "params": {"path": "assets/models/porsche_rain_field.glb"},
        "position": start,
        "rotation": [0.0, 0.0, yaw],
        "animation": [
            {
                "property": "location",
                "easing": "linear",
                "from": start,
                "to": end,
                "start": 0.0,
                "end": SHOT_DURATION,
            }
        ],
    }


def _lighting(shot_index, states):
    start = states[0]
    middle = states[len(states) // 2]
    base = middle.position
    if shot_index < 3:
        if shot_index == 0:
            world = {"color": "#5f6d7a", "strength": 0.45}
            sun_energy = 1.8
            fill_energy = 2600.0
        else:
            world = {"color": "#586572", "strength": 0.38}
            sun_energy = 1.5
            fill_energy = 1900.0
        lights = [
            {"id": "storm_sun", "type": "sun", "rotation": [50.0, 0.0, 35.0], "color": "#c5d1de", "energy": sun_energy},
            {
                "id": "storm_fill",
                "type": "area",
                "position": [base[0], base[1] + 20.0, base[2] + 35.0],
                "rotation": [0.0, 0.0, 0.0],
                "color": "#b9c6d4",
                "energy": fill_energy,
                "size": 55.0,
            },
        ]
        if shot_index == 2:
            middle_right = middle.right
            lights.append(
                {
                    "id": "wheel_side_fill",
                    "type": "area",
                    "position": [base[0] + middle_right[0] * 9.0, base[1] + middle_right[1] * 9.0, base[2] + 5.0],
                    "rotation": [55.0, 0.0, 0.0],
                    "color": "#bccbd9",
                    "energy": 1800.0,
                    "size": 24.0,
                }
            )
            for s in (188.0, 216.0, 250.0):
                point = route_point(s)
                right = route_right(s)
                lights.append(
                    {
                        "id": f"wheel_fill_{int(s)}",
                        "type": "point",
                        "position": [point[0] + right[0] * 4.2, point[1] + right[1] * 4.2, point[2] + 1.15],
                        "color": "#c4d2e4",
                        "energy": 120.0,
                        "radius": 0.35,
                    }
                )
    elif shot_index == 3:
        world = {"color": "#323a43", "strength": 0.28}
        lights = [
            {"id": "storm_sun", "type": "sun", "rotation": [45.0, 0.0, 20.0], "color": "#aebdcd", "energy": 0.8},
        ]
        for s in (270.0, 280.0, 290.0, 300.0, 310.0, 320.0, 330.0, 340.0):
            point = route_point(s)
            lights.append(
                {
                    "id": f"tunnel_light_{int(s)}",
                    "type": "point",
                    "position": [point[0], point[1], point[2] + 5.7],
                    "color": "#ffd8a4",
                    "energy": 220.0,
                    "radius": 0.28,
                }
            )
    else:
        world = {"color": "#8cb6df", "strength": 0.78}
        lights = [
            {"id": "sun", "type": "sun", "rotation": [42.0, 0.0, 25.0], "color": "#fff0d2", "energy": 4.3},
            {
                "id": "sky_fill",
                "type": "area",
                "position": [base[0], base[1] + 4.0, base[2] + 32.0],
                "rotation": [0.0, 0.0, 0.0],
                "color": "#cfe2ff",
                "energy": 900.0,
                "size": 50.0,
            },
            {
                "id": "tunnel_exit_fill",
                "type": "point",
                "position": [route_point(345.0)[0], route_point(345.0)[1], route_point(345.0)[2] + 4.8],
                "color": "#ffd9a6",
                "energy": 95.0,
                "radius": 0.3,
            },
        ]
    return world, lights


def _shot_scene(shot_index):
    times = _times()
    start_time = shot_index * SHOT_DURATION
    states = [car_state(start_time + time) for time in times]
    world_spec, lights = _lighting(shot_index, states)
    objects = [
        {
            "id": "world",
            "type": "imported_model",
            "params": {"path": "assets/models/porsche_mountain_world.glb"},
        },
        _car_object(shot_index, start_time, times, states),
    ]
    if shot_index < 3:
        objects.append(_rain_object(shot_index, times, states))
    if shot_index == 2:
        objects.append(_focus_object(times, states))
    camera = _camera_spec(shot_index, times, states)
    return {
        "version": "1.0",
        "metadata": {
            "title": SHOTS[shot_index][1],
            "description": SHOTS[shot_index][2],
            "shot_index": shot_index + 1,
        },
        "scene": {
            "name": f"porsche_{SHOTS[shot_index][0]}",
            "duration": SHOT_DURATION,
            "world": world_spec,
        },
        "passes": {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False},
        "materials": {},
        "objects": objects,
        "camera": camera,
        "lights": lights,
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    shots_directory = OUTPUT_DIR / "shots"
    shots_directory.mkdir(parents=True, exist_ok=True)
    for shot_index, (shot_id, title, description) in enumerate(SHOTS):
        scene = _shot_scene(shot_index)
        (shots_directory / f"{shot_id}.json").write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    production = {
        "version": "1.0",
        "metadata": {
            "title": "Porsche 911 GT3: Rain, Tunnel, Sunlight",
            "description": "A 20-second five-shot sequence: a red Porsche 911 GT3 on a rainy mountain road, through a tunnel, out into a sunlit corner.",
            "style": "cinematic automotive previsualisation",
            "storyboard": [
                "0-4 s: aerial approach in the storm",
                "4-8 s: low front three-quarter tracking",
                "8-12 s: close-up rear wheel and wet road",
                "12-16 s: rear tracking through the tunnel",
                "16-20 s: side tracking as the car exits into sunlight and turns",
            ],
        },
        "shots": [
            {"id": shot_id, "title": title, "description": description, "scene": f"shots/{shot_id}.json"}
            for shot_id, title, description in SHOTS
        ],
    }
    production_path = OUTPUT_DIR / "production.json"
    production_path.write_text(json.dumps(production, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {production_path}")


if __name__ == "__main__":
    main()
