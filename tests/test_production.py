from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from adapters.generic_video import probe_video
from orchestrator.job_manager import OutputDirectoryError
from orchestrator.production_selection import ProductionSelectionError, select_latest_production
from orchestrator.production import (
    ProductionError,
    preflight_production,
    render_production,
    validate_production_file,
)


def _shot_scene(name: str) -> dict:
    return {
        "version": "1.0",
        "scene": {"name": name, "duration": 0.1},
        "materials": {"box": {"base_color": "#e6a23c", "roughness": 0.5}},
        "objects": [
            {
                "id": "box",
                "type": "cube",
                "params": {"size": 1.0},
                "position": [0, 0, 0.5],
                "material": "box",
            }
        ],
        "camera": {
            "type": "perspective",
            "position": [0, -4.0, 2.0],
            "focal_length": 35,
            "target": {"type": "point", "position": [0, 0, 0.5]},
        },
        "lights": [{"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3}],
        "passes": {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False},
    }


def _make_production(
    tmp_path: Path,
    *,
    shots: list[tuple[str, dict]] | None = None,
    production_extra: dict | None = None,
) -> Path:
    production_dir = tmp_path / "productions" / "unit_production"
    shots_dir = production_dir / "shots"
    shots_dir.mkdir(parents=True)
    shot_entries = []
    if shots is None:
        shots = [("shot_01", _shot_scene("unit_shot_01")), ("shot_02", _shot_scene("unit_shot_02"))]
    for shot_id, scene in shots:
        scene_path = shots_dir / f"{shot_id}.json"
        scene_path.write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
        shot_entries.append({"id": shot_id, "scene": f"shots/{shot_id}.json", "title": shot_id})
    production = {
        "version": "1.0",
        "metadata": {"title": "Unit production"},
        "shots": shot_entries,
    }
    if production_extra:
        production.update(production_extra)
    production_path = production_dir / "production.json"
    production_path.write_text(json.dumps(production, indent=2) + "\n", encoding="utf-8")
    return production_path


def test_production_manifest_resolves_ordered_shots(tmp_path: Path):
    production = validate_production_file(_make_production(tmp_path))
    assert production.slug == "unit_production"
    assert production.metadata["title"] == "Unit production"
    assert [shot.id for shot in production.shots] == ["shot_01", "shot_02"]
    assert production.shots[0].scene_path.is_file()
    assert production.shots[0].scene_path.parent == production.root_dir / "shots"


def test_production_manifest_rejects_ambiguous_or_unsafe_shots(tmp_path: Path):
    production_path = _make_production(tmp_path)
    production = json.loads(production_path.read_text(encoding="utf-8"))

    duplicate = copy.deepcopy(production)
    duplicate["shots"][1]["id"] = "shot_01"
    production_path.write_text(json.dumps(duplicate), encoding="utf-8")
    with pytest.raises(ProductionError, match="duplicate shot id"):
        validate_production_file(production_path)

    missing = copy.deepcopy(production)
    missing["shots"][0]["scene"] = "shots/does_not_exist.json"
    production_path.write_text(json.dumps(missing), encoding="utf-8")
    with pytest.raises(ProductionError, match="file not found"):
        validate_production_file(production_path)

    outside = copy.deepcopy(production)
    outside["shots"][0]["scene"] = "../outside.json"
    production_path.write_text(json.dumps(outside), encoding="utf-8")
    with pytest.raises(ProductionError, match="'" + ".." + "' path"):
        validate_production_file(production_path)

    unknown = copy.deepcopy(production)
    unknown["vehicle_only"] = True
    production_path.write_text(json.dumps(unknown), encoding="utf-8")
    with pytest.raises(ProductionError, match="unknown field"):
        validate_production_file(production_path)


def test_production_preflight_rejects_render_settings_inside_a_shot(tmp_path: Path):
    scene = _shot_scene("unit_shot_01")
    scene["scene"]["fps"] = 24
    production_path = _make_production(tmp_path, shots=[("shot_01", scene)])
    production = validate_production_file(production_path)
    with pytest.raises(ProductionError, match="sets render setting"):
        preflight_production(production, "preview")


def test_production_preflight_reports_fixed_modes(tmp_path: Path):
    production = validate_production_file(_make_production(tmp_path))
    preview = preflight_production(production, "preview")
    final = preflight_production(production, "final")
    assert [item.plan["render_profile"] for item in preview] == ["draft", "draft"]
    assert {item.plan["frame_count"] for item in preview} == {1}
    assert [item.plan["render_profile"] for item in final] == ["reference", "reference"]
    assert {item.plan["frame_count"] for item in final} == {2}


def test_reuse_requires_marked_output_and_cannot_combine_with_overwrite(tmp_path: Path):
    production_path = _make_production(tmp_path)
    output_dir = tmp_path / "unmarked_output"
    output_dir.mkdir()
    (output_dir / "keep.txt").write_text("user file\n", encoding="utf-8")
    with pytest.raises(OutputDirectoryError, match="not marked"):
        render_production(
            production_path,
            mode="preview",
            output_dir=output_dir,
            reuse_shots=True,
        )
    with pytest.raises(ProductionError, match="cannot be combined"):
        render_production(
            production_path,
            mode="preview",
            output_dir=output_dir,
            reuse_shots=True,
            overwrite=True,
        )
    assert (output_dir / "keep.txt").read_text(encoding="utf-8") == "user file\n"
    assert not (output_dir / ".ai3d-production").exists()


def test_monkey_storm_production_is_a_valid_two_shot_production(project_root: Path):
    production = validate_production_file(
        project_root / "productions" / "monkey_storm_two_shot" / "production.json"
    )
    plans = preflight_production(production, "preview")
    assert [shot.id for shot in production.shots] == ["shot_01", "shot_02"]
    assert [item.plan["render_profile"] for item in plans] == ["draft", "draft"]
    assert sum(item.plan["frame_count"] for item in plans) == 156
    assert sum(item.plan["duration_seconds"] for item in plans) == 13.0


@pytest.mark.integration
def test_render_production_assembles_shots_and_keeps_their_outputs(tmp_path: Path):
    production_path = _make_production(tmp_path)
    output_dir = tmp_path / "assembled_output"

    result = render_production(
        production_path,
        mode="preview",
        output_dir=output_dir,
        overwrite=True,
    )

    assert result.mode == "preview"
    assert [shot.shot.id for shot in result.shots] == ["shot_01", "shot_02"]
    assert output_dir / "production_manifest.json" == result.output_dir / "production_manifest.json"
    assert (output_dir / "shots" / "shot_01" / "preview.mp4").is_file()
    assert (output_dir / "shots" / "shot_02" / "preview.mp4").is_file()
    assert (output_dir / "shots" / "shot_01" / "manifest.json").is_file()
    assert (output_dir / "preview.mp4").is_file()

    manifest = json.loads((output_dir / "production_manifest.json").read_text(encoding="utf-8"))
    assert manifest["mode"] == "preview"
    assert manifest["render_settings"] == {
        "profile": "draft",
        "engine": "cycles",
        "cycles_device_requested": "auto",
    }
    assert manifest["frame_count"] == 2
    assert manifest["duration_seconds"] == pytest.approx(2 / 12, abs=0.01)
    assert manifest["fps"] == 12
    assert manifest["resolution"] == {"width": 512, "height": 288}
    assert [shot["id"] for shot in manifest["shots"]] == ["shot_01", "shot_02"]
    assert [shot["source_scene"] for shot in manifest["shots"]] == [
        "shots/shot_01.json",
        "shots/shot_02.json",
    ]

    video = probe_video(output_dir / "preview.mp4")
    assert video["frame_count"] == 2
    assert video["width"] == 512
    assert video["height"] == 288
    assert video["fps"] == 12.0
    assert video["duration_seconds"] == pytest.approx(2 / 12, abs=0.01)

    shot_one_preview = output_dir / "shots" / "shot_01" / "preview.mp4"
    shot_two_preview = output_dir / "shots" / "shot_02" / "preview.mp4"
    first_times = {
        "shot_01": shot_one_preview.stat().st_mtime_ns,
        "shot_02": shot_two_preview.stat().st_mtime_ns,
    }
    reused = render_production(
        production_path,
        mode="preview",
        output_dir=output_dir,
        reuse_shots=True,
    )
    assert [shot.reused for shot in reused.shots] == [True, True]
    assert all(shot.result is None for shot in reused.shots)
    assert (output_dir / "shots" / "shot_01" / "revision.json").is_file()
    assert reused.manifest["revision"]["reused_shots"] == ["shot_01", "shot_02"]
    assert reused.manifest["revision"]["rendered_shots"] == []
    assert {
        "shot_01": shot_one_preview.stat().st_mtime_ns,
        "shot_02": shot_two_preview.stat().st_mtime_ns,
    } == first_times

    shot_one_path = production_path.parent / "shots" / "shot_01.json"
    shot_one_scene = json.loads(shot_one_path.read_text(encoding="utf-8"))
    shot_one_scene["materials"]["box"]["base_color"] = "#ff0000"
    shot_one_path.write_text(json.dumps(shot_one_scene, indent=2) + "\n", encoding="utf-8")
    changed = render_production(
        production_path,
        mode="preview",
        output_dir=output_dir,
        reuse_shots=True,
    )
    assert [shot.reused for shot in changed.shots] == [False, True]
    assert changed.manifest["revision"]["reused_shots"] == ["shot_02"]
    assert changed.manifest["revision"]["rendered_shots"] == ["shot_01"]
    assert shot_one_preview.stat().st_mtime_ns != first_times["shot_01"]
    assert shot_two_preview.stat().st_mtime_ns == first_times["shot_02"]

    production_data = json.loads(production_path.read_text(encoding="utf-8"))
    production_data["shots"] = production_data["shots"][:1]
    production_path.write_text(json.dumps(production_data, indent=2) + "\n", encoding="utf-8")
    shortened = render_production(
        production_path,
        mode="preview",
        output_dir=output_dir,
        reuse_shots=True,
    )
    assert [shot.shot.id for shot in shortened.shots] == ["shot_01"]
    assert [shot.reused for shot in shortened.shots] == [True]
    assert shortened.manifest["frame_count"] == 1
    assert (output_dir / "shots" / "shot_01" / "preview.mp4").is_file()
    assert not (output_dir / "shots" / "shot_02").exists()


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr)
    return completed.stdout.strip()


def _git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "productions").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    return repo


def _write_production(repo: Path, slug: str, shot_count: int = 1) -> Path:
    production_dir = repo / "productions" / slug
    (production_dir / "shots").mkdir(parents=True, exist_ok=True)
    shots = []
    for index in range(shot_count):
        shot_id = f"shot_{index + 1:02d}"
        (production_dir / "shots" / f"{shot_id}.json").write_text("{}\n", encoding="utf-8")
        shots.append({"id": shot_id, "scene": f"shots/{shot_id}.json"})
    production_path = production_dir / "production.json"
    production_path.write_text(
        json.dumps({"version": "1.0", "shots": shots}, indent=2) + "\n",
        encoding="utf-8",
    )
    return production_path


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.skipif(shutil.which("git") is None, reason="Git is required")
def test_latest_production_follows_shot_scene_changes(tmp_path: Path):
    repo = _git_repo(tmp_path)
    production_path = _write_production(repo, "alpha", shot_count=2)
    first = _commit_all(repo, "add alpha production")
    selected = select_latest_production(repo)
    assert selected["path"] == "productions/alpha/production.json"
    assert selected["directory"] == "productions/alpha"
    assert selected["commit"] == first
    assert selected["status"] == "A"

    production_path.write_text(
        production_path.read_text(encoding="utf-8").replace("shot_01", "shot_01"),
        encoding="utf-8",
    )
    # A non-production JSON change must not become the selected production.
    (repo / "productions" / "README.md").write_text("notes\n", encoding="utf-8")
    _commit_all(repo, "docs only")
    assert select_latest_production(repo)["commit"] == first

    (repo / "productions" / "alpha" / "shots" / "shot_02.json").write_text(
        '{"changed": true}\n', encoding="utf-8"
    )
    edited = _commit_all(repo, "revise alpha shot")
    selected = select_latest_production(repo)
    assert selected["commit"] == edited
    assert selected["path"] == "productions/alpha/production.json"


@pytest.mark.skipif(shutil.which("git") is None, reason="Git is required")
def test_ambiguous_production_change_is_rejected(tmp_path: Path):
    repo = _git_repo(tmp_path)
    _write_production(repo, "alpha")
    _write_production(repo, "beta")
    _commit_all(repo, "add two productions")
    with pytest.raises(ProductionSelectionError, match="more than one production"):
        select_latest_production(repo)
