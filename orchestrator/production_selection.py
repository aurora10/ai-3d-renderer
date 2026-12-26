"""Find the production changed by the newest production-changing commit."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

PRODUCTIONS_DIRECTORY = "productions"
MAX_PRODUCTION_COMMITS = 200


class ProductionSelectionError(RuntimeError):
    """The latest production change cannot be selected unambiguously."""


def _git(repo: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise ProductionSelectionError(f"Git could not run: {exc}") from exc
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip()
        raise ProductionSelectionError(message or f"git {' '.join(args)} failed")
    return completed.stdout


def _production_directories(repo: Path, commit: str, root_directory: str) -> set[str]:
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
        root_directory,
    )
    changed: set[str] = set()
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0][0]
        if status not in ("A", "M", "R", "C"):
            continue
        path = parts[2] if status in ("R", "C") and len(parts) >= 3 else parts[1]
        normalized = Path(path)
        if normalized.suffix.lower() != ".json":
            continue
        if len(normalized.parts) < 3 or normalized.parts[0] != Path(root_directory).parts[0]:
            continue
        production_dir = Path(normalized.parts[0]) / Path(normalized.parts[1])
        marker = repo / production_dir / "production.json"
        if marker.is_file():
            changed.add(production_dir.as_posix())
    return changed


def select_latest_production(
    repo_root: str | Path = ".",
    *,
    productions_directory: str = PRODUCTIONS_DIRECTORY,
    max_commits: int = MAX_PRODUCTION_COMMITS,
) -> dict[str, Any]:
    """Return the production changed by the newest production-changing commit."""
    repo = Path(repo_root).expanduser().resolve()
    if not (repo / ".git").exists():
        raise ProductionSelectionError(f"Not a Git repository: {repo}")
    shallow = _git(repo, "rev-parse", "--is-shallow-repository").strip()
    if shallow == "true":
        raise ProductionSelectionError(
            "The checkout has shallow history. Fetch full history before selecting a production."
        )

    commits = [
        line.strip()
        for line in _git(
            repo,
            "log",
            f"-n{int(max_commits)}",
            "--format=%H",
            "--",
            productions_directory,
        ).splitlines()
        if line.strip()
    ]
    if not commits:
        raise ProductionSelectionError(
            f"No commits found for '{productions_directory}/'. Add a production before using the production notebook."
        )

    for commit in commits:
        directories = sorted(_production_directories(repo, commit, productions_directory))
        if not directories:
            continue
        if len(directories) > 1:
            listed = ", ".join(f"{name}/production.json" for name in directories)
            raise ProductionSelectionError(
                "The newest production-changing commit changed more than one production: "
                f"{listed}. Push one production per commit so the notebook can choose safely."
            )
        production_dir = directories[0]
        production_file = repo / production_dir / "production.json"
        relative_production = production_file.relative_to(repo).as_posix()
        subject = _git(repo, "log", "-1", "--format=%s", commit).strip()
        try:
            _git(repo, "cat-file", "-e", f"{commit}^:{relative_production}")
        except ProductionSelectionError:
            status = "A"
        else:
            status = "M"
        return {
            "path": relative_production,
            "directory": production_dir,
            "commit": commit,
            "short_commit": commit[:7],
            "status": status,
            "subject": subject,
        }

    raise ProductionSelectionError(
        f"No production was found under {productions_directory}/ in the last {max_commits} "
        "production-changing commits. Add a production.json and push it."
    )
