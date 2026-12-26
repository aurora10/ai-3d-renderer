"""Schema constants and small helpers for scene descriptions.

This module is pure Python: it can be imported by the external orchestrator
and by Blender's embedded Python.  No scene content is ever executed as code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"


class SceneDocument(dict):
    """A scene dictionary that remembers the JSON file it came from.

    Keeping the source path outside the JSON data means validation stays
    strictly schema-based while relative imported-model paths can still be
    resolved by the public ``load_scene`` / ``create_render_job`` interface.
    """

    def __init__(self, data: dict[str, Any] | None = None, path: str | Path | None = None):
        super().__init__(data or {})
        self.path = Path(path).expanduser().resolve() if path is not None else None

OBJECT_TYPES = (
    "cube",
    "sphere",
    "cylinder",
    "plane",
    "cone",
    "torus",
    "custom_mesh",
    "imported_model",
)

OBJECT_TYPE_ALIASES = {
    "mesh": "custom_mesh",
    "model": "imported_model",
}

CAMERA_TYPES = ("perspective", "orthographic")
LIGHT_TYPES = ("sun", "point", "area", "spot")

EASINGS = (
    "linear",
    "ease_in",
    "ease_out",
    "ease_in_out",
    "step",
)

OBJECT_ANIMATION_PROPERTIES = ("location", "rotation", "scale", "visibility")
CAMERA_ANIMATION_PROPERTIES = (
    "location",
    "rotation",
    "dolly",
    "focal_length",
    "ortho_scale",
)

OBJECT_FIELDS = {
    "id",
    "type",
    "params",
    "position",
    "rotation",
    "scale",
    "material",
    "visible",
    "shading",
    "animation",
}

CAMERA_FIELDS = {
    "id",
    "type",
    "position",
    "rotation",
    "focal_length",
    "ortho_scale",
    "clip_start",
    "clip_end",
    "sensor_width_mm",
    "target",
    "animation",
}

LIGHT_FIELDS = {
    "id",
    "type",
    "position",
    "rotation",
    "color",
    "energy",
    "radius",
    "size",
    "spot_size",
    "spot_blend",
    "shadow",
}

MATERIAL_FIELDS = {
    "base_color",
    "roughness",
    "metallic",
    "emission_color",
    "emission_strength",
    "alpha",
    "textures",
    "texture_scale",
    "transmission",
    "ior",
    "normal_strength",
}

MATERIAL_TEXTURE_FIELDS = {
    "base_color",
    "normal",
    "roughness",
    "metallic",
    "emission",
    "alpha",
}

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".exr", ".hdr", ".tif", ".tiff", ".webp", ".bmp")

WORLD_FIELDS = {"color", "strength", "image", "rotation"}

TRACK_FIELDS = {
    "property",
    "from",
    "to",
    "start",
    "end",
    "keyframes",
    "easing",
    "interpolation",
}
KEYFRAME_FIELDS = {"time", "value"}

SCENE_FIELDS = {
    "name",
    "description",
    "duration",
    "fps",
    "resolution",
    "render_profile",
    "engine",
    "world",
    "units",
    "coordinate_system",
}

TOP_LEVEL_FIELDS = {
    "version",
    "metadata",
    "scene",
    "objects",
    "materials",
    "camera",
    "lights",
    "passes",
}

PASS_FIELDS = {"rgb", "depth", "normals", "masks", "edges"}

# Per-type parameter keys and defaults.  Omitted values are filled by the
# validator so the Blender builder sees one canonical shape.
PRIMITIVE_PARAMS = {
    "cube": {"size": 1.0},
    "sphere": {"radius": 0.5, "segments": 32, "rings": 16},
    "cylinder": {"radius": 0.5, "depth": 1.0, "vertices": 32},
    "plane": {"size": 10.0},
    "cone": {"radius1": 0.5, "radius2": 0.0, "depth": 1.0, "vertices": 32},
    "torus": {
        "major_radius": 1.0,
        "minor_radius": 0.25,
        "major_segments": 48,
        "minor_segments": 12,
    },
    "custom_mesh": {},
    "imported_model": {},
}

IMPORTABLE_EXTENSIONS = (".obj", ".fbx", ".glb", ".gltf", ".stl", ".ply")
IMPORTED_MODEL_PARAMS = {"path", "preserve_hierarchy", "animation", "loop"}

DEFAULT_WORLD = {"color": "#202633", "strength": 0.35}
DEFAULT_UNITS = {"system": "metric", "scale_length": 1.0}
DEFAULT_COORDINATE_SYSTEM = "right_handed_z_up"
DEFAULT_PASSES = {
    "rgb": True,
    "depth": True,
    "normals": True,
    "masks": True,
    "edges": True,
}

DEFAULT_MATERIAL = {
    "base_color": "#b8bcc4",
    "roughness": 0.65,
    "metallic": 0.0,
    "emission_color": "#000000",
    "emission_strength": 0.0,
    "alpha": 1.0,
    "textures": {},
    "texture_scale": [1.0, 1.0],
    "transmission": 0.0,
    "ior": 1.45,
    "normal_strength": 1.0,
}

DEFAULT_LIGHT_ENERGY = {
    "sun": 3.0,
    "point": 250.0,
    "area": 250.0,
    "spot": 500.0,
}

ID_PATTERN = r"^[A-Za-z_][A-Za-z0-9_.-]*$"
