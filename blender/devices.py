"""Cycles render-device discovery and safe CPU fallback.

This module only touches Blender preferences.  It never starts a render, so it
can be reused by the Colab probe script and by the renderer itself.

``auto`` selects the first usable NVIDIA backend in CUDA then OptiX order.
CPU is used when neither backend exposes a GPU device, and the requested /
actual choice is returned for the render report and manifest.
"""

from __future__ import annotations

from typing import Any

import bpy

REQUESTED_DEVICES = ("auto", "cpu", "cuda", "optix")
_NVIDIA_BACKENDS = {"cuda": "CUDA", "optix": "OPTIX"}


def _cycles_preferences() -> Any | None:
    addon = bpy.context.preferences.addons.get("cycles")
    return addon.preferences if addon is not None else None


def _supported_compute_types(prefs: Any) -> list[str]:
    # Blender fills the enum dynamically, so its RNA enum_items list is empty.
    # get_device_types(context) is the supported way to ask this Blender build
    # which compute backends it can use.
    try:
        return [str(item[0]) for item in prefs.get_device_types(bpy.context)]
    except Exception:
        prop = prefs.bl_rna.properties.get("compute_device_type")
        if prop is None:
            return []
        return [item.identifier for item in prop.enum_items]


def _device_records(prefs: Any) -> list[dict[str, Any]]:
    records = []
    for device in prefs.devices:
        records.append(
            {
                "name": str(device.name),
                "type": str(device.type),
                "use": bool(device.use),
            }
        )
    return records


def _refresh(prefs: Any, backend: str) -> None:
    prefs.compute_device_type = backend
    prefs.refresh_devices()


def probe_cycles_devices() -> dict[str, Any]:
    """Report every Cycles backend and GPU device Blender can see.

    This is intentionally read-mostly: the current backend preference is
    restored after probing.  It is used by ``probe_devices.py`` and by the
    Colab notebook before rendering.
    """
    prefs = _cycles_preferences()
    report: dict[str, Any] = {
        "blender_version": bpy.app.version_string,
        "available_compute_types": [],
        "backends": {},
        "gpu_devices": [],
    }
    if prefs is None:
        report["error"] = "Cycles add-on is not available"
        return report

    supported = _supported_compute_types(prefs)
    report["available_compute_types"] = supported
    try:
        original_backend = prefs.compute_device_type
    except Exception:
        original_backend = None

    for enum_name in supported:
        if enum_name in ("NONE", "CPU"):
            continue
        try:
            _refresh(prefs, enum_name)
        except (TypeError, ValueError, RuntimeError) as exc:
            report["backends"][enum_name] = {"error": str(exc), "devices": []}
            continue
        devices = [record for record in _device_records(prefs) if record["type"] != "CPU"]
        report["backends"][enum_name] = {"devices": devices}
        for record in devices:
            candidate = dict(record)
            candidate["backend"] = enum_name
            report["gpu_devices"].append(candidate)

    if original_backend:
        try:
            prefs.compute_device_type = original_backend
            prefs.refresh_devices()
        except Exception:
            pass
    return report


def configure_cycles_device(scene: Any, requested: str = "cpu") -> dict[str, Any]:
    """Select a Cycles device and record the effective choice.

    The return value is JSON-serializable and includes:
    requested, actual, backend, gpu_names, fallback and reason.  If a GPU was
    requested but none is available, the scene is switched to CPU and
    ``fallback`` is true.  No exception is raised for an unavailable GPU.
    """
    requested = (requested or "cpu").lower()
    if requested not in REQUESTED_DEVICES:
        raise ValueError(
            f"Unsupported Cycles device '{requested}'; expected one of {', '.join(REQUESTED_DEVICES)}"
        )

    result: dict[str, Any] = {
        "requested": requested,
        "actual": "CPU",
        "backend": "CPU",
        "gpu_names": [],
        "fallback": False,
        "reason": "CPU explicitly requested",
        "devices": [],
    }
    prefs = _cycles_preferences()
    if prefs is None:
        result["fallback"] = requested != "cpu"
        result["reason"] = "Cycles add-on is not available; using CPU"
        scene.cycles.device = "CPU"
        return result

    supported = _supported_compute_types(prefs)
    result["available_compute_types"] = supported
    if requested == "cpu":
        scene.cycles.device = "CPU"
        try:
            for device in prefs.devices:
                device.use = device.type == "CPU"
            result["devices"] = _device_records(prefs)
        except Exception:
            pass
        return result

    candidates = ["CUDA", "OPTIX"] if requested == "auto" else [_NVIDIA_BACKENDS[requested]]
    attempts: list[dict[str, Any]] = []
    for backend in candidates:
        if backend not in supported:
            attempts.append({"backend": backend, "reason": "backend is not compiled into this Blender build"})
            continue
        try:
            _refresh(prefs, backend)
        except Exception as exc:
            attempts.append({"backend": backend, "reason": f"could not activate backend: {exc}"})
            continue
        gpu_devices = [device for device in prefs.devices if device.type != "CPU"]
        attempts.append(
            {
                "backend": backend,
                "devices": [str(device.name) for device in gpu_devices],
            }
        )
        if gpu_devices:
            for device in prefs.devices:
                device.use = device in gpu_devices
            scene.cycles.device = "GPU"
            result.update(
                {
                    "actual": "GPU",
                    "backend": backend,
                    "gpu_names": [str(device.name) for device in gpu_devices],
                    "fallback": False,
                    "reason": f"Cycles will use {backend} GPU device(s)",
                    "devices": _device_records(prefs),
                    "attempts": attempts,
                }
            )
            return result

    # No usable GPU was found.  Leave the scene in a known-good CPU state.
    scene.cycles.device = "CPU"
    try:
        for device in prefs.devices:
            device.use = device.type == "CPU"
    except Exception:
        pass
    result.update(
        {
            "actual": "CPU",
            "backend": "CPU",
            "fallback": True,
            "reason": (
                f"requested {requested} GPU acceleration but no usable CUDA/OptiX device "
                "was found; using CPU"
            ),
            "attempts": attempts,
            "devices": _device_records(prefs),
        }
    )
    return result
