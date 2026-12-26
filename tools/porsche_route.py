"""Shared route, timing and vehicle state for the Porsche mountain shot.

Used by both the offline car-animation builder and the production scene builder
so the car root, wheel clips and cameras always agree. It has no Blender or
third-party dependencies.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

# A winding mountain road. The car starts at s=0. The tunnel occupies
# [TUNNEL_START, TUNNEL_EXIT]; shot 4 starts at the entrance and shot 5 starts
# at the exit. Elevations are in metres.
CONTROL_POINTS: tuple[tuple[float, float, float], ...] = (
    (0.0, 0.0, 0.0),
    (0.0, 45.0, 1.5),
    (18.0, 85.0, 3.0),
    (22.0, 130.0, 5.0),
    (0.0, 165.0, 7.0),
    (-22.0, 200.0, 9.0),
    (-22.0, 242.0, 11.0),
    (-8.0, 283.0, 13.0),
    (20.0, 318.0, 15.0),
    (58.0, 345.0, 17.0),
    (102.0, 360.0, 19.0),
    (145.0, 365.0, 20.0),
)

WHEELBASE = 2.45
LANE_OFFSET = 1.65  # right lane centre, to the right of the road centreline
CAR_Z_LIFT = 0.033
SHOT_DURATION = 4.0
SHOT_COUNT = 5

# The car's speed at the boundaries of the five shots. Speeds are linear
# between these knots. The tunnel shot accelerates; the last shot brakes into
# the corner.
SPEED_TIMES = (0.0, 4.0, 8.0, 12.0, 16.0, 20.0)
SPEED_VALUES = (18.0, 22.0, 24.0, 21.0, 24.0, 14.0)

TUNNEL_START = 262.0
TUNNEL_EXIT = 352.0


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _length(a):
    return math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2)


def _normalize(a):
    length = _length(a)
    if length <= 1e-12:
        return (0.0, 0.0, 1.0)
    return _scale(a, 1.0 / length)


def _catmull(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return tuple(
        0.5
        * (
            2.0 * p1[i]
            + (-p0[i] + p2[i]) * t
            + (2.0 * p0[i] - 5.0 * p1[i] + 4.0 * p2[i] - p3[i]) * t2
            + (-p0[i] + 3.0 * p1[i] - 3.0 * p2[i] + p3[i]) * t3
        )
        for i in range(3)
    )


def _build_samples(points: Iterable[tuple[float, float, float]], subdivisions: int = 160):
    points = tuple(points)
    extended = (points[0],) + points + (points[-1],)
    samples: list[tuple[float, float, float]] = []
    for index in range(len(points) - 1):
        p0, p1, p2, p3 = extended[index : index + 4]
        for step in range(subdivisions):
            samples.append(_catmull(p0, p1, p2, p3, step / subdivisions))
    samples.append(points[-1])
    distances = [0.0]
    for index in range(1, len(samples)):
        distances.append(distances[-1] + _length(_sub(samples[index], samples[index - 1])))
    return samples, distances


_ROUTE_POINTS, _ROUTE_DISTANCES = _build_samples(CONTROL_POINTS)
ROUTE_LENGTH = _ROUTE_DISTANCES[-1]


def _position_at_distance(distance: float):
    if distance <= 0.0:
        return _ROUTE_POINTS[0]
    if distance >= ROUTE_LENGTH:
        return _ROUTE_POINTS[-1]
    lo = 0
    hi = len(_ROUTE_DISTANCES) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if _ROUTE_DISTANCES[mid] <= distance:
            lo = mid
        else:
            hi = mid
    span = _ROUTE_DISTANCES[hi] - _ROUTE_DISTANCES[lo]
    factor = 0.0 if span <= 0 else (distance - _ROUTE_DISTANCES[lo]) / span
    a = _ROUTE_POINTS[lo]
    b = _ROUTE_POINTS[hi]
    return tuple(a[i] + (b[i] - a[i]) * factor for i in range(3))


def route_point(distance: float):
    return _position_at_distance(distance)


def route_tangent(distance: float):
    center = route_point(distance)
    before = route_point(distance - 0.25)
    after = route_point(distance + 0.25)
    return _normalize(_sub(after, before))


def route_right(distance: float):
    tangent = route_tangent(distance)
    right = (tangent[1] * 0.0 - 0.0, 0.0, 0.0 - tangent[1] * 1.0)
    # right = up x forward, where up=(0,0,1)
    return _normalize((tangent[1], -tangent[0], 0.0))


def route_heading(distance: float) -> float:
    tangent = route_tangent(distance)
    # The car model points along local -Y. Heading is rotation about Z.
    return math.degrees(math.atan2(tangent[0], -tangent[1]))


def route_curvature(distance: float) -> float:
    delta = 0.5
    a = math.radians(route_heading(distance - delta))
    b = math.radians(route_heading(distance + delta))
    difference = b - a
    while difference > math.pi:
        difference -= 2.0 * math.pi
    while difference < -math.pi:
        difference += 2.0 * math.pi
    return difference / (2.0 * delta)


def route_pitch(distance: float) -> float:
    """Degrees around the car's local X that keep the body on the road slope."""
    tangent = route_tangent(distance)
    horizontal = math.hypot(tangent[0], tangent[1])
    return -math.degrees(math.atan2(tangent[2], horizontal)) if horizontal else 0.0


def _speed_at_time(time: float) -> float:
    if time <= SPEED_TIMES[0]:
        return SPEED_VALUES[0]
    for index in range(len(SPEED_TIMES) - 1):
        if time <= SPEED_TIMES[index + 1]:
            span = SPEED_TIMES[index + 1] - SPEED_TIMES[index]
            factor = 0.0 if span <= 0 else (time - SPEED_TIMES[index]) / span
            return SPEED_VALUES[index] + (SPEED_VALUES[index + 1] - SPEED_VALUES[index]) * factor
    return SPEED_VALUES[-1]


def _acceleration_at_time(time: float) -> float:
    for index in range(len(SPEED_TIMES) - 1):
        if time <= SPEED_TIMES[index + 1]:
            span = SPEED_TIMES[index + 1] - SPEED_TIMES[index]
            return (SPEED_VALUES[index + 1] - SPEED_VALUES[index]) / span
    return 0.0


_DISTANCE_KNOTS = [0.0]
for _index in range(len(SPEED_TIMES) - 1):
    _DISTANCE_KNOTS.append(
        _DISTANCE_KNOTS[-1]
        + 0.5 * (SPEED_VALUES[_index] + SPEED_VALUES[_index + 1])
        * (SPEED_TIMES[_index + 1] - SPEED_TIMES[_index])
    )


def distance_at_time(time: float) -> float:
    """Distance along the route centreline after ``time`` seconds."""
    if time <= SPEED_TIMES[0]:
        return 0.0
    for index in range(len(SPEED_TIMES) - 1):
        if time <= SPEED_TIMES[index + 1]:
            start = SPEED_TIMES[index]
            end = SPEED_TIMES[index + 1]
            span = end - start
            tau = time - start
            acceleration = (SPEED_VALUES[index + 1] - SPEED_VALUES[index]) / span
            return _DISTANCE_KNOTS[index] + SPEED_VALUES[index] * tau + 0.5 * acceleration * tau * tau
    return _DISTANCE_KNOTS[-1]


def speed_at_time(time: float) -> float:
    return _speed_at_time(time)


@dataclass(frozen=True)
class CarState:
    time: float
    distance: float
    speed: float
    position: tuple[float, float, float]
    heading_deg: float
    pitch_deg: float
    steering_deg: float
    lateral_accel: float
    forward: tuple[float, float, float]
    right: tuple[float, float, float]


def car_state(time: float) -> CarState:
    distance = distance_at_time(time)
    speed = speed_at_time(time)
    center = route_point(distance)
    forward = route_tangent(distance)
    right = route_right(distance)
    position = (
        center[0] + right[0] * LANE_OFFSET,
        center[1] + right[1] * LANE_OFFSET,
        center[2] + CAR_Z_LIFT,
    )
    curvature = route_curvature(distance)
    steering = math.degrees(math.atan(WHEELBASE * curvature))
    steering = max(-16.0, min(16.0, steering))
    lateral_accel = speed * speed * curvature
    return CarState(
        time=time,
        distance=distance,
        speed=speed,
        position=position,
        heading_deg=route_heading(distance),
        pitch_deg=route_pitch(distance),
        steering_deg=steering,
        lateral_accel=lateral_accel,
        forward=forward,
        right=right,
    )


if __name__ == "__main__":
    print(f"route length {ROUTE_LENGTH:.2f} m")
    print("distance knots", [round(v, 2) for v in _DISTANCE_KNOTS])
    for index in range(SHOT_COUNT):
        time = index * SHOT_DURATION
        state = car_state(time)
        print(
            round(time, 2),
            "s", round(state.distance, 2),
            "v", round(state.speed, 2),
            "pos", tuple(round(v, 2) for v in state.position),
            "heading", round(state.heading_deg, 1),
            "steer", round(state.steering_deg, 1),
        )
    for distance in (0.0, 80.0, 172.0, 262.0, 352.0, 428.0):
        point = route_point(distance)
        print("point", distance, tuple(round(v, 2) for v in point), "heading", round(route_heading(distance), 1), "curv", round(route_curvature(distance), 4), "steer", round(math.degrees(math.atan(WHEELBASE*route_curvature(distance))), 1))
