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


def _import_model(spec: dict[str, Any], base_dir: Path | None, project_root: Path) -> Any:
    path = _resolve_import_path(spec["params"]["path"], base_dir, project_root)
    before = set(bpy.data.objects)
    bpy.ops.object.select_all(action="DESELECT")
    operator = _import_operator(path)
    operator(filepath=str(path))
    bpy.context.view_layer.update()
    new_objects = [obj for obj in bpy.data.objects if obj not in before]
    meshes = [obj for obj in new_objects if obj.type == "MESH"]
    if not meshes:
        for obj in new_objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        raise RuntimeError(f"Imported model contains no mesh objects: {path}")

    # Save names before joining: Blender invalidates the Python structs of
    # meshes consumed by object.join(), so accessing obj.name afterwards raises
    # ReferenceError.  Name lookup is stable and works for all imported types.
    new_names = [obj.name for obj in new_objects]

    # Flatten the import to a single mesh.  This gives one object ID, one
    # pass index and straightforward object-level animation.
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
    # Preserve the file's own orientation and scale by baking its transform
    # into the mesh.  Some glTF files express their real-world size with a
    # node scale; replacing that scale with the scene's scale would shrink
    # the car.  After this step the scene transform is the only transform.
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    _link_to_scene_root(root)

    for name in new_names:
        if name == keep_name:
            continue
        # Joined meshes are gone already; remove imported empties/lights/etc.
        other = bpy.data.objects.get(name)
        if other is not None:
            bpy.data.objects.remove(other, do_unlink=True)
    # The joined object is the only mesh kept.  Look it up again by name in
    # case the join operation replaced it.
    root = bpy.data.objects.get(keep_name) or root
    return root


def build_objects(
    scene: dict[str, Any],
    library: MaterialLibrary,
    *,
    base_dir: str | Path | None = None,
    project_root: str | Path | None = None,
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
            root = _import_model(spec, source_dir, project_path)
        elif object_type == "custom_mesh":
            root = _add_custom_mesh(params)
        else:
            root = _add_primitive(object_type, params)

        root.name = spec["id"]
        if root.name != spec["id"]:
            root.name = f"{spec['id']}_{index}"
        _apply_shading(root, object_type, spec)
        _set_base_transform(root, spec)
        _set_pass_index(root, index)
        root.hide_render = not bool(spec.get("visible", True))
        root.hide_viewport = not bool(spec.get("visible", True))
        material = library.for_object(spec, use_default=not imported)
        if imported and material is None:
            # Keep the imported material slots when the scene does not
            # explicitly assign a material.  Fall back to the default gray if
            # the file had no materials at all.
            if not getattr(root.data, "materials", None):
                material = library.default
        assign_material(root, material)
        built[spec["id"]] = BuiltObject(
            spec_id=spec["id"],
            root=root,
            meshes=[root],
            imported=imported,
            pass_index=index,
        )

    # Use the scene root collection for every object.  Operators normally do
    # this already; this is a guard for imported files and unusual contexts.
    for item in built.values():
        _link_to_scene_root(item.root)
    return built
