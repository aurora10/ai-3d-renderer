"""Create the Blender camera from a validated camera description."""

from __future__ import annotations

import math
from typing import Any

import bpy

from scene_engine.animation import bake_camera_animation


def create_camera(scene: dict[str, Any]) -> tuple[Any, Any]:
    camera_spec = scene["camera"]
    camera_data = bpy.data.cameras.new(f"{camera_spec['id']}_data")
    camera_object = bpy.data.objects.new(camera_spec["id"], camera_data)
    bpy.context.scene.collection.objects.link(camera_object)
    camera_object.rotation_mode = "XYZ"
    camera_data.type = "ORTHO" if camera_spec["type"] == "orthographic" else "PERSP"
    camera_data.lens = float(camera_spec.get("focal_length", 35.0))
    camera_data.ortho_scale = float(camera_spec.get("ortho_scale", 10.0))
    camera_data.sensor_width = float(camera_spec.get("sensor_width_mm", 36.0))
    camera_data.clip_start = float(camera_spec.get("clip_start", 0.1))
    camera_data.clip_end = float(camera_spec.get("clip_end", 100.0))
    camera_data.dof.use_dof = False
    camera_object.location = [float(value) for value in camera_spec.get("position", [0.0, -6.0, 2.0])]
    camera_object.rotation_euler = [
        math.radians(float(value)) for value in camera_spec.get("rotation", [70.0, 0.0, 0.0])
    ]
    bpy.context.scene.camera = camera_object
    return camera_object, camera_data


def bake_camera(
    camera_object: Any,
    camera_data: Any,
    scene: dict[str, Any],
    objects_by_id: dict[str, dict[str, Any]],
    fps: int,
    frame_end: int,
) -> list[dict[str, Any]]:
    return bake_camera_animation(
        camera_object,
        camera_data,
        scene["camera"],
        objects_by_id,
        fps,
        frame_end,
    )
