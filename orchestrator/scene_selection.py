"""Find the scene changed by the newest scene-changing Git commit.

The Colab workflow is: create or edit one scene under ``examples/``, commit and
push it, then rerun the notebook.  The notebook calls this helper so it does
not need a manual scene path or render settings.

If one commit changes several scene files it prefers a newly added scene, then
requires a single remaining candidate.  Ambiguous pushes fail with a clear
message instead of silently choosing a scene.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

EXAMPLES_DIRECTORY = "examples"
MAX_SCENE_COMMITS = 200


class SceneSelectionError(RuntimeError):
    """The latest scene change cannot be selected unambiguously."""


def _git(repo: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise SceneSelectionError(f"Git could not run: {exc}") from exc
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip()
        raise SceneSelectionError(message or f"git {' '.join(args)} failed")
    return completed.stdout


def _scene_changes(repo: Path, commit: str, examples_directory: str) -> list[tuple[str, str]]:
    output = _git(
        repo,
        "diff-tree",
        "--root",
        "--no-commit-id",
        "--name-status",
        "-r",
        "-m",
        "--first-parent",
        commit,
        "--",
        examples_directory,
    )
    changes: dict[str, str] = {}
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0][0]
        if status not in ("A", "M", "R", "C"):
            continue
        if status in ("R", "C") and len(parts) >= 3:
            path = parts[2]
        else:
            path = parts[1]
        normalized = Path(path).as_posix()
        if not normalized.endswith(".json"):
            continue
        if not (repo / normalized).is_file():
            continue
        changes[normalized] = "A" if status == "A" else "M"
    return sorted(changes.items())


def select_latest_scene(
    repo_root: str | Path = ".",
    *,
    examples_directory: str = EXAMPLES_DIRECTORY,
    max_commits: int = MAX_SCENE_COMMITS,
) -> dict[str, Any]:
    """Return the scene changed by the newest scene-changing commit.

    Files are selected from ``examples/``.  A commit that adds one scene and
    edits another is accepted by choosing the added scene.  A commit with more
    than one ambiguous scene is rejected.
    """
    repo = Path(repo_root).expanduser().resolve()
    if not (repo / ".git").exists():
        raise SceneSelectionError(f"Not a Git repository: {repo}")
    shallow = _git(repo, "rev-parse", "--is-shallow-repository").strip()
    if shallow == "true":
        raise SceneSelectionError(
            "The checkout has shallow history. Fetch full history before selecting a scene."
        )

    commits = [
        line.strip()
        for line in _git(
            repo,
            "log",
            f"-n{int(max_commits)}",
            "--format=%H",
            "--",
            examples_directory,
        ).splitlines()
        if line.strip()
    ]
    if not commits:
        raise SceneSelectionError(
            f"No commits found for '{examples_directory}/'. Add a scene JSON under {examples_directory}/ and push it."
        )

    for commit in commits:
        changes = _scene_changes(repo, commit, examples_directory)
        if not changes:
            continue
        added = [item for item in changes if item[1] == "A"]
        if len(added) == 1:
            selected = added[0]
        elif len(changes) == 1:
            selected = changes[0]
        else:
            listed = ", ".join(path for path, _ in changes)
            raise SceneSelectionError(
                "The newest scene-changing commit changed more than one scene: "
                f"{listed}. Push one scene file per commit so the notebook can choose safely."
            )

        path, status = selected
        subject = _git(repo, "log", "-1", "--format=%s", commit).strip()
        return {
            "path": path,
            "commit": commit,
            "short_commit": commit[:7],
            "status": status,
            "subject": subject,
        }

    raise SceneSelectionError(
        f"No scene JSON was found in {examples_directory}/ in the last {max_commits} scene-changing commits. "
        "Create a scene under examples/ and push it."
    )
