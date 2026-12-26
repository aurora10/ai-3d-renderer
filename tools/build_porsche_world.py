"""Build the reusable Porsche mountain-road environment and rain volume.

Run inside Blender 3.6:

    Blender --background --factory-startup --python tools/build_porsche_world.py

Outputs:
  assets/models/porsche_mountain_world.glb
  assets/models/porsche_rain_field.glb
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
    ROUTE_LENGTH,
    route_point,
    route_right,
    route_tangent,
)

WORLD_OUTPUT = PROJECT_ROOT / "assets" / "models" / "porsche_mountain_world.glb"
RAIN_OUTPUT = PROJECT_ROOT / "assets" / "models" / "porsche_rain_field.glb"
TUNNEL_START = 262.0
TUNNEL_EXIT = 352.0
ROAD_MAX_S = 470.0
ROAD_HALF_WIDTH = 4.1
SHOULDER_HALF_WIDTH = 5.2
TUNNEL_HALF_WIDTH = 5.2
TUNNEL_HEIGHT = 6.2


def _srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _hex(value: str):
    value = value.lstrip("#")
    return tuple(_srgb_to_linear(int(value[i : i + 2], 16) / 255.0) for i in (0, 2, 4)) + (1.0,)


def _material(name, color, *, roughness=0.7, metallic=0.0, emission=None, strength=0.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    principled = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
    principled.inputs["Base Color"].default_value = _hex(color)
    principled.inputs["Roughness"].default_value = roughness
    principled.inputs["Metallic"].default_value = metallic
    if emission:
        socket = principled.inputs.get("Emission") or principled.inputs.get("Emission Color")
        if socket is not None:
            socket.default_value = _hex(emission)
        strength_socket = principled.inputs.get("Emission Strength")
        if strength_socket is not None:
            strength_socket.default_value = strength
    material.diffuse_color = _hex(color)
    material.roughness = roughness
    material.metallic = metallic
    return material


def _materials():
    return {
        "wet_asphalt": _material("WetAsphalt", "#111418", roughness=0.14),
        "shoulder": _material("WetShoulder", "#2b2d30", roughness=0.62),
        "road_line": _material("RoadLine", "#d4d1c4", roughness=0.45),
        "rock": _material("MountainRock", "#4b463c", roughness=0.93),
        "rock_dark": _material("DistantMountainRock", "#29313a", roughness=1.0),
        "concrete": _material("TunnelConcrete", "#595c5e", roughness=0.72),
        "puddle": _material("RainPuddle", "#071018", roughness=0.018, metallic=0.15),
        "guardrail": _material("Guardrail", "#9a9d9f", roughness=0.32, metallic=0.85),
        "pine_needles": _material("PineNeedles", "#15321c", roughness=0.88),
        "pine_trunk": _material("PineTrunk", "#39291c", roughness=0.92),
        "tunnel_light": _material("TunnelLight", "#fff0d0", roughness=0.35, emission="#ffe2a8", strength=9.0),
        "rain": _material("RainStreak", "#c8d5e3", roughness=0.4, emission="#c8d5e3", strength=0.35),
    }


class MeshAccumulator:
    def __init__(self, materials):
        self.vertices: list[tuple[float, float, float]] = []
        self.faces: list[tuple[int, ...]] = []
        self.face_materials: list[int] = []
        self.face_smooth: list[bool] = []
        self.material_names = list(materials)
        self.material_indices = {name: index for index, name in enumerate(self.material_names)}
        self.materials = [materials[name] for name in self.material_names]

    def add(self, verts, faces, material_name, *, smooth=False):
        offset = len(self.vertices)
        self.vertices.extend(tuple(float(v) for v in vertex) for vertex in verts)
        material_index = self.material_indices[material_name]
        for face in faces:
            self.faces.append(tuple(offset + int(index) for index in face))
            self.face_materials.append(material_index)
            self.face_smooth.append(smooth)

    def build(self, name):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for material in self.materials:
            mesh.materials.append(material)
        for polygon, material_index, smooth in zip(mesh.polygons, self.face_materials, self.face_smooth):
            polygon.material_index = material_index
            polygon.use_smooth = smooth
        mesh.validate()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def _right_at(s):
    return route_right(s)


def _offset(s, lateral, height=0.0):
    point = route_point(s)
    right = route_right(s)
    return (
        point[0] + right[0] * lateral,
        point[1] + right[1] * lateral,
        point[2] + height,
    )


def _ribbon(acc, s_start, s_end, lateral_a, lateral_b, height, material, *, step=1.0, smooth=False):
    s_values = []
    s = s_start
    while s <= s_end + 1e-9:
        s_values.append(s)
        s += step
    if not s_values or s_values[-1] < s_end:
        s_values.append(s_end)
    verts = []
    for s in s_values:
        verts.append(_offset(s, lateral_a, height))
        verts.append(_offset(s, lateral_b, height))
    faces = []
    for index in range(len(s_values) - 1):
        a = index * 2
        faces.append((a, a + 2, a + 3, a + 1))
    acc.add(verts, faces, material, smooth=smooth)


def _box(acc, center, half, material, *, forward=None, right=None):
    if forward is None:
        forward = (0.0, 1.0, 0.0)
    if right is None:
        right = (1.0, 0.0, 0.0)
    up = (0.0, 0.0, 1.0)
    cx, cy, cz = center
    hx, hy, hz = half
    signs = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    verts = []
    for sx, sy, sz in signs:
        verts.append(
            (
                cx + forward[0] * hx * sx + right[0] * hy * sy + up[0] * hz * sz,
                cy + forward[1] * hx * sx + right[1] * hy * sy + up[1] * hz * sz,
                cz + forward[2] * hx * sx + right[2] * hy * sy + up[2] * hz * sz,
            )
        )
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    acc.add(verts, faces, material)


def _smoothstep(a, b, x):
    if b <= a:
        return 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _tunnel_blend(s):
    return _smoothstep(246.0, 264.0, s) * (1.0 - _smoothstep(349.0, 369.0, s))


def _noise(s, lateral):
    return (
        2.2 * math.sin(s * 0.173 + lateral * 0.39 + 0.3) * math.cos(s * 0.071 + lateral * 0.23)
        + 1.1 * math.sin(s * 0.41 - lateral * 0.13 + 1.7)
        + 0.5 * math.sin(s * 0.93 + lateral * 0.61)
    )


def _terrain_height(s, side, distance):
    base = route_point(s)[2]
    noise = _noise(s, distance) * (0.25 + 0.02 * distance)
    if side < 0:
        return base + 0.58 * max(0.0, distance - SHOULDER_HALF_WIDTH) ** 1.12 + noise
    drop = -0.52 * min(max(0.0, distance - SHOULDER_HALF_WIDTH), 54.8)
    if distance > 60.0:
        drop += 0.58 * (distance - 60.0)
    drop += noise
    rise = 0.60 * max(0.0, distance - SHOULDER_HALF_WIDTH) ** 1.12 + noise
    blend = _tunnel_blend(s)
    return base + drop * (1.0 - blend) + rise * blend


def _terrain(acc):
    left_distances = [5.2, 6.5, 8.0, 10.0, 13.0, 17.0, 22.0, 28.0, 36.0, 46.0, 58.0, 72.0, 90.0, 112.0, 140.0, 175.0]
    right_distances = [5.2, 6.5, 8.0, 10.0, 13.0, 17.0, 22.0, 28.0, 36.0, 46.0, 58.0, 70.0, 85.0, 103.0, 125.0, 150.0, 180.0, 215.0]
    s_values = [float(s) for s in range(0, int(ROAD_MAX_S) + 1, 4)]
    for side, distances in ((-1, left_distances), (1, right_distances)):
        verts = []
        for s in s_values:
            for distance in distances:
                lateral = side * distance
                point = _offset(s, lateral, 0.0)
                verts.append((point[0], point[1], _terrain_height(s, side, distance)))
        faces = []
        width = len(distances)
        for si in range(len(s_values) - 1):
            for di in range(width - 1):
                a = si * width + di
                b = (si + 1) * width + di
                faces.append((a, b, b + 1, a + 1))
        material = "rock_dark" if side > 0 else "rock"
        acc.add(verts, faces, material, smooth=True)


def _road(acc):
    _ribbon(acc, 0.0, ROAD_MAX_S, -SHOULDER_HALF_WIDTH, SHOULDER_HALF_WIDTH, 0.005, "shoulder", step=1.0)
    _ribbon(acc, 0.0, ROAD_MAX_S, -ROAD_HALF_WIDTH, ROAD_HALF_WIDTH, 0.02, "wet_asphalt", step=1.0)
    for lateral in (-3.7, 3.7):
        _ribbon(acc, 0.0, ROAD_MAX_S, lateral - 0.06, lateral + 0.06, 0.032, "road_line", step=1.0)
    s = 2.0
    while s < ROAD_MAX_S:
        _ribbon(acc, s, min(s + 3.2, ROAD_MAX_S), -0.06, 0.06, 0.032, "road_line", step=0.8)
        s += 8.5


def _puddles(acc):
    rng = random.Random(17)
    for index in range(34):
        s = rng.uniform(6.0, ROAD_MAX_S - 6.0)
        if TUNNEL_START - 4.0 < s < TUNNEL_EXIT + 4.0:
            continue
        lateral = rng.uniform(-3.0, 3.0)
        length = rng.uniform(2.2, 4.8)
        width = rng.uniform(0.55, 1.25)
        center = _offset(s, lateral, 0.034)
        right = route_right(s)
        forward = route_tangent(s)
        verts = [center]
        segments = 10
        for segment in range(segments):
            angle = 2.0 * math.pi * segment / segments
            dx = math.cos(angle) * width * 0.5
            dy = math.sin(angle) * length * 0.5
            verts.append(
                (
                    center[0] + right[0] * dx + forward[0] * dy,
                    center[1] + right[1] * dx + forward[1] * dy,
                    center[2],
                )
            )
        faces = [(0, 1 + segment, 1 + (segment + 1) % segments) for segment in range(segments)]
        acc.add(verts, faces, "puddle", smooth=False)


def _guardrail(acc):
    s = 0.0
    posts = []
    while s <= ROAD_MAX_S:
        if not (TUNNEL_START - 1.0 <= s <= TUNNEL_EXIT + 1.0):
            point = _offset(s, 5.05, 0.0)
            forward = route_tangent(s)
            right = route_right(s)
            center = (point[0], point[1], point[2] + 0.42)
            _box(acc, center, (0.055, 0.055, 0.42), "guardrail", forward=forward, right=right)
            posts.append(s)
        s += 4.0
    segments = []
    s = 0.0
    while s < ROAD_MAX_S:
        segments.append((s, s + 4.0))
        s += 4.0
    for start, end in segments:
        if start >= TUNNEL_START - 1.0 and end <= TUNNEL_EXIT + 1.0:
            continue
        verts = []
        for value in (start, end):
            point = _offset(value, 5.05, 0.0)
            verts.append((point[0], point[1], point[2] + 0.55))
            verts.append((point[0], point[1], point[2] + 0.72))
        acc.add(verts, [(0, 1, 3, 2)], "guardrail", smooth=False)


def _tunnel(acc):
    s_values = []
    s = TUNNEL_START
    while s <= TUNNEL_EXIT + 1e-9:
        s_values.append(s)
        s += 1.0
    # Interior walls and ceiling.
    for side in (-1, 1):
        verts = []
        for value in s_values:
            point = _offset(value, side * TUNNEL_HALF_WIDTH, 0.0)
            verts.append((point[0], point[1], point[2] + 0.02))
            verts.append((point[0], point[1], point[2] + TUNNEL_HEIGHT))
        faces = []
        for index in range(len(s_values) - 1):
            a = index * 2
            faces.append((a, a + 2, a + 3, a + 1))
        acc.add(verts, faces, "concrete", smooth=True)
    ceiling = []
    for value in s_values:
        left = _offset(value, -TUNNEL_HALF_WIDTH, TUNNEL_HEIGHT)
        right = _offset(value, TUNNEL_HALF_WIDTH, TUNNEL_HEIGHT)
        ceiling.extend([left, right])
    faces = []
    for index in range(len(s_values) - 1):
        a = index * 2
        faces.append((a, a + 1, a + 3, a + 2))
    acc.add(ceiling, faces, "concrete", smooth=False)

    # Portal wall with a rectangular opening, both ends.
    for value in (TUNNEL_START, TUNNEL_EXIT):
        right = route_right(value)
        forward = route_tangent(value)
        for half_width, side in ((7.4, -1), (7.4, 1)):
            lateral = side * 12.6
            point = _offset(value, lateral, 0.0)
            center = (point[0], point[1], point[2] + 11.0)
            _box(acc, center, (0.42, half_width, 11.0), "rock", forward=forward, right=right)
        point = _offset(value, 0.0, 0.0)
        center = (point[0], point[1], point[2] + 14.1)
        _box(acc, center, (0.42, 5.2, 7.9), "rock", forward=forward, right=right)

        # Concrete frame around the tunnel mouth.
        for lateral in (-5.65, 5.65):
            point = _offset(value, lateral, 0.0)
            center = (point[0], point[1], point[2] + 3.2)
            _box(acc, center, (0.50, 0.45, 3.2), "concrete", forward=forward, right=right)
        point = _offset(value, 0.0, 0.0)
        center = (point[0], point[1], point[2] + 6.55)
        _box(acc, center, (0.50, 5.2, 0.35), "concrete", forward=forward, right=right)

    # Rock cap above the tunnel.
    s_cap = []
    s = TUNNEL_START
    while s <= TUNNEL_EXIT + 1e-9:
        s_cap.append(s)
        s += 4.0
    lateral_values = [-40.0, -30.0, -20.0, -10.0, 0.0, 10.0, 20.0, 30.0, 40.0]
    verts = []
    for value in s_cap:
        for lateral in lateral_values:
            point = _offset(value, lateral, 0.0)
            height = 22.0 - 0.18 * abs(lateral) + 1.2 * math.sin(value * 0.21 + lateral * 0.17)
            verts.append((point[0], point[1], point[2] + height))
    faces = []
    width = len(lateral_values)
    for si in range(len(s_cap) - 1):
        for li in range(width - 1):
            a = si * width + li
            b = (si + 1) * width + li
            faces.append((a, b, b + 1, a + 1))
    acc.add(verts, faces, "rock", smooth=True)

    # Ceiling light fixtures.
    s = TUNNEL_START + 5.0
    while s < TUNNEL_EXIT - 2.0:
        point = _offset(s, 0.0, 0.0)
        forward = route_tangent(s)
        right = route_right(s)
        center = (point[0], point[1], point[2] + TUNNEL_HEIGHT - 0.08)
        _box(acc, center, (1.1, 0.20, 0.035), "tunnel_light", forward=forward, right=right)
        s += 9.0


def _add_pine(acc, base, height, radius, yaw):
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)

    def world(x, y, z):
        return (base[0] + x * cos_yaw - y * sin_yaw, base[1] + x * sin_yaw + y * cos_yaw, base[2] + z)

    sides = 7
    trunk_radius = max(0.06, radius * 0.08)
    trunk_height = height * 0.18
    ring = [world(trunk_radius * math.cos(2 * math.pi * i / 6), trunk_radius * math.sin(2 * math.pi * i / 6), 0.0) for i in range(6)]
    top_ring = [world(trunk_radius * 0.7 * math.cos(2 * math.pi * i / 6), trunk_radius * 0.7 * math.sin(2 * math.pi * i / 6), trunk_height) for i in range(6)]
    verts = ring + top_ring
    faces = [(i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6)]
    acc.add(verts, faces, "pine_trunk", smooth=True)

    for layer in range(6):
        z_base = height * (0.12 + 0.145 * layer)
        layer_height = height * 0.29
        layer_radius = radius * (1.0 - 0.135 * layer)
        base_ring = [world(layer_radius * math.cos(2 * math.pi * i / sides), layer_radius * math.sin(2 * math.pi * i / sides), z_base) for i in range(sides)]
        apex = world(0.0, 0.0, min(height, z_base + layer_height))
        verts = base_ring + [apex]
        faces = [(i, (i + 1) % sides, sides) for i in range(sides)]
        acc.add(verts, faces, "pine_needles", smooth=True)


def _pines(acc):
    rng = random.Random(91)
    s = 4.0
    count = 0
    while s < ROAD_MAX_S:
        if not (252.0 <= s <= 362.0):
            for side in (-1, 1):
                for _ in range(2):
                    if rng.random() < 0.66:
                        distance = rng.uniform(7.2, 31.0)
                        point = _offset(s + rng.uniform(-1.8, 1.8), side * distance, 0.0)
                        height = rng.uniform(4.2, 8.8)
                        radius = height * rng.uniform(0.19, 0.27)
                        base = (
                            point[0],
                            point[1],
                            _terrain_height(s, side, distance) - 0.10,
                        )
                        _add_pine(acc, base, height, radius, rng.uniform(0.0, 2.0 * math.pi))
                        count += 1
        s += 4.0
    print("PINES", count)


def _build_world(materials):
    acc = MeshAccumulator(materials)
    _terrain(acc)
    _road(acc)
    _puddles(acc)
    _guardrail(acc)
    _tunnel(acc)
    _pines(acc)
    world = acc.build("PorscheMountainWorld")
    return world


def _rain(materials):
    acc = MeshAccumulator(materials)
    rng = random.Random(404)
    drops = 0
    for _ in range(2800):
        x = rng.uniform(-24.0, 24.0)
        y = rng.uniform(-50.0, 50.0)
        z = rng.uniform(0.0, 58.0)
        width = 0.022
        height = rng.uniform(0.28, 0.62)
        for axis in ("x", "y"):
            if axis == "x":
                quad = [
                    (x - width, y, z),
                    (x + width, y, z),
                    (x + width, y, z + height),
                    (x - width, y, z + height),
                ]
            else:
                quad = [
                    (x, y - width, z),
                    (x, y + width, z),
                    (x, y + width, z + height),
                    (x, y - width, z + height),
                ]
            acc.add(quad, [(0, 1, 2, 3)], "rain", smooth=False)
        drops += 1
    print("RAIN_DROPS", drops)
    return acc.build("RainField")


def _export(obj, path):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
        export_animations=False,
        export_apply=False,
    )
    print(f"Wrote {path}")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = _materials()
    world = _build_world(materials)
    _export(world, WORLD_OUTPUT)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = _materials()
    rain = _rain(materials)
    _export(rain, RAIN_OUTPUT)
    print("WORLD_BUILD_DONE")


if __name__ == "__main__":
    main()
