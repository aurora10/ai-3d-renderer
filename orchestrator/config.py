"""Configuration loading shared by the orchestrator modules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "configs"
PROFILES_PATH = CONFIG_DIR / "render_profiles.json"
DEFAULTS_PATH = CONFIG_DIR / "defaults.json"


def read_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_profiles(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    return read_json(path or PROFILES_PATH)


def load_defaults(path: str | Path | None = None) -> dict[str, Any]:
    return read_json(path or DEFAULTS_PATH)
