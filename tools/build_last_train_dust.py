"""Build a small atmospheric dust-mote asset for the train arrival shot."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.build_last_train_station import Acc, _mat  # noqa: E402

OUT = PROJECT_ROOT / "assets" / "models" / "the_last_train" / "dust_motes.glb"


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials = {"dust": _mat("DustMote", "#d0b18a", roughness=1.0, emission="#c89761", strength=0.18)}
    acc = Acc(materials)
    rng = random.Random(33)
    for _ in range(950):
        x = rng.uniform(-7.0, 7.0)
        y = rng.uniform(-15.0, 55.0)
        z = rng.uniform(0.2, 5.8)
        size = rng.uniform(0.008, 0.028)
        height = rng.uniform(0.008, 0.035)
        acc.add(
            [
                (x - size, y, z),
                (x + size, y, z),
                (x + size, y, z + height),
                (x - size, y, z + height),
            ],
            [(0, 1, 2, 3)],
            "dust",
        )
        # A second perpendicular card gives the mote some thickness from all angles.
        acc.add(
            [
                (x, y - size, z),
                (x, y + size, z),
                (x, y + size, z + height),
                (x, y - size, z + height),
            ],
            [(0, 1, 2, 3)],
            "dust",
        )
    obj = acc.build("DustMotes")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_animations=False, export_apply=False)
    print("DUST_DONE", len(obj.data.vertices), len(obj.data.polygons))


if __name__ == "__main__":
    main()
