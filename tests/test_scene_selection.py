from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from orchestrator.scene_selection import SceneSelectionError, select_latest_scene

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="Git is required")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    return repo


def _write(repo: Path, relative: str, content: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()


def test_latest_scene_follows_the_newest_scene_commit(tmp_path: Path):
    repo = _repo(tmp_path)
    _write(repo, "examples/old.json", "{}\n")
    first = _commit(repo, "add old scene")
    selected = select_latest_scene(repo)
    assert selected["path"] == "examples/old.json"
    assert selected["status"] == "A"
    assert selected["commit"] == first

    _write(repo, "README.md", "docs only\n")
    _commit(repo, "docs only")
    assert select_latest_scene(repo)["path"] == "examples/old.json"

    _write(repo, "examples/old.json", '{"changed": true}\n')
    modified = _commit(repo, "edit old scene")
    selected = select_latest_scene(repo)
    assert selected["path"] == "examples/old.json"
    assert selected["status"] == "M"
    assert selected["commit"] == modified

    # If one new scene and one edited scene arrive together, the new one wins.
    _write(repo, "examples/new.json", "{}\n")
    _write(repo, "examples/old.json", '{"changed": "again"}\n')
    added = _commit(repo, "add new scene while editing old")
    selected = select_latest_scene(repo)
    assert selected["path"] == "examples/new.json"
    assert selected["status"] == "A"
    assert selected["commit"] == added


def test_ambiguous_or_missing_scene_change_is_rejected(tmp_path: Path):
    repo = _repo(tmp_path)
    _write(repo, "examples/a.json", "{}\n")
    _write(repo, "examples/b.json", "{}\n")
    _commit(repo, "add two scenes")

    with pytest.raises(SceneSelectionError, match="more than one scene"):
        select_latest_scene(repo)

    empty = _repo(tmp_path / "empty")
    _write(empty, "examples/not-a-scene.txt", "text\n")
    _commit(empty, "no scene JSON")
    with pytest.raises(SceneSelectionError):
        select_latest_scene(empty)
