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

from blender.devices import probe_cycles_devices  # noqa: E402


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    report = probe_cycles_devices()
    print("AI3D_DEVICES_JSON " + json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
