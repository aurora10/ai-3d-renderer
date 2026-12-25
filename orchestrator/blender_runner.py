"""Locate Blender and run render scripts with its embedded Python."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orchestrator.config import PROJECT_ROOT, load_defaults

VERSION_RE = re.compile(r"Blender\s+(\d+)\.(\d+)(?:\.(\d+))?")


class BlenderError(RuntimeError):
    """Blender could not be found, started, or failed while rendering."""

    def __init__(self, message: str, *, returncode: int | None = None, log_path: str | None = None):
        self.returncode = returncode
        self.log_path = log_path
        super().__init__(message)


@dataclass
class BlenderRun:
    executable: Path
    command: list[str]
    returncode: int
    wall_seconds: float
    log_path: Path
    stdout: str
    stderr: str


def parse_blender_version(text: str) -> tuple[int, int, int] | None:
    match = VERSION_RE.search(text)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)


def blender_version(executable: str | Path, timeout: float = 30.0) -> tuple[str, tuple[int, int, int] | None]:
    path = Path(executable)
    try:
        result = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable ({exc})", None
    first_line = (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr) else ""
    return first_line, parse_blender_version(result.stdout or result.stderr)


def _glob_candidates(patterns: list[str]) -> list[Path]:
    candidates: list[Path] = []
    for pattern in patterns:
        expanded = os.path.expanduser(pattern)
        if not os.path.isabs(expanded):
            expanded = str(PROJECT_ROOT / expanded)
        for match in glob.glob(expanded, recursive=True):
            path = Path(match)
            if path.is_file() and os.access(path, os.X_OK):
                candidates.append(path)
    return candidates


def discover_blender(
    explicit: str | Path | None = None,
    *,
    defaults: dict[str, Any] | None = None,
    minimum_version: str | None = None,
    maximum_version_exclusive: str | None = None,
) -> Path:
    """Find a usable Blender executable.

    Search order: explicit argument, configured environment variables, PATH,
    then the configured glob patterns.  Blender 3.6.x is the supported and
    tested series; newer major versions use a different Eevee API and are
    rejected rather than failing midway through a render.
    """
    defaults = defaults if defaults is not None else load_defaults()
    config = defaults.get("blender", {})
    env_names = config.get("env_vars", ["AI3D_BLENDER_BIN", "BLENDER_BIN"])
    configured_minimum = minimum_version or config.get("minimum_version", "3.6.0")
    configured_maximum = maximum_version_exclusive or config.get("max_version_exclusive", "4.0.0")
    minimum = parse_blender_version(f"Blender {configured_minimum}") or (3, 6, 0)
    maximum = parse_blender_version(f"Blender {configured_maximum}") or (4, 0, 0)

    def version_problem(version: tuple[int, int, int]) -> str | None:
        if version < minimum:
            return f"older than the required minimum {configured_minimum}"
        if version >= maximum:
            return (
                f"newer than the supported series (this build targets Blender 3.6.x; "
                f"tested with 3.6.23). Install Blender 3.6 LTS or set AI3D_BLENDER_BIN to a 3.6 executable."
            )
        return None

    explicit_candidates: list[tuple[str, Path]] = []
    if explicit:
        explicit_candidates.append(("explicit", Path(explicit).expanduser()))
    for env_name in env_names:
        value = os.environ.get(env_name)
        if value:
            explicit_candidates.append((env_name, Path(value).expanduser()))

    for source, path in explicit_candidates:
        if not path.is_file() or not os.access(path, os.X_OK):
            raise BlenderError(f"Blender path from {source} is not an executable file: {path}")
        label, version = blender_version(path)
        if version is None:
            raise BlenderError(f"Could not read a Blender version from {path} ({label})")
        problem = version_problem(version)
        if problem:
            raise BlenderError(f"Blender {version[0]}.{version[1]}.{version[2]} at {path} is {problem}")
        return path.resolve()

    path_candidate = shutil.which("blender")
    glob_candidates = _glob_candidates(config.get("search_globs", []))
    if path_candidate:
        glob_candidates.insert(0, Path(path_candidate))

    usable: list[tuple[tuple[int, int, int], Path]] = []
    for candidate in glob_candidates:
        version = blender_version(candidate)[1]
        if version is None or version_problem(version):
            continue
        usable.append((version, candidate.resolve()))
    if not usable:
        raise BlenderError(
            "No compatible Blender executable was found.\n"
            "Install Blender 3.6 LTS or set AI3D_BLENDER_BIN to its executable path.\n"
            "Searched PATH and: " + "; ".join(config.get("search_globs", []))
        )
    usable.sort(key=lambda item: (item[0], str(item[1])), reverse=True)
    return usable[0][1]


def run_blender_script(
    executable: str | Path,
    script: str | Path,
    request_path: str | Path,
    log_path: str | Path,
    *,
    timeout_seconds: float | None = None,
    cwd: str | Path | None = None,
) -> BlenderRun:
    """Run a Blender Python script in background mode and log its output."""
    command = [
        str(Path(executable)),
        "--background",
        "--factory-startup",
        "--python",
        str(Path(script).resolve()),
        "--",
        str(Path(request_path).resolve()),
    ]
    log_target = Path(log_path)
    log_target.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        result = subprocess.run(
            command,
            cwd=str(Path(cwd).resolve()) if cwd else str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - started
        stdout = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
        stderr = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode("utf-8", "replace")
        log_target.write_text(stdout + stderr + f"\n[ai-3d-renderer] timed out after {elapsed:.1f}s\n", encoding="utf-8")
        raise BlenderError(
            f"Blender rendering timed out after {elapsed:.1f}s. See {log_target}",
            returncode=None,
            log_path=str(log_target),
        ) from exc
    except OSError as exc:
        raise BlenderError(f"Could not start Blender: {exc}", log_path=str(log_target)) from exc

    elapsed = time.monotonic() - started
    log_target.write_text(
        f"$ {' '.join(command)}\n\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}\n",
        encoding="utf-8",
    )
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-30:])
        raise BlenderError(
            f"Blender exited with code {result.returncode}. See {log_target}\n{tail}",
            returncode=result.returncode,
            log_path=str(log_target),
        )
    return BlenderRun(
        executable=Path(executable),
        command=command,
        returncode=result.returncode,
        wall_seconds=elapsed,
        log_path=log_target,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def read_render_report(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)
