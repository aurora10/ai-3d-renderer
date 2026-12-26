"""Validation for AI-generated JSON scene descriptions.

The validator is intentionally strict about structure but liberal about
defaults.  It never evaluates expressions, imports modules, or executes any
text from the scene file.  All accepted input is plain JSON data.
"""

from __future__ import annotations

import copy
import math
import re
from pathlib import Path
from typing import Any

from scene_engine.schema import (
    CAMERA_ANIMATION_PROPERTIES,
    CAMERA_FIELDS,
    CAMERA_TYPES,
    DEFAULT_COORDINATE_SYSTEM,
    DEFAULT_MATERIAL,
    DEFAULT_PASSES,
    DEFAULT_UNITS,
    DEFAULT_WORLD,
    EASINGS,
    IMAGE_EXTENSIONS,
    IMPORTABLE_EXTENSIONS,
    IMPORTED_MODEL_PARAMS,
    KEYFRAME_FIELDS,
    LIGHT_FIELDS,
    LIGHT_TYPES,
    MATERIAL_FIELDS,
    MATERIAL_TEXTURE_FIELDS,
    OBJECT_ANIMATION_PROPERTIES,
    OBJECT_FIELDS,
    OBJECT_TYPE_ALIASES,
    OBJECT_TYPES,
    PASS_FIELDS,
    PRIMITIVE_PARAMS,
    SCENE_FIELDS,
    TOP_LEVEL_FIELDS,
    WORLD_FIELDS,
    TRACK_FIELDS,
    SceneDocument,
)
from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

MAX_OBJECTS = 500
MAX_FRAMES = 3600
MAX_DURATION_SECONDS = 3600.0
MAX_CUSTOM_VERTICES = 100_000
MAX_CUSTOM_FACES = 200_000
MAX_ANIMATION_TRACKS = 2000


class SceneValidationError(ValueError):
    """Raised when a scene description fails validation.

    ``errors`` keeps every individual message so callers (and the CLI) can
    print a compact checklist rather than only the first problem.
    """

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        message = "Scene validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        super().__init__(message)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(
    value: dict[str, Any],
    allowed: set[str],
    path: str,
    errors: list[str],
) -> None:
    for key in value:
        if key not in allowed:
            errors.append(f"{path}: unknown field '{key}'")


def _vector(
    value: Any,
    path: str,
    errors: list[str],
    *,
    positive: bool = False,
) -> bool:
    if not isinstance(value, list) or len(value) != 3:
        errors.append(f"{path}: expected a list of three numbers")
        return False
    if not all(_is_number(item) for item in value):
        errors.append(f"{path}: every component must be a finite number")
        return False
    if positive and any(item <= 0 for item in value):
        errors.append(f"{path}: every component must be greater than zero")
        return False
    return True


def _color(value: Any, path: str, errors: list[str]) -> bool:
    if isinstance(value, str):
        if not HEX_RE.match(value):
            errors.append(f"{path}: expected '#rrggbb' or a list of three values in [0, 1]")
            return False
        return True
    if isinstance(value, list) and len(value) == 3 and all(_is_number(item) for item in value):
        if any(item < 0 or item > 1 for item in value):
            errors.append(f"{path}: color channels must be between 0 and 1")
            return False
        return True
    errors.append(f"{path}: expected '#rrggbb' or a list of three values in [0, 1]")
    return False


def _image_path(
    value: Any,
    path: str,
    errors: list[str],
    *,
    base_dir: Path | None,
    project_root: Path,
) -> bool:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path}: expected a relative image path")
        return False
    represented = Path(value)
    if represented.is_absolute() or ".." in represented.parts:
        errors.append(f"{path}: absolute paths and '..' are not allowed: {value}")
        return False
    if represented.suffix.lower() not in IMAGE_EXTENSIONS:
        errors.append(
            f"{path}: expected one of {', '.join(IMAGE_EXTENSIONS)}; got {represented.suffix or 'no extension'}"
        )
        return False
    candidates = []
    if base_dir is not None:
        candidates.append(base_dir / represented)
    candidates.append(project_root / represented)
    if not any(candidate.is_file() for candidate in candidates):
        errors.append(f"{path}: image not found relative to the scene or project root: {value}")
        return False
    return True


def _validate_material(
    value: Any,
    path: str,
    errors: list[str],
    *,
    base_dir: Path | None,
    project_root: Path,
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        errors.append(f"{path}: expected an object")
        return None
    _check_keys(value, MATERIAL_FIELDS, path, errors)
    material = copy.deepcopy(DEFAULT_MATERIAL)
    material.update(copy.deepcopy(value))
    if _color(material.get("base_color"), f"{path}.base_color", errors) is False:
        return None
    if _color(material.get("emission_color"), f"{path}.emission_color", errors) is False:
        return None
    for key in ("roughness", "metallic", "alpha", "transmission"):
        if not _is_number(material.get(key)) or not 0.0 <= float(material[key]) <= 1.0:
            errors.append(f"{path}.{key}: expected a number between 0 and 1")
    if not _is_number(material.get("emission_strength")) or material["emission_strength"] < 0:
        errors.append(f"{path}.emission_strength: expected a non-negative number")
    if not _is_number(material.get("ior")) or material["ior"] <= 0:
        errors.append(f"{path}.ior: expected a positive number")
    if not _is_number(material.get("normal_strength")) or material["normal_strength"] < 0:
        errors.append(f"{path}.normal_strength: expected a non-negative number")
    textures = material.get("textures", {})
    if not isinstance(textures, dict):
        errors.append(f"{path}.textures: expected an object")
    else:
        unknown_textures = sorted(set(textures) - MATERIAL_TEXTURE_FIELDS)
        if unknown_textures:
            errors.append(f"{path}.textures: unknown channel(s): {', '.join(unknown_textures)}")
        for channel, image_path in textures.items():
            if channel in MATERIAL_TEXTURE_FIELDS:
                _image_path(
                    image_path,
                    f"{path}.textures.{channel}",
                    errors,
                    base_dir=base_dir,
                    project_root=project_root,
                )
    scale = material.get("texture_scale", [1.0, 1.0])
    if (
        not isinstance(scale, list)
        or len(scale) != 2
        or not all(_is_number(item) and float(item) > 0 for item in scale)
    ):
        errors.append(f"{path}.texture_scale: expected two positive numbers")
    return material


def _validate_values(
    property_name: str,
    value: Any,
    path: str,
    errors: list[str],
    *,
    camera: bool = False,
) -> None:
    if property_name in ("location", "rotation"):
        _vector(value, path, errors)
    elif property_name == "scale":
        _vector(value, path, errors, positive=True)
    elif property_name == "visibility":
        if not isinstance(value, bool):
            errors.append(f"{path}: expected true or false")
    elif property_name in ("dolly", "focal_length", "ortho_scale"):
        if not _is_number(value):
            errors.append(f"{path}: expected a finite number")
        elif property_name in ("focal_length", "ortho_scale") and value <= 0:
            errors.append(f"{path}: expected a number greater than zero")
    else:
        errors.append(f"{path}: unsupported property '{property_name}'")


def _validate_animation(
    tracks: Any,
    path: str,
    duration: float,
    errors: list[str],
    allowed_properties: tuple[str, ...],
    *,
    camera: bool = False,
) -> list[dict[str, Any]]:
    if tracks is None:
        return []
    if not isinstance(tracks, list):
        errors.append(f"{path}: expected a list of animation tracks")
        return []
    if len(tracks) > MAX_ANIMATION_TRACKS:
        errors.append(f"{path}: at most {MAX_ANIMATION_TRACKS} tracks are allowed")
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(tracks):
        tpath = f"{path}[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{tpath}: expected an object")
            continue
        _check_keys(raw, TRACK_FIELDS, tpath, errors)
        track = copy.deepcopy(raw)
        property_name = track.get("property")
        if property_name not in allowed_properties:
            errors.append(
                f"{tpath}.property: expected one of {', '.join(allowed_properties)}; got {property_name!r}"
            )
            continue
        has_keyframes = "keyframes" in track
        has_range = any(key in track for key in ("from", "to", "start", "end"))
        if has_keyframes and has_range:
            errors.append(f"{tpath}: use either 'keyframes' or 'from/to/start/end', not both")
            continue
        if not has_keyframes and not has_range:
            errors.append(f"{tpath}: missing animation data (keyframes or from/to/start/end)")
            continue

        easing = track.get("easing", track.get("interpolation", "linear"))
        if "easing" in track and "interpolation" in track and track["easing"] != track["interpolation"]:
            errors.append(f"{tpath}: 'easing' and 'interpolation' disagree")
            continue
        if easing not in EASINGS:
            errors.append(f"{tpath}.easing: expected one of {', '.join(EASINGS)}; got {easing!r}")
            continue
        track["easing"] = easing
        track.pop("interpolation", None)

        if has_keyframes:
            keyframes = track.get("keyframes")
            if not isinstance(keyframes, list) or len(keyframes) < 2:
                errors.append(f"{tpath}.keyframes: expected at least two keyframes")
                continue
            previous_time: float | None = None
            bad = False
            for k_index, frame in enumerate(keyframes):
                kpath = f"{tpath}.keyframes[{k_index}]"
                if not isinstance(frame, dict):
                    errors.append(f"{kpath}: expected an object")
                    bad = True
                    continue
                _check_keys(frame, KEYFRAME_FIELDS, kpath, errors)
                if "time" not in frame or "value" not in frame:
                    errors.append(f"{kpath}: requires 'time' and 'value'")
                    bad = True
                    continue
                key_time = frame["time"]
                if not _is_number(key_time) or key_time < 0 or key_time > duration + 1e-9:
                    errors.append(f"{kpath}.time: must be between 0 and scene duration ({duration})")
                    bad = True
                    continue
                if previous_time is not None and key_time <= previous_time:
                    errors.append(f"{kpath}.time: keyframe times must be strictly increasing")
                    bad = True
                    continue
                _validate_values(property_name, frame["value"], f"{kpath}.value", errors, camera=camera)
                previous_time = float(key_time)
            if bad:
                continue
            # Do not add start/end here: this track type is identified by
            # 'keyframes', and adding the range fields makes a second
            # validation pass reject it as a mixed track.
            normalized.append(track)
            continue

        missing = [key for key in ("from", "to", "start", "end") if key not in track]
        if missing:
            errors.append(f"{tpath}: missing fields {', '.join(missing)}")
            continue
        start, end = track["start"], track["end"]
        if not _is_number(start) or not _is_number(end):
            errors.append(f"{tpath}: start and end must be finite numbers")
            continue
        if start < 0 or end < 0 or start > duration + 1e-9 or end > duration + 1e-9:
            errors.append(f"{tpath}: start and end must be between 0 and scene duration ({duration})")
            continue
        if end < start:
            errors.append(f"{tpath}: end must be greater than or equal to start")
            continue
        _validate_values(property_name, track["from"], f"{tpath}.from", errors, camera=camera)
        _validate_values(property_name, track["to"], f"{tpath}.to", errors, camera=camera)
        normalized.append(track)
    return normalized


def _validate_object_params(
    object_type: str,
    raw: Any,
    path: str,
    errors: list[str],
    *,
    base_dir: Path | None,
    project_root: Path,
) -> dict[str, Any] | None:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        errors.append(f"{path}: expected an object")
        return None

    if object_type in PRIMITIVE_PARAMS and object_type not in ("custom_mesh", "imported_model"):
        defaults = PRIMITIVE_PARAMS[object_type]
        _check_keys(raw, set(defaults), path, errors)
        params = copy.deepcopy(defaults)
        params.update(copy.deepcopy(raw))
        checks = {
            "cube": {"size": (0, None)},
            "sphere": {"radius": (0, None), "segments": (3, 256), "rings": (2, 128)},
            "cylinder": {"radius": (0, None), "depth": (0, None), "vertices": (3, 256)},
            "plane": {"size": (0, None)},
            "cone": {
                "radius1": (0, None),
                "radius2": (0, None),
                "depth": (0, None),
                "vertices": (3, 256),
            },
            "torus": {
                "major_radius": (0, None),
                "minor_radius": (0, None),
                "major_segments": (3, 256),
                "minor_segments": (3, 128),
            },
        }[object_type]
        for key, (minimum, maximum) in checks.items():
            value = params.get(key)
            integer = key in ("segments", "rings", "vertices", "major_segments", "minor_segments")
            if integer and not _is_int(value):
                errors.append(f"{path}.{key}: expected an integer")
            elif not _is_number(value):
                errors.append(f"{path}.{key}: expected a number")
            elif minimum is not None and (
                value < minimum if key == "radius2" else value <= minimum
            ):
                errors.append(f"{path}.{key}: expected a value {'at least' if key == 'radius2' else 'greater than'} {minimum}")
            elif maximum is not None and (value < minimum or value > maximum):
                errors.append(f"{path}.{key}: expected a value between {minimum} and {maximum}")
        if object_type == "torus" and _is_number(params.get("major_radius")) and _is_number(params.get("minor_radius")):
            if params["major_radius"] <= params["minor_radius"]:
                errors.append(f"{path}: major_radius must be greater than minor_radius")
        return params

    if object_type == "custom_mesh":
        _check_keys(raw, {"vertices", "faces"}, path, errors)
        vertices = raw.get("vertices")
        faces = raw.get("faces")
        if not isinstance(vertices, list) or len(vertices) < 3:
            errors.append(f"{path}.vertices: expected at least three points")
            vertices = None
        elif len(vertices) > MAX_CUSTOM_VERTICES:
            errors.append(f"{path}.vertices: too many vertices (limit {MAX_CUSTOM_VERTICES})")
            vertices = None
        else:
            for index, vertex in enumerate(vertices):
                _vector(vertex, f"{path}.vertices[{index}]", errors)
        if not isinstance(faces, list) or not faces:
            errors.append(f"{path}.faces: expected at least one face")
            faces = None
        elif len(faces) > MAX_CUSTOM_FACES:
            errors.append(f"{path}.faces: too many faces (limit {MAX_CUSTOM_FACES})")
            faces = None
        else:
            vertex_count = len(vertices) if isinstance(vertices, list) else 0
            for index, face in enumerate(faces):
                fpath = f"{path}.faces[{index}]"
                if not isinstance(face, list) or len(face) < 3:
                    errors.append(f"{fpath}: expected a list of at least three vertex indices")
                    continue
                if not all(_is_int(item) for item in face):
                    errors.append(f"{fpath}: every vertex index must be an integer")
                    continue
                if any(item < 0 or item >= vertex_count for item in face):
                    errors.append(f"{fpath}: vertex index out of range")
        return {"vertices": vertices, "faces": faces} if vertices is not None and faces is not None else None

    if object_type == "imported_model":
        _check_keys(raw, IMPORTED_MODEL_PARAMS, path, errors)
        preserve = raw.get("preserve_hierarchy")
        if preserve is not None and not isinstance(preserve, bool):
            errors.append(f"{path}.preserve_hierarchy: expected true or false")
        animation = raw.get("animation")
        if animation is not None and not isinstance(animation, str):
            errors.append(f"{path}.animation: expected an animation clip name or null")
        loop = raw.get("loop")
        if loop is not None and not isinstance(loop, bool):
            errors.append(f"{path}.loop: expected true or false")
        model_path = raw.get("path")
        if not isinstance(model_path, str) or not model_path.strip():
            errors.append(f"{path}.path: expected a relative model path")
            return None
        represented = Path(model_path)
        if represented.is_absolute() or ".." in represented.parts:
            errors.append(f"{path}.path: absolute paths and '..' are not allowed")
            return None
        if represented.suffix.lower() not in IMPORTABLE_EXTENSIONS:
            errors.append(
                f"{path}.path: expected one of {', '.join(IMPORTABLE_EXTENSIONS)}; got {represented.suffix or 'no extension'}"
            )
            return None
        if base_dir is not None:
            candidates = [base_dir / represented, project_root / represented]
            if not any(candidate.exists() for candidate in candidates):
                errors.append(f"{path}.path: model not found relative to the scene or project root: {model_path}")
                return None
        normalized = {"path": model_path}
        if preserve is not None:
            normalized["preserve_hierarchy"] = preserve
        if "animation" in raw:
            normalized["animation"] = animation
        if loop is not None:
            normalized["loop"] = loop
        return normalized

    errors.append(f"{path}: unsupported object type")
    return None


def _validate_objects(
    raw_objects: Any,
    materials: dict[str, dict[str, Any]],
    duration: float,
    errors: list[str],
    *,
    base_dir: Path | None,
    project_root: Path,
) -> list[dict[str, Any]]:
    if raw_objects is None:
        raw_objects = []
    if not isinstance(raw_objects, list):
        errors.append("objects: expected a list")
        return []
    if len(raw_objects) == 0:
        errors.append("objects: a scene needs at least one object")
    if len(raw_objects) > MAX_OBJECTS:
        errors.append(f"objects: at most {MAX_OBJECTS} objects are allowed")

    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_objects):
        path = f"objects[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{path}: expected an object")
            continue
        _check_keys(raw, OBJECT_FIELDS, path, errors)
        object_id = raw.get("id")
        if not isinstance(object_id, str) or not ID_RE.match(object_id):
            errors.append(f"{path}.id: expected an identifier matching {ID_RE.pattern}")
            continue
        if object_id in seen:
            errors.append(f"{path}.id: duplicate object id '{object_id}'")
            continue
        seen.add(object_id)
        if object_id in ("object_index",):
            errors.append(f"{path}.id: '{object_id}' is reserved")
            continue

        object_type = raw.get("type")
        object_type = OBJECT_TYPE_ALIASES.get(object_type, object_type)
        if object_type not in OBJECT_TYPES:
            errors.append(
                f"{path}.type: unsupported object type {raw.get('type')!r}; expected one of {', '.join(OBJECT_TYPES)}"
            )
            continue

        normalized_object: dict[str, Any] = {
            "id": object_id,
            "type": object_type,
            "params": {},
            "position": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
            "visible": True,
            "shading": "auto",
            "animation": [],
        }
        for key in ("position", "rotation", "scale"):
            if key in raw:
                if key == "scale":
                    _vector(raw[key], f"{path}.{key}", errors, positive=True)
                else:
                    _vector(raw[key], f"{path}.{key}", errors)
                normalized_object[key] = raw[key]
        if "visible" in raw:
            if not isinstance(raw["visible"], bool):
                errors.append(f"{path}.visible: expected true or false")
            else:
                normalized_object["visible"] = raw["visible"]
        if "shading" in raw:
            if raw["shading"] not in ("auto", "flat", "smooth"):
                errors.append(f"{path}.shading: expected 'auto', 'flat' or 'smooth'")
            else:
                normalized_object["shading"] = raw["shading"]

        params = _validate_object_params(
            object_type,
            raw.get("params"),
            f"{path}.params",
            errors,
            base_dir=base_dir,
            project_root=project_root,
        )
        if params is not None:
            normalized_object["params"] = params

        if "material" in raw:
            material_ref = raw["material"]
            if material_ref is None:
                # Explicit null means "use the default material", matching an
                # omitted material field.  This keeps normalised scenes valid
                # when they are validated a second time.
                pass
            elif isinstance(material_ref, str):
                if material_ref not in materials:
                    errors.append(f"{path}.material: unknown material '{material_ref}'")
                else:
                    normalized_object["material"] = material_ref
            elif isinstance(material_ref, dict):
                normalized_material = _validate_material(
                    material_ref,
                    f"{path}.material",
                    errors,
                    base_dir=base_dir,
                    project_root=project_root,
                )
                if normalized_material is not None:
                    # Keep inline material definitions inline.  The Blender
                    # builder gives each inline material a deterministic name.
                    normalized_object["material"] = normalized_material
            else:
                errors.append(f"{path}.material: expected a material name, an inline material object or null")
        normalized_object["animation"] = _validate_animation(
            raw.get("animation"),
            f"{path}.animation",
            duration,
            errors,
            OBJECT_ANIMATION_PROPERTIES,
        )
        normalized.append(normalized_object)
    return normalized


def _validate_camera(
    raw: Any,
    object_ids: set[str],
    duration: float,
    errors: list[str],
) -> dict[str, Any]:
    if raw is None:
        errors.append("camera: missing required camera")
        return {}
    if not isinstance(raw, dict):
        errors.append("camera: expected an object")
        return {}
    _check_keys(raw, CAMERA_FIELDS, "camera", errors)
    camera: dict[str, Any] = {
        "id": raw.get("id", "camera"),
        "type": raw.get("type"),
        "position": raw.get("position", [0.0, -6.0, 2.0]),
        "rotation": raw.get("rotation", [70.0, 0.0, 0.0]),
        "focal_length": raw.get("focal_length", 35.0),
        "ortho_scale": raw.get("ortho_scale", 10.0),
        "clip_start": raw.get("clip_start", 0.1),
        "clip_end": raw.get("clip_end", 100.0),
        "sensor_width_mm": raw.get("sensor_width_mm", 36.0),
        "target": None,
        "animation": [],
    }
    if camera["type"] not in CAMERA_TYPES:
        errors.append(f"camera.type: expected one of {', '.join(CAMERA_TYPES)}")
    if not isinstance(camera["id"], str) or not ID_RE.match(camera["id"]):
        errors.append(f"camera.id: expected an identifier matching {ID_RE.pattern}")
    _vector(camera["position"], "camera.position", errors)
    _vector(camera["rotation"], "camera.rotation", errors)
    for key in ("focal_length", "ortho_scale", "sensor_width_mm"):
        if not _is_number(camera[key]) or camera[key] <= 0:
            errors.append(f"camera.{key}: expected a number greater than zero")
    if not _is_number(camera["clip_start"]) or camera["clip_start"] <= 0:
        errors.append("camera.clip_start: expected a number greater than zero")
    if not _is_number(camera["clip_end"]) or camera["clip_end"] <= 0:
        errors.append("camera.clip_end: expected a number greater than zero")
    if (
        _is_number(camera["clip_start"])
        and _is_number(camera["clip_end"])
        and camera["clip_end"] <= camera["clip_start"]
    ):
        errors.append("camera.clip_end: must be greater than clip_start")

    if "target" in raw and raw["target"] is not None:
        target = raw["target"]
        tpath = "camera.target"
        if not isinstance(target, dict):
            errors.append(f"{tpath}: expected an object")
        else:
            _check_keys(target, {"type", "position", "object", "offset"}, tpath, errors)
            target_type = target.get("type")
            if target_type is None:
                if "position" in target and "object" not in target:
                    target_type = "point"
                elif "object" in target and "position" not in target:
                    target_type = "object"
            target_norm: dict[str, Any] = {"type": target_type, "offset": target.get("offset", [0.0, 0.0, 0.0])}
            _vector(target_norm["offset"], f"{tpath}.offset", errors)
            if target_type == "point":
                if "position" not in target:
                    errors.append(f"{tpath}.position: required for a point target")
                else:
                    _vector(target["position"], f"{tpath}.position", errors)
                    target_norm["position"] = target["position"]
                if "object" in target:
                    errors.append(f"{tpath}.object: not valid for a point target")
            elif target_type == "object":
                target_id = target.get("object")
                if not isinstance(target_id, str):
                    errors.append(f"{tpath}.object: expected an object id")
                elif target_id not in object_ids:
                    errors.append(f"{tpath}.object: unknown object '{target_id}'")
                else:
                    target_norm["object"] = target_id
                if "position" in target:
                    errors.append(f"{tpath}.position: not valid for an object target")
            else:
                errors.append(f"{tpath}.type: expected 'point' or 'object'")
            camera["target"] = target_norm

    camera["animation"] = _validate_animation(
        raw.get("animation"),
        "camera.animation",
        duration,
        errors,
        CAMERA_ANIMATION_PROPERTIES,
        camera=True,
    )
    return camera


def _validate_lights(raw_lights: Any, errors: list[str]) -> list[dict[str, Any]]:
    if raw_lights is None:
        return []
    if not isinstance(raw_lights, list):
        errors.append("lights: expected a list")
        return []
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_lights):
        path = f"lights[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{path}: expected an object")
            continue
        _check_keys(raw, LIGHT_FIELDS, path, errors)
        light_id = raw.get("id")
        if not isinstance(light_id, str) or not ID_RE.match(light_id):
            errors.append(f"{path}.id: expected an identifier matching {ID_RE.pattern}")
            continue
        if light_id in seen:
            errors.append(f"{path}.id: duplicate light id '{light_id}'")
            continue
        seen.add(light_id)
        light_type = raw.get("type")
        if light_type not in LIGHT_TYPES:
            errors.append(f"{path}.type: expected one of {', '.join(LIGHT_TYPES)}")
            continue
        light: dict[str, Any] = {
            "id": light_id,
            "type": light_type,
            "position": raw.get("position", [0.0, 0.0, 5.0]),
            "rotation": raw.get("rotation", [0.0, 0.0, 0.0]),
            "color": raw.get("color", "#ffffff"),
            "energy": raw.get("energy", {"sun": 3.0, "point": 250.0, "area": 250.0, "spot": 500.0}[light_type]),
            "radius": raw.get("radius", 0.15),
            "size": raw.get("size", 2.0),
            "spot_size": raw.get("spot_size", 45.0),
            "spot_blend": raw.get("spot_blend", 0.2),
            "shadow": raw.get("shadow", True),
        }
        _vector(light["position"], f"{path}.position", errors)
        _vector(light["rotation"], f"{path}.rotation", errors)
        _color(light["color"], f"{path}.color", errors)
        for key, minimum in (("energy", 0), ("radius", 0), ("size", 0), ("spot_size", 0)):
            if not _is_number(light[key]) or light[key] < minimum:
                errors.append(f"{path}.{key}: expected a non-negative number")
        if _is_number(light["spot_size"]) and not 0 < light["spot_size"] <= 180:
            errors.append(f"{path}.spot_size: expected a number between 0 and 180 degrees")
        if not _is_number(light["spot_blend"]) or not 0 <= light["spot_blend"] <= 1:
            errors.append(f"{path}.spot_blend: expected a number between 0 and 1")
        if not isinstance(light["shadow"], bool):
            errors.append(f"{path}.shadow: expected true or false")
        normalized.append(light)
    return normalized


def validate_scene(
    scene: Any,
    *,
    profiles: dict[str, dict[str, Any]] | None = None,
    defaults: dict[str, Any] | None = None,
    base_dir: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and normalize a scene description.

    Returns a deep-copied scene with defaults filled in.  Raises
    :class:`SceneValidationError` with every detected problem otherwise.
    """
    errors: list[str] = []
    if not isinstance(scene, dict):
        raise SceneValidationError(["scene: top-level JSON value must be an object"])
    source_path = getattr(scene, "path", None)

    profiles = profiles if profiles is not None else load_profiles()
    defaults = defaults if defaults is not None else load_defaults()
    project_root_path = Path(project_root) if project_root is not None else PROJECT_ROOT
    base_dir_path = Path(base_dir) if base_dir is not None else None
    if base_dir_path is None and source_path is not None:
        base_dir_path = Path(source_path).resolve().parent

    normalized = copy.deepcopy(scene)
    _check_keys(normalized, TOP_LEVEL_FIELDS, "scene", errors)

    if normalized.get("version", "1.0") != "1.0":
        errors.append("version: only scene schema version '1.0' is supported")
    normalized["version"] = "1.0"
    if "metadata" in normalized and not isinstance(normalized["metadata"], dict):
        errors.append("metadata: expected an object")

    scene_spec = normalized.get("scene")
    if not isinstance(scene_spec, dict):
        errors.append("scene: missing required scene settings object")
        scene_spec = {}
    _check_keys(scene_spec, SCENE_FIELDS, "scene", errors)
    duration = scene_spec.get("duration")
    if not _is_number(duration) or duration <= 0:
        errors.append("scene.duration: expected a number greater than zero")
        duration = 1.0
    elif duration > MAX_DURATION_SECONDS:
        errors.append(f"scene.duration: at most {MAX_DURATION_SECONDS} seconds are supported")
    normalized["scene"] = scene_spec
    scene_spec.setdefault("name", "untitled")
    if not isinstance(scene_spec.get("name"), str) or not scene_spec["name"].strip():
        errors.append("scene.name: expected a non-empty string")
    if "description" in scene_spec and not isinstance(scene_spec["description"], str):
        errors.append("scene.description: expected a string")

    if "render_profile" in scene_spec:
        if scene_spec["render_profile"] not in profiles and scene_spec["render_profile"] != "auto":
            errors.append(
                f"scene.render_profile: unknown profile '{scene_spec['render_profile']}'; "
                f"expected one of {', '.join(profiles)} or 'auto'"
            )
    else:
        scene_spec["render_profile"] = defaults.get("default_profile", "draft")
    if "engine" in scene_spec and scene_spec["engine"] not in ("eevee", "cycles"):
        errors.append("scene.engine: expected 'eevee' or 'cycles'")

    if "fps" in scene_spec:
        if not _is_int(scene_spec["fps"]) or not 1 <= scene_spec["fps"] <= 120:
            errors.append("scene.fps: expected an integer between 1 and 120")
        else:
            frame_count = int(round(duration * scene_spec["fps"]))
            if frame_count < 1 or frame_count > MAX_FRAMES:
                errors.append(f"scene: frame count must be between 1 and {MAX_FRAMES}")
    if "resolution" in scene_spec:
        resolution = scene_spec["resolution"]
        if not isinstance(resolution, dict):
            errors.append("scene.resolution: expected an object with width and height")
        else:
            _check_keys(resolution, {"width", "height"}, "scene.resolution", errors)
            for key in ("width", "height"):
                value = resolution.get(key)
                if not _is_int(value):
                    errors.append(f"scene.resolution.{key}: expected an integer")
                elif not 16 <= value <= 4096:
                    errors.append(f"scene.resolution.{key}: expected a value between 16 and 4096")
                elif value % 2:
                    errors.append(f"scene.resolution.{key}: H.264 export requires an even value")

    world = scene_spec.get("world", copy.deepcopy(DEFAULT_WORLD))
    if not isinstance(world, dict):
        errors.append("scene.world: expected an object")
        world = copy.deepcopy(DEFAULT_WORLD)
    else:
        _check_keys(world, WORLD_FIELDS, "scene.world", errors)
        world = copy.deepcopy(DEFAULT_WORLD) | world
        _color(world.get("color"), "scene.world.color", errors)
        if not _is_number(world.get("strength")) or world["strength"] < 0:
            errors.append("scene.world.strength: expected a non-negative number")
        if "image" in world and world.get("image") is not None:
            _image_path(
                world.get("image"),
                "scene.world.image",
                errors,
                base_dir=base_dir_path,
                project_root=project_root_path,
            )
        if "rotation" in world and not _is_number(world.get("rotation")):
            errors.append("scene.world.rotation: expected a number of degrees")
    scene_spec["world"] = world

    units = scene_spec.get("units", copy.deepcopy(DEFAULT_UNITS))
    if not isinstance(units, dict):
        errors.append("scene.units: expected an object")
        units = copy.deepcopy(DEFAULT_UNITS)
    else:
        _check_keys(units, {"system", "scale_length"}, "scene.units", errors)
        units = copy.deepcopy(DEFAULT_UNITS) | units
        if units.get("system") != "metric":
            errors.append("scene.units.system: only 'metric' is supported")
        if not _is_number(units.get("scale_length")) or units["scale_length"] <= 0:
            errors.append("scene.units.scale_length: expected a number greater than zero")
    scene_spec["units"] = units
    scene_spec.setdefault("coordinate_system", DEFAULT_COORDINATE_SYSTEM)
    if scene_spec["coordinate_system"] != DEFAULT_COORDINATE_SYSTEM:
        errors.append("scene.coordinate_system: only 'right_handed_z_up' is supported")

    raw_materials = normalized.get("materials", {})
    materials: dict[str, dict[str, Any]] = {}
    if not isinstance(raw_materials, dict):
        errors.append("materials: expected an object mapping names to material definitions")
        raw_materials = {}
    for name, raw_material in raw_materials.items():
        if not isinstance(name, str) or not name:
            errors.append("materials: material names must be non-empty strings")
            continue
        material = _validate_material(
            raw_material,
            f"materials.{name}",
            errors,
            base_dir=base_dir_path,
            project_root=project_root_path,
        )
        if material is not None:
            materials[name] = material
    normalized["materials"] = materials

    objects = _validate_objects(
        normalized.get("objects"),
        materials,
        duration,
        errors,
        base_dir=base_dir_path,
        project_root=project_root_path,
    )
    normalized["objects"] = objects
    object_ids = {obj["id"] for obj in objects}

    normalized["camera"] = _validate_camera(normalized.get("camera"), object_ids, duration, errors)
    normalized["lights"] = _validate_lights(normalized.get("lights"), errors)

    raw_passes = normalized.get("passes", copy.deepcopy(DEFAULT_PASSES))
    if not isinstance(raw_passes, dict):
        errors.append("passes: expected an object of booleans")
        raw_passes = copy.deepcopy(DEFAULT_PASSES)
    else:
        _check_keys(raw_passes, PASS_FIELDS, "passes", errors)
        passes = copy.deepcopy(DEFAULT_PASSES) | raw_passes
        for key in PASS_FIELDS:
            if not isinstance(passes.get(key), bool):
                errors.append(f"passes.{key}: expected true or false")
        if passes.get("rgb") is not True:
            errors.append("passes.rgb: the RGB pass is required for preview export and cannot be disabled")
        normalized["passes"] = passes
    if errors:
        raise SceneValidationError(errors)
    if source_path is not None:
        return SceneDocument(normalized, source_path)
    return normalized
