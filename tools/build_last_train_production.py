"""Generate THE LAST TRAIN's six four-second scenes and production manifest."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scene_engine.animation import look_at_euler_degrees  # noqa: E402
from tools.last_train_layout import (  # noqa: E402
    DOOR_APPROACH,
    DOOR_X,
    DOOR_Y,
    PLATFORM_Z,
    SHOT_DURATION,
    TRAIN_FRONT_Y,
    TRAVELLER_START,
)

OUT_DIR = PROJECT_ROOT / "productions" / "the_last_train"
SHOTS_DIR = OUT_DIR / "shots"
ASSETS = "assets/models/the_last_train"
SKIES = "assets/textures/the_last_train"

SCENES = [
    {
        "id": "scene_01",
        "title": "Abandoned station in the desert",
        "description": "Wide aerial establishing view of a vast abandoned futuristic railway station at golden sunset. A tiny lone traveller stands on the platform.",
    },
    {
        "id": "scene_02",
        "title": "The traveller",
        "description": "Camera slowly pushes toward the lone traveller from behind. The long dark coat moves in the wind and the traveller looks toward the horizon.",
    },
    {
        "id": "scene_03",
        "title": "The train arrives",
        "description": "Low frontal view down the tracks as a gigantic illuminated futuristic train appears through dusty darkness, its headlights growing larger.",
    },
    {
        "id": "scene_04",
        "title": "Passing train",
        "description": "Side-tracking shot of the huge train slowing along the platform. Illuminated windows and platform lights reflect while the traveller appears briefly in the foreground.",
    },
    {
        "id": "scene_05",
        "title": "The doors open",
        "description": "Platform-level view of the train doors opening. Warm interior light spills onto the dark platform as the traveller approaches the entrance.",
    },
    {
        "id": "scene_06",
        "title": "Entering the train",
        "description": "Wide rear view of the traveller stepping into the glowing train as the camera pulls back and the doors slide closed.",
    },
]


def _write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _linear(prop, start, end, t0=0.0, t1=SHOT_DURATION, easing="linear"):
    return {"property": prop, "from": start, "to": end, "start": t0, "end": t1, "easing": easing}


def _keyed(prop, keys, easing="linear"):
    return {
        "property": prop,
        "easing": easing,
        "keyframes": [{"time": float(time), "value": value} for time, value in keys],
    }


def _imported(object_id, asset, *, position, rotation=(0.0, 0.0, 0.0), animation=None, preserve=False, extra_params=None):
    params = {"path": asset}
    if preserve:
        params["preserve_hierarchy"] = True
    if animation is not None:
        params["animation"] = animation
    if extra_params:
        params.update(extra_params)
    return {
        "id": object_id,
        "type": "imported_model",
        "params": params,
        "position": list(position),
        "rotation": list(rotation),
    }


def _world(name, strength):
    return {
        "image": f"{SKIES}/{name}.png",
        "color": "#3c3446" if name == "sky_sunset" else "#172033",
        "strength": strength,
        "rotation": 0.0,
    }


def _sun(energy, color, rotation):
    return {"id": "sun", "type": "sun", "position": [0.0, 0.0, 10.0], "rotation": list(rotation), "color": color, "energy": energy, "shadow": True}


def _area(light_id, position, rotation, color, energy, size, *, shadow=False):
    return {
        "id": light_id,
        "type": "area",
        "position": list(position),
        "rotation": list(rotation),
        "color": color,
        "energy": energy,
        "size": size,
        "shadow": shadow,
    }


def _point(light_id, position, color, energy, radius=0.25, *, shadow=True):
    return {
        "id": light_id,
        "type": "point",
        "position": list(position),
        "rotation": [0.0, 0.0, 0.0],
        "color": color,
        "energy": energy,
        "radius": radius,
        "shadow": shadow,
    }


def _camera(position, target, focal, animation=None):
    camera = {
        "type": "perspective",
        "position": list(position),
        "focal_length": focal,
        "clip_start": 0.1,
        "clip_end": 1500.0,
        "target": target,
    }
    if animation is not None:
        camera["animation"] = animation
    return camera


def _point_target(position, offset=(0.0, 0.0, 0.0)):
    return {"type": "point", "position": list(position), "offset": list(offset)}


def _object_target(object_id, offset=(0.0, 0.0, 0.0)):
    return {"type": "object", "object": object_id, "offset": list(offset)}


def _base_scene(name, title, description, world, objects, camera, lights):
    return {
        "version": "1.0",
        "metadata": {"title": title, "description": description, "scene_id": name},
        "scene": {"name": name, "description": description, "duration": SHOT_DURATION, "world": world},
        "passes": {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False},
        "materials": {},
        "objects": objects,
        "camera": camera,
        "lights": lights,
    }


def _station_light_rig(include):
    if not include:
        return []
    # Warm pools under the skeletal arches; these make the station visibly awake.
    lights = []
    for y in (-36.0, -18.0, 0.0, 18.0, 36.0):
        lights.append(_area(f"platform_light_{int(y)}", [8.0, y, 12.0], [0.0, 0.0, 0.0], "#ffc38a", 180.0, 10.0))
    lights.append(_area("platform_edge_fill", [2.4, 0.0, 1.2], [0.0, 70.0, 0.0], "#ffd0a0", 130.0, 18.0))
    return lights


def _scene_01():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    traveller = _imported(
        "traveller", f"{ASSETS}/traveller.glb",
        position=list(TRAVELLER_START),
        animation="Stand", preserve=True,
    )
    camera = _camera(
        [26.0, -62.0, 32.0],
        _point_target([2.0, 8.0, 2.0]),
        24.0,
        animation=[_linear("location", [26.0, -62.0, 32.0], [22.0, -46.0, 29.0], easing="ease_in_out")],
    )
    lights = [
        _sun(4.2, "#ffb66f", [-72.0, 0.0, 0.0]),
        _area("sunset_fill", [14.0, -18.0, 11.0], [55.0, 0.0, 0.0], "#8aa2c6", 420.0, 18.0),
    ]
    return _base_scene(
        "scene_01", SCENES[0]["title"], SCENES[0]["description"], _world("sky_sunset", 0.58),
        [station, traveller], camera, lights,
    )


def _scene_02():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    traveller = _imported(
        "traveller", f"{ASSETS}/traveller.glb",
        position=list(TRAVELLER_START),
        animation="Wind", preserve=True,
    )
    camera = _camera(
        [5.2, -8.8, 1.75],
        _object_target("traveller", [0.0, 0.0, 1.0]),
        52.0,
        animation=[_linear("location", [5.2, -8.8, 1.75], [5.1, -7.0, 1.65], easing="ease_in_out")],
    )
    lights = [
        _sun(4.4, "#ffbd78", [-73.0, 0.0, 0.0]),
        _area("silhouette_fill", [8.0, -7.0, 3.0], [65.0, 0.0, 0.0], "#8aa2c6", 260.0, 6.0),
    ]
    return _base_scene(
        "scene_02", SCENES[1]["title"], SCENES[1]["description"], _world("sky_sunset", 0.55),
        [station, traveller], camera, lights,
    )


def _scene_03():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    train = _imported(
        "train", f"{ASSETS}/futuristic_train.glb",
        position=[0.0, 70.0, 0.0],
        animation="Closed", preserve=True,
    )
    train["animation"] = [_linear("location", [0.0, 70.0, 0.0], [0.0, 50.0, 0.0])]
    dust = _imported("dust", f"{ASSETS}/dust_motes.glb", position=(0.0, 0.0, 0.0))
    camera = _camera([0.0, -58.0, 0.65], _point_target([0.0, 18.0, 2.0]), 33.0)
    lights = [
        _sun(1.15, "#ff9658", [-78.0, 0.0, 0.0]),
        _area("dusk_fill", [12.0, -15.0, 12.0], [55.0, 0.0, 0.0], "#40557c", 220.0, 18.0),
        _point("train_headlight_spill", [0.0, 2.0, 2.2], "#ffe2b0", 1000.0, 0.7, shadow=False),
    ]
    return _base_scene(
        "scene_03", SCENES[2]["title"], SCENES[2]["description"], _world("sky_dusk", 0.48),
        [station, train, dust], camera, lights,
    )


def _scene_04():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    station_lights = _imported("station_lights", f"{ASSETS}/station_lights.glb", position=(0.0, 0.0, 0.0))
    train = _imported(
        "train", f"{ASSETS}/futuristic_train.glb",
        position=[0.0, 50.0, 0.0],
        animation="Closed", preserve=True,
    )
    train["animation"] = [_linear("location", [0.0, 50.0, 0.0], [0.0, 0.0, 0.0], easing="ease_out")]
    traveller = _imported(
        "traveller", f"{ASSETS}/traveller.glb",
        position=list(TRAVELLER_START), animation="Stand", preserve=True,
    )
    camera = _camera(
        [7.2, 47.0, 1.75],
        _object_target("train", [0.0, 0.0, 1.9]),
        38.0,
        animation=[_linear("location", [7.2, 47.0, 1.75], [7.2, -3.0, 1.75], easing="ease_out")],
    )
    lights = [
        _sun(0.55, "#ff9a5f", [-83.0, 0.0, 0.0]),
        _area("dusk_cool_fill", [18.0, -15.0, 12.0], [55.0, 0.0, 0.0], "#40567a", 260.0, 18.0),
        *_station_light_rig(True),
    ]
    return _base_scene(
        "scene_04", SCENES[3]["title"], SCENES[3]["description"], _world("sky_dusk", 0.50),
        [station, station_lights, train, traveller], camera, lights,
    )


def _scene_05():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    station_lights = _imported("station_lights", f"{ASSETS}/station_lights.glb", position=(0.0, 0.0, 0.0))
    train = _imported(
        "train", f"{ASSETS}/futuristic_train.glb",
        position=[0.0, 0.0, 0.0], animation="Opening", preserve=True,
    )
    traveller = _imported(
        "traveller", f"{ASSETS}/traveller.glb",
        position=list(TRAVELLER_START),
        rotation=[0.0, 0.0, 35.4],
        animation="Walk", preserve=True,
    )
    traveller["animation"] = [
        _linear("location", list(TRAVELLER_START), list(DOOR_APPROACH)),
        _keyed("rotation", [(0.0, [0.0, 0.0, 35.4]), (4.0, [0.0, 0.0, 35.4])]),
    ]
    camera = _camera(
        [6.4, -5.4, 1.55],
        _point_target([DOOR_X, DOOR_Y, 1.7]),
        45.0,
    )
    lights = [
        _sun(0.28, "#8fa8cd", [-85.0, 0.0, 0.0]),
        _area("night_cool_fill", [18.0, -12.0, 12.0], [50.0, 0.0, 0.0], "#3c5278", 320.0, 18.0),
        _point("door_spill", [1.82, 0.0, 2.05], "#ffb46a", 800.0, 0.5, shadow=False),
        *_station_light_rig(True),
    ]
    return _base_scene(
        "scene_05", SCENES[4]["title"], SCENES[4]["description"], _world("sky_night", 0.42),
        [station, station_lights, train, traveller], camera, lights,
    )


def _scene_06():
    station = _imported("station", f"{ASSETS}/desert_station.glb", position=(0.0, 0.0, 0.0))
    station_lights = _imported("station_lights", f"{ASSETS}/station_lights.glb", position=(0.0, 0.0, 0.0))
    train = _imported(
        "train", f"{ASSETS}/futuristic_train.glb",
        position=[0.0, 0.0, 0.0], animation="Closing", preserve=True,
    )
    traveller = _imported(
        "traveller", f"{ASSETS}/traveller.glb",
        position=list(DOOR_APPROACH),
        rotation=[0.0, 0.0, 80.5],
        animation="Walk", preserve=True,
    )
    traveller["animation"] = [
        _linear("location", list(DOOR_APPROACH), [1.10, 0.02, PLATFORM_Z]),
        _keyed("rotation", [(0.0, [0.0, 0.0, 80.5]), (4.0, [0.0, 0.0, 80.5])]),
    ]
    camera = _camera(
        [6.0, -2.8, 1.75],
        _point_target([DOOR_X, DOOR_Y, 1.65]),
        38.0,
        animation=[_linear("location", [6.0, -2.8, 1.75], [8.2, -3.6, 2.05], easing="ease_in_out")],
    )
    lights = [
        _sun(0.22, "#8199bf", [-85.0, 0.0, 0.0]),
        _area("night_cool_fill", [18.0, -12.0, 12.0], [50.0, 0.0, 0.0], "#3b4f73", 300.0, 18.0),
        _point("door_spill", [1.82, 0.0, 2.05], "#ffb46a", 560.0, 0.5, shadow=False),
        *_station_light_rig(True),
    ]
    return _base_scene(
        "scene_06", SCENES[5]["title"], SCENES[5]["description"], _world("sky_night", 0.40),
        [station, station_lights, train, traveller], camera, lights,
    )


SCENE_BUILDERS = {
    "scene_01": _scene_01,
    "scene_02": _scene_02,
    "scene_03": _scene_03,
    "scene_04": _scene_04,
    "scene_05": _scene_05,
    "scene_06": _scene_06,
}


def _target_at(objects, camera, t):
    target = camera.get("target", {})
    if target.get("type") == "object":
        obj = next(item for item in objects if item["id"] == target["object"])
        base = list(obj["position"])
        for track in obj.get("animation", []):
            if track.get("property") == "location":
                if "from" in track and track.get("start", 0.0) <= t <= track.get("end", SHOT_DURATION):
                    amount = (t - track.get("start", 0.0)) / (track.get("end", SHOT_DURATION) - track.get("start", 0.0))
                    base = [a + (b - a) * amount for a, b in zip(track["from"], track["to"])]
        return [a + b for a, b in zip(base, target.get("offset", [0.0, 0.0, 0.0]))]
    return [a + b for a, b in zip(target["position"], target.get("offset", [0.0, 0.0, 0.0]))]


def _camera_end(camera):
    end = list(camera["position"])
    for track in camera.get("animation", []):
        if track.get("property") == "location" and "to" in track:
            end = list(track["to"])
    return end


def _manifest():
    scene_specs = {}
    manifest_scenes = []
    for scene in SCENES:
        scene_id = scene["id"]
        payload = SCENE_BUILDERS[scene_id]()
        scene_specs[scene_id] = payload
        objects = payload["objects"]
        camera = payload["camera"]
        train = next((item for item in objects if item["id"] == "train"), None)
        traveller = next((item for item in objects if item["id"] == "traveller"), None)
        start = list(camera["position"])
        end = _camera_end(camera)
        target_start = _target_at(objects, camera, 0.0)
        target_end = _target_at(objects, camera, SHOT_DURATION)
        orientation = [round(v, 3) for v in look_at_euler_degrees(start, target_start)]
        orientation_end = [round(v, 3) for v in look_at_euler_degrees(end, target_end)]
        station_lights = any(item["id"] == "station_lights" for item in objects)
        dust = any(item["id"] == "dust" for item in objects)
        manifest_scenes.append(
            {
                "scene_id": scene_id,
                "duration_seconds": SHOT_DURATION,
                "title": scene["title"],
                "description": scene["description"],
                "source_scene": f"shots/{scene_id}.json",
                "output_video": f"{scene_id}.mp4",
                "environment": {
                    "asset": f"{ASSETS}/desert_station.glb",
                    "description": "Abandoned low-poly futuristic desert station with platform, ballast track, skeletal arches, far gate, tower, dunes and distant mesas.",
                    "station_lights_asset": f"{ASSETS}/station_lights.glb" if station_lights else None,
                    "dust_asset": f"{ASSETS}/dust_motes.glb" if dust else None,
                    "sky_image": f"{SKIES}/{payload['scene']['world']['image'].split('/')[-1]}",
                },
                "objects": {
                    "station": "stations and desert visible",
                    "train": {
                        "asset": f"{ASSETS}/futuristic_train.glb",
                        "present": train is not None,
                        "animation": train["params"].get("animation") if train else None,
                        "position_start": train["position"] if train else None,
                        "position_end": train["animation"][0]["to"] if train and train.get("animation") else None,
                        "state": "five-car, 90 m illuminated train; doors closed in scenes 3-4; opening in scene 5; closing in scene 6" if train else "not arrived yet; absent from this scene",
                    },
                    "traveller": {
                        "asset": f"{ASSETS}/traveller.glb",
                        "present": traveller is not None,
                        "animation": traveller["params"].get("animation") if traveller else None,
                        "position_start": traveller["position"] if traveller else None,
                        "position_end": traveller["animation"][0]["to"] if traveller and traveller.get("animation") else (traveller["position"] if traveller else None),
                        "state": "standing at platform position" if traveller and scene_id in ("scene_01", "scene_02", "scene_04") else (
                            "walking toward the train door" if scene_id == "scene_05" else ("walking into the train" if scene_id == "scene_06" else "not visible; train arrival is the subject")
                        ),
                    },
                },
                "character": {
                    "asset": f"{ASSETS}/traveller.glb",
                    "present": traveller is not None,
                    "clip": traveller["params"].get("animation") if traveller else None,
                    "height_m": 2.0,
                    "position_start": traveller["position"] if traveller else None,
                    "position_end": traveller["animation"][0]["to"] if traveller and traveller.get("animation") else (traveller["position"] if traveller else None),
                    "rotation_start_degrees": traveller["rotation"] if traveller else None,
                    "action": (
                        "stands, coat moving slightly in wind" if scene_id == "scene_02" else
                        "stands alone" if scene_id in ("scene_01", "scene_04") else
                        "walks toward the door" if scene_id == "scene_05" else
                        "walks through the train doorway" if scene_id == "scene_06" else
                        "no traveller in this scene"
                    ),
                },
                "camera": {
                    "position_start": start,
                    "position_end": end,
                    "target_start": target_start,
                    "target_end": target_end,
                    "focal_length_mm": camera["focal_length"],
                    "orientation_euler_degrees_at_start": orientation,
                    "orientation_euler_degrees_at_end": orientation_end,
                    "movement": (
                        "slow forward aerial push" if scene_id == "scene_01" else
                        "slow push toward the traveller from behind" if scene_id == "scene_02" else
                        "fixed, low, centred on the tracks" if scene_id == "scene_03" else
                        "parallel side-tracking camera following the slowing train" if scene_id == "scene_04" else
                        "fixed platform-level medium shot" if scene_id == "scene_05" else
                        "slow pull backward from the train doorway"
                    ),
                },
                "lighting": {
                    "sky_image": payload["scene"]["world"]["image"],
                    "world_strength": payload["scene"]["world"]["strength"],
                    "sun": next((light for light in payload["lights"] if light["id"] == "sun"), None),
                    "practicals": [light for light in payload["lights"] if light["id"] not in ("sun", "sunset_fill", "silhouette_fill", "dusk_fill", "dusk_cool_fill", "night_cool_fill")],
                    "fill_lights": [light for light in payload["lights"] if light["id"] in ("sunset_fill", "silhouette_fill", "dusk_fill", "dusk_cool_fill", "night_cool_fill")],
                    "station_lights_on": station_lights,
                    "train_windows_and_interior": "warm emissive train windows and doorway interior" if train else None,
                    "summary": (
                        "golden sunset, long shadows" if scene_id in ("scene_01", "scene_02") else
                        "darkening dusk with strong headlights" if scene_id == "scene_03" else
                        "dusk, station lights, train-window reflections" if scene_id == "scene_04" else
                        "cool night exterior and warm interior spill" if scene_id == "scene_05" else
                        "night, warm interior glow as doors close"
                    ),
                },
                "start_state": {
                    "train": "Absent; platform empty except the traveller." if scene_id in ("scene_01", "scene_02") else (
                        "Train far down the tracks, doors closed." if scene_id == "scene_03" else
                        "Train centre at y=50, doors closed; traveller at platform position." if scene_id == "scene_04" else
                        "Train stopped at y=0, doors closed, traveller at platform position." if scene_id == "scene_05" else
                        "Train stopped at y=0, doors open, traveller at the doorway."
                    ),
                    "camera": {"position": start, "target": target_start},
                    "station_lights": "off" if not station_lights else "on",
                },
                "end_state": {
                    "train": "Not arrived." if scene_id in ("scene_01", "scene_02") else (
                        "Train front near the station; doors closed." if scene_id == "scene_03" else
                        "Train stopped at the platform, doors closed." if scene_id == "scene_04" else
                        "Doors fully open; traveller reaching the doorway." if scene_id == "scene_05" else
                        "Doors closed; traveller inside; empty platform."
                    ),
                    "camera": {"position": end, "target": target_end},
                    "station_lights": "off" if not station_lights else "on",
                },
                "continuity_dependencies": {
                    "previous_scene": None if scene_id == "scene_01" else f"scene_{int(scene_id[-2:]) - 1:02d}",
                    "next_scene": None if scene_id == "scene_06" else f"scene_{int(scene_id[-2:]) + 1:02d}",
                    "notes": (
                        "Same station, traveller, time of day and camera direction. Train not yet present."
                        if scene_id == "scene_01" else
                        "Traveller remains at the same platform position as scene 01."
                        if scene_id == "scene_02" else
                        "Train enters from the far gate; no traveller on the tracks."
                        if scene_id == "scene_03" else
                        "Train continues the deceleration from scene 03's end and stops at y=0 for scene 05."
                        if scene_id == "scene_04" else
                        "Doors open for the first time; traveller starts from the position held in scenes 01, 02 and 04."
                        if scene_id == "scene_05" else
                        "Traveller starts at the doorway, doors begin open and close at the end."
                    ),
                },
                "rendering_settings": {
                    "mode": "final",
                    "width": 1280,
                    "height": 720,
                    "aspect_ratio": "16:9",
                    "fps": 24,
                    "duration_seconds": SHOT_DURATION,
                    "frames": 96,
                    "profile": "reference",
                    "engine": "cycles",
                    "device": "auto",
                    "audio": False,
                    "passes": "rgb only",
                },
            }
        )
    return {
        "version": "1.0",
        "production_id": "the_last_train",
        "title": "THE LAST TRAIN — REFERENCE VIDEO PRODUCTION",
        "purpose": "Six independent 4-second 3D reference clips for an AI video-generation model.",
        "delivery": {
            "separate_clips": True,
            "concatenated_video_requested": False,
            "clips": [f"scene_{index:02d}.mp4" for index in range(1, 7)],
            "manifest": "production_manifest.json",
            "audio": False,
        },
        "render_settings": {
            "mode": "final",
            "width": 1280,
            "height": 720,
            "aspect_ratio": "16:9",
            "fps": 24,
            "duration_seconds": SHOT_DURATION,
            "frames_per_scene": 96,
            "profile": "reference",
            "engine": "cycles",
            "device": "auto",
            "audio": False,
            "passes": "rgb only",
        },
        "shared_assets": {
            "station": f"{ASSETS}/desert_station.glb",
            "station_lights": f"{ASSETS}/station_lights.glb",
            "train": f"{ASSETS}/futuristic_train.glb",
            "traveller": f"{ASSETS}/traveller.glb",
            "dust": f"{ASSETS}/dust_motes.glb",
            "skies": [f"{SKIES}/sky_sunset.png", f"{SKIES}/sky_dusk.png", f"{SKIES}/sky_night.png"],
        },
        "scenes": manifest_scenes,
    }


def main():
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    for scene in SCENES:
        scene_id = scene["id"]
        payload = SCENE_BUILDERS[scene_id]()
        _write(SHOTS_DIR / f"{scene_id}.json", payload)
    production = {
        "version": "1.0",
        "metadata": {
            "title": "THE LAST TRAIN — REFERENCE VIDEO PRODUCTION",
            "description": "Six independent 4-second reference scenes for a lone traveller, an abandoned desert station and an illuminated futuristic train.",
            "style": "low-poly cinematic science-fiction previsualisation",
        },
        "shots": [
            {"id": scene["id"], "title": scene["title"], "description": scene["description"], "scene": f"shots/{scene['id']}.json"}
            for scene in SCENES
        ],
    }
    _write(OUT_DIR / "production.json", production)
    _write(OUT_DIR / "production_manifest.json", _manifest())
    print("WROTE", OUT_DIR)


if __name__ == "__main__":
    main()
