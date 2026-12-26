"""Balloon-simple mesh construction inside Blender.

Every object is generated from data.  No scene text is ever passed to
``eval``, ``exec``, or a Blender Python expression.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy

from orchestrator.config import PROJECT_ROOT
from scene_engine.materials import MaterialLibrary, assign_material


@dataclass
class BuiltObject:
    """A logical scene object and the Blender objects that realize it."""

    spec_id: str
    root: Any
    meshes: list[Any] = field(default_factory=list)
    imported: bool = False
    pass_index: int = 0


def _link_to_scene_root(obj: Any) -> None:
    scene_collection = bpy.context.scene.collection
    for collection in list(obj.users_collection):
        collection.objects.unlink(obj)
    scene_collection.objects.link(obj)


def _set_base_transform(obj: Any, spec: dict[str, Any]) -> None:
    obj.rotation_mode = "XYZ"
    obj.location = [float(value) for value in spec.get("position", [0.0, 0.0, 0.0])]
    obj.rotation_euler = [math.radians(float(value)) for value in spec.get("rotation", [0.0, 0.0, 0.0])]
    obj.scale = [float(value) for value in spec.get("scale", [1.0, 1.0, 1.0])]


def _set_pass_index(obj: Any, value: int) -> None:
    obj.pass_index = int(value)


def _ensure_uvs(obj: Any) -> None:
    """Give an untextured mesh a simple box projection.

    Imported assets normally carry UVs.  Custom meshes and some imports do
    not.  A texture-material override would otherwise have no coordinates.
    Existing UVs are never replaced.
    """
    if getattr(obj, "type", None) != "MESH":
        return
    mesh = obj.data
    if getattr(mesh, "uv_layers", None) and len(mesh.uv_layers) > 0:
        return
    if not mesh.vertices or not mesh.polygons:
        return
    uv_layer = mesh.uv_layers.new(name="UVMap")
    axes = {
        "x": [float(vertex.co[0]) for vertex in mesh.vertices],
        "y": [float(vertex.co[1]) for vertex in mesh.vertices],
        "z": [float(vertex.co[2]) for vertex in mesh.vertices],
    }
    lows = {axis: min(values) for axis, values in axes.items()}
    spans = {
        axis: max(max(values) - lows[axis], 1e-6)
        for axis, values in axes.items()
    }
    index = {"x": 0, "y": 1, "z": 2}
    for polygon in mesh.polygons:
        normal = polygon.normal
        ax = abs(float(normal[0]))
        ay = abs(float(normal[1]))
        az = abs(float(normal[2]))
        if ax >= ay and ax >= az:
            projection = ("y", "z")
        elif ay >= ax and ay >= az:
            projection = ("x", "z")
        else:
            projection = ("x", "y")
        for loop_index in polygon.loop_indices:
            vertex = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            u = (float(vertex[index[projection[0]]]) - lows[projection[0]]) / spans[projection[0]]
            v = (float(vertex[index[projection[1]]]) - lows[projection[1]]) / spans[projection[1]]
            uv_layer.data[loop_index].uv = (u, v)


def _make_smooth(obj: Any, *, auto_smooth: bool = False, smooth: bool = True) -> None:
    if obj.type != "MESH":
        return
    for polygon in obj.data.polygons:
        polygon.use_smooth = bool(smooth)
    if smooth and auto_smooth:
        obj.data.use_auto_smooth = True
        obj.data.auto_smooth_angle = math.radians(40.0)
    elif hasattr(obj.data, "use_auto_smooth"):
        obj.data.use_auto_smooth = False


def _apply_shading(obj: Any, object_type: str, spec: dict[str, Any]) -> None:
    shading = spec.get("shading", "auto")
    if shading == "auto":
        if object_type in ("sphere", "torus"):
            _make_smooth(obj)
        elif object_type in ("cylinder", "cone"):
            _make_smooth(obj, auto_smooth=True)
        return
    _make_smooth(obj, auto_smooth=object_type in ("cylinder", "cone"), smooth=shading == "smooth")


def _add_primitive(object_type: str, params: dict[str, Any]) -> Any:
    if object_type == "cube":
        bpy.ops.mesh.primitive_cube_add(size=float(params["size"]))
    elif object_type == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=int(params["segments"]),
            ring_count=int(params["rings"]),
            radius=float(params["radius"]),
        )
    elif object_type == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=int(params["vertices"]),
            radius=float(params["radius"]),
            depth=float(params["depth"]),
        )
    elif object_type == "plane":
        bpy.ops.mesh.primitive_plane_add(size=float(params["size"]))
    elif object_type == "cone":
        bpy.ops.mesh.primitive_cone_add(
            vertices=int(params["vertices"]),
            radius1=float(params["radius1"]),
            radius2=float(params["radius2"]),
            depth=float(params["depth"]),
        )
    elif object_type == "torus":
        bpy.ops.mesh.primitive_torus_add(
            major_segments=int(params["major_segments"]),
            minor_segments=int(params["minor_segments"]),
            major_radius=float(params["major_radius"]),
            minor_radius=float(params["minor_radius"]),
        )
    else:
        raise ValueError(f"Unsupported primitive type '{object_type}'")
    obj = bpy.context.object
    if obj is None:
        raise RuntimeError(f"Blender did not create an object for primitive '{object_type}'")
    _link_to_scene_root(obj)
    if object_type in ("sphere", "torus"):
        _make_smooth(obj)
    elif object_type in ("cylinder", "cone"):
        _make_smooth(obj, auto_smooth=True)
    return obj


def _add_custom_mesh(params: dict[str, Any]) -> Any:
    vertices = [[float(value) for value in point] for point in params["vertices"]]
    faces = [[int(index) for index in face] for face in params["faces"]]
    mesh = bpy.data.meshes.new("ai3d_custom_mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.validate(verbose=False)
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("ai3d_custom", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _resolve_import_path(relative_path: str, base_dir: Path | None, project_root: Path) -> Path:
    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(base_dir / relative_path)
    candidates.append(project_root / relative_path)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(
        f"Imported model '{relative_path}' was not found relative to "
        f"{base_dir if base_dir is not None else project_root} or {project_root}"
    )


def _import_operator(path: Path) -> Any:
    suffix = path.suffix.lower()
    if suffix == ".obj":
        return bpy.ops.wm.obj_import
    if suffix == ".fbx":
        return bpy.ops.import_scene.fbx
    if suffix in (".glb", ".gltf"):
        return bpy.ops.import_scene.gltf
    if suffix == ".stl":
        return bpy.ops.import_mesh.stl
    if suffix == ".ply":
        return bpy.ops.import_mesh.ply
    raise ValueError(f"Unsupported imported model format: {suffix}")


@dataclass
class ImportedModel:
    """An imported asset and the Blender objects that make up one scene object."""

    root: Any
    meshes: list[Any]
    preserved: bool


def _available_nla_clips(objects: list[Any]) -> list[str]:
    names: list[str] = []
    for obj in objects:
        animation_data = getattr(obj, "animation_data", None)
        if not animation_data:
            continue
        for track in animation_data.nla_tracks:
            if track.strips and track.name not in names:
                names.append(track.name)
    return names


def _repeat_nla_strip(strip: Any, frame_end: int) -> None:
    length = float(strip.frame_end - strip.frame_start)
    if length <= 0:
        return
    strip.repeat = max(1.0, math.ceil((float(frame_end) - float(strip.frame_start)) / length))


def _select_imported_animation(
    objects: list[Any],
    params: dict[str, Any],
    *,
    path: Path,
    frame_end: int,
) -> None:
    """Choose one imported NLA clip, or disable imported animation.

    glTF animations become NLA tracks named after the animation. Leaving the
    importer's default active action can play an unrelated clip, so a selected
    NLA track is isolated and all active actions are cleared.
    """
    requested_present = "animation" in params
    requested = params.get("animation")
    loop = bool(params.get("loop", False))
    clips = _available_nla_clips(objects)

    if requested_present and (requested is None or requested == ""):
        for obj in objects:
            animation_data = getattr(obj, "animation_data", None)
            if not animation_data:
                continue
            animation_data.action = None
            for track in animation_data.nla_tracks:
                track.mute = True
        return

    if requested_present:
        if not isinstance(requested, str) or requested not in clips:
            available = ", ".join(clips) if clips else "none"
            raise ValueError(
                f"Animation clip {requested!r} was not found in {path.name}. "
                f"Available imported clips: {available}"
            )
        selected = requested
    elif clips:
        selected = clips[0]
    else:
        if loop:
            # A format that imports a single active action instead of NLA
            # tracks can still loop that action.
            for obj in objects:
                animation_data = getattr(obj, "animation_data", None)
                action = getattr(animation_data, "action", None) if animation_data else None
                if action is None:
                    continue
                for fcurve in action.fcurves:
                    fcurve.extrapolation = "CYCLIC"
        return

    for obj in objects:
        animation_data = getattr(obj, "animation_data", None)
        if not animation_data:
            continue
        animation_data.action = None
        for track in animation_data.nla_tracks:
            track.mute = track.name != selected
            if track.name == selected and loop:
                for strip in track.strips:
                    _repeat_nla_strip(strip, frame_end)


def _remove_objects(objects: list[Any]) -> None:
    for obj in list(objects):
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)


def _preserve_import(
    new_objects: list[Any],
    meshes: list[Any],
    *,
    params: dict[str, Any],
    path: Path,
    frame_end: int,
) -> ImportedModel:
    # Imported cameras and lights must not override the scene camera or lights.
    remove = [obj for obj in new_objects if obj.type in ("CAMERA", "LIGHT", "SPEAKER")]
    remaining = [obj for obj in new_objects if obj not in remove]
    _remove_objects(remove)
    remaining_set = set(remaining)

    root = bpy.data.objects.new("ai3d_import_root", None)
    bpy.context.scene.collection.objects.link(root)
    for obj in remaining:
        if obj.parent is None or obj.parent not in remaining_set:
            world = obj.matrix_world.copy()
            obj.parent = root
            obj.matrix_world = world
            _link_to_scene_root(obj)

    _select_imported_animation(remaining, params, path=path, frame_end=frame_end)
    bpy.context.view_layer.update()
    return ImportedModel(root=root, meshes=meshes, preserved=True)


def _flatten_import(
    new_objects: list[Any],
    meshes: list[Any],
    new_names: list[str],
) -> ImportedModel:
    # A rigged file may be flattened on request.  Remove the armature modifier
    # before joining so the geometry is the rest mesh and no dangling modifier
    # is left on the single object.
    for mesh_obj in meshes:
        for modifier in list(mesh_obj.modifiers):
            if modifier.type == "ARMATURE":
                mesh_obj.modifiers.remove(modifier)

    for mesh_obj in meshes:
        world = mesh_obj.matrix_world.copy()
        mesh_obj.parent = None
        mesh_obj.matrix_world = world
    bpy.ops.object.select_all(action="DESELECT")
    for mesh_obj in meshes:
        mesh_obj.select_set(True)
    root = meshes[0]
    keep_name = root.name
    bpy.context.view_layer.objects.active = root
    if len(meshes) > 1:
        bpy.ops.object.join()
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    _link_to_scene_root(root)
    root.animation_data_clear()

    for name in new_names:
        if name == keep_name:
            continue
        other = bpy.data.objects.get(name)
        if other is not None:
            bpy.data.objects.remove(other, do_unlink=True)
    root = bpy.data.objects.get(keep_name) or root
    return ImportedModel(root=root, meshes=[root], preserved=False)


def _import_model(
    spec: dict[str, Any],
    base_dir: Path | None,
    project_root: Path,
    *,
    frame_end: int,
) -> ImportedModel:
    path = _resolve_import_path(spec["params"]["path"], base_dir, project_root)
    before = set(bpy.data.objects)
    bpy.ops.object.select_all(action="DESELECT")
    operator = _import_operator(path)
    operator(filepath=str(path))
    bpy.context.view_layer.update()
    new_objects = [obj for obj in bpy.data.objects if obj not in before]
    meshes = [obj for obj in new_objects if obj.type == "MESH"]
    if not meshes:
        _remove_objects(new_objects)
        raise RuntimeError(f"Imported model contains no mesh objects: {path}")

    new_names = [obj.name for obj in new_objects]
    has_armature = any(obj.type == "ARMATURE" for obj in new_objects)
    has_animation = any(
        getattr(obj, "animation_data", None) is not None
        and (
            getattr(obj.animation_data, "action", None) is not None
            or len(obj.animation_data.nla_tracks) > 0
        )
        for obj in new_objects
    )
    params = spec.get("params", {})
    preserve_value = params.get("preserve_hierarchy")
    preserve = bool(preserve_value) if preserve_value is not None else (has_armature or has_animation)
    if not preserve and "animation" in params and params.get("animation") not in (None, ""):
        _remove_objects(new_objects)
        raise ValueError(
            f"Imported model {path.name} has preserve_hierarchy=false, so its animation clip "
            f"{params.get('animation')!r} cannot be played."
        )

    if preserve:
        return _preserve_import(
            new_objects,
            meshes,
            params=params,
            path=path,
            frame_end=frame_end,
        )
    return _flatten_import(new_objects, meshes, new_names)


def build_objects(
    scene: dict[str, Any],
    library: MaterialLibrary,
    *,
    base_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    frame_end: int,
) -> dict[str, BuiltObject]:
    """Create all scene objects and return them keyed by logical ID."""
    scene_collection = bpy.context.scene.collection
    source_dir = Path(base_dir).expanduser().resolve() if base_dir is not None else None
    project_path = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    built: dict[str, BuiltObject] = {}

    for index, spec in enumerate(scene.get("objects", []), start=1):
        object_type = spec["type"]
        params = spec.get("params", {})
        imported = object_type == "imported_model"
        if imported:
            imported_model = _import_model(
                spec,
                source_dir,
                project_path,
                frame_end=frame_end,
            )
            root = imported_model.root
            mesh_objects = imported_model.meshes
        elif object_type == "custom_mesh":
            root = _add_custom_mesh(params)
            mesh_objects = [root]
        else:
            root = _add_primitive(object_type, params)
            mesh_objects = [root]

        root.name = spec["id"]
        if root.name != spec["id"]:
            root.name = f"{spec['id']}_{index}"
        for mesh_obj in mesh_objects:
            _apply_shading(mesh_obj, object_type, spec)
            _ensure_uvs(mesh_obj)
            _set_pass_index(mesh_obj, index)
            mesh_obj.hide_render = not bool(spec.get("visible", True))
            mesh_obj.hide_viewport = not bool(spec.get("visible", True))
        _set_base_transform(root, spec)
        root.hide_render = not bool(spec.get("visible", True))
        root.hide_viewport = not bool(spec.get("visible", True))

        material = library.for_object(spec, use_default=not imported)
        if imported:
            if material is not None:
                for mesh_obj in mesh_objects:
                    assign_material(mesh_obj, material)
            else:
                # Keep the imported material slots when the scene does not
                # explicitly assign a material.  Fall back to gray only for a
                # mesh that arrived with no materials at all.
                for mesh_obj in mesh_objects:
                    if not getattr(mesh_obj.data, "materials", None):
                        assign_material(mesh_obj, library.default)
        else:
            assign_material(root, material)
        built[spec["id"]] = BuiltObject(
            spec_id=spec["id"],
            root=root,
            meshes=mesh_objects,
            imported=imported,
            pass_index=index,
        )

    # Use the scene root collection for every object.  Operators normally do
    # this already; this is a guard for imported files and unusual contexts.
    for item in built.values():
        _link_to_scene_root(item.root)
        for mesh_obj in item.meshes:
            _link_to_scene_root(mesh_obj)
    return built
