"""Build the low-poly assets for the monkey story scene.

Run from the project root with Blender 3.6.x:

    blender --background --factory-startup --python tools/build_story_assets.py

The outputs are written to ``assets/models/story/``.  These are original
project assets: they use Blender's built-in Suzanne mesh plus procedural
geometry and plain materials.  No external model or texture is downloaded.
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
from mathutils import Vector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "assets" / "models" / "story"


def srgb_to_linear(value: float) -> float:
    value = value / 255.0
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def rgba(hex_color: str) -> tuple[float, float, float, float]:
    value = hex_color.lstrip("#")
    return tuple(srgb_to_linear(int(value[index : index + 2], 16)) for index in (0, 2, 4)) + (1.0,)  # type: ignore[return-value]


def make_material(
    name: str,
    color: str,
    *,
    roughness: float = 0.7,
    metallic: float = 0.0,
    emission: str | None = None,
    emission_strength: float = 0.0,
):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba(color)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None:
        for key in ("Emission", "Emission Color"):
            if key in bsdf.inputs:
                bsdf.inputs[key].default_value = rgba(emission)
                break
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return material


def assign_material(obj, material, *, smooth: bool = True):
    obj.data.materials.append(material)
    if smooth and hasattr(obj.data, "polygons"):
        for polygon in obj.data.polygons:
            polygon.use_smooth = True
    return obj


def add_uv_sphere(name, location, scale, material, *, smooth=True, segments=24, rings=12):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments,
        ring_count=rings,
        radius=1.0,
        location=location,
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    assign_material(obj, material, smooth=smooth)
    return obj


def add_ico_sphere(name, location, radius, material, *, subdivisions=2, scale=None):
    bpy.ops.mesh.primitive_ico_sphere_add(
        subdivisions=subdivisions,
        radius=radius,
        location=location,
    )
    obj = bpy.context.object
    obj.name = name
    if scale is not None:
        obj.scale = scale
    assign_material(obj, material, smooth=True)
    return obj


def add_cube(name, location, scale, material, *, smooth=False):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    assign_material(obj, material, smooth=smooth)
    return obj


def add_cylinder_between(name, start, end, radius, material, *, vertices=12):
    start = Vector(start)
    end = Vector(end)
    direction = end - start
    length = direction.length
    if length < 1e-8:
        return None
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=length,
        location=(start + end) / 2.0,
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    assign_material(obj, material, smooth=True)
    return obj


def add_limb(name, joints, radius, material, end_material):
    parts = []
    for index, (start, end) in enumerate(zip(joints, joints[1:])):
        part = add_cylinder_between(f"{name}_segment_{index}", start, end, radius, material)
        if part is not None:
            parts.append(part)
    for index, joint in enumerate(joints):
        if index == 0:
            size = radius
            joint_material = material
        elif index == len(joints) - 1:
            size = radius * 1.35
            joint_material = end_material
        else:
            size = radius
            joint_material = material
        parts.append(
            add_uv_sphere(
                f"{name}_joint_{index}",
                joint,
                (size, size, size),
                joint_material,
                segments=14,
                rings=8,
            )
        )
    return parts


def add_curve_tail(points, material, *, bevel_depth=0.045):
    curve = bpy.data.curves.new("tail_curve", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = bevel_depth
    curve.bevel_resolution = 2
    curve.resolution_u = 8
    curve.use_fill_caps = True
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for point, coordinate in zip(spline.bezier_points, points):
        point.co = coordinate
        point.handle_left_type = "AUTO"
        point.handle_right_type = "AUTO"
    obj = bpy.data.objects.new("tail", curve)
    bpy.context.collection.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.object
    obj.name = "tail"
    assign_material(obj, material, smooth=True)
    return obj


def join_parts(parts, name, *, origin_cursor=(0.0, 0.0, 0.0), geometry_origin=False):
    bpy.ops.object.select_all(action="DESELECT")
    for part in parts:
        part.select_set(True)
    root = parts[0]
    bpy.context.view_layer.objects.active = root
    bpy.ops.object.join()
    root = bpy.context.object
    root.name = name
    if geometry_origin:
        bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
    else:
        bpy.context.scene.cursor.location = origin_cursor
        bpy.ops.object.origin_set(type="ORIGIN_CURSOR", center="MEDIAN")
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    return root


def export_asset(root, filename):
    path = OUTPUT_DIR / filename
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
    )
    print(f"wrote {path}")


def build_monkey(pose: str, filename: str, fur: str, face: str):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = {
        "fur": make_material("fur", fur, roughness=0.85),
        "face": make_material("face", face, roughness=0.75),
        "eye": make_material("eye", "#080808", roughness=0.2),
    }

    if pose == "ride":
        body_center = (0.0, 0.0, 0.39)
        body_scale = (0.31, 0.26, 0.41)
        head_center = (0.0, 0.0, 0.94)
        head_scale = 0.235
        shoulders = [(-0.26, -0.01, 0.61), (0.26, -0.01, 0.61)]
        hands = [(-0.26, -0.56, 0.40), (0.26, -0.56, 0.40)]
        hips = [(-0.17, 0.0, 0.03), (0.17, 0.0, 0.03)]
        feet = [(-0.25, -0.23, -0.28), (0.25, -0.23, -0.28)]
        knees = [(-0.22, -0.20, -0.12), (0.22, -0.20, -0.12)]
        tail_points = [
            (0.17, 0.17, 0.14),
            (0.38, 0.29, 0.25),
            (0.49, 0.33, 0.50),
            (0.45, 0.29, 0.72),
        ]
        belly_y = -0.18
    else:
        body_center = (0.0, 0.0, 0.93)
        body_scale = (0.31, 0.26, 0.47)
        head_center = (0.0, 0.0, 1.49)
        head_scale = 0.235
        tail_points = [
            (0.18, 0.17, 0.63),
            (0.37, 0.28, 0.76),
            (0.52, 0.33, 0.61),
            (0.55, 0.29, 0.40),
            (0.47, 0.25, 0.25),
        ]
        belly_y = -0.20
        if pose == "climb":
            shoulders = [(-0.27, 0.0, 1.18), (0.27, 0.0, 1.18)]
            hands = [(-0.43, -0.14, 1.66), (0.43, -0.14, 1.66)]
            hips = [(-0.16, 0.0, 0.63), (0.16, 0.0, 0.63)]
            knees = [(-0.24, -0.13, 0.38), (0.24, -0.13, 0.38)]
            feet = [(-0.18, -0.05, 0.10), (0.18, -0.05, 0.10)]
        elif pose == "ground":
            shoulders = [(-0.27, 0.0, 1.18), (0.27, 0.0, 1.18)]
            hands = [(-0.54, -0.08, 1.38), (0.54, -0.08, 1.38)]
            hips = [(-0.16, 0.0, 0.63), (0.16, 0.0, 0.63)]
            knees = [(-0.19, -0.04, 0.34), (0.19, -0.04, 0.34)]
            feet = [(-0.20, -0.08, 0.06), (0.20, -0.08, 0.06)]
        else:
            raise ValueError(pose)

    parts = [
        add_uv_sphere("body", body_center, body_scale, materials["fur"]),
        add_uv_sphere(
            "belly",
            (0.0, belly_y, body_center[2]),
            (body_scale[0] * 0.64, 0.065, body_scale[2] * 0.68),
            materials["face"],
        ),
    ]

    bpy.ops.mesh.primitive_monkey_add(location=head_center)
    head = bpy.context.object
    head.name = "head"
    head.scale = (head_scale, head_scale, head_scale)
    assign_material(head, materials["face"], smooth=True)
    parts.append(head)
    eye_y = head_center[1] - 0.185 * (head_scale / 0.24)
    eye_z = head_center[2] + 0.08 * (head_scale / 0.24)
    for side, x_offset in (("l", -0.085), ("r", 0.085)):
        parts.append(
            add_uv_sphere(
                f"eye_{side}",
                (head_center[0] + x_offset * (head_scale / 0.24), eye_y, eye_z),
                (0.031, 0.031, 0.031),
                materials["eye"],
                segments=14,
                rings=8,
            )
        )

    for side, (shoulder, hand) in enumerate(zip(shoulders, hands)):
        elbow = (
            (shoulder[0] + hand[0]) / 2.0,
            min(shoulder[1], hand[1]) - 0.05,
            (shoulder[2] + hand[2]) / 2.0,
        )
        parts.extend(
            add_limb(
                f"arm_{side}",
                [shoulder, elbow, hand],
                0.060,
                materials["fur"],
                materials["face"],
            )
        )
    for side, (hip, knee, foot) in enumerate(zip(hips, knees, feet)):
        parts.extend(
            add_limb(
                f"leg_{side}",
                [hip, knee, foot],
                0.067,
                materials["fur"],
                materials["face"],
            )
        )

    parts.append(add_curve_tail(tail_points, materials["fur"]))
    root = join_parts(parts, filename.removesuffix(".glb"))
    export_asset(root, filename)


def build_tree():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark = make_material("bark", "#5B3B22", roughness=0.95)
    leaves_dark = make_material("leaves_dark", "#2E6B3A", roughness=0.9)
    leaves_light = make_material("leaves_light", "#3E844B", roughness=0.9)

    parts = []
    bpy.ops.mesh.primitive_cone_add(
        vertices=14,
        radius1=0.52,
        radius2=0.27,
        depth=4.4,
        location=(0.0, 0.0, 2.2),
    )
    trunk = bpy.context.object
    trunk.name = "trunk"
    assign_material(trunk, bark, smooth=True)
    parts.append(trunk)

    branches = [
        ((0.10, 0.0, 3.25), (1.05, -0.35, 3.62), 0.105),
        ((-0.10, 0.0, 3.85), (-0.95, 0.22, 4.25), 0.095),
        ((0.0, 0.0, 4.10), (0.55, -0.35, 4.55), 0.085),
    ]
    for index, (start, end, radius) in enumerate(branches):
        part = add_cylinder_between(f"branch_{index}", start, end, radius, bark)
        if part:
            parts.append(part)

    leaf_specs = [
        ((0.35, 0.0, 5.25), 1.12, leaves_dark),
        ((-0.62, 0.22, 5.08), 0.96, leaves_light),
        ((0.28, -0.27, 5.86), 0.86, leaves_dark),
        ((0.95, 0.20, 4.82), 0.64, leaves_light),
        ((-0.48, -0.25, 5.70), 0.64, leaves_dark),
        ((0.08, 0.38, 4.75), 0.50, leaves_light),
    ]
    for index, (location, radius, material) in enumerate(leaf_specs):
        parts.append(
            add_ico_sphere(
                f"leaves_{index}",
                location,
                radius,
                material,
                subdivisions=2,
                scale=(1.0, 0.95, 0.80),
            )
        )

    root = join_parts(parts, "tree")
    export_asset(root, "tree.glb")


def build_banana():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    peel = make_material("banana_peel", "#F2D03B", roughness=0.55)
    stem = make_material("banana_stem", "#6E5222", roughness=0.9)
    curve = bpy.data.curves.new("banana_curve", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.060
    curve.bevel_resolution = 3
    curve.resolution_u = 10
    curve.use_fill_caps = True
    spline = curve.splines.new("BEZIER")
    points = [
        ((-0.27, 0.0, 0.19), 0.25),
        ((-0.17, 0.0, 0.29), 0.75),
        ((0.0, 0.0, 0.33), 1.0),
        ((0.17, 0.0, 0.29), 0.75),
        ((0.27, 0.0, 0.19), 0.25),
    ]
    spline.bezier_points.add(len(points) - 1)
    for point, (coordinate, radius) in zip(spline.bezier_points, points):
        point.co = coordinate
        point.radius = radius
        point.handle_left_type = "AUTO"
        point.handle_right_type = "AUTO"
    obj = bpy.data.objects.new("banana_peel", curve)
    bpy.context.collection.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.object
    obj.name = "banana_peel"
    assign_material(obj, peel, smooth=True)
    parts = [obj, add_uv_sphere("banana_tip", (-0.275, 0.0, 0.185), (0.035, 0.035, 0.035), stem, segments=12, rings=8)]
    root = join_parts(parts, "banana", geometry_origin=True)
    export_asset(root, "banana.glb")


def build_cloud():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dark = make_material("cloud_dark", "#434A54", roughness=1.0)
    light = make_material("cloud_light", "#5B6470", roughness=1.0)

    specs = [
        ((0.0, 0.0, 0.0), (2.35, 1.45, 0.88), dark),
        ((1.75, 0.10, -0.15), (1.65, 1.18, 0.72), light),
        ((-1.95, 0.0, -0.10), (1.65, 1.25, 0.76), dark),
        ((0.55, 0.18, 0.55), (1.32, 0.92, 0.68), light),
        ((-0.72, 0.10, 0.50), (1.20, 0.88, 0.64), dark),
        ((3.10, 0.20, -0.42), (0.98, 0.80, 0.58), dark),
        ((-3.00, 0.18, -0.42), (1.00, 0.80, 0.58), light),
    ]
    parts = []
    for index, (location, scale, material) in enumerate(specs):
        parts.append(add_uv_sphere(f"cloud_puff_{index}", location, scale, material, segments=20, rings=10))
    root = join_parts(parts, "storm_cloud")
    export_asset(root, "storm_cloud.glb")


def build_wheel():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tire = make_material("tire", "#0D0D10", roughness=0.95)
    rim = make_material("wheel_rim", "#9BA1A8", roughness=0.35, metallic=0.75)
    hub = make_material("wheel_hub", "#555B62", roughness=0.5, metallic=0.5)

    bpy.ops.mesh.primitive_torus_add(
        major_segments=28,
        minor_segments=10,
        major_radius=0.27,
        minor_radius=0.09,
        location=(0.0, 0.0, 0.0),
    )
    tire_obj = bpy.context.object
    tire_obj.name = "tire"
    tire_obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    assign_material(tire_obj, tire, smooth=True)

    rim_obj = add_cylinder_between("rim", (0.0, -0.055, 0.0), (0.0, 0.055, 0.0), 0.19, rim, vertices=24)
    hub_obj = add_cylinder_between("hub", (0.0, -0.075, 0.0), (0.0, 0.075, 0.0), 0.075, hub, vertices=16)
    parts = [tire_obj]
    if rim_obj:
        parts.append(rim_obj)
    if hub_obj:
        parts.append(hub_obj)
    for index in range(5):
        angle = math.tau * index / 5.0
        start = (0.055 * math.cos(angle), 0.0, 0.055 * math.sin(angle))
        end = (0.195 * math.cos(angle), 0.0, 0.195 * math.sin(angle))
        spoke = add_cylinder_between(f"spoke_{index}", start, end, 0.012, rim, vertices=8)
        if spoke:
            parts.append(spoke)
    root = join_parts(parts, "motorcycle_wheel")
    export_asset(root, "motorcycle_wheel.glb")


def build_motorcycle():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    red = make_material("bike_red", "#A93226", roughness=0.35, metallic=0.35)
    black = make_material("bike_black", "#111216", roughness=0.7)
    steel = make_material("bike_steel", "#8A9098", roughness=0.35, metallic=0.75)
    chrome = make_material("bike_chrome", "#D0D4D8", roughness=0.18, metallic=0.85)
    lamp = make_material("bike_lamp", "#FFF0C2", roughness=0.15, emission="#FFF0C2", emission_strength=6.0)

    parts = []
    parts.append(add_cube("engine", (0.04, 0.0, 0.53), (0.40, 0.24, 0.28), steel))
    parts.append(add_uv_sphere("tank", (-0.24, 0.0, 0.83), (0.28, 0.20, 0.18), red))
    parts.append(add_cube("seat", (0.28, 0.0, 0.82), (0.68, 0.20, 0.07), black))
    parts.append(add_uv_sphere("front_fender", (-0.74, 0.0, 0.72), (0.31, 0.11, 0.075), red))
    parts.append(add_uv_sphere("rear_fender", (0.76, 0.0, 0.71), (0.34, 0.11, 0.075), red))
    parts.append(add_uv_sphere("headlight", (-0.69, 0.0, 0.96), (0.105, 0.13, 0.12), lamp))
    parts.append(add_uv_sphere("tail_light", (0.98, 0.0, 0.66), (0.065, 0.08, 0.065), make_material("bike_tail_light", "#E92822", roughness=0.3, emission="#E92822", emission_strength=2.5)))

    frame_tubes = [
        ("frame_top", (0.60, 0.0, 0.70), (-0.56, 0.0, 0.79), 0.035, steel),
        ("frame_down", (0.55, 0.0, 0.58), (-0.53, 0.0, 1.29), 0.035, steel),
        ("fork_l", (-0.75, -0.10, 0.36), (-0.56, -0.10, 1.27), 0.030, chrome),
        ("fork_r", (-0.75, 0.10, 0.36), (-0.56, 0.10, 1.27), 0.030, chrome),
        ("swing_arm_l", (0.78, -0.11, 0.36), (0.10, -0.11, 0.46), 0.030, steel),
        ("swing_arm_r", (0.78, 0.11, 0.36), (0.10, 0.11, 0.46), 0.030, steel),
        ("exhaust", (0.25, 0.16, 0.40), (1.00, 0.16, 0.49), 0.048, chrome),
        ("handlebar", (-0.56, -0.32, 1.27), (-0.56, 0.32, 1.27), 0.028, black),
        ("footpeg_l", (0.20, -0.22, 0.33), (0.20, -0.34, 0.33), 0.022, black),
        ("footpeg_r", (0.20, 0.22, 0.33), (0.20, 0.34, 0.33), 0.022, black),
    ]
    for name, start, end, radius, material in frame_tubes:
        part = add_cylinder_between(name, start, end, radius, material)
        if part:
            parts.append(part)

    for side, y in (("l", -0.31), ("r", 0.31)):
        parts.append(add_uv_sphere(f"grip_{side}", (-0.56, y, 1.27), (0.045, 0.045, 0.045), black, segments=14, rings=8))

    root = join_parts(parts, "motorcycle_body")
    export_asset(root, "motorcycle_body.glb")


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    build_monkey("climb", "monkey_a_climb.glb", "#8B5A34", "#D6AA76")
    build_monkey("ground", "monkey_a_ground.glb", "#8B5A34", "#D6AA76")
    build_monkey("ride", "monkey_a_ride.glb", "#8B5A34", "#D6AA76")
    build_monkey("ride", "monkey_b_ride.glb", "#4A3A2E", "#C59363")
    build_tree()
    build_banana()
    build_cloud()
    build_wheel()
    build_motorcycle()


if __name__ == "__main__":
    main()
