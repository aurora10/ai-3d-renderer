from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from orchestrator.blender_runner import discover_blender
from orchestrator.job_manager import create_render_job
from orchestrator.pipeline import export_outputs, render_scene
from orchestrator.validator import SceneValidationError, validate_scene


def _scene(params: dict) -> dict:
    return {
        "version": "1.0",
        "metadata": {"title": "Rigged import probe"},
        "scene": {
            "name": "rigged_import_probe",
            "duration": 14 / 12,
            "fps": 12,
            "resolution": {"width": 64, "height": 36},
            "render_profile": "draft",
            "world": {"color": "#202633", "strength": 0.4},
        },
        "passes": {"rgb": True, "depth": False, "normals": False, "masks": True, "edges": False},
        "objects": [
            {
                "id": "floor",
                "type": "plane",
                "params": {"size": 12},
                "material": {"base_color": "#333333"},
            },
            {
                "id": "hero",
                "type": "imported_model",
                "params": params,
                "animation": [
                    {
                        "property": "location",
                        "start": 0.0,
                        "end": 0.75,
                        "from": [0.0, 0.0, 0.0],
                        "to": [1.0, 0.0, 0.0],
                        "easing": "linear",
                    },
                    {
                        "property": "visibility",
                        "start": 0.0,
                        "end": 1.0,
                        "from": True,
                        "to": False,
                        "easing": "step",
                    },
                ],
            },
        ],
        "camera": {
            "type": "perspective",
            "position": [3.0, -6.0, 2.6],
            "focal_length": 35.0,
            "target": {"type": "point", "position": [0.0, 0.0, 1.2]},
        },
        "lights": [{"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3.0}],
    }


def test_rig_import_parameters_validate(project_root: Path, profiles: dict, defaults: dict):
    scene = _scene(
        {
            "path": "assets/models/rigged_robot.glb",
            "preserve_hierarchy": True,
            "animation": "Wave",
            "loop": True,
        }
    )
    validated = validate_scene(
        scene,
        profiles=profiles,
        defaults=defaults,
        base_dir=project_root / "examples",
    )
    assert validated["objects"][1]["params"] == {
        "path": "assets/models/rigged_robot.glb",
        "preserve_hierarchy": True,
        "animation": "Wave",
        "loop": True,
    }

    scene = _scene(
        {
            "path": "assets/models/rigged_robot.glb",
            "preserve_hierarchy": "yes",
            "animation": 3,
            "loop": "yes",
            "unexpected": True,
        }
    )
    with pytest.raises(SceneValidationError) as exc_info:
        validate_scene(
            scene,
            profiles=profiles,
            defaults=defaults,
            base_dir=project_root / "examples",
        )
    message = str(exc_info.value)
    assert "preserve_hierarchy" in message
    assert "animation" in message
    assert "loop" in message
    assert "unknown field" in message


@pytest.mark.integration
def test_rigged_import_preserves_clip_masks_and_scene_animation(tmp_path: Path):
    scene = _scene(
        {
            "path": "assets/models/rigged_robot.glb",
            "animation": "Wave",
            "loop": True,
        }
    )
    scene_path = tmp_path / "scene.json"
    scene_path.write_text(json.dumps(scene, indent=2), encoding="utf-8")
    job = create_render_job(
        scene,
        output_dir=tmp_path / "out",
        scene_path=scene_path,
    )
    result = render_scene(job, overwrite=True)
    assert result.report["status"] == "ok", result.report
    assert result.plan["frame_count"] == 14
    result = export_outputs(result)
    manifest = json.loads((job.output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["object_id_map"] == {"floor": 1, "hero": 2}
    assert (job.output_dir / "masks" / "hero" / "mask_0001.png").is_file()

    inspect_script = tmp_path / "inspect_rig.py"
    inspect_script.write_text(
        '''import json
import bpy

bpy.ops.wm.open_mainfile(filepath=__BLEND__)
scene = bpy.context.scene
root = bpy.data.objects.get("hero")
armature = bpy.data.objects.get("RiggedRobotRig")
body = bpy.data.objects.get("RiggedRobotBody")
armature_data = armature.animation_data
nla = [
    {
        "name": track.name,
        "mute": track.mute,
        "strips": [
            {"name": strip.name, "start": strip.frame_start, "end": strip.frame_end, "repeat": strip.repeat}
            for strip in track.strips
        ],
    }
    for track in armature_data.nla_tracks
]
samples = []
for frame in (1, 7, 13, 14):
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    samples.append(
        {
            "frame": frame,
            "root_location": list(root.location),
            "armature_world": list(armature.matrix_world.translation),
            "upper_quaternion": list(armature.pose.bones["upper"].rotation_quaternion),
            "body_hide_render": body.hide_render,
        }
    )
print(
    "AI3D_RIG "
    + json.dumps(
        {
            "root_type": root.type,
            "armature_parent": armature.parent.name if armature.parent else None,
            "body_parent": body.parent.name if body.parent else None,
            "body_pass_index": body.pass_index,
            "body_modifiers": [modifier.type for modifier in body.modifiers],
            "active_action": armature_data.action.name if armature_data.action else None,
            "nla": nla,
            "samples": samples,
        }
    )
)
'''.replace("__BLEND__", repr(str(job.output_dir / "scene.blend"))),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            str(discover_blender()),
            "--background",
            "--factory-startup",
            "--python",
            str(inspect_script),
        ],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    payload = next(
        (line[len("AI3D_RIG ") :] for line in completed.stdout.splitlines() if line.startswith("AI3D_RIG ")),
        None,
    )
    assert payload is not None, completed.stdout[-2000:]
    report = json.loads(payload)
    assert report["root_type"] == "EMPTY"
    assert report["armature_parent"] == "hero"
    assert report["body_parent"] == "RiggedRobotRig"
    assert report["body_pass_index"] == 2
    assert "ARMATURE" in report["body_modifiers"]
    assert report["active_action"] is None
    tracks = {track["name"]: track for track in report["nla"]}
    assert tracks["Wave"]["mute"] is False
    assert tracks["Lean"]["mute"] is True
    wave_strip = tracks["Wave"]["strips"][0]
    assert wave_strip["repeat"] == pytest.approx(2.0)
    samples = {sample["frame"]: sample for sample in report["samples"]}
    assert samples[1]["root_location"][0] == pytest.approx(0.0, abs=1e-5)
    assert samples[13]["root_location"][0] == pytest.approx(1.0, abs=1e-5)
    assert samples[13]["armature_world"][0] == pytest.approx(1.0, abs=1e-5)
    assert samples[1]["upper_quaternion"] == pytest.approx([1.0, 0.0, 0.0, 0.0], abs=1e-5)
    assert samples[7]["upper_quaternion"][2] > 0.25
    assert samples[13]["upper_quaternion"] == pytest.approx([1.0, 0.0, 0.0, 0.0], abs=1e-5)
    assert samples[14]["upper_quaternion"] != pytest.approx([1.0, 0.0, 0.0, 0.0], abs=1e-5)
    assert samples[1]["body_hide_render"] is False
    assert samples[14]["body_hide_render"] is True
