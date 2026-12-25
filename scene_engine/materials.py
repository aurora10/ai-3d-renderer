"""Simple Principled BSDF materials for the structural renderer."""

from __future__ import annotations

import re
from typing import Any

import bpy

from scene_engine.schema import DEFAULT_MATERIAL


def srgb_to_linear(channel: float) -> float:
    channel = max(0.0, min(1.0, float(channel)))
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def color_to_linear(value: Any) -> tuple[float, float, float, float]:
    """Convert a schema color (sRGB hex or 0..1 list) to Blender linear RGBA."""
    if isinstance(value, str):
        if not re.match(r"^#[0-9a-fA-F]{6}$", value):
            raise ValueError(f"Expected '#rrggbb' color, got {value!r}")
        return tuple(srgb_to_linear(int(value[i : i + 2], 16) / 255.0) for i in (1, 3, 5)) + (1.0,)  # type: ignore[return-value]
    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        rgba = [srgb_to_linear(component) for component in value[:3]]
        alpha = float(value[3]) if len(value) == 4 else 1.0
        return rgba[0], rgba[1], rgba[2], alpha
    raise ValueError(f"Expected '#rrggbb' or an RGB list, got {value!r}")


def _make_principled(name: str, definition: dict[str, Any]) -> bpy.types.Material:
    material = bpy.data.materials.new(name=name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    output.name = "Material Output"
    output.location = (320, 0)
    principled = nodes.new("ShaderNodeBsdfPrincipled")
    principled.name = "Principled BSDF"
    principled.location = (0, 0)
    links.new(principled.outputs["BSDF"], output.inputs["Surface"])

    base = color_to_linear(definition.get("base_color", DEFAULT_MATERIAL["base_color"]))
    emission = color_to_linear(definition.get("emission_color", DEFAULT_MATERIAL["emission_color"]))
    principled.inputs["Base Color"].default_value = base
    principled.inputs["Metallic"].default_value = float(definition.get("metallic", 0.0))
    principled.inputs["Roughness"].default_value = float(definition.get("roughness", 0.65))
    principled.inputs["Emission"].default_value = emission
    principled.inputs["Emission Strength"].default_value = float(definition.get("emission_strength", 0.0))
    alpha = float(definition.get("alpha", 1.0))
    principled.inputs["Alpha"].default_value = alpha
    material.diffuse_color = (base[0], base[1], base[2], alpha)
    material.metallic = float(definition.get("metallic", 0.0))
    material.roughness = float(definition.get("roughness", 0.65))
    if alpha < 1.0:
        material.blend_method = "BLEND"
        try:
            material.shadow_method = "HASHED"
        except AttributeError:
            pass
    return material


class MaterialLibrary:
    """Materials keyed by library name and per-object inline definitions."""

    def __init__(self, scene: dict[str, Any]):
        self.scene = scene
        self.named: dict[str, bpy.types.Material] = {}
        self.inline: dict[str, bpy.types.Material] = {}
        self.default: bpy.types.Material | None = None
        for name, definition in scene.get("materials", {}).items():
            self.named[name] = _make_principled(f"mat_{name}", definition)
        for object_spec in scene.get("objects", []):
            material_def = object_spec.get("material")
            if isinstance(material_def, dict):
                self.inline[object_spec["id"]] = _make_principled(
                    f"mat_inline_{object_spec['id']}", material_def
                )
        self.default = _make_principled("mat_default", dict(DEFAULT_MATERIAL))

    def for_object(self, object_spec: dict[str, Any], *, use_default: bool = True) -> bpy.types.Material | None:
        material = object_spec.get("material")
        if isinstance(material, str):
            return self.named[material]
        if isinstance(material, dict):
            return self.inline[object_spec["id"]]
        return self.default if use_default else None


def assign_material(obj: Any, material: Any | None) -> None:
    if material is None:
        return
    existing = list(obj.data.materials) if hasattr(obj, "data") and hasattr(obj.data, "materials") else []
    if existing:
        for index in range(len(obj.data.materials)):
            obj.data.materials[index] = material
    else:
        if hasattr(obj, "data") and hasattr(obj.data, "materials"):
            obj.data.materials.append(material)
