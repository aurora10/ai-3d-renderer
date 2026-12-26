"""Build the reusable two-bone rigged robot with Blender 3.6.

The renderer never runs this file. It is an offline generator for the small
example character in assets/models/rigged_robot.glb.
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT = PROJECT_ROOT / "assets" / "models" / "rigged_robot.glb"


def _key_quaternion(bone, angle: float) -> None:
    bone.rotation_mode = "QUATERNION"
    bone.rotation_quaternion = (
        math.cos(math.radians(angle) / 2.0),
        0.0,
        math.sin(math.radians(angle) / 2.0),
        0.0,
    )


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    armature = bpy.context.object
    armature.name = "RiggedRobotRig"
    armature.data.name = "RiggedRobotRigData"
    bones = armature.data.edit_bones
    root = bones[0]
    root.name = "root"
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)
    upper = bones.new("upper")
    upper.head = (0.0, 0.0, 1.0)
    upper.tail = (0.0, 0.0, 2.0)
    upper.parent = root
    upper.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=8, radius=0.28, depth=2.0, location=(0.0, 0.0, 1.0)
    )
    body = bpy.context.object
    body.name = "RiggedRobotBody"
    for name in ("root", "upper"):
        body.vertex_groups.new(name=name)
    for vertex in body.data.vertices:
        world_z = (body.matrix_world @ vertex.co).z
        group = "root" if world_z < 1.0 else "upper"
        body.vertex_groups[group].add([vertex.index], 1.0, "REPLACE")
    body.parent = armature
    modifier = body.modifiers.new("Armature", "ARMATURE")
    modifier.object = armature

    armature.animation_data_create()

    wave = bpy.data.actions.new("Wave")
    wave.use_fake_user = True
    armature.animation_data.action = wave
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    upper_pose = armature.pose.bones["upper"]
    for frame, angle in ((1, 0.0), (13, 45.0), (25, 0.0)):
        _key_quaternion(upper_pose, angle)
        upper_pose.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    bpy.ops.object.mode_set(mode="OBJECT")

    armature.animation_data.action = None
    lean = bpy.data.actions.new("Lean")
    lean.use_fake_user = True
    armature.animation_data.action = lean
    bpy.ops.object.mode_set(mode="POSE")
    root_pose = armature.pose.bones["root"]
    for frame, angle in ((1, 0.0), (13, 30.0), (25, 0.0)):
        _key_quaternion(root_pose, angle)
        root_pose.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    bpy.ops.object.mode_set(mode="OBJECT")
    armature.animation_data.action = wave

    bpy.ops.object.select_all(action="DESELECT")
    armature.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = armature
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUTPUT),
        export_format="GLB",
        use_selection=True,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_skins=True,
        export_nla_strips=False,
        export_anim_slide_to_zero=True,
    )
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
