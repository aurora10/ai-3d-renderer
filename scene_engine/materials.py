"""Simple Principled BSDF materials for the structural renderer."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import bpy

from orchestrator.config import PROJECT_ROOT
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


def _resolve_image_path(value: str, base_dir: str | Path | None) -> Path:
    relative = Path(value)
    candidates = []
    if base_dir is not None:
        candidates.append(Path(base_dir) / relative)
    candidates.append(PROJECT_ROOT / relative)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(f"Image texture not found: {value}")


def _color_space(image_path: Path, *, color_data: bool) -> str:
    if not color_data:
        return "Non-Color"
    return "Linear" if image_path.suffix.lower() in (".exr", ".hdr") else "sRGB"


def _set_input(node: Any, names: tuple[str, ...], value: Any) -> None:
    for name in names:
        target = node.inputs.get(name)
        if target is not None:
            target.default_value = value
            return


def _image_node(
    nodes: Any,
    links: Any,
    image_path: Path,
    *,
    color_data: bool,
    label: str,
    location: tuple[float, float],
) -> Any:
    node = nodes.new("ShaderNodeTexImage")
    node.label = label
    node.name = label
    node.location = location
    node.interpolation = "Linear"
    image = bpy.data.images.load(str(image_path), check_existing=False)
    image.colorspace_settings.name = _color_space(image_path, color_data=color_data)
    node.image = image
    return node


def _make_principled(
    name: str,
    definition: dict[str, Any],
    *,
    base_dir: str | Path | None = None,
) -> bpy.types.Material:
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
    transmission = float(definition.get("transmission", 0.0))
    principled.inputs["Alpha"].default_value = alpha
    _set_input(principled, ("Transmission", "Transmission Weight"), transmission)
    _set_input(principled, ("IOR",), float(definition.get("ior", 1.45)))
    material.diffuse_color = (base[0], base[1], base[2], alpha)
    material.metallic = float(definition.get("metallic", 0.0))
    material.roughness = float(definition.get("roughness", 0.65))

    textures = definition.get("textures") or {}
    texture_scale = definition.get("texture_scale") or [1.0, 1.0]
    if textures:
        texcoord = nodes.new("ShaderNodeTexCoord")
        texcoord.name = "UV Coordinates"
        texcoord.location = (-1000, 80)
        mapping = nodes.new("ShaderNodeMapping")
        mapping.name = "Texture Mapping"
        mapping.location = (-800, 80)
        mapping.inputs["Scale"].default_value = (
            float(texture_scale[0]),
            float(texture_scale[1]),
            1.0,
        )
        links.new(texcoord.outputs["UV"], mapping.inputs["Vector"])
        vector_output = mapping.outputs["Vector"]

        def image_for(channel: str, color_data: bool, location: tuple[float, float]) -> Any:
            image_path = _resolve_image_path(str(textures[channel]), base_dir)
            node = _image_node(
                nodes,
                links,
                image_path,
                color_data=color_data,
                label=f"{channel.replace('_', ' ').title()} Texture",
                location=location,
            )
            links.new(vector_output, node.inputs["Vector"])
            return node

        if "base_color" in textures:
            node = image_for("base_color", True, (-560, 360))
            links.new(node.outputs["Color"], principled.inputs["Base Color"])
        if "metallic" in textures:
            node = image_for("metallic", False, (-560, 160))
            links.new(node.outputs["Color"], principled.inputs["Metallic"])
        if "roughness" in textures:
            node = image_for("roughness", False, (-560, -40))
            links.new(node.outputs["Color"], principled.inputs["Roughness"])
        if "normal" in textures:
            node = image_for("normal", False, (-560, -240))
            normal_map = nodes.new("ShaderNodeNormalMap")
            normal_map.name = "Normal Map"
            normal_map.location = (-260, -240)
            normal_map.inputs["Strength"].default_value = float(
                definition.get("normal_strength", 1.0)
            )
            links.new(node.outputs["Color"], normal_map.inputs["Color"])
            links.new(normal_map.outputs["Normal"], principled.inputs["Normal"])
        if "emission" in textures:
            node = image_for("emission", True, (-560, -440))
            emission_input = principled.inputs.get("Emission Color")
            if emission_input is None:
                emission_input = principled.inputs["Emission"]
            links.new(node.outputs["Color"], emission_input)
        if "alpha" in textures:
            node = image_for("alpha", False, (-560, -620))
            multiply = nodes.new("ShaderNodeMath")
            multiply.name = "Alpha Multiply"
            multiply.operation = "MULTIPLY"
            multiply.location = (-260, -620)
            multiply.inputs[1].default_value = alpha
            links.new(node.outputs["Color"], multiply.inputs[0])
            links.new(multiply.outputs[0], principled.inputs["Alpha"])

    if alpha < 1.0 or "alpha" in textures or transmission > 0.0:
        material.blend_method = "BLEND"
        try:
            material.shadow_method = "HASHED"
        except AttributeError:
            pass
    return material


class MaterialLibrary:
    """Materials keyed by library name and per-object inline definitions."""

    def __init__(self, scene: dict[str, Any], *, base_dir: str | Path | None = None):
        self.scene = scene
        self.base_dir = base_dir
        self.named: dict[str, bpy.types.Material] = {}
        self.inline: dict[str, bpy.types.Material] = {}
        self.default: bpy.types.Material | None = None
        for name, definition in scene.get("materials", {}).items():
            self.named[name] = _make_principled(f"mat_{name}", definition, base_dir=base_dir)
        for object_spec in scene.get("objects", []):
            material_def = object_spec.get("material")
            if isinstance(material_def, dict):
                self.inline[object_spec["id"]] = _make_principled(
                    f"mat_inline_{object_spec['id']}", material_def, base_dir=base_dir
                )
        self.default = _make_principled("mat_default", dict(DEFAULT_MATERIAL), base_dir=base_dir)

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
