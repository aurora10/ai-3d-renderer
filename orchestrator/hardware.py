"""Portable, read-only hardware probing.

Only standard-library calls are used.  On macOS a few ``sysctl`` and
``system_profiler`` calls are used to collect the information needed by the
renderer and by the hardware report.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _run(command: list[str], timeout: float = 30.0) -> str:
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def memory_gb() -> float:
    """Return total physical memory in GiB (binary gigabytes)."""
    if sys.platform == "darwin":
        raw = _run(["sysctl", "-n", "hw.memsize"])
        if raw.isdigit():
            return int(raw) / (1024 ** 3)
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kib = int(line.split()[1])
                    return kib / (1024 ** 2)
        except (OSError, ValueError, IndexError):
            pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return pages * page_size / (1024 ** 3)
    except (ValueError, OSError):
        return 0.0


def machine_model() -> str:
    if sys.platform == "darwin":
        raw = _run(["sysctl", "-n", "hw.model"])
        if raw:
            return raw
    return platform.node() or "unknown"


def gpu_devices() -> list[dict[str, str]]:
    if sys.platform != "darwin":
        return []
    output = _run(["system_profiler", "SPDisplaysDataType"], timeout=60)
    devices: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith("Chipset Model:"):
            if current:
                devices.append(current)
            current = {"name": stripped.split(":", 1)[1].strip()}
        elif current is not None and stripped.startswith("Metal Support:"):
            current["metal"] = stripped.split(":", 1)[1].strip()
        elif current is not None and stripped.startswith("VRAM (Total):"):
            current["vram"] = stripped.split(":", 1)[1].strip()
    if current:
        devices.append(current)
    return devices


def hardware_info() -> dict[str, Any]:
    """Collect a compact hardware summary without modifying the machine."""
    system = platform.system()
    mac_version = platform.mac_ver()[0] if system == "Darwin" else ""
    try:
        free_disk_gb = shutil.disk_usage("/").free / (1024 ** 3)
    except OSError:
        free_disk_gb = 0.0
    cpu = platform.processor() or "unknown"
    if system == "Darwin":
        cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"]) or cpu
    return {
        "system": system,
        "machine": platform.machine(),
        "macos_version": mac_version,
        "model": machine_model(),
        "cpu": cpu,
        "cpu_count": os.cpu_count() or 0,
        "memory_gb": round(memory_gb(), 3),
        "gpus": gpu_devices(),
        "free_disk_gb": round(free_disk_gb, 3),
        "python_version": platform.python_version(),
    }


def recommend_profile(defaults: dict[str, Any], available_memory_gb: float | None = None) -> tuple[str, str]:
    """Choose a default profile from RAM and return (profile, reason)."""
    rule = defaults.get("auto_profile", {})
    threshold = float(rule.get("ram_gb_threshold", 16.0))
    below = str(rule.get("below_threshold", "draft"))
    above = str(rule.get("at_or_above_threshold", "reference"))
    memory = memory_gb() if available_memory_gb is None else float(available_memory_gb)
    if memory >= threshold:
        return above, f"auto: {memory:.1f} GiB RAM is at or above the {threshold:.1f} GiB threshold"
    return below, f"auto: {memory:.1f} GiB RAM is below the {threshold:.1f} GiB threshold"


def gpu_name_summary(gpus: list[dict[str, str]]) -> str:
    names = [re.sub(r"\s+", " ", gpu.get("name", "")).strip() for gpu in gpus]
    names = [name for name in names if name]
    return ", ".join(names) if names else "unknown"
