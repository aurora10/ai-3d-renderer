"""Build the low-poly traveller with object-level Stand, Wind and Walk clips."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.build_last_train_station import Acc, _mat  # noqa: E402

OUT = PROJECT_ROOT / "assets" / "models" / "the_last_train" / "traveller.glb"
FPS = 24
FRAMES = 97


def _materials():
    return {
        "coat": _mat("TravellerCoat", "#171a20", roughness=0.92, metallic=0.0),
        "coat_edge": _mat("TravellerCoatEdge", "#252a32", roughness=0.9, metallic=0.0),
        "trousers": _mat("TravellerTrousers", "#0f1115", roughness=0.9, metallic=0.0),
        "boots": _mat("TravellerBoots", "#090a0b", roughness=0.78, metallic=0.0),
        "skin": _mat("TravellerSkin", "#7d5b47", roughness=0.78, metallic=0.0),
        "scarf": _mat("TravellerScarf", "#8a2f22", roughness=0.88, metallic=0.0),
        "hat": _mat("TravellerHat", "#121318", roughness=0.88, metallic=0.0),
    }


def _build_body(materials):
    acc = Acc(materials)
    # Long coat torso, widest at the hips.
    acc.frustum((0.0, 0.0, 0.78), 0.36, 0.31, 0.80, 8, "coat")
    acc.frustum((0.0, 0.0, 1.54), 0.25, 0.22, 0.09, 8, "coat_edge")
    # Neck and head.
    acc.frustum((0.0, 0.0, 1.60), 0.085, 0.075, 0.09, 8, "skin")
    acc.ellipsoid((0.0, 0.02, 1.73), (0.13, 0.145, 0.16), "skin", segments=14, rings=8)
    # Scarf wrap and one hanging end.
    acc.frustum((0.0, 0.0, 1.53), 0.19, 0.18, 0.10, 10, "scarf")
    acc.box((0.13, 0.13, 1.35), (0.05, 0.045, 0.18), "scarf")
    acc.box((0.16, 0.16, 1.13), (0.04, 0.04, 0.18), "scarf")
    # Hat.
    acc.frustum((0.0, 0.01, 1.83), 0.27, 0.26, 0.035, 14, "hat")
    acc.frustum((0.0, 0.01, 1.86), 0.145, 0.115, 0.17, 10, "hat")
    # Coat lapels / front seam panel.
    acc.box((0.0, 0.326, 1.20), (0.055, 0.022, 0.38), "coat_edge")
    acc.box((0.0, 0.30, 1.39), (0.16, 0.018, 0.055), "coat_edge")
    obj = acc.build("Body")
    return obj


def _build_arm(materials, name):
    acc = Acc(materials)
    # Local origin is the shoulder. Geometry hangs downward.
    acc.frustum((0.0, 0.0, -0.66), 0.082, 0.105, 0.66, 7, "coat")
    acc.frustum((0.0, 0.0, -0.73), 0.035, 0.05, 0.08, 7, "skin")
    obj = acc.build(name)
    return obj


def _build_leg(materials, name):
    acc = Acc(materials)
    # Local origin is the hip. Geometry hangs downward.
    acc.frustum((0.0, 0.0, -0.82), 0.095, 0.11, 0.82, 7, "trousers")
    acc.box((0.0, 0.045, -0.86), (0.105, 0.17, 0.07), "boots")
    obj = acc.build(name)
    return obj


def _build_coat_tails(materials):
    acc = Acc(materials)
    # Two coat tails swing from the waist. Local origin is the waist.
    for x in (-0.17, 0.17):
        acc.frustum((x, 0.12, -0.55), 0.145, 0.17, 0.56, 6, "coat")
        acc.box((x, 0.255, -0.54), (0.03, 0.012, 0.25), "coat_edge")
    obj = acc.build("CoatTails")
    return obj


def _set_recording(obj, action):
    obj.animation_data_create()
    obj.animation_data.action = action
    obj.rotation_mode = "XYZ"


def _key_rotation(obj, action, keys):
    _set_recording(obj, action)
    for frame, angle in keys:
        obj.rotation_euler = (math.radians(angle), 0.0, 0.0)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    obj.animation_data.action = None


def _key_location(obj, action, keys):
    _set_recording(obj, action)
    for frame, z in keys:
        obj.location.z = z
        obj.keyframe_insert(data_path="location", frame=frame)
    obj.animation_data.action = None


def _add_track(obj, name, action):
    track = obj.animation_data.nla_tracks.new()
    track.name = name
    strip = track.strips.new(name, 1, action)
    strip.action_frame_start = 1
    strip.action_frame_end = FRAMES
    strip.frame_start = 1
    strip.frame_end = FRAMES
    track.mute = False


def _clip(obj, name, tracker, rotations=None, locations=None):
    action = bpy.data.actions.new(f"{name}_{obj.name}")
    action.use_fake_user = True
    if rotations is not None:
        _key_rotation(obj, action, rotations)
    if locations is not None:
        _key_location(obj, action, locations)
    _add_track(obj, name, action)


def _animate(parts):
    body, arm_left, arm_right, leg_left, leg_right, coat = parts
    # Frame-based sine sample helpers make the clips simple and deterministic.
    def frames():
        return list(range(1, FRAMES + 1))

    def t(frame):
        return (frame - 1) / FPS

    # Stand: minimal sway, coat tails move slightly.
    stand = frames()
    _clip(body, "Stand", None, locations=[(f, 0.006 * math.sin(2.0 * math.pi * 0.35 * t(f))) for f in stand])
    _clip(arm_left, "Stand", None, rotations=[(f, 1.5 * math.sin(2.0 * math.pi * 0.35 * t(f))) for f in stand])
    _clip(arm_right, "Stand", None, rotations=[(f, -1.5 * math.sin(2.0 * math.pi * 0.35 * t(f))) for f in stand])
    _clip(leg_left, "Stand", None, rotations=[(f, 0.0) for f in stand])
    _clip(leg_right, "Stand", None, rotations=[(f, 0.0) for f in stand])
    _clip(coat, "Stand", None, rotations=[(f, 2.5 * math.sin(2.0 * math.pi * 0.35 * t(f) + 0.6)) for f in stand])
    # Wind: stronger coat movement for the character introduction.
    wind = frames()
    _clip(body, "Wind", None, locations=[(f, 0.004 * math.sin(2.0 * math.pi * 0.4 * t(f))) for f in wind])
    _clip(arm_left, "Wind", None, rotations=[(f, 2.0 * math.sin(2.0 * math.pi * 0.4 * t(f))) for f in wind])
    _clip(arm_right, "Wind", None, rotations=[(f, -2.0 * math.sin(2.0 * math.pi * 0.4 * t(f))) for f in wind])
    _clip(leg_left, "Wind", None, rotations=[(f, 0.0) for f in wind])
    _clip(leg_right, "Wind", None, rotations=[(f, 0.0) for f in wind])
    _clip(coat, "Wind", None, rotations=[(f, 5.0 + 5.5 * math.sin(2.0 * math.pi * 0.5 * t(f) + 0.4)) for f in wind])
    # Walk: a slow readable stride, body bob and counter-swinging arms.
    walk = frames()
    _clip(body, "Walk", None, locations=[(f, -0.014 * abs(math.sin(2.0 * math.pi * 2.0 * t(f)))) for f in walk])
    _clip(leg_left, "Walk", None, rotations=[(f, 27.0 * math.sin(2.0 * math.pi * 2.0 * t(f))) for f in walk])
    _clip(leg_right, "Walk", None, rotations=[(f, -27.0 * math.sin(2.0 * math.pi * 2.0 * t(f))) for f in walk])
    _clip(arm_left, "Walk", None, rotations=[(f, -16.0 * math.sin(2.0 * math.pi * 2.0 * t(f))) for f in walk])
    _clip(arm_right, "Walk", None, rotations=[(f, 16.0 * math.sin(2.0 * math.pi * 2.0 * t(f))) for f in walk])
    _clip(coat, "Walk", None, rotations=[(f, 4.0 + 4.0 * math.sin(4.0 * math.pi * 2.0 * t(f) + 0.3)) for f in walk])


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    materials = _materials()
    root = bpy.data.objects.new("Traveller", None)
    bpy.context.scene.collection.objects.link(root)
    body = _build_body(materials)
    arm_left = _build_arm(materials, "ArmLeft")
    arm_right = _build_arm(materials, "ArmRight")
    leg_left = _build_leg(materials, "LegLeft")
    leg_right = _build_leg(materials, "LegRight")
    coat = _build_coat_tails(materials)
    body.parent = root
    body.location = (0.0, 0.0, 0.0)
    arm_left.parent = root
    arm_left.location = (-0.35, 0.0, 1.42)
    arm_right.parent = root
    arm_right.location = (0.35, 0.0, 1.42)
    leg_left.parent = root
    leg_left.location = (-0.14, 0.0, 0.9)
    leg_right.parent = root
    leg_right.location = (0.14, 0.0, 0.9)
    coat.parent = root
    coat.location = (0.0, 0.12, 1.02)
    _animate((body, arm_left, arm_right, leg_left, leg_right, coat))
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
    print("TRAVELLER_DONE", OUT, len(body.data.vertices), len(bpy.data.actions))


if __name__ == "__main__":
    main()
