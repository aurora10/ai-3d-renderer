"""Build the monkey story scene JSON.

Run from the project root:

    python3 tools/build_story_scene.py

The JSON file is the editable scene; this helper recreates the delivered version.
"""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT = PROJECT_ROOT / 'examples' / 'monkey_motorcycle_story.json'
DURATION = 13.0
MOUTH = [-4.10, -0.78, 3.98]
BIKE_BASE_X = 11.0
BIKE_STOP_X = -0.40
BIKE_END_X = -11.0
BIKE_Y = 0.75
WHEEL_RADIUS = 0.36
BIKE_OFFSETS = {'driver': 0.05, 'passenger': 0.45, 'front_wheel': -0.75, 'rear_wheel': 0.75}


def loc_track(start, end, frm, to, easing='linear'):
    return {
        'property': 'location',
        'start': start,
        'end': end,
        'from': frm,
        'to': to,
        'easing': easing,
    }


def rotation_track(start, end, frm, to, easing='linear'):
    return {
        'property': 'rotation',
        'start': start,
        'end': end,
        'from': frm,
        'to': to,
        'easing': easing,
    }


def key_track(prop, values, easing='linear'):
    return {
        'property': prop,
        'easing': easing,
        'keyframes': [{'time': time, 'value': value} for time, value in values],
    }


def visibility(values):
    return {
        'property': 'visibility',
        'easing': 'step',
        'keyframes': [{'time': time, 'value': value} for time, value in values],
    }


def bolt_geometry():
    main = [
        (-0.06, 0.0, 3.05),
        (0.29, 0.0, 2.62),
        (-0.18, 0.0, 2.18),
        (0.28, 0.0, 1.74),
        (-0.05, 0.0, 1.28),
        (0.20, 0.0, 0.84),
        (-0.06, 0.0, 0.38),
        (0.12, 0.0, 0.0),
    ]
    branches = [
        [(0.27, 0.0, 1.74), (0.60, 0.0, 1.94), (0.78, 0.0, 1.88)],
        [(-0.17, 0.0, 2.18), (-0.48, 0.0, 2.38), (-0.62, 0.0, 2.34)],
        [(0.20, 0.0, 0.84), (0.42, 0.0, 1.02), (0.56, 0.0, 0.96)],
    ]
    vertices = []
    faces = []

    def add_path(points, width=0.11):
        for first, second in zip(points, points[1:]):
            ax, _, az = first
            bx, _, bz = second
            dx, dz = bx - ax, bz - az
            length = (dx * dx + dz * dz) ** 0.5
            if length < 1e-8:
                continue
            px, pz = -dz / length * width / 2.0, dx / length * width / 2.0
            base = len(vertices)
            vertices.extend([
                [ax - px, 0.0, az - pz],
                [ax + px, 0.0, az + pz],
                [bx + px, 0.0, bz + pz],
                [bx - px, 0.0, bz - pz],
            ])
            faces.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])

    add_path(main, width=0.15)
    for branch in branches:
        add_path(branch, width=0.09)
    return vertices, faces


def build():
    bolt_vertices, bolt_faces = bolt_geometry()
    objects = []

    objects.append({
        'id': 'ground',
        'type': 'plane',
        'params': {'size': 60.0},
        'position': [0.0, 0.0, 0.0],
        'material': 'grass',
    })
    objects.append({
        'id': 'path',
        'type': 'plane',
        'params': {'size': 1.0},
        'position': [0.0, BIKE_Y, 0.015],
        'scale': [40.0, 1.6, 1.0],
        'material': 'dirt',
    })
    objects.append({
        'id': 'tree',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/tree.glb'},
        'position': [-4.0, 0.0, 0.0],
    })

    banana_starts = [2.75, 3.10, 3.45, 3.80]
    banana_positions = [
        ([-3.20, -0.55, 3.98], [0.0, 0.0, -24.0], 1.10),
        ([-3.02, -0.55, 4.10], [0.0, 0.0, -4.0], 1.15),
        ([-3.30, -0.55, 4.19], [0.0, 0.0, 18.0], 1.00),
        ([-3.10, -0.55, 4.31], [0.0, 0.0, 8.0], 1.06),
    ]
    for index, (start, (position, rotation, scale)) in enumerate(zip(banana_starts, banana_positions), start=1):
        arrive = start + 0.35
        hide = arrive + 0.20
        objects.append({
            'id': f'banana_{index}',
            'type': 'imported_model',
            'params': {'path': 'assets/models/story/banana.glb'},
            'position': position,
            'rotation': rotation,
            'scale': [scale, scale, scale],
            'animation': [
                key_track(
                    'location',
                    [
                        (start, position),
                        (start + 0.18, [position[0] - 0.38, position[1] - 0.10, position[2] + 0.06]),
                        (arrive, MOUTH),
                    ],
                ),
                {'property': 'scale', 'start': arrive, 'end': hide, 'from': [scale, scale, scale], 'to': [0.01, 0.01, 0.01], 'easing': 'ease_in'},
                visibility([(0.0, True), (hide, False)]),
            ],
        })

    objects.append({
        'id': 'cloud_low',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/storm_cloud.glb'},
        'position': [0.0, 5.0, 10.4],
        'scale': [2.5, 1.6, 1.5],
        'visible': False,
        'animation': [
            visibility([(0.0, False), (4.4, True)]),
            loc_track(4.5, 6.0, [0.0, 5.0, 10.4], [0.0, 5.0, 5.2], 'ease_in_out'),
        ],
    })
    objects.append({
        'id': 'cloud_high',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/storm_cloud.glb'},
        'position': [-2.0, 9.0, 12.0],
        'scale': [3.2, 1.8, 2.2],
        'visible': False,
        'animation': [
            visibility([(0.0, False), (4.5, True)]),
            loc_track(4.7, 6.2, [-2.0, 9.0, 12.0], [-1.0, 9.0, 3.8], 'ease_in_out'),
        ],
    })

    bolt_specs = [
        ('bolt_1', [-5.15, 2.2, 4.4], [0.0, 0.0, 20.0], [1.05, 1.0, 1.05], [(5.25, 5.375), (6.75, 6.875)]),
        ('bolt_2', [-1.85, 2.6, 4.8], [0.0, 0.0, 6.0], [0.95, 1.0, 1.1], [(5.75, 5.875), (7.25, 7.375)]),
        ('bolt_3', [2.35, 2.3, 4.5], [0.0, 0.0, -12.0], [1.0, 1.0, 0.95], [(6.25, 6.375)]),
    ]
    for identifier, position, rotation, scale, pulses in bolt_specs:
        events = [(0.0, False)]
        for start, end in pulses:
            events.extend([(start, True), (end, False)])
        objects.append({
            'id': identifier,
            'type': 'custom_mesh',
            'params': {'vertices': bolt_vertices, 'faces': bolt_faces},
            'position': position,
            'rotation': rotation,
            'scale': scale,
            'material': 'lightning',
            'shading': 'flat',
            'visible': False,
            'animation': [visibility(events)],
        })

    # The first monkey climbs from the ground to the banana branch.
    objects.append({
        'id': 'monkey_a_climb',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/monkey_a_climb.glb'},
        'position': [-4.30, -0.55, 0.0],
        'animation': [
            key_track(
                'location',
                [
                    (0.0, [-4.30, -0.55, 0.0]),
                    (0.75, [-4.14, -0.55, 0.55]),
                    (1.25, [-4.21, -0.55, 1.05]),
                    (1.75, [-4.05, -0.55, 1.55]),
                    (2.25, [-4.15, -0.55, 2.05]),
                    (2.75, [-4.10, -0.55, 2.55]),
                ],
            ),
            key_track(
                'location',
                [
                    (6.5, [-4.10, -0.55, 2.55]),
                    (6.75, [-4.00, -0.55, 3.05]),
                    (7.0, [-3.40, -0.55, 2.70]),
                    (7.25, [-2.95, -0.55, 1.75]),
                    (7.5, [-2.70, -0.55, 0.70]),
                    (7.75, [-2.60, -0.55, 0.0]),
                ],
            ),
            key_track(
                'rotation',
                [
                    (5.25, [0.0, 0.0, 0.0]),
                    (5.333, [0.0, 0.0, 7.0]),
                    (5.416, [0.0, 0.0, -7.0]),
                    (5.5, [0.0, 0.0, 7.0]),
                    (5.583, [0.0, 0.0, -7.0]),
                    (5.666, [0.0, 0.0, 0.0]),
                    (5.75, [0.0, 0.0, 0.0]),
                    (5.833, [0.0, 0.0, -8.0]),
                    (5.916, [0.0, 0.0, 8.0]),
                    (6.0, [0.0, 0.0, -8.0]),
                    (6.083, [0.0, 0.0, 8.0]),
                    (6.166, [0.0, 0.0, 0.0]),
                ],
            ),
            visibility([(0.0, True), (7.75, False)]),
        ],
    })

    objects.append({
        'id': 'monkey_a_ground',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/monkey_a_ground.glb'},
        'position': [-2.60, -0.55, 0.0],
        'visible': False,
        'animation': [
            key_track(
                'location',
                [
                    (7.75, [-2.60, -0.55, 0.0]),
                    (8.0, [-2.60, -0.55, 0.2]),
                    (8.25, [-2.60, -0.55, 0.0]),
                    (8.5, [-2.60, -0.55, 0.06]),
                    (8.75, [-2.60, -0.55, 0.0]),
                ],
            ),
            key_track(
                'location',
                [
                    (9.5, [-2.60, -0.55, 0.0]),
                    (9.75, [-1.85, -0.10, 0.65]),
                    (10.0, [-0.80, 0.40, 1.05]),
                    (10.25, [0.05, BIKE_Y, 0.86]),
                ],
            ),
            rotation_track(8.0, 8.5, [0.0, 0.0, 0.0], [0.0, 0.0, 70.0], 'ease_in_out'),
            rotation_track(9.5, 10.25, [0.0, 0.0, 70.0], [0.0, 0.0, -90.0], 'ease_in_out'),
            visibility([(0.0, False), (7.75, True), (10.25, False)]),
        ],
    })

    objects.append({
        'id': 'monkey_a_ride',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/monkey_a_ride.glb'},
        'position': [BIKE_STOP_X + BIKE_OFFSETS['passenger'], BIKE_Y, 0.86],
        'rotation': [0.0, 0.0, -90.0],
        'scale': [0.95, 0.95, 0.95],
        'visible': False,
        'animation': [
            visibility([(0.0, False), (10.25, True)]),
            loc_track(
                10.5,
                13.0,
                [BIKE_STOP_X + BIKE_OFFSETS['passenger'], BIKE_Y, 0.86],
                [BIKE_END_X + BIKE_OFFSETS['passenger'], BIKE_Y, 0.86],
                'ease_in',
            ),
        ],
    })

    objects.append({
        'id': 'monkey_b_ride',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/monkey_b_ride.glb'},
        'position': [BIKE_BASE_X + BIKE_OFFSETS['driver'], BIKE_Y, 0.86],
        'rotation': [0.0, 0.0, -90.0],
        'animation': [
            loc_track(
                7.75,
                9.25,
                [BIKE_BASE_X + BIKE_OFFSETS['driver'], BIKE_Y, 0.86],
                [BIKE_STOP_X + BIKE_OFFSETS['driver'], BIKE_Y, 0.86],
                'ease_out',
            ),
            loc_track(
                10.5,
                13.0,
                [BIKE_STOP_X + BIKE_OFFSETS['driver'], BIKE_Y, 0.86],
                [BIKE_END_X + BIKE_OFFSETS['driver'], BIKE_Y, 0.86],
                'ease_in',
            ),
        ],
    })

    objects.append({
        'id': 'motorcycle',
        'type': 'imported_model',
        'params': {'path': 'assets/models/story/motorcycle_body.glb'},
        'position': [BIKE_BASE_X, BIKE_Y, 0.0],
        'animation': [
            loc_track(7.75, 9.25, [BIKE_BASE_X, BIKE_Y, 0.0], [BIKE_STOP_X, BIKE_Y, 0.0], 'ease_out'),
            loc_track(10.5, 13.0, [BIKE_STOP_X, BIKE_Y, 0.0], [BIKE_END_X, BIKE_Y, 0.0], 'ease_in'),
        ],
    })

    entry_distance = BIKE_BASE_X - BIKE_STOP_X
    exit_distance = BIKE_STOP_X - BIKE_END_X
    entry_angle = -(entry_distance / WHEEL_RADIUS) * 180.0 / 3.141592653589793
    exit_angle = -((entry_distance + exit_distance) / WHEEL_RADIUS) * 180.0 / 3.141592653589793
    for identifier, offset in (
        ('wheel_front', BIKE_OFFSETS['front_wheel']),
        ('wheel_rear', BIKE_OFFSETS['rear_wheel']),
    ):
        objects.append({
            'id': identifier,
            'type': 'imported_model',
            'params': {'path': 'assets/models/story/motorcycle_wheel.glb'},
            'position': [BIKE_BASE_X + offset, BIKE_Y, WHEEL_RADIUS],
            'animation': [
                loc_track(
                    7.75,
                    9.25,
                    [BIKE_BASE_X + offset, BIKE_Y, WHEEL_RADIUS],
                    [BIKE_STOP_X + offset, BIKE_Y, WHEEL_RADIUS],
                    'ease_out',
                ),
                loc_track(
                    10.5,
                    13.0,
                    [BIKE_STOP_X + offset, BIKE_Y, WHEEL_RADIUS],
                    [BIKE_END_X + offset, BIKE_Y, WHEEL_RADIUS],
                    'ease_in',
                ),
                {
                    'property': 'rotation',
                    'start': 7.75,
                    'end': 9.25,
                    'from': [0.0, 0.0, 0.0],
                    'to': [0.0, round(entry_angle, 3), 0.0],
                    'easing': 'ease_out',
                },
                {
                    'property': 'rotation',
                    'start': 10.5,
                    'end': 13.0,
                    'from': [0.0, round(entry_angle, 3), 0.0],
                    'to': [0.0, round(exit_angle, 3), 0.0],
                    'easing': 'ease_in',
                },
            ],
        })

    scene = {
        'version': '1.0',
        'metadata': {
            'title': 'Monkey, bananas and the motorcycle',
            'description': (
                'A stylized low-poly story: a monkey climbs a tree, eats a bunch of bananas, '
                'is frightened by a storm, leaps to the ground, and rides away on the back seat '
                'of another monkey\'s motorcycle. Character animation is object-level; limbs do not pose.'
            ),
            'storyboard': [
                '0.00-2.75: monkey A climbs the tree',
                '2.75-4.35: monkey A eats four bananas',
                '4.50-6.00: storm clouds move in',
                '5.25, 5.75, 6.25, 6.75, 7.25: lightning flashes',
                '6.50-7.75: frightened monkey A springs to the ground',
                '7.75-9.25: monkey B rides in on the motorcycle and stops',
                '9.50-10.25: monkey A jumps onto the back seat',
                '10.50-13.00: both monkeys ride away',
            ],
        },
        'scene': {
            'name': 'monkey_motorcycle_story',
            'duration': DURATION,
            'render_profile': 'draft',
            'world': {'color': '#6B8FB8', 'strength': 0.55},
        },
        'materials': {
            'grass': {'base_color': '#3F6D3B', 'roughness': 1.0},
            'dirt': {'base_color': '#7D5A39', 'roughness': 1.0},
            'lightning': {
                'base_color': '#EAF6FF',
                'roughness': 0.2,
                'emission_color': '#DCEBFF',
                'emission_strength': 7.0,
            },
        },
        'objects': objects,
        'camera': {
            'type': 'perspective',
            'position': [0.0, -17.0, 4.7],
            'focal_length': 35.0,
            'clip_start': 0.1,
            'clip_end': 100.0,
            'target': {'type': 'point', 'position': [0.0, 0.0, 3.2]},
        },
        'lights': [
            {
                'id': 'sun',
                'type': 'sun',
                'rotation': [50.0, 0.0, 30.0],
                'color': '#FFF1D8',
                'energy': 3.0,
            },
            {
                'id': 'fill',
                'type': 'area',
                'position': [-3.0, -6.0, 6.0],
                'rotation': [60.0, 0.0, -30.0],
                'color': '#C3D9FF',
                'energy': 250.0,
                'size': 6.0,
            },
        ],
    }

    OUT.write_text(json.dumps(scene, indent=2) + '\n', encoding='utf-8')
    print(f'wrote {OUT} with {len(objects)} objects, {len(json.dumps(scene))} chars')
    print(f'wheel angles: {entry_angle:.1f} then {exit_angle:.1f}')


if __name__ == '__main__':
    build()
