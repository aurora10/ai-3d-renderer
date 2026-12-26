"""World background and simple lights."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import bpy

from scene_engine.materials import _color_space, _resolve_image_path, color_to_linear


def build_world(scene: dict[str, Any], *, base_dir: str | Path | None = None) -> Any:
    world_spec = scene.get("scene", {}).get("world", {"color": "#202633", "strength": 0.35})
    world = bpy.data.worlds.new("ai3d_world")
    bpy.context.scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    background = nodes.get("Background")
    if background is not None:
        background.inputs["Strength"].default_value = float(world_spec.get("strength", 0.35))
        image_value = world_spec.get("image")
        if image_value:
            image_path = _resolve_image_path(str(image_value), base_dir)
            image = bpy.data.images.load(str(image_path), check_existing=False)
            image.colorspace_settings.name = _color_space(image_path, color_data=True)
            environment = nodes.new("ShaderNodeTexEnvironment")
            environment.name = "Environment Texture"
            environment.label = "Environment Texture"
            environment.location = (-500, 300)
            environment.image = image
            texcoord = nodes.new("ShaderNodeTexCoord")
            texcoord.name = "Environment Coordinates"
            texcoord.location = (-950, 300)
            mapping = nodes.new("ShaderNodeMapping")
            mapping.name = "Environment Rotation"
            mapping.location = (-750, 300)
            mapping.inputs["Rotation"].default_value = (
                0.0,
                0.0,
                math.radians(float(world_spec.get("rotation", 0.0))),
            )
            links.new(texcoord.outputs["Generated"], mapping.inputs["Vector"])
            links.new(mapping.outputs["Vector"], environment.inputs["Vector"])
            links.new(environment.outputs["Color"], background.inputs["Color"])
        else:
            rgba = color_to_linear(world_spec.get("color", "#202633"))
            background.inputs["Color"].default_value = rgba
    return world


def _add_light(spec: dict[str, Any]) -> Any:
    light_type = spec["type"]
    data_type = {
        "sun": "SUN",
        "point": "POINT",
        "area": "AREA",
        "spot": "SPOT",
    }[light_type]
    data = bpy.data.lights.new(spec["id"], data_type)
    obj = bpy.data.objects.new(spec["id"], data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = [float(value) for value in spec.get("position", [0.0, 0.0, 5.0])]
    obj.rotation_euler = [math.radians(float(value)) for value in spec.get("rotation", [0.0, 0.0, 0.0])]
    rgba = color_to_linear(spec.get("color", "#ffffff"))
    data.color = rgba[:3]
    data.energy = float(spec.get("energy", 1.0))
    data.use_shadow = bool(spec.get("shadow", True))
    radius = float(spec.get("radius", 0.15))
    if light_type == "point":
        data.shadow_soft_size = radius
    elif light_type == "area":
        data.shape = "SQUARE"
        data.size = float(spec.get("size", 2.0))
    elif light_type == "spot":
        data.spot_size = math.radians(float(spec.get("spot_size", 45.0)))
        data.spot_blend = float(spec.get("spot_blend", 0.2))
        data.shadow_soft_size = radius
    elif light_type == "sun":
        data.angle = math.radians(0.526)
    return obj


def build_lights(scene: dict[str, Any]) -> list[Any]:
    """Create described lights, or one default sun when none are supplied."""
    specs = scene.get("lights", [])
    if not specs:
        specs = [
            {
                "id": "default_sun",
                "type": "sun",
                "position": [0.0, 0.0, 6.0],
                "rotation": [50.0, 0.0, 30.0],
                "color": "#ffffff",
                "energy": 2.5,
                "shadow": True,
            }
        ]
    return [_add_light(spec) for spec in specs]
