from __future__ import annotations

import json
from pathlib import Path

from orchestrator.production import preflight_production, validate_production_file
from orchestrator.revision import build_shot_revision


def _write_project(tmp_path: Path) -> Path:
    production_dir = tmp_path / "productions" / "revision_demo"
    shots_dir = production_dir / "shots"
    shots_dir.mkdir(parents=True)
    (shots_dir / "texture.png").write_bytes(b"base color texture")
    (shots_dir / "sky.png").write_bytes(b"world image")
    (shots_dir / "model.bin").write_bytes(b"buffer")
    (shots_dir / "model_tex.png").write_bytes(b"model texture")
    (shots_dir / "model.gltf").write_text(
        json.dumps(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"uri": "model.bin", "byteLength": 6}],
                "images": [{"uri": "model_tex.png"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    scene = {
        "version": "1.0",
        "metadata": {"title": "Revision fixture"},
        "scene": {
            "name": "revision_shot",
            "duration": 0.1,
            "world": {"color": "#202633", "strength": 0.4, "image": "sky.png"},
        },
        "materials": {
            "painted": {
                "base_color": "#e6a23c",
                "textures": {"base_color": "texture.png"},
            }
        },
        "objects": [
            {
                "id": "model",
                "type": "imported_model",
                "params": {"path": "model.gltf", "preserve_hierarchy": True},
                "position": [0, 0, 0],
                "material": "painted",
            }
        ],
        "camera": {
            "type": "perspective",
            "position": [0, -4, 2],
            "focal_length": 35,
            "target": {"type": "point", "position": [0, 0, 0.5]},
        },
        "lights": [{"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3}],
        "passes": {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False},
    }
    (shots_dir / "shot_01.json").write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    (production_dir / "production.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "shots": [{"id": "shot_01", "scene": "shots/shot_01.json"}],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return production_dir / "production.json"


def _revision(project_root: Path, production_path: Path, mode: str = "preview"):
    production = validate_production_file(production_path)
    plan = preflight_production(production, mode)[0]
    return build_shot_revision(
        production="productions/revision_demo/production.json",
        shot_id=plan.shot.id,
        scene_path=plan.shot.scene_path,
        scene=plan.validated_scene,
        plan=plan.plan,
        mode=mode,
        project_root=project_root,
    )


def test_fingerprint_tracks_scene_textures_models_sidecars_and_mode(tmp_path: Path, project_root: Path):
    production_path = _write_project(tmp_path)
    shots_dir = production_path.parent / "shots"
    baseline = _revision(project_root, production_path)
    assert _revision(project_root, production_path).fingerprint == baseline.fingerprint

    roles = {item["role"] for item in baseline.dependencies}
    assert {
        "texture:base_color",
        "world-image",
        "imported-model",
        "gltf-buffer",
        "gltf-image",
    } <= roles

    scenes = {item["role"]: item for item in baseline.dependencies if "sha256" in item}
    assert scenes["imported-model"]["sha256"]
    assert scenes["gltf-buffer"]["sha256"]
    assert scenes["gltf-image"]["sha256"]

    scene_path = shots_dir / "shot_01.json"
    scene_path.write_text(scene_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    scene_change = _revision(project_root, production_path)
    assert scene_change.fingerprint != baseline.fingerprint

    (shots_dir / "texture.png").write_bytes(b"changed texture")
    texture_change = _revision(project_root, production_path)
    assert texture_change.fingerprint != scene_change.fingerprint

    (shots_dir / "sky.png").write_bytes(b"changed world")
    world_change = _revision(project_root, production_path)
    assert world_change.fingerprint != texture_change.fingerprint

    (shots_dir / "model.bin").write_bytes(b"changed buffer")
    buffer_change = _revision(project_root, production_path)
    assert buffer_change.fingerprint != world_change.fingerprint

    (shots_dir / "model_tex.png").write_bytes(b"changed model texture")
    image_change = _revision(project_root, production_path)
    assert image_change.fingerprint != buffer_change.fingerprint

    final = _revision(project_root, production_path, mode="final")
    assert final.fingerprint != image_change.fingerprint
