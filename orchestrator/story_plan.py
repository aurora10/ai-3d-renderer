"""A compact, deterministic story-plan layer above scenes and productions.

An external AI director can author a story plan. A deterministic builder turns
each planned shot into a normal scene JSON file and writes the production
manifest. The plan never contains code and is never executed.
"""

from __future__ import annotations

import copy
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orchestrator.assets import AssetCatalog, load_asset_catalog
from orchestrator.config import PROJECT_ROOT, load_defaults, load_profiles
from orchestrator.job_manager import slugify
from orchestrator.production import preflight_production, validate_production_file
from orchestrator.validator import SceneValidationError, validate_scene
from scene_engine.animation import object_pose
from scene_engine.schema import EASINGS, ID_PATTERN, OBJECT_TYPE_ALIASES, OBJECT_TYPES

STORY_PLAN_VERSION = "1.0"
STORY_PLAN_FIELDS = {"version", "metadata", "materials", "environment", "shots"}
SHOT_FIELDS = {
    "id",
    "title",
    "description",
    "duration",
    "environment",
    "materials",
    "camera",
    "objects",
}
OBJECT_FIELDS = {
    "id",
    "asset",
    "type",
    "params",
    "position",
    "rotation",
    "scale",
    "visible",
    "shading",
    "material",
    "actions",
    "animation",
    "import",
}
ENVIRONMENT_FIELDS = {"lighting", "world", "lights", "ground"}
IMPORT_FIELDS = {"preserve_hierarchy", "animation", "loop"}
GROUND_FIELDS = {"size", "material"}
DEFAULT_LIGHTING = "day"
DEFAULT_GROUND_SIZE = 30.0
DEFAULT_CAMERA = {
    "type": "perspective",
    "position": [0.0, -6.0, 2.0],
    "focal_length": 35.0,
    "clip_start": 0.1,
    "clip_end": 100.0,
    "target": {"type": "point", "position": [0.0, 0.0, 1.0]},
}
ACTIONS = {
    "move": {"start", "end", "to", "easing"},
    "rotate": {"start", "end", "to", "easing"},
    "scale": {"start", "end", "to", "easing"},
    "jump": {"start", "end", "to", "height", "easing"},
    "appear": {"time"},
    "disappear": {"time"},
}


class StoryPlanError(RuntimeError):
    """The story plan or a generated scene is invalid."""


@dataclass(frozen=True)
class StoryPlan:
    path: Path
    metadata: dict[str, Any]
    materials: dict[str, Any]
    environment: dict[str, Any]
    shots: tuple[dict[str, Any], ...]


@dataclass
class StoryPlanResult:
    plan: StoryPlan
    output_dir: Path
    production_path: Path
    scene_paths: list[Path]


def load_lighting_presets(
    path: str | Path | None = None,
    *,
    project_root: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load named environment lighting presets."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    preset_path = Path(path).expanduser().resolve() if path is not None else root / "configs" / "lighting_presets.json"
    try:
        payload = json.loads(preset_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StoryPlanError(f"Lighting presets file not found: {preset_path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryPlanError(f"Could not read lighting presets {preset_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise StoryPlanError("Lighting presets: top-level JSON value must be an object")
    if payload.get("version") != "1.0":
        raise StoryPlanError("Lighting presets.version: expected '1.0'")
    presets = payload.get("presets")
    if not isinstance(presets, dict):
        raise StoryPlanError("Lighting presets.presets: expected an object")
    result: dict[str, dict[str, Any]] = {}
    for name, preset in presets.items():
        if not isinstance(name, str) or not name:
            raise StoryPlanError("Lighting preset names must be non-empty strings")
        if not isinstance(preset, dict):
            raise StoryPlanError(f"Lighting preset '{name}' must be an object")
        if set(preset) - {"world", "lights"}:
            raise StoryPlanError(f"Lighting preset '{name}' has unknown fields")
        if not isinstance(preset.get("world"), dict):
            raise StoryPlanError(f"Lighting preset '{name}'.world must be an object")
        if not isinstance(preset.get("lights"), list):
            raise StoryPlanError(f"Lighting preset '{name}'.lights must be a list")
        result[name] = copy.deepcopy(preset)
    return result


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _check_keys(value: dict[str, Any], allowed: set[str], path: str, errors: list[str]) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        errors.append(f"{path}: unknown field(s): {', '.join(unknown)}")


def _vector(value: Any, path: str, errors: list[str], *, positive: bool = False) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        errors.append(f"{path}: expected a three-number vector")
        return False
    if not all(_is_number(item) for item in value):
        errors.append(f"{path}: expected finite numbers")
        return False
    if positive and any(float(item) <= 0 for item in value):
        errors.append(f"{path}: expected positive values")
        return False
    return True


def _validate_environment(
    value: Any,
    path: str,
    errors: list[str],
    presets: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        errors.append(f"{path}: expected an object")
        return None
    _check_keys(value, ENVIRONMENT_FIELDS, path, errors)
    lighting = value.get("lighting")
    if lighting is not None:
        if not isinstance(lighting, str) or lighting not in presets:
            errors.append(
                f"{path}.lighting: unknown preset {lighting!r}; "
                f"expected one of {', '.join(sorted(presets))}"
            )
    world = value.get("world")
    if world is not None and not isinstance(world, dict):
        errors.append(f"{path}.world: expected an object")
    lights = value.get("lights")
    if lights is not None and not isinstance(lights, list):
        errors.append(f"{path}.lights: expected a list")
    ground = value.get("ground")
    if ground is not None:
        if not isinstance(ground, dict):
            errors.append(f"{path}.ground: expected an object or null")
        else:
            _check_keys(ground, GROUND_FIELDS, f"{path}.ground", errors)
            if "size" in ground and (not _is_number(ground["size"]) or ground["size"] <= 0):
                errors.append(f"{path}.ground.size: expected a positive number")
            material = ground.get("material")
            if material is not None and not isinstance(material, (str, dict)):
                errors.append(f"{path}.ground.material: expected a material name or object")
    return copy.deepcopy(value)


def _validate_actions(
    actions: Any,
    path: str,
    duration: float,
    errors: list[str],
) -> list[dict[str, Any]] | None:
    if actions is None:
        return []
    if not isinstance(actions, list):
        errors.append(f"{path}: expected a list")
        return None
    normalized: list[dict[str, Any]] = []
    for index, action in enumerate(actions):
        action_path = f"{path}[{index}]"
        if not isinstance(action, dict):
            errors.append(f"{action_path}: expected an object")
            continue
        action_type = action.get("type")
        if action_type not in ACTIONS:
            errors.append(
                f"{action_path}.type: unsupported action {action_type!r}; "
                f"expected one of {', '.join(sorted(ACTIONS))}"
            )
            continue
        allowed = {"type"} | ACTIONS[action_type]
        _check_keys(action, allowed, action_path, errors)

        if action_type in ("appear", "disappear"):
            time = action.get("time")
            if not _is_number(time):
                errors.append(f"{action_path}.time: expected a number")
            elif time < 0 or time > duration + 1e-9:
                errors.append(f"{action_path}.time: must be between 0 and {duration}")
            normalized.append(copy.deepcopy(action))
            continue

        start = action.get("start")
        end = action.get("end")
        if not _is_number(start) or not _is_number(end):
            errors.append(f"{action_path}.start/end: expected numbers")
            continue
        if start < 0 or end > duration + 1e-9 or start >= end:
            errors.append(
                f"{action_path}.start/end: expected 0 <= start < end <= {duration}"
            )
            continue
        if "to" not in action:
            errors.append(f"{action_path}.to: required")
            continue
        _vector(
            action["to"],
            f"{action_path}.to",
            errors,
            positive=action_type == "scale",
        )
        easing = action.get("easing", "linear")
        if easing not in EASINGS:
            errors.append(
                f"{action_path}.easing: expected one of {', '.join(EASINGS)}"
            )
        if action_type == "jump":
            height = action.get("height")
            if not _is_number(height) or height <= 0:
                errors.append(f"{action_path}.height: expected a positive number")
        normalized.append(copy.deepcopy(action))
    return normalized


def _validate_object(
    raw: Any,
    path: str,
    duration: float,
    errors: list[str],
    catalog: AssetCatalog,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        errors.append(f"{path}: expected an object")
        return None
    _check_keys(raw, OBJECT_FIELDS, path, errors)
    object_id = raw.get("id")
    if not isinstance(object_id, str) or not re.fullmatch(ID_PATTERN, object_id):
        errors.append(f"{path}.id: expected an identifier matching {ID_PATTERN}")
        return None
    asset_id = raw.get("asset")
    object_type = raw.get("type")
    if asset_id is not None and object_type is not None:
        errors.append(f"{path}: use either 'asset' or 'type', not both")
        return None
    if asset_id is None and object_type is None:
        errors.append(f"{path}: expected 'asset' or 'type'")
        return None
    if asset_id is not None:
        if not isinstance(asset_id, str) or not asset_id:
            errors.append(f"{path}.asset: expected an asset id")
        else:
            try:
                entry = catalog.by_id(asset_id)
            except Exception as exc:
                errors.append(f"{path}.asset: {exc}")
        if "params" in raw:
            errors.append(f"{path}.params: not allowed when using an asset")
    else:
        object_type = OBJECT_TYPE_ALIASES.get(object_type, object_type)
        if object_type == "imported_model":
            errors.append(
                f"{path}.type: use 'asset' with a catalog id instead of an imported model path"
            )
        elif object_type not in OBJECT_TYPES:
            errors.append(
                f"{path}.type: expected one of {', '.join(t for t in OBJECT_TYPES if t != 'imported_model')}"
            )
        if "params" in raw and not isinstance(raw["params"], dict):
            errors.append(f"{path}.params: expected an object")

    import_options = raw.get("import")
    if import_options is not None:
        if asset_id is None:
            errors.append(f"{path}.import: only allowed when using an asset")
        elif not isinstance(import_options, dict):
            errors.append(f"{path}.import: expected an object")
        else:
            _check_keys(import_options, IMPORT_FIELDS, f"{path}.import", errors)
            preserve = import_options.get("preserve_hierarchy")
            if preserve is not None and not isinstance(preserve, bool):
                errors.append(f"{path}.import.preserve_hierarchy: expected true or false")
            clip = import_options.get("animation")
            if clip is not None and not isinstance(clip, str):
                errors.append(f"{path}.import.animation: expected a clip name or null")
            loop = import_options.get("loop")
            if loop is not None and not isinstance(loop, bool):
                errors.append(f"{path}.import.loop: expected true or false")
            if (
                isinstance(clip, str)
                and clip
                and asset_id is not None
                and isinstance(asset_id, str)
            ):
                try:
                    entry = catalog.by_id(asset_id)
                except Exception:
                    entry = None
                if entry is not None and entry.animations and clip not in entry.animations:
                    errors.append(
                        f"{path}.import.animation: clip '{clip}' is not listed for asset '{asset_id}'; "
                        f"listed clips: {', '.join(entry.animations)}"
                    )

    if "position" in raw:
        _vector(raw["position"], f"{path}.position", errors)
    if "rotation" in raw:
        _vector(raw["rotation"], f"{path}.rotation", errors)
    if "scale" in raw:
        _vector(raw["scale"], f"{path}.scale", errors, positive=True)
    if "visible" in raw and not isinstance(raw["visible"], bool):
        errors.append(f"{path}.visible: expected true or false")
    if "shading" in raw and raw["shading"] not in ("auto", "flat", "smooth"):
        errors.append(f"{path}.shading: expected 'auto', 'flat' or 'smooth'")
    if "material" in raw and not isinstance(raw["material"], (str, dict)):
        errors.append(f"{path}.material: expected a material name or inline object")

    if "actions" in raw and "animation" in raw:
        errors.append(f"{path}: use either 'actions' or 'animation', not both")
    actions = _validate_actions(raw.get("actions"), f"{path}.actions", duration, errors)
    animation = raw.get("animation")
    if animation is not None and not isinstance(animation, list):
        errors.append(f"{path}.animation: expected a list of scene animation tracks")
    if actions is None:
        return None
    result = copy.deepcopy(raw)
    if "actions" in result:
        result["actions"] = actions
    return result


def _validate_shot(
    raw: Any,
    path: str,
    errors: list[str],
    catalog: AssetCatalog,
    presets: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        errors.append(f"{path}: expected an object")
        return None
    _check_keys(raw, SHOT_FIELDS, path, errors)
    shot_id = raw.get("id")
    if not isinstance(shot_id, str) or not re.fullmatch(ID_PATTERN, shot_id):
        errors.append(f"{path}.id: expected a valid identifier")
        shot_id = "shot"
    duration = raw.get("duration")
    if not _is_number(duration) or duration <= 0:
        errors.append(f"{path}.duration: expected a positive number")
        duration = 1.0
    for key in ("title", "description"):
        if key in raw and not isinstance(raw[key], str):
            errors.append(f"{path}.{key}: expected a string")
    _validate_environment(raw.get("environment"), f"{path}.environment", errors, presets)
    if "materials" in raw and not isinstance(raw["materials"], dict):
        errors.append(f"{path}.materials: expected an object")
    if "camera" in raw and not isinstance(raw["camera"], dict):
        errors.append(f"{path}.camera: expected an object")
    objects = raw.get("objects")
    if not isinstance(objects, list) or not objects:
        errors.append(f"{path}.objects: expected a non-empty list")
        objects = []
    seen_ids: set[str] = set()
    normalized_objects: list[dict[str, Any]] = []
    for object_index, object_raw in enumerate(objects):
        object_path = f"{path}.objects[{object_index}]"
        object_data = _validate_object(object_raw, object_path, duration, errors, catalog)
        if object_data is None:
            continue
        object_id = object_data.get("id")
        if object_id in seen_ids:
            errors.append(f"{object_path}.id: duplicate object id '{object_id}'")
            continue
        seen_ids.add(object_id)
        normalized_objects.append(object_data)
    result = copy.deepcopy(raw)
    result["id"] = shot_id
    result["duration"] = duration
    if "objects" in result:
        result["objects"] = normalized_objects
    return result


def _validate_story_plan(
    data: Any,
    path: Path,
    *,
    catalog: AssetCatalog,
    presets: dict[str, dict[str, Any]],
) -> StoryPlan:
    if not isinstance(data, dict):
        raise StoryPlanError("Story plan: top-level JSON value must be an object")
    errors: list[str] = []
    _check_keys(data, STORY_PLAN_FIELDS, "story_plan", errors)
    version = data.get("version", STORY_PLAN_VERSION)
    if version != STORY_PLAN_VERSION:
        errors.append(f"story_plan.version: expected '{STORY_PLAN_VERSION}'")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        errors.append("story_plan.metadata: expected an object")
        metadata = {}
    materials = data.get("materials", {})
    if not isinstance(materials, dict):
        errors.append("story_plan.materials: expected an object")
        materials = {}
    environment = _validate_environment(data.get("environment"), "story_plan.environment", errors, presets)
    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots:
        errors.append("story_plan.shots: expected a non-empty list")
        raw_shots = []
    shots: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_shot in enumerate(raw_shots):
        shot = _validate_shot(
            raw_shot,
            f"story_plan.shots[{index}]",
            errors,
            catalog,
            presets,
        )
        if shot is None:
            continue
        shot_id = shot.get("id")
        if shot_id in seen_ids:
            errors.append(f"story_plan.shots[{index}].id: duplicate shot id '{shot_id}'")
            continue
        seen_ids.add(shot_id)
        shots.append(shot)
    if errors:
        raise StoryPlanError("Story plan validation failed:\n- " + "\n- ".join(errors))
    return StoryPlan(
        path=path,
        metadata=copy.deepcopy(metadata),
        materials=copy.deepcopy(materials),
        environment=environment or {},
        shots=tuple(shots),
    )


def load_story_plan(
    path: str | Path,
    *,
    project_root: str | Path | None = None,
    catalog: AssetCatalog | None = None,
    presets: dict[str, dict[str, Any]] | None = None,
) -> StoryPlan:
    source = Path(path).expanduser().resolve()
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StoryPlanError(f"Story plan not found: {source}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryPlanError(f"Could not read story plan {source}: {exc}") from exc
    catalog = catalog if catalog is not None else load_asset_catalog(project_root=root)
    presets = presets if presets is not None else load_lighting_presets(project_root=root)
    return _validate_story_plan(raw, source, catalog=catalog, presets=presets)


def _merge_environment(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    if "lighting" in override and "lights" not in override:
        # A new lighting preset should use that preset's lights, not keep a
        # plan-level explicit light list.
        result.pop("lights", None)
    for key, value in override.items():
        if key in ("world", "ground") and isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = {**result[key], **copy.deepcopy(value)}
        else:
            result[key] = copy.deepcopy(value)
    return result


def _add_actions(spec: dict[str, Any], actions: list[dict[str, Any]], duration: float) -> None:
    del duration
    spec["animation"] = []
    events: list[tuple[float, bool]] = []
    for action in sorted(actions, key=lambda item: float(item.get("start", item.get("time", 0.0)))):
        action_type = action["type"]
        if action_type in ("appear", "disappear"):
            events.append((float(action["time"]), action_type == "appear"))
            continue
        start = float(action["start"])
        end = float(action["end"])
        easing = str(action.get("easing", "linear"))
        if action_type == "move":
            current = object_pose(spec, start)["location"]
            spec["animation"].append(
                {
                    "property": "location",
                    "start": start,
                    "end": end,
                    "from": current,
                    "to": [float(value) for value in action["to"]],
                    "easing": easing,
                }
            )
        elif action_type == "rotate":
            current = object_pose(spec, start)["rotation"]
            spec["animation"].append(
                {
                    "property": "rotation",
                    "start": start,
                    "end": end,
                    "from": current,
                    "to": [float(value) for value in action["to"]],
                    "easing": easing,
                }
            )
        elif action_type == "scale":
            current = object_pose(spec, start)["scale"]
            spec["animation"].append(
                {
                    "property": "scale",
                    "start": start,
                    "end": end,
                    "from": current,
                    "to": [float(value) for value in action["to"]],
                    "easing": easing,
                }
            )
        elif action_type == "jump":
            current_pose = object_pose(spec, start)["location"]
            target = [float(value) for value in action["to"]]
            midpoint = (start + end) / 2.0
            peak = max(float(current_pose[2]), float(target[2])) + float(action["height"])
            peak_position = [
                (float(current_pose[0]) + target[0]) / 2.0,
                (float(current_pose[1]) + target[1]) / 2.0,
                peak,
            ]
            spec["animation"].append(
                {
                    "property": "location",
                    "easing": easing,
                    "keyframes": [
                        {"time": start, "value": [float(value) for value in current_pose]},
                        {"time": midpoint, "value": peak_position},
                        {"time": end, "value": target},
                    ],
                }
            )

    if events:
        events.sort()
        keyframes = [{"time": 0.0, "value": bool(spec.get("visible", True))}]
        for time, visible in events:
            if time == 0.0:
                keyframes[0]["value"] = visible
            elif bool(keyframes[-1]["value"]) != visible:
                keyframes.append({"time": time, "value": visible})
        if len(keyframes) == 1:
            spec["visible"] = bool(keyframes[0]["value"])
        else:
            spec["visible"] = bool(keyframes[0]["value"])
            spec["animation"].append(
                {"property": "visibility", "easing": "step", "keyframes": keyframes}
            )


def _build_object(
    raw: dict[str, Any],
    *,
    duration: float,
    catalog: AssetCatalog,
) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "id": raw["id"],
        "position": copy.deepcopy(raw.get("position", [0.0, 0.0, 0.0])),
        "rotation": copy.deepcopy(raw.get("rotation", [0.0, 0.0, 0.0])),
        "scale": copy.deepcopy(raw.get("scale", [1.0, 1.0, 1.0])),
        "visible": bool(raw.get("visible", True)),
    }
    if "asset" in raw:
        entry = catalog.by_id(raw["asset"])
        import_params: dict[str, Any] = {"path": entry.relative_path}
        if entry.animated or entry.rigged:
            import_params["preserve_hierarchy"] = True
        import_params.update(copy.deepcopy(raw.get("import", {})))
        spec.update(
            {
                "type": "imported_model",
                "params": import_params,
            }
        )
    else:
        object_type = OBJECT_TYPE_ALIASES.get(raw.get("type"), raw.get("type"))
        spec["type"] = object_type
        if "params" in raw:
            spec["params"] = copy.deepcopy(raw["params"])
    for key in ("shading", "material"):
        if key in raw:
            spec[key] = copy.deepcopy(raw[key])
    if "animation" in raw:
        spec["animation"] = copy.deepcopy(raw["animation"])
    elif "actions" in raw:
        _add_actions(spec, copy.deepcopy(raw["actions"]), duration)
    return spec


def _lighting_for(
    environment: dict[str, Any],
    presets: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lighting_name = environment.get("lighting", DEFAULT_LIGHTING)
    if lighting_name not in presets:
        raise StoryPlanError(
            f"Unknown lighting preset '{lighting_name}'. Expected one of {', '.join(sorted(presets))}."
        )
    preset = presets[lighting_name]
    world = copy.deepcopy(preset["world"])
    if isinstance(environment.get("world"), dict):
        world.update(copy.deepcopy(environment["world"]))
    lights = (
        copy.deepcopy(environment["lights"])
        if "lights" in environment
        else copy.deepcopy(preset["lights"])
    )
    return world, lights


def _ground_object(environment: dict[str, Any]) -> dict[str, Any] | None:
    ground = environment.get("ground")
    if not isinstance(ground, dict):
        return None
    spec: dict[str, Any] = {
        "id": "ground",
        "type": "plane",
        "params": {"size": float(ground.get("size", DEFAULT_GROUND_SIZE))},
        "position": [0.0, 0.0, 0.0],
    }
    if "material" in ground:
        spec["material"] = copy.deepcopy(ground["material"])
    return spec


def _build_shot_scene(
    plan: StoryPlan,
    shot: dict[str, Any],
    *,
    slug: str,
    catalog: AssetCatalog,
    presets: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    environment = _merge_environment(plan.environment, shot.get("environment") or {})
    world, lights = _lighting_for(environment, presets)
    ground = _ground_object(environment)

    materials = copy.deepcopy(plan.materials)
    materials.update(copy.deepcopy(shot.get("materials", {})))

    objects: list[dict[str, Any]] = []
    object_ids: set[str] = set()
    if ground is not None:
        objects.append(ground)
        object_ids.add("ground")
    for raw_object in shot.get("objects", []):
        object_spec = _build_object(raw_object, duration=float(shot["duration"]), catalog=catalog)
        if object_spec["id"] in object_ids:
            raise StoryPlanError(
                f"Shot '{shot['id']}' objects: duplicate id '{object_spec['id']}' (environment ground uses id 'ground')"
            )
        object_ids.add(object_spec["id"])
        objects.append(object_spec)

    camera = copy.deepcopy(shot.get("camera", DEFAULT_CAMERA))
    title = shot.get("title") or shot["id"]
    scene = {
        "version": "1.0",
        "metadata": {
            "title": title,
            "description": shot.get("description", ""),
            "story_plan": plan.path.name,
        },
        "scene": {
            "name": f"{slug}_{shot['id']}",
            "duration": float(shot["duration"]),
            "world": world,
        },
        "materials": materials,
        "objects": objects,
        "camera": camera,
        "lights": lights,
    }
    return scene


def build_story_plan(
    plan_path: str | Path,
    *,
    output_dir: str | Path | None = None,
    project_root: str | Path | None = None,
) -> StoryPlanResult:
    """Build a production and every shot scene from a story plan."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    plan = load_story_plan(plan_path, project_root=root)
    catalog = load_asset_catalog(project_root=root)
    presets = load_lighting_presets(project_root=root)
    target_dir = Path(output_dir).expanduser().resolve() if output_dir is not None else plan.path.parent
    production_path = target_dir / "production.json"
    shots_dir = (target_dir / "shots").resolve()
    if plan.path.resolve() == production_path.resolve():
        raise StoryPlanError("The story plan cannot be named production.json; it would be overwritten by the build.")
    if shots_dir in plan.path.resolve().parents:
        raise StoryPlanError("The story plan cannot live inside the generated shots directory.")
    slug = slugify(target_dir.name)

    profiles = load_profiles()
    defaults = load_defaults()
    built_scenes: list[tuple[Path, dict[str, Any]]] = []
    for shot in plan.shots:
        scene = _build_shot_scene(
            plan,
            shot,
            slug=slug,
            catalog=catalog,
            presets=presets,
        )
        scene_path = target_dir / "shots" / f"{shot['id']}.json"
        try:
            validate_scene(
                scene,
                profiles=profiles,
                defaults=defaults,
                base_dir=scene_path.parent,
                project_root=root,
            )
        except SceneValidationError as exc:
            raise StoryPlanError(f"Shot '{shot['id']}' produced an invalid scene:\n{exc}") from exc
        built_scenes.append((scene_path, scene))

    production = {
        "version": "1.0",
        "metadata": copy.deepcopy(plan.metadata) | {"story_plan": plan.path.name},
        "shots": [
            {
                "id": shot["id"],
                "title": shot.get("title"),
                "description": shot.get("description"),
                "scene": f"shots/{shot['id']}.json",
            }
            for shot in plan.shots
        ],
    }

    (target_dir / "shots").mkdir(parents=True, exist_ok=True)
    for scene_path, scene in built_scenes:
        scene_path.write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    production_path.write_text(json.dumps(production, indent=2) + "\n", encoding="utf-8")

    validated_production = validate_production_file(production_path)
    preflight_production(validated_production, "preview", output_dir=target_dir)
    preflight_production(validated_production, "final", output_dir=target_dir)

    return StoryPlanResult(
        plan=plan,
        output_dir=target_dir,
        production_path=production_path,
        scene_paths=[path for path, _ in built_scenes],
    )
