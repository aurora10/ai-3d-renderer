"""Deterministic animation evaluation and camera math.

Everything in this module is pure Python so tests can run without Blender.
Blender-specific baking helpers are imported lazily at the bottom and only
when called from inside Blender.

Timeline convention
-------------------
* Frames are numbered from 1.
* Frame 1 is sampled at t = 0.
* Frame N is sampled at t = (N - 1) / fps.
* The clip lasts N / fps seconds, so the final frame starts one frame before
  the nominal clip end.

Animation tracks use "cue" semantics: sorted by start time, the latest track
whose start time is at or before the current time supplies the property value.
A track holds its final value after its end time.  This makes multiple
sequential animation sequences easy to express.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from scene_engine.schema import EASINGS


def clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def ease(value: float, easing: str) -> float:
    """Apply an easing curve to a value already in [0, 1]."""
    u = clamp01(value)
    if easing not in EASINGS:
        raise ValueError(f"Unknown easing '{easing}'")
    if easing == "linear":
        return u
    if easing == "ease_in":
        return u * u
    if easing == "ease_out":
        return 1.0 - (1.0 - u) * (1.0 - u)
    if easing == "ease_in_out":
        return u * u * (3.0 - 2.0 * u)
    # step: hold the starting value until the segment end
    return 0.0 if u < 1.0 else 1.0


def frame_count(duration: float, fps: int) -> int:
    count = int(round(float(duration) * int(fps)))
    if count < 1:
        raise ValueError("Duration and FPS produce fewer than one frame")
    return count


def frame_time(frame: int, fps: int) -> float:
    if frame < 1:
        raise ValueError("Frame numbers start at 1")
    return (frame - 1) / float(fps)


def frames(duration: float, fps: int) -> Iterable[tuple[int, float]]:
    total = frame_count(duration, fps)
    for frame in range(1, total + 1):
        yield frame, frame_time(frame, fps)


# ---------------------------------------------------------------------------
# Vector and rotation helpers
# ---------------------------------------------------------------------------


def _vadd(a: list[float], b: list[float]) -> list[float]:
    return [a[i] + b[i] for i in range(3)]


def _vsub(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> list[float]:
    return [a[i] - b[i] for i in range(3)]


def _vscale(a: list[float] | tuple[float, ...], scalar: float) -> list[float]:
    return [a[i] * scalar for i in range(3)]


def _vdot(a: Iterable[float], b: Iterable[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _vlen(a: Iterable[float]) -> float:
    return math.sqrt(max(0.0, _vdot(a, a)))


def vnormalize(a: list[float] | tuple[float, ...]) -> list[float]:
    length = _vlen(a)
    if length < 1e-15:
        raise ValueError("Cannot normalize a zero-length vector")
    return [component / length for component in a]


def _cross(a: Iterable[float], b: Iterable[float]) -> list[float]:
    ax, ay, az = a
    bx, by, bz = b
    return [ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx]


def _matmul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _matvec(matrix: list[list[float]], vector: Iterable[float]) -> list[float]:
    return [sum(matrix[i][k] * vector[k] for k in range(3)) for i in range(3)]


def euler_xyz_matrix(rotation_degrees: list[float]) -> list[list[float]]:
    """Return Blender's Euler XYZ rotation matrix (R = Rz @ Ry @ Rx)."""
    rx, ry, rz = (math.radians(float(angle)) for angle in rotation_degrees)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    rot_x = [[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]]
    rot_y = [[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]]
    rot_z = [[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]]
    return _matmul(_matmul(rot_z, rot_y), rot_x)


def rotate_vector(rotation_degrees: list[float], vector: list[float]) -> list[float]:
    return _matvec(euler_xyz_matrix(rotation_degrees), vector)


def camera_forward(rotation_degrees: list[float]) -> list[float]:
    """Unit vector along the camera's local -Z axis."""
    return vnormalize(rotate_vector(rotation_degrees, [0.0, 0.0, -1.0]))


def look_at_euler_degrees(
    position: list[float] | tuple[float, ...],
    target: list[float] | tuple[float, ...],
    up: list[float] | tuple[float, ...] = (0.0, 0.0, 1.0),
) -> list[float]:
    """Euler XYZ angles that make a Blender camera look at ``target``.

    A Blender camera looks down its local -Z axis with local +Y as up.
    """
    direction = _vsub(target, position)
    if _vlen(direction) < 1e-12:
        raise ValueError("Camera position and target must differ")
    local_z = vnormalize([-component for component in direction])  # local +Z points backwards
    x_axis = _cross(up, local_z)
    if _vlen(x_axis) < 1e-9:
        # Looking straight up or down: choose a stable reference right vector.
        x_axis = [1.0, 0.0, 0.0]
    else:
        x_axis = vnormalize(x_axis)
    y_axis = _cross(local_z, x_axis)
    matrix = [
        [x_axis[0], y_axis[0], local_z[0]],
        [x_axis[1], y_axis[1], local_z[1]],
        [x_axis[2], y_axis[2], local_z[2]],
    ]
    # Decompose R = Rz @ Ry @ Rx.
    s_y = -matrix[2][0]
    s_y = max(-1.0, min(1.0, s_y))
    y_angle = math.asin(s_y)
    x_angle = math.atan2(matrix[2][1], matrix[2][2])
    z_angle = math.atan2(matrix[1][0], matrix[0][0])
    return [math.degrees(x_angle), math.degrees(y_angle), math.degrees(z_angle)]


# ---------------------------------------------------------------------------
# Animation evaluation
# ---------------------------------------------------------------------------


def _interpolate(from_value: Any, to_value: Any, factor: float, property_name: str) -> Any:
    if property_name == "visibility":
        # Visibility is discrete.  It switches at the end of the segment.
        return to_value if factor >= 1.0 else from_value
    if isinstance(from_value, bool) or isinstance(to_value, bool):
        raise ValueError("Boolean values are only valid for the visibility property")
    if isinstance(from_value, list):
        return [float(from_value[i]) + (float(to_value[i]) - float(from_value[i])) * factor for i in range(len(from_value))]
    return float(from_value) + (float(to_value) - float(from_value)) * factor


def _track_segment_value(track: dict[str, Any], current_time: float) -> Any:
    property_name = track["property"]
    easing_name = track.get("easing", "linear")
    if "keyframes" in track:
        keyframes = track["keyframes"]
        if current_time <= keyframes[0]["time"]:
            return keyframes[0]["value"]
        for index in range(len(keyframes) - 1):
            left = keyframes[index]
            right = keyframes[index + 1]
            if current_time <= right["time"]:
                span = right["time"] - left["time"]
                if span <= 0:
                    return right["value"]
                factor = ease((current_time - left["time"]) / span, easing_name)
                return _interpolate(left["value"], right["value"], factor, property_name)
        return keyframes[-1]["value"]
    start = float(track["start"])
    end = float(track["end"])
    if current_time <= start:
        return track["from"]
    if current_time >= end:
        return track["to"]
    span = end - start
    if span <= 0:
        return track["to"]
    factor = ease((current_time - start) / span, easing_name)
    return _interpolate(track["from"], track["to"], factor, property_name)


def _track_start(track: dict[str, Any]) -> float:
    if "start" in track:
        return float(track["start"])
    if track.get("keyframes"):
        return float(track["keyframes"][0]["time"])
    return 0.0


def evaluate_tracks(base_value: Any, tracks: list[dict[str, Any]], property_name: str, t: float) -> Any:
    """Evaluate one property at time ``t`` using cue semantics."""
    ordered = sorted(
        ((index, track) for index, track in enumerate(tracks) if track["property"] == property_name),
        key=lambda item: (_track_start(item[1]), item[0]),
    )
    value = base_value
    for _, track in ordered:
        if t + 1e-12 >= _track_start(track):
            value = _track_segment_value(track, t)
    return value


def object_pose(object_spec: dict[str, Any], t: float) -> dict[str, Any]:
    """Evaluate one object's local transform and visibility at time t."""
    tracks = object_spec.get("animation", [])
    location = [float(value) for value in evaluate_tracks(object_spec["position"], tracks, "location", t)]
    rotation = [float(value) for value in evaluate_tracks(object_spec["rotation"], tracks, "rotation", t)]
    scale = [float(value) for value in evaluate_tracks(object_spec["scale"], tracks, "scale", t)]
    visible = bool(evaluate_tracks(bool(object_spec.get("visible", True)), tracks, "visibility", t))
    return {"location": location, "rotation": rotation, "scale": scale, "visible": visible}


def target_position(camera_spec: dict[str, Any], objects_by_id: dict[str, dict[str, Any]], t: float) -> list[float] | None:
    target = camera_spec.get("target")
    if target is None:
        return None
    offset = [float(value) for value in target.get("offset", [0.0, 0.0, 0.0])]
    if target.get("type") == "object":
        object_id = target["object"]
        object_spec = objects_by_id[object_id]
        base = [float(value) for value in object_spec["position"]]
        origin = evaluate_tracks(base, object_spec.get("animation", []), "location", t)
        return _vadd([float(value) for value in origin], offset)
    if target.get("type") == "point":
        base = [float(value) for value in target["position"]]
        return _vadd(base, offset)
    raise ValueError(f"Unsupported camera target type: {target.get('type')!r}")


def camera_pose(camera_spec: dict[str, Any], objects_by_id: dict[str, dict[str, Any]], t: float) -> dict[str, Any]:
    """Evaluate the camera at time t, including look-at and dolly movement."""
    tracks = camera_spec.get("animation", [])
    location = [float(value) for value in evaluate_tracks(camera_spec["position"], tracks, "location", t)]
    rotation = [float(value) for value in evaluate_tracks(camera_spec["rotation"], tracks, "rotation", t)]
    dolly = float(evaluate_tracks(0.0, tracks, "dolly", t))
    focal_length = float(evaluate_tracks(camera_spec.get("focal_length", 35.0), tracks, "focal_length", t))
    ortho_scale = float(evaluate_tracks(camera_spec.get("ortho_scale", 10.0), tracks, "ortho_scale", t))
    target = target_position(camera_spec, objects_by_id, t)

    if target is not None:
        if _vlen(_vsub(target, location)) < 1e-12:
            # Degenerate pose: use the authored rotation as the direction fallback.
            forward = camera_forward(rotation)
        else:
            forward = vnormalize(_vsub(target, location))
        final_location = _vadd(location, _vscale(forward, dolly))
        try:
            final_rotation = look_at_euler_degrees(final_location, target)
        except ValueError:
            final_rotation = rotation
    else:
        forward = camera_forward(rotation)
        final_location = _vadd(location, _vscale(forward, dolly))
        final_rotation = rotation

    return {
        "location": final_location,
        "rotation": final_rotation,
        "focal_length": focal_length,
        "ortho_scale": ortho_scale,
        "dolly": dolly,
        "target_position": target,
    }


# ---------------------------------------------------------------------------
# Optional Blender baking (imported only inside Blender)
# ---------------------------------------------------------------------------


def bake_object_animation(
    obj: Any,
    object_spec: dict[str, Any],
    fps: int,
    frame_end: int,
    *,
    visibility_objects: Iterable[Any] | None = None,
) -> None:
    """Insert one transform/visibility key per frame on a Blender object.

    A preserved imported model is a hierarchy (an empty parent, an armature
    and several meshes), so the logical object's scene visibility must be
    keyed on every mesh. The root still carries the scene transform animation.
    """
    obj.rotation_mode = "XYZ"
    visibility_targets: list[Any] = []
    for target in (obj, *(visibility_objects or [])):
        if target not in visibility_targets:
            visibility_targets.append(target)
    for frame in range(1, frame_end + 1):
        t = frame_time(frame, fps)
        pose = object_pose(object_spec, t)
        obj.location = pose["location"]
        obj.rotation_euler = [math.radians(angle) for angle in pose["rotation"]]
        obj.scale = pose["scale"]
        for target in visibility_targets:
            target.hide_render = not pose["visible"]
            target.hide_viewport = not pose["visible"]
        obj.keyframe_insert(data_path="location", frame=frame)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
        obj.keyframe_insert(data_path="scale", frame=frame)
        for target in visibility_targets:
            target.keyframe_insert(data_path="hide_render", frame=frame)
            target.keyframe_insert(data_path="hide_viewport", frame=frame)
    # One key per frame makes the baked curves exact at rendered frames.
    _set_fcurve_interpolation(obj, None, "LINEAR")
    for target in visibility_targets:
        _set_fcurve_interpolation(target, "hide_render", "CONSTANT")
        _set_fcurve_interpolation(target, "hide_viewport", "CONSTANT")


def bake_camera_animation(
    camera_object: Any,
    camera_data: Any,
    camera_spec: dict[str, Any],
    objects_by_id: dict[str, dict[str, Any]],
    fps: int,
    frame_end: int,
) -> list[dict[str, Any]]:
    """Bake camera transforms and return the per-frame camera samples."""
    camera_object.rotation_mode = "XYZ"
    samples: list[dict[str, Any]] = []
    for frame in range(1, frame_end + 1):
        t = frame_time(frame, fps)
        pose = camera_pose(camera_spec, objects_by_id, t)
        camera_object.location = pose["location"]
        camera_object.rotation_euler = [math.radians(angle) for angle in pose["rotation"]]
        if camera_spec.get("type") == "orthographic":
            camera_data.type = "ORTHO"
            camera_data.ortho_scale = pose["ortho_scale"]
        else:
            camera_data.type = "PERSP"
            camera_data.lens = pose["focal_length"]
        camera_object.keyframe_insert(data_path="location", frame=frame)
        camera_object.keyframe_insert(data_path="rotation_euler", frame=frame)
        camera_data.keyframe_insert(data_path="ortho_scale", frame=frame)
        camera_data.keyframe_insert(data_path="lens", frame=frame)
        samples.append(
            {
                "frame": frame,
                "time_seconds": round(t, 9),
                "location": [round(float(value), 9) for value in pose["location"]],
                "rotation_euler_degrees": [round(float(value), 9) for value in pose["rotation"]],
                "focal_length_mm": round(float(pose["focal_length"]), 9),
                "ortho_scale": round(float(pose["ortho_scale"]), 9),
                "dolly": round(float(pose["dolly"]), 9),
                "target_position": (
                    [round(float(value), 9) for value in pose["target_position"]]
                    if pose["target_position"] is not None
                    else None
                ),
            }
        )
    _set_fcurve_interpolation(camera_object, None, "LINEAR")
    _set_fcurve_interpolation(camera_data, None, "LINEAR")
    return samples


def _set_fcurve_interpolation(datablock: Any, data_path: str | None, interpolation: str) -> None:
    animation_data = getattr(datablock, "animation_data", None)
    if not animation_data or not animation_data.action:
        return
    for fcurve in animation_data.action.fcurves:
        if data_path is not None and fcurve.data_path != data_path:
            continue
        for point in fcurve.keyframe_points:
            point.interpolation = interpolation
