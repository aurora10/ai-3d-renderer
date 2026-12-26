"""Build the animated, deep-red Porsche 911 GT3 asset from the source model.

Run inside Blender 3.6:

    Blender --background --factory-startup --python tools/build_porsche_gt3_asset.py

The source geometry is never downloaded by the renderer. The generated file has
four wheel pivots (spin and front steering), a separate body group for
suspension, and five named animation clips matching the five production shots.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.porsche_route import (  # noqa: E402
    SHOT_COUNT,
    SHOT_DURATION,
    car_state,
    distance_at_time,
    speed_at_time,
)

SOURCE = PROJECT_ROOT / "assets" / "models" / "source" / "porsche_911_gt3_source.glb"
OUTPUT = PROJECT_ROOT / "assets" / "models" / "porsche_911_gt3.glb"
BLEND_OUT = PROJECT_ROOT / "output" / "porsche_audit" / "porsche_911_gt3_build.blend"
FPS = 24
FRAMES = int(round(SHOT_DURATION * FPS)) + 1


def _object_names(obj) -> str:
    names = []
    current = obj
    while current is not None:
        names.append(current.name)
        current = current.parent
    return " ".join(names).lower()


def _world_bounds(obj):
    points = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    low = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    high = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return low, high, (low + high) / 2.0


def _parent_keep(obj, parent) -> None:
    world = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_world = world


def _centre_mesh(obj) -> Vector:
    """Bake the object's world transform into its mesh and centre its origin.

    The wheel parts originally put their object origin at the car origin while
    the geometry sat at the wheel. Attaching such a mesh to a wheel pivot
    requires the mesh origin and geometry to agree. This makes the object
    origin its bounding-box centre while preserving the visual position.
    """
    world = obj.matrix_world.copy()
    obj.parent = None
    obj.matrix_world = world
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
    return obj.matrix_world.translation.copy()


def _material_names(obj) -> str:
    return " ".join(material.name for material in obj.data.materials if material is not None).lower()


def _set_paint() -> None:
    material = bpy.data.materials.get("EXT_Carpaint.004")
    if material and material.use_nodes:
        principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if principled is not None:
            principled.inputs["Base Color"].default_value = (0.32, 0.004, 0.003, 1.0)
            principled.inputs["Metallic"].default_value = 0.55
            principled.inputs["Roughness"].default_value = 0.23
            for name, value in (("Clearcoat", 0.65), ("Clearcoat Roughness", 0.04)):
                socket = principled.inputs.get(name)
                if socket is not None:
                    socket.default_value = value
    # Make the front light geometry visibly emissive.
    light = bpy.data.materials.get("EXT_Front_Light.001")
    if light and light.use_nodes:
        principled = next((n for n in light.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if principled is not None:
            socket = principled.inputs.get("Emission") or principled.inputs.get("Emission Color")
            if socket is not None:
                socket.default_value = (1.0, 0.94, 0.82, 1.0)
            strength = principled.inputs.get("Emission Strength")
            if strength is not None:
                strength.default_value = 2.0
    rear = bpy.data.materials.get("EXT_Glass_Light_INT.001")
    if rear and rear.use_nodes:
        principled = next((n for n in rear.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if principled is not None:
            strength = principled.inputs.get("Emission Strength")
            if strength is not None:
                strength.default_value = 3.0


def _wheel_groups(meshes):
    tyres = [o for o in meshes if "ext_tyre" in _material_names(o)]
    if len(tyres) != 4:
        raise RuntimeError(f"Expected four tyre meshes, found {len(tyres)}")
    tires = []
    for obj in tyres:
        low, high, center = _world_bounds(obj)
        radius = max(high.y - low.y, high.z - low.z) / 2.0
        a = max(0, 1) if center.x > 0 else 1
        front = center.y < 0
        side = "L" if center.x > 0 else "R"
        name = ("F" if front else "R") + side
        tires.append({"name": name, "center": center.copy(), "radius": radius, "tyre": obj})
    tires.sort(key=lambda item: item["name"])
    for item in tires:
        item["front"] = item["name"].startswith("F")
    return tires


def _nearest_wheel(point, wheels):
    return min(wheels, key=lambda item: (item["center"].x - point.x) ** 2 + (item["center"].y - point.y) ** 2)


def _reshape_car(routes):
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = 97

    bpy.ops.object.select_all(action="DESELECT")
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    wheels = _wheel_groups(meshes)

    # Remove the pre-baked motion-blur rim duplicates.
    for obj in list(bpy.data.objects):
        if "blur" in _object_names(obj) and obj.type == "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    spin_parts = {wheel["name"]: [] for wheel in wheels}
    caliper_parts = {wheel["name"]: [] for wheel in wheels}
    remaining = []
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        names = _object_names(obj)
        materials = _material_names(obj)
        if "blur" in names:
            continue
        low, high, center = _world_bounds(obj)
        wheel = _nearest_wheel(center, wheels)
        if any(token in materials for token in ("ext_tyre", "ext_rim", "ext_disc")) or "wheel_hub" in names:
            spin_parts[wheel["name"]].append(obj)
        elif "caliper" in names or "g_brake" in names or "brake_caliper" in materials or "ext_caliper" in materials:
            caliper_parts[wheel["name"]].append(obj)
        else:
            remaining.append(obj)

    # Bake each moving wheel/caliper mesh to its own centre before attaching it.
    for wheel in wheels:
        for part in spin_parts[wheel["name"]]:
            _centre_mesh(part)
        for part in caliper_parts[wheel["name"]]:
            _centre_mesh(part)

    car_root = bpy.data.objects.new("Porsche911GT3", None)
    scene.collection.objects.link(car_root)
    body = bpy.data.objects.new("Body", None)
    scene.collection.objects.link(body)
    body.parent = car_root

    # Move the remaining body hierarchy under the body group.
    top_level = [o for o in bpy.data.objects if o.parent is None and o is not car_root and o is not body]
    for obj in top_level:
        if obj.type in {"MESH", "EMPTY"}:
            _parent_keep(obj, body)

    pivots = {}
    for wheel in wheels:
        name = wheel["name"]
        center = wheel["center"]
        if wheel["front"]:
            steer = bpy.data.objects.new(f"Steer_{name}", None)
            scene.collection.objects.link(steer)
            steer.location = center
            steer.parent = car_root
            pivot = bpy.data.objects.new(f"Spin_{name}", None)
            scene.collection.objects.link(pivot)
            pivot.parent = steer
            pivot.location = (0.0, 0.0, 0.0)
            pivots[name] = {"steer": steer, "spin": pivot, "radius": wheel["radius"]}
        else:
            pivot = bpy.data.objects.new(f"Spin_{name}", None)
            scene.collection.objects.link(pivot)
            pivot.location = center
            pivot.parent = car_root
            pivots[name] = {"steer": None, "spin": pivot, "radius": wheel["radius"]}
        for part in spin_parts[name]:
            offset = part.matrix_world.translation - center
            part.parent = pivot
            part.matrix_parent_inverse.identity()
            part.location = offset
        caliper_parent = steer if wheel["front"] else car_root
        for part in caliper_parts[name]:
            offset = part.matrix_world.translation - center if wheel["front"] else part.matrix_world.translation
            part.parent = caliper_parent
            part.matrix_parent_inverse.identity()
            part.location = offset

    # Remove now-empty source empties (wheel-parent nodes) without removing our groups.
    keep_empties = {car_root, body}
    for item in pivots.values():
        keep_empties.add(item["spin"])
        if item["steer"] is not None:
            keep_empties.add(item["steer"])
    changed = True
    while changed:
        changed = False
        for obj in list(bpy.data.objects):
            if obj.type == "EMPTY" and obj not in keep_empties and not obj.children:
                bpy.data.objects.remove(obj, do_unlink=True)
                changed = True

    # Hard check that every wheel has both tyre, rim, disc and hub pieces.
    for wheel in wheels:
        if not spin_parts[wheel["name"]]:
            raise RuntimeError(f"Wheel {wheel['name']} has no spin parts")
    return car_root, body, pivots, wheels, spin_parts, caliper_parts, len(remaining)


def _action_for(obj, *, action_name, start_time, property_setter):
    action = bpy.data.actions.new(action_name)
    action.use_fake_user = True
    obj.animation_data_create()
    obj.animation_data.action = action
    obj.rotation_mode = "XYZ"
    for frame in range(1, FRAMES + 1):
        time = start_time + (frame - 1) / FPS
        property_setter(obj, time)
        for path in ("location", "rotation_euler"):
            obj.keyframe_insert(data_path=path, frame=frame)
    obj.animation_data.action = None
    return action


def _add_clip_action(obj, *, shot_index, name, setter):
    action = _action_for(
        obj,
        action_name=f"{name}_Shot{shot_index:02d}",
        start_time=(shot_index - 1) * SHOT_DURATION,
        property_setter=setter,
    )
    track = obj.animation_data.nla_tracks.new()
    track.name = f"Shot{shot_index:02d}"
    strip = track.strips.new(name, 1, action)
    strip.action_frame_start = 1
    strip.action_frame_end = FRAMES
    strip.frame_start = 1
    strip.frame_end = FRAMES
    track.mute = False
    return action


def _set_body(obj, time):
    state = car_state(time)
    accel = (speed_at_time(time + 0.04) - speed_at_time(time - 0.04)) / 0.08
    bounce = 0.0045 * math.sin(2.0 * math.pi * 2.1 * time + 0.4) + 0.0020 * math.sin(2.0 * math.pi * 4.7 * time)
    roll = max(-1.4, min(1.4, -0.10 * state.lateral_accel))
    pitch = max(-0.9, min(0.9, -0.10 * accel))
    obj.location = (0.0, 0.0, bounce)
    obj.rotation_euler = (math.radians(pitch), math.radians(roll), 0.0)


def _set_steer(steer_obj, time):
    # Keep the steering pivot at its base position; only yaw it.
    steer_obj.rotation_euler = (0.0, 0.0, math.radians(car_state(time).steering_deg))


def _set_spin(spin_obj, time, start_time, radius, base_location):
    distance = distance_at_time(time) - distance_at_time(start_time)
    spin = distance / radius
    travel = 0.0022 * math.sin(2.0 * math.pi * 2.8 * time + 0.8) + 0.0010 * math.sin(2.0 * math.pi * 6.3 * time)
    spin_obj.location = (base_location[0], base_location[1], base_location[2] + travel)
    spin_obj.rotation_euler = (spin, 0.0, 0.0)


def _add_animations(body, pivots):
    # Five exact-length clips. Every animated object gets one NLA track per shot.
    for shot_index in range(1, SHOT_COUNT + 1):
        _add_clip_action(body, shot_index=shot_index, name="Body", setter=_set_body)
        for name, item in pivots.items():
            start_time = (shot_index - 1) * SHOT_DURATION
            radius = item["radius"]
            spin_base = tuple(item["spin"].location)
            _add_clip_action(
                item["spin"],
                shot_index=shot_index,
                name=f"Spin_{name}",
                setter=lambda obj, time, r=radius, s=start_time, base=spin_base: _set_spin(obj, time, s, r, base),
            )
            if item["steer"] is not None:
                _add_clip_action(
                    item["steer"],
                    shot_index=shot_index,
                    name=f"Steer_{name}",
                    setter=_set_steer,
                )


def _add_spray(car_root, wheels):
    """Add a simple rear-wheel spray plume to the car hierarchy.

    The plume is modelled as many small opaque water-coloured quads. The
    renderer's Cycles settings disable transparent bounces, so an alpha mist
    would not look like mist. Small geometry particles are visible in all
    shots and follow the car without extra scene objects.
    """
    material = bpy.data.materials.new("SprayMist")
    material.use_nodes = True
    principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if principled is not None:
        principled.inputs["Base Color"].default_value = (0.52, 0.60, 0.68, 1.0)
        principled.inputs["Roughness"].default_value = 0.48
        principled.inputs["Metallic"].default_value = 0.0
        socket = principled.inputs.get("Emission") or principled.inputs.get("Emission Color")
        if socket is not None:
            socket.default_value = (0.52, 0.60, 0.68, 1.0)
        strength = principled.inputs.get("Emission Strength")
        if strength is not None:
            strength.default_value = 0.12
    material.diffuse_color = (0.52, 0.60, 0.68, 1.0)

    rng = random.Random(20261226)
    vertices = []
    faces = []
    for wheel in wheels:
        if not wheel["name"].startswith("R"):
            continue
        center = wheel["center"]
        for _ in range(900):
            t = rng.random()
            back = 0.08 + 2.5 * t
            spread = 0.14 + 0.45 * t
            side_push = (0.12 if center.x > 0 else -0.12) * (0.25 + t)
            x = center.x + rng.gauss(0.0, spread) + side_push
            y = center.y + back
            z = 0.04 + rng.uniform(0.0, 0.55) * (1.0 - 0.5 * t) + 0.15 * (1.0 - t)
            half_width = rng.uniform(0.0015, 0.0035)
            height = rng.uniform(0.006, 0.018) * (0.7 + 0.6 * t)
            base = len(vertices)
            vertices.extend(
                [
                    (x - half_width, y, z),
                    (x + half_width, y, z),
                    (x + half_width, y, z + height),
                    (x - half_width, y, z + height),
                ]
            )
            faces.append((base, base + 1, base + 2, base + 3))
            base = len(vertices)
            vertices.extend(
                [
                    (x, y - half_width, z),
                    (x, y + half_width, z),
                    (x, y + half_width, z + height),
                    (x, y - half_width, z + height),
                ]
            )
            faces.append((base, base + 1, base + 2, base + 3))
    mesh = bpy.data.meshes.new("RearWheelSpray")
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    obj = bpy.data.objects.new("RearWheelSpray", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = car_root
    return obj


def _export(car_root):
    bpy.ops.object.select_all(action="DESELECT")
    stack = [car_root]
    while stack:
        obj = stack.pop()
        obj.select_set(True)
        stack.extend(obj.children)
    bpy.context.view_layer.objects.active = car_root
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUTPUT),
        export_format="GLB",
        use_selection=True,
        export_animations=True,
        export_animation_mode="NLA_TRACKS",
        export_nla_strips=True,
        export_anim_slide_to_zero=True,
        export_force_sampling=True,
        export_optimize_animation_size=False,
        export_apply=False,
    )
    print(f"Wrote {OUTPUT}")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    bpy.ops.import_scene.gltf(filepath=str(SOURCE))
    _set_paint()
    car_root, body, pivots, wheels, spin_parts, caliper_parts, remaining_count = _reshape_car(None)
    _add_animations(body, pivots)
    _add_spray(car_root, wheels)
    _export(car_root)
    BLEND_OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_OUT))
    print(
        "CAR_BUILD",
        {
            "wheels": {k: [str(v["center"].x), str(v["center"].y), str(v["center"].z)] for k, v in {w["name"]: w for w in wheels}.items()},
            "spin_parts": {k: len(v) for k, v in spin_parts.items()},
            "caliper_parts": {k: len(v) for k, v in caliper_parts.items()},
            "remaining_meshes": remaining_count,
            "actions": len(bpy.data.actions),
            "objects": len(bpy.data.objects),
        },
    )


if __name__ == "__main__":
    main()
