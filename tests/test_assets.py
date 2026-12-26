from __future__ import annotations

import json
from pathlib import Path

import pytest

from orchestrator.assets import AssetCatalogError, load_asset_catalog


def _write_catalog(root: Path, models: list[dict]) -> Path:
    (root / "assets" / "models").mkdir(parents=True, exist_ok=True)
    catalog = root / "assets" / "catalog.json"
    catalog.write_text(json.dumps({"version": "1.0", "models": models}, indent=2), encoding="utf-8")
    return catalog


def _entry(asset_id: str, name: str = "Model", path: str | None = None, **extra) -> dict:
    data = {
        "id": asset_id,
        "name": name,
        "path": path or f"assets/models/{asset_id}.glb",
        "kind": "prop",
        "tags": ["test"],
        "description": "A test asset.",
        "animated": False,
        "rigged": False,
    }
    data.update(extra)
    return data


def test_project_catalog_lists_existing_models_and_searches(project_root: Path):
    catalog = load_asset_catalog(project_root=project_root)
    assert catalog.version == "1.0"
    assert len(catalog.models) == 14
    assert len({entry.id for entry in catalog.models}) == 14
    for entry in catalog.models:
        assert entry.path.is_file()
        assert entry.relative_path.startswith("assets/models/")

    cars = catalog.search("car")
    assert [entry.id for entry in cars] == ["mclaren_720s_blue", "porsche_911_gt3"]
    monkeys = catalog.search(kind="character")
    assert [entry.id for entry in monkeys] == [
        "monkey_a_climb",
        "monkey_a_ground",
        "monkey_a_ride",
        "monkey_b_ride",
        "rigged_robot",
    ]
    storm = catalog.search(tag="storm")
    assert [entry.id for entry in storm] == ["storm_cloud", "porsche_rain_field"]
    world = catalog.by_id("porsche_mountain_world")
    assert world.kind == "environment"
    assert world.path.is_file()
    rain = catalog.by_id("porsche_rain_field")
    assert rain.kind == "effect"
    porsche = catalog.by_id("porsche_911_gt3")
    assert porsche.animated is True
    assert porsche.animations == ("Shot01", "Shot02", "Shot03", "Shot04", "Shot05")
    robot = catalog.by_id("rigged_robot")
    assert robot.animated is True
    assert robot.rigged is True
    assert robot.animations == ("Wave", "Lean")
    assert [entry.id for entry in catalog.search("wave")] == ["rigged_robot"]


def test_catalog_rejects_missing_duplicate_and_unknown_entries(tmp_path: Path):
    (tmp_path / "assets" / "models").mkdir(parents=True)
    (tmp_path / "assets" / "models" / "a.glb").write_bytes(b"placeholder")
    (tmp_path / "assets" / "models" / "b.glb").write_bytes(b"placeholder")

    catalog_path = _write_catalog(
        tmp_path,
        [_entry("a", path="assets/models/a.glb"), _entry("a", path="assets/models/b.glb")],
    )
    with pytest.raises(AssetCatalogError, match="duplicate asset id"):
        load_asset_catalog(catalog_path, project_root=tmp_path)

    catalog_path = _write_catalog(tmp_path, [_entry("a", path="assets/models/missing.glb")])
    with pytest.raises(AssetCatalogError, match="model file not found"):
        load_asset_catalog(catalog_path, project_root=tmp_path)

    catalog_path = _write_catalog(tmp_path, [_entry("a", path="assets/models/a.glb", licence="x")])
    with pytest.raises(AssetCatalogError, match="unknown field"):
        load_asset_catalog(catalog_path, project_root=tmp_path)

    catalog_path = _write_catalog(tmp_path, [_entry("a", path="assets/models/a.glb", animations=["Wave", "Wave"])])
    with pytest.raises(AssetCatalogError, match="clip names must be unique"):
        load_asset_catalog(catalog_path, project_root=tmp_path)

    catalog_path = _write_catalog(tmp_path, [_entry("a", path="assets/models/a.glb", animations=[""])])
    with pytest.raises(AssetCatalogError, match="non-empty strings"):
        load_asset_catalog(catalog_path, project_root=tmp_path)

    catalog_path = _write_catalog(tmp_path, [_entry("a", path="assets/models/a.glb"), _entry("b", path="assets/models/a.glb")])
    with pytest.raises(AssetCatalogError, match="duplicate model path"):
        load_asset_catalog(catalog_path, project_root=tmp_path)


def test_catalog_rejects_escaping_paths(tmp_path: Path):
    _write_catalog(tmp_path, [_entry("outside", path="../outside.glb")])
    with pytest.raises(AssetCatalogError, match="'..' path"):
        load_asset_catalog(project_root=tmp_path)
