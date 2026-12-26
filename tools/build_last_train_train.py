"""Build the low-poly futuristic train and its sliding door animation clips."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.build_last_train_station import Acc, _mat  # noqa: E402
from tools.last_train_layout import (  # noqa: E402
    DOOR_BOTTOM_Z,
    DOOR_HALF_WIDTH,
    DOOR_TOP_Z,
    DOOR_X,
    DOOR_Y,
    TRAIN_CARS,
    TRAIN_CAR_LENGTH,
    TRAIN_FRONT_Y,
    TRAIN_HALF_WIDTH,
    TRAIN_REAR_Y,
)

OUT = PROJECT_ROOT / "assets" / "models" / "the_last_train" / "futuristic_train.glb"
FPS = 24
FRAMES = 97


def _materials():
    return {
        "body": _mat("TrainBody", "#1b2229", roughness=0.38, metallic=0.62),
        "body_alt": _mat("TrainBodyPanel", "#28313a", roughness=0.45, metallic=0.5),
        "trim": _mat("TrainTrim", "#8e9aa0", roughness=0.35, metallic=0.7),
        "teal": _mat("TrainTeal", "#2d8a8a", roughness=0.45, metallic=0.3),
        "amber": _mat("TrainAmber", "#b46c2e", roughness=0.55, metallic=0.25),
        "window": _mat("TrainWindowWarm", "#442f20", roughness=0.15, metallic=0.0, emission="#ffd39a", strength=4.2),
        "window_cool": _mat("TrainWindowCool", "#2e3944", roughness=0.15, metallic=0.0, emission="#b6dcff", strength=2.8),
        "interior": _mat("TrainInterior", "#3c2a1d", roughness=0.25, metallic=0.0, emission="#ffbc74", strength=9.0),
        "headlight": _mat("TrainHeadlight", "#fff6e2", roughness=0.15, metallic=0.0, emission="#fff2d0", strength=18.0),
        "undercarriage": _mat("TrainUndercarriage", "#0d1013", roughness=0.8, metallic=0.1),
        "door": _mat("TrainDoor", "#202830", roughness=0.36, metallic=0.55),
        "door_window": _mat("TrainDoorWindow", "#3f2a1d", roughness=0.2, emission="#ffd08a", strength=3.5),
        "glow_trim": _mat("TrainGlowTrim", "#fff0d2", roughness=0.3, emission="#ffd996", strength=6.0),
    }


def _window(acc, side, y, z=2.85, width=1.55, height=0.86, material="window"):
    acc.box((side * (TRAIN_HALF_WIDTH + 0.012), y, z), (0.012, width / 2.0, height / 2.0), material)
    # thin trim above and below the window
    acc.box((side * (TRAIN_HALF_WIDTH + 0.018), y, z - height / 2.0 - 0.07), (0.020, width / 2.0 + 0.08, 0.035), "trim")
    acc.box((side * (TRAIN_HALF_WIDTH + 0.018), y, z + height / 2.0 + 0.07), (0.020, width / 2.0 + 0.08, 0.035), "trim")


def _build_body(materials):
    acc = Acc(materials)
    # Body cars.
    centers = [(-36.0, True), (-18.0, False), (0.0, False), (18.0, False), (36.0, False)]
    for center, is_front in centers:
        if is_front:
            y_start, y_end = -41.0, center + 8.75
            body_center = (y_start + y_end) / 2.0
            body_half_y = (y_end - y_start) / 2.0
        else:
            body_center = center
            body_half_y = 8.75
        low = 0.45
        high = 3.95
        acc.box((0.0, body_center, (low + high) / 2.0), (TRAIN_HALF_WIDTH, body_half_y, (high - low) / 2.0), "body" if not is_front else "body_alt")
        # Roof cap.
        acc.box((0.0, body_center, high + 0.10), (1.30, body_half_y - 0.25, 0.12), "body")
        # Long teal and amber livery lines.
        acc.box((TRAIN_HALF_WIDTH + 0.008, body_center, 1.65), (0.015, body_half_y - 0.3, 0.055), "teal")
        acc.box((-TRAIN_HALF_WIDTH - 0.008, body_center, 1.65), (0.015, body_half_y - 0.3, 0.055), "teal")
        acc.box((TRAIN_HALF_WIDTH + 0.008, body_center, 0.92), (0.015, body_half_y - 0.3, 0.04), "amber")
        acc.box((-TRAIN_HALF_WIDTH - 0.008, body_center, 0.92), (0.015, body_half_y - 0.3, 0.04), "amber")
        # Roof spine and periodic fins.
        if not is_front:
            acc.box((0.0, center, high + 0.25), (0.22, body_half_y - 0.6, 0.09), "trim")
        for offset in (-6.0, 0.0, 6.0):
            y = center + offset
            if not is_front or y > -39.0:
                acc.box((0.0, y, high + 0.42), (0.075, 0.09, 0.35), "trim")
        # Undercarriage and bogie boxes.
        acc.box((0.0, center, 0.32), (1.18, body_half_y - 0.4, 0.24), "undercarriage")
        for offset in (-5.8, 5.8):
            acc.box((0.0, center + offset, 0.20), (0.95, 1.25, 0.16), "undercarriage")
        # Windows on both sides.
        window_offsets = [-5.9, -2.95, 0.0, 2.95, 5.9]
        for side in (-1, 1):
            for offset in window_offsets:
                y = center + offset
                if center == 0.0 and side == 1 and abs(y - DOOR_Y) < 2.0:
                    continue
                if is_front and y < -39.6:
                    continue
                material = "window_cool" if (center in (-18.0, 36.0) and offset == 0.0) else "window"
                _window(acc, side, y, material=material)
        # Vertical side mullions.
        for offset in (-7.4, -4.45, -1.47, 1.47, 4.45, 7.4):
            y = center + offset
            if center == 0.0 and abs(y - DOOR_Y) < 2.2:
                continue
            for side in (-1, 1):
                acc.box((side * (TRAIN_HALF_WIDTH + 0.017), y, 2.15), (0.018, 0.045, 1.55), "body")
        # Inter-car dark bellows.
        if center < 36.0 and not is_front:
            acc.box((0.0, center + 9.08, 2.2), (1.15, 0.22, 1.55), "undercarriage")
    # Front nose.
    acc.box((0.0, -41.0, 2.2), (1.52, 0.22, 1.75), "body_alt")
    # Tapered nose from y=-45 to y=-41.
    front = [
        (-0.95, TRAIN_FRONT_Y, 0.95),
        (0.95, TRAIN_FRONT_Y, 0.95),
        (0.95, TRAIN_FRONT_Y, 3.15),
        (-0.95, TRAIN_FRONT_Y, 3.15),
        (-1.5, -41.0, 0.45),
        (1.5, -41.0, 0.45),
        (1.5, -41.0, 3.95),
        (-1.5, -41.0, 3.95),
    ]
    acc.add(
        front,
        [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)],
        "body_alt",
    )
    # Headlight panel at the nose face.
    for x in (-0.56, 0.56):
        acc.box((x, TRAIN_FRONT_Y - 0.018, 2.35), (0.21, 0.022, 0.14), "headlight")
        acc.box((x, TRAIN_FRONT_Y - 0.035, 2.35), (0.28, 0.025, 0.20), "trim")
    acc.box((0.0, TRAIN_FRONT_Y - 0.045, 1.45), (0.55, 0.03, 0.045), "glow_trim")
    acc.box((0.0, TRAIN_FRONT_Y - 0.03, 2.85), (0.55, 0.03, 0.24), "window_cool")
    # A sloped central nose ridge.
    acc.box((0.0, -43.2, 3.85), (0.20, 1.6, 0.07), "trim")
    # Door frame and warm interior plane (door itself is separate).
    acc.box((DOOR_X, DOOR_Y, (DOOR_BOTTOM_Z + DOOR_TOP_Z) / 2.0), (0.025, DOOR_HALF_WIDTH + 0.14, (DOOR_TOP_Z - DOOR_BOTTOM_Z) / 2.0), "interior")
    # Frame strips around the doorway.
    for y in (-DOOR_HALF_WIDTH - 0.08, DOOR_HALF_WIDTH + 0.08):
        acc.box((DOOR_X + 0.045, y, (DOOR_BOTTOM_Z + DOOR_TOP_Z) / 2.0), (0.05, 0.06, (DOOR_TOP_Z - DOOR_BOTTOM_Z) / 2.0), "trim")
    acc.box((DOOR_X + 0.045, 0.0, DOOR_TOP_Z + 0.08), (0.05, DOOR_HALF_WIDTH + 0.14, 0.07), "trim")
    acc.box((DOOR_X + 0.045, 0.0, DOOR_BOTTOM_Z - 0.05), (0.05, DOOR_HALF_WIDTH + 0.14, 0.055), "trim")
    obj = acc.build("TrainBody")
    return obj


def _build_door(materials, side, name):
    acc = Acc(materials)
    center_y = side * (DOOR_HALF_WIDTH / 2.0 + 0.008)
    midpoint_z = (DOOR_BOTTOM_Z + DOOR_TOP_Z) / 2.0
    height_half = (DOOR_TOP_Z - DOOR_BOTTOM_Z) / 2.0
    # Door leaf, slightly angled edges are kept simple.
    acc.box((DOOR_X + 0.075, center_y, midpoint_z), (0.045, DOOR_HALF_WIDTH / 2.0 - 0.015, height_half), "door")
    # A tall window and lower light strip.
    acc.box((DOOR_X + 0.125, center_y, midpoint_z + 0.35), (0.012, DOOR_HALF_WIDTH * 0.30, height_half * 0.48), "door_window")
    acc.box((DOOR_X + 0.126, center_y, midpoint_z - 0.62), (0.012, DOOR_HALF_WIDTH * 0.35, 0.035), "glow_trim")
    # Vertical edge trim.
    for edge in (-1, 1):
        acc.box((DOOR_X + 0.12, center_y + edge * (DOOR_HALF_WIDTH / 2.0 - 0.05), midpoint_z), (0.012, 0.035, height_half - 0.03), "trim")
    obj = acc.build(name)
    return obj


def _action(obj, name, keys):
    action = bpy.data.actions.new(f"{name}_{obj.name}")
    action.use_fake_user = True
    obj.animation_data_create()
    obj.animation_data.action = action
    obj.rotation_mode = "XYZ"
    for frame, offset in keys:
        obj.location = (0.0, offset, 0.0)
        obj.keyframe_insert(data_path="location", frame=frame)
    obj.animation_data.action = None
    return action


def _tracks(obj, actions):
    for name, action in actions.items():
        track = obj.animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 1, action)
        strip.action_frame_start = 1
        strip.action_frame_end = FRAMES
        strip.frame_start = 1
        strip.frame_end = FRAMES
        track.mute = False


def _animate_doors(left, right):
    open_offset = DOOR_HALF_WIDTH + 0.02
    closed = [(1, 0.0), (FRAMES, 0.0)]
    opened = [(1, -(open_offset)), (FRAMES, -(open_offset))]
    opening = [(1, 0.0), (49, -(open_offset)), (FRAMES, -(open_offset))]
    closing = [(1, -(open_offset)), (49, -(open_offset)), (85, 0.0), (FRAMES, 0.0)]
    for obj, sign in ((left, -1.0), (right, 1.0)):
        actions = {
            "Closed": _action(obj, "Closed", [(1, 0.0), (25, 0.0005), (49, 0.0), (73, -0.0003), (FRAMES, 0.0)]),
            "Open": _action(obj, "Open", [(1, sign * open_offset), (49, sign * open_offset + 0.0002), (FRAMES, sign * open_offset)]),
            "Opening": _action(obj, "Opening", [(1, 0.0), (49, sign * open_offset), (FRAMES, sign * open_offset)]),
            "Closing": _action(obj, "Closing", [(1, sign * open_offset), (49, sign * open_offset), (85, 0.0), (FRAMES, 0.0)]),
        }
        _tracks(obj, actions)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    materials = _materials()
    root = bpy.data.objects.new("Train", None)
    bpy.context.scene.collection.objects.link(root)
    body = _build_body(materials)
    body.parent = root
    left = _build_door(materials, -1, "DoorLeft")
    right = _build_door(materials, 1, "DoorRight")
    left.parent = root
    right.parent = root
    _animate_doors(left, right)
    # Select the whole train hierarchy for export.
    bpy.ops.object.select_all(action="DESELECT")
    stack = [root]
    while stack:
        obj = stack.pop()
        obj.select_set(True)
        stack.extend(obj.children)
    bpy.context.view_layer.objects.active = root
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT),
        export_format="GLB",
        use_selection=True,
        export_animations=True,
        export_animation_mode="NLA_TRACKS",
        export_nla_strips=True,
        export_anim_slide_to_zero=True,
        export_force_sampling=True,
        export_optimize_animation_size=False,
        export_apply=False,
    )
    print("TRAIN_DONE", OUT, len(body.data.vertices), len(body.data.polygons), len(bpy.data.actions))


if __name__ == "__main__":
    main()
