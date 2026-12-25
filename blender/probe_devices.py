"""Blender-side probe used by the Colab notebook.

Run with:
    blender --background --factory-startup --python blender/probe_devices.py

The last line begins with ``AI3D_DEVICES_JSON `` so the notebook can parse it
without mixing it with Blender's normal console output.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import bpy  # noqa: E402

from blender.devices import configure_cycles_device, probe_cycles_devices  # noqa: E402


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    report = probe_cycles_devices()

    # Run the same device-selection code the renderer uses. This is a
    # preflight test: it does not render anything, but it tells the notebook
    # whether Blender can actually configure Cycles for a GPU.
    try:
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        report["auto_selection"] = configure_cycles_device(scene, "auto")
    except Exception as exc:  # pragma: no cover - only on unexpected Blender failures
        report["auto_selection"] = {
            "requested": "auto",
            "actual": "UNKNOWN",
            "backend": "UNKNOWN",
            "fallback": False,
            "gpu_names": [],
            "reason": f"preflight device selection failed: {exc}",
        }

    print("AI3D_DEVICES_JSON " + json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
