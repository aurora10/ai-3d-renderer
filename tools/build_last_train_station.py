"""Build the low-poly abandoned desert station and its separate light asset."""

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

from tools.last_train_layout import (  # noqa: E402
    PLATFORM_X0,
    PLATFORM_X1,
    PLATFORM_Y0,
    PLATFORM_Y1,
    PLATFORM_Z,
    STATION_ARCH_HEIGHT,
    STATION_ARCH_X,
    STATION_ARCH_Y,
    STATION_FAR_GATE_Y,
    STATION_TOWER_POSITION,
    TRACK_X,
    TRAIN_HALF_WIDTH,
)

STATION_OUT = PROJECT_ROOT / "assets" / "models" / "the_last_train" / "desert_station.glb"
LIGHTS_OUT = PROJECT_ROOT / "assets" / "models" / "the_last_train" / "station_lights.glb"


def _srgb_to_linear(channel):
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _hex(value):
    value = value.lstrip("#")
    return tuple(_srgb_to_linear(int(value[i : i + 2], 16) / 255.0) for i in (0, 2, 4)) + (1.0,)


def _mat(name, color, *, roughness=0.8, metallic=0.0, emission=None, strength=0.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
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
    return material


class Acc:
    def __init__(self, materials):
        self.vertices = []
        self.faces = []
        self.face_materials = []
        self.materials = []
        self.material_names = list(materials)
        self.material_indices = {}
        for name, material in materials.items():
            self.material_indices[name] = len(self.materials)
            self.materials.append(material)

    def add(self, verts, faces, material_name):
        offset = len(self.vertices)
        self.vertices.extend(tuple(float(v) for v in v) for v in verts)
        material_index = self.material_indices[material_name]
        for face in faces:
            self.faces.append(tuple(offset + int(i) for i in face))
            self.face_materials.append(material_index)

    def box(self, center, half, material_name):
        cx, cy, cz = center
        hx, hy, hz = half
        verts = [
            (cx - hx, cy - hy, cz - hz),
            (cx + hx, cy - hy, cz - hz),
            (cx + hx, cy + hy, cz - hz),
            (cx - hx, cy + hy, cz - hz),
            (cx - hx, cy - hy, cz + hz),
            (cx + hx, cy - hy, cz + hz),
            (cx + hx, cy + hy, cz + hz),
            (cx - hx, cy + hy, cz + hz),
        ]
        faces = [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ]
        self.add(verts, faces, material_name)

    def triangle_prism(self, x0, x1, peak_x, z_base, peak_z, y, thickness, material_name):
        y0 = y - thickness / 2.0
        y1 = y + thickness / 2.0
        verts = [
            (x0, y0, z_base),
            (peak_x, y0, peak_z),
            (x1, y0, z_base),
            (x0, y1, z_base),
            (peak_x, y1, peak_z),
            (x1, y1, z_base),
        ]
        faces = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
        self.add(verts, faces, material_name)

    def frustum(self, center, base_radius, top_radius, height, sides, material_name, *, y_scale=1.0, rotation=0.0):
        cx, cy, cz = center
        base = []
        top = []
        for index in range(sides):
            angle = rotation + 2.0 * math.pi * index / sides
            base.append((cx + math.cos(angle) * base_radius, cy + math.sin(angle) * base_radius * y_scale, cz))
            top.append((cx + math.cos(angle) * top_radius, cy + math.sin(angle) * top_radius * y_scale, cz + height))
        faces = []
        for index in range(sides):
            a = index
            b = (index + 1) % sides
            faces.append((a, b, sides + b, sides + a))
        faces.append(tuple(range(sides - 1, -1, -1)))
        faces.append(tuple(range(sides, sides * 2)))
        self.add(base + top, faces, material_name)

    def ellipsoid(self, center, radii, material_name, *, segments=14, rings=7):
        cx, cy, cz = center
        rx, ry, rz = radii
        verts = []
        for ring in range(rings + 1):
            phi = math.pi * ring / rings
            for segment in range(segments):
                theta = 2.0 * math.pi * segment / segments
                verts.append(
                    (
                        cx + rx * math.sin(phi) * math.cos(theta),
                        cy + ry * math.sin(phi) * math.sin(theta),
                        cz + rz * math.cos(phi),
                    )
                )
        faces = []
        for ring in range(rings):
            for segment in range(segments):
                a = ring * segments + segment
                b = ring * segments + (segment + 1) % segments
                c = (ring + 1) * segments + (segment + 1) % segments
                d = (ring + 1) * segments + segment
                faces.append((a, b, c, d))
        self.add(verts, faces, material_name)

    def build(self, name):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for material in self.materials:
            mesh.materials.append(material)
        for polygon, material_index in zip(mesh.polygons, self.face_materials):
            polygon.material_index = material_index
        mesh.validate()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def _materials():
    return {
        "sand": _mat("DesertSand", "#b28659", roughness=1.0),
        "sand_light": _mat("SandHighlight", "#c49a6c", roughness=1.0),
        "concrete": _mat("StationConcrete", "#887f71", roughness=0.86),
        "platform": _mat("StationPlatform", "#716c63", roughness=0.38, metallic=0.05),
        "concrete_dark": _mat("StationConcreteDark", "#5d5a55", roughness=0.9),
        "steel": _mat("StationSteel", "#34383e", roughness=0.42, metallic=0.65),
        "teal": _mat("FadedTeal", "#2f6a6b", roughness=0.62, metallic=0.2),
        "amber": _mat("FadedAmber", "#a2622c", roughness=0.65, metallic=0.15),
        "edge": _mat("PlatformEdge", "#c69a3b", roughness=0.62),
        "ballast": _mat("TrackBallast", "#4d4136", roughness=1.0),
        "rail": _mat("RailSteel", "#7a7d80", roughness=0.36, metallic=0.8),
        "sleeper": _mat("RailSleeper", "#3d3026", roughness=0.95),
        "mountain": _mat("DistantMesa", "#72545a", roughness=1.0),
        "mountain_dark": _mat("DistantMesaDark", "#523f47", roughness=1.0),
        "light": _mat("StationLight", "#ffd6a0", roughness=0.3, emission="#ffd6a0", strength=7.0),
        "beacon": _mat("StationBeacon", "#ff9b52", roughness=0.3, emission="#ff9b52", strength=9.0),
    }


def _build_station(materials):
    acc = Acc(materials)
    # Desert floor and large dune forms.
    acc.box((0.0, 0.0, -0.35), (260.0, 260.0, 0.35), "sand")
    rng = random.Random(12)
    for cx, cy, rx, ry, rz in [
        (-95, 35, 58, 75, 11),
        (-70, -70, 42, 58, 8),
        (-130, 110, 80, 90, 15),
        (85, 70, 55, 70, 9),
        (135, -35, 70, 95, 13),
        (75, 150, 65, 58, 12),
        (-45, 165, 52, 65, 10),
        (185, 120, 74, 90, 18),
        (-190, -90, 90, 80, 16),
        (30, -150, 70, 55, 11),
    ]:
        acc.ellipsoid((cx, cy, 0.0), (rx, ry, rz), "sand_light" if rng.random() > 0.5 else "sand", segments=16, rings=8)

    # Distant mesas.
    for cx, cy, radius, height in [
        (-175, 245, 68, 55),
        (-40, 275, 52, 44),
        (95, 250, 80, 65),
        (230, 220, 70, 58),
        (-300, 205, 85, 60),
    ]:
        acc.frustum((cx, cy, 0.0), radius, radius * 0.34, height, 7, "mountain", rotation=0.5)
        acc.frustum((cx + radius * 0.18, cy + 10, 0.0), radius * 0.72, radius * 0.24, height * 1.25, 6, "mountain_dark", rotation=0.2)

    # Platform.
    acc.box(((PLATFORM_X0 + PLATFORM_X1) / 2.0, 0.0, PLATFORM_Z / 2.0), ((PLATFORM_X1 - PLATFORM_X0) / 2.0, (PLATFORM_Y1 - PLATFORM_Y0) / 2.0, PLATFORM_Z / 2.0), "concrete")
    acc.box(((PLATFORM_X0 + PLATFORM_X1) / 2.0, 0.0, PLATFORM_Z + 0.0015), ((PLATFORM_X1 - PLATFORM_X0) / 2.0, (PLATFORM_Y1 - PLATFORM_Y0) / 2.0, 0.0015), "platform")
    acc.box((PLATFORM_X0 + 0.07, 0.0, 0.55), (0.07, (PLATFORM_Y1 - PLATFORM_Y0) / 2.0, 0.55), "concrete_dark")
    acc.box((PLATFORM_X0 + 0.28, 0.0, PLATFORM_Z + 0.012), (0.10, (PLATFORM_Y1 - PLATFORM_Y0) / 2.0, 0.012), "edge")
    # A second faded platform wall stripe.
    acc.box((PLATFORM_X1 - 0.25, 0.0, PLATFORM_Z - 0.18), (0.08, (PLATFORM_Y1 - PLATFORM_Y0) / 2.0, 0.12), "concrete_dark")

    # Track bed, sleepers, rails.
    acc.box((-0.25, 0.0, 0.06), (2.05, 120.0, 0.08), "ballast")
    for index in range(-84, 85):
        y = index * 1.45
        acc.box((0.0, y, 0.15), (1.35, 0.11, 0.075), "sleeper")
    for x in (-TRACK_X, TRACK_X):
        acc.box((x, 0.0, 0.22), (0.055, 120.0, 0.05), "rail")

    # Skeletal future arches.
    for y in STATION_ARCH_Y:
        x_left, x_right = STATION_ARCH_X
        for x in (x_left, x_right):
            bottom = PLATFORM_Z if x < PLATFORM_X1 else 0.0
            acc.box((x, y, (bottom + STATION_ARCH_HEIGHT) / 2.0), (0.42, 0.36, (STATION_ARCH_HEIGHT - bottom) / 2.0), "steel")
            acc.box((x, y - 0.38, 10.5), (0.48, 0.03, 1.55), "teal")
            acc.box((x, y + 0.38, 10.5), (0.48, 0.03, 1.55), "teal")
            acc.box((x, y, bottom + 0.55), (0.50, 0.43, 0.14), "amber")
        acc.box(((x_left + x_right) / 2.0, y, STATION_ARCH_HEIGHT + 0.35), ((x_right - x_left) / 2.0 + 0.7, 0.42, 0.35), "steel")
        acc.triangle_prism(x_left - 0.35, x_right + 0.35, (x_left + x_right) / 2.0, STATION_ARCH_HEIGHT + 0.7, STATION_ARCH_HEIGHT + 6.6, y, 0.30, "teal")
        # Lower chord and hangers.
        acc.box(((x_left + x_right) / 2.0, y, 13.1), ((x_right - x_left) / 2.0, 0.20, 0.18), "steel")
        for x in (x_left + 2.0, x_left + 5.0, x_right - 5.0, x_right - 2.0):
            acc.box((x, y, 14.8), (0.09, 0.12, 1.8), "steel")

    # Far gate and its massive lintel.
    y_gate = STATION_FAR_GATE_Y
    for x in (-8.5, 8.5):
        acc.box((x, y_gate, 12.0), (2.4, 2.0, 12.0), "concrete_dark")
        acc.box((x, y_gate - 2.0, 17.5), (2.65, 0.08, 0.7), "teal")
        acc.box((x, y_gate - 2.0, 4.0), (2.65, 0.08, 0.6), "amber")
    acc.box((0.0, y_gate, 24.0), (11.0, 2.2, 2.0), "steel")
    acc.triangle_prism(-11.0, 11.0, 0.0, 26.0, 34.0, y_gate, 1.4, "steel")

    # Tower.
    tx, ty, _ = STATION_TOWER_POSITION
    acc.frustum((tx, ty, 0.0), 3.2, 1.8, 42.0, 4, "concrete_dark", rotation=math.pi / 4.0)
    for z in (18.0, 30.0, 38.0):
        acc.box((tx, ty, z), (3.3 - 0.03 * z, 3.3 - 0.03 * z, 0.18), "steel")
    acc.frustum((tx, ty, 42.0), 1.6, 0.4, 8.0, 4, "steel", rotation=math.pi / 4.0)
    # A tilted antenna.
    acc.box((tx + 0.7, ty + 0.2, 51.0), (0.12, 0.12, 6.0), "steel")

    # Broken billboard: a small abandoned detail.
    acc.box((17.0, 18.0, 8.0), (0.18, 3.2, 2.2), "concrete_dark")
    acc.box((17.0, 18.0, 4.0), (0.25, 0.35, 4.0), "steel")
    acc.box((16.78, 18.0, 8.0), (0.03, 2.6, 1.4), "teal")

    # Sand drift patches on the platform edge.
    for cx, cy, rx, ry, rz in [
        (4.5, 34.0, 2.3, 4.8, 0.12),
        (11.1, -22.0, 2.7, 5.2, 0.15),
        (6.2, -47.0, 1.8, 3.8, 0.11),
        (12.2, 44.0, 2.0, 4.0, 0.13),
    ]:
        acc.ellipsoid((cx, cy, PLATFORM_Z + 0.02), (rx, ry, rz), "sand", segments=10, rings=4)

    obj = acc.build("DesertStation")
    obj["asset"] = "desert_station"
    return obj


def _build_lights(materials):
    acc = Acc(materials)
    # Platform edge line lights.
    acc.box((PLATFORM_X0 + 0.48, 0.0, PLATFORM_Z + 0.045), (0.045, 61.0, 0.045), "light")
    # Long canopy-height bars under every arch.
    x0, x1 = STATION_ARCH_X
    for y in STATION_ARCH_Y:
        acc.box(((x0 + x1) / 2.0, y, STATION_ARCH_HEIGHT - 0.23), ((x1 - x0) / 2.0 - 0.35, 0.07, 0.06), "light")
        for x in (x0 + 0.48, x1 - 0.48):
            acc.box((x, y, 10.0), (0.04, 0.05, 3.1), "light")
    # Far gate light bar and tower beacon.
    acc.box((0.0, STATION_FAR_GATE_Y - 2.25, 22.2), (9.0, 0.06, 0.10), "light")
    tx, ty, _ = STATION_TOWER_POSITION
    acc.box((tx, ty, 41.0), (2.4, 2.4, 0.16), "beacon")
    acc.box((tx + 0.7, ty + 0.2, 57.4), (0.2, 0.2, 0.45), "beacon")
    obj = acc.build("StationLights")
    return obj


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
    print("WROTE", path)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = _materials()
    station = _build_station(materials)
    station_verts = len(station.data.vertices)
    station_polys = len(station.data.polygons)
    _export(station, STATION_OUT)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = _materials()
    lights = _build_lights(materials)
    light_polys = len(lights.data.polygons)
    _export(lights, LIGHTS_OUT)
    print("STATION_DONE", station_verts, station_polys, light_polys)


if __name__ == "__main__":
    main()
