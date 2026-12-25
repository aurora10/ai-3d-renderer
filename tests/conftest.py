from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.config import load_defaults, load_profiles  # noqa: E402
from orchestrator.validator import validate_scene  # noqa: E402


@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def profiles() -> dict:
    return load_profiles()


@pytest.fixture(scope="session")
def defaults() -> dict:
    return load_defaults()


@pytest.fixture(scope="session")
def demo_path() -> Path:
    return ROOT / "examples" / "demo.json"


@pytest.fixture(scope="function")
def demo_raw(demo_path: Path) -> dict:
    return json.loads(demo_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="function")
def demo_scene(demo_raw: dict, profiles: dict, defaults: dict) -> dict:
    return validate_scene(
        copy.deepcopy(demo_raw),
        profiles=profiles,
        defaults=defaults,
        base_dir=ROOT / "examples",
    )


@pytest.fixture()
def copy_scene():
    def _copy(scene: dict) -> dict:
        return copy.deepcopy(scene)

    return _copy


@pytest.fixture(scope="session")
def integration_path() -> Path:
    return ROOT / "tests" / "fixtures" / "integration_scene.json"


@pytest.fixture(scope="session")
def integration_scene(integration_path: Path, profiles: dict, defaults: dict) -> dict:
    raw = json.loads(integration_path.read_text(encoding="utf-8"))
    return validate_scene(
        raw,
        profiles=profiles,
        defaults=defaults,
        base_dir=integration_path.parent,
    )
