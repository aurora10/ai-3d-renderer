"""Searchable catalog of models available to a scene director.

The catalog is plain data. It lists models that already exist in the repository
and gives each one a stable id, tags and a short description. It does not
generate or download models.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orchestrator.config import PROJECT_ROOT
from scene_engine.schema import ID_PATTERN, IMPORTABLE_EXTENSIONS

ASSET_CATALOG_VERSION = "1.0"
ASSET_CATALOG_PATH = PROJECT_ROOT / "assets" / "catalog.json"
ASSET_FIELDS = {
    "id",
    "name",
    "path",
    "kind",
    "tags",
    "description",
    "animated",
    "rigged",
    "animations",
}
TOP_LEVEL_FIELDS = {"version", "models"}
KIND_PATTERN = r"^[a-z][a-z0-9_-]*$"


class AssetCatalogError(RuntimeError):
    """The asset catalog is missing, malformed or points at a missing model."""


@dataclass(frozen=True)
class AssetEntry:
    id: str
    name: str
    path: Path
    relative_path: str
    kind: str
    tags: tuple[str, ...]
    description: str
    animated: bool
    rigged: bool
    animations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.relative_path,
            "kind": self.kind,
            "tags": list(self.tags),
            "description": self.description,
            "animated": self.animated,
            "rigged": self.rigged,
            "animations": list(self.animations),
        }

    def searchable_text(self) -> str:
        return " ".join(
            [self.id, self.name, self.kind, self.description, *self.tags, *self.animations]
        ).lower()


@dataclass(frozen=True)
class AssetCatalog:
    path: Path
    version: str
    models: tuple[AssetEntry, ...]

    def search(
        self,
        query: str | None = None,
        *,
        kind: str | None = None,
        tag: str | None = None,
    ) -> list[AssetEntry]:
        terms = [part for part in (query or "").lower().split() if part]
        wanted_kind = kind.lower() if kind else None
        wanted_tag = tag.lower() if tag else None
        matches: list[AssetEntry] = []
        for entry in self.models:
            if wanted_kind is not None and entry.kind.lower() != wanted_kind:
                continue
            if wanted_tag is not None and wanted_tag not in {value.lower() for value in entry.tags}:
                continue
            haystack = entry.searchable_text()
            if any(term not in haystack for term in terms):
                continue
            matches.append(entry)
        return matches

    def by_id(self, asset_id: str) -> AssetEntry:
        for entry in self.models:
            if entry.id == asset_id:
                return entry
        raise AssetCatalogError(f"Asset id '{asset_id}' was not found in {self.path}")


def load_asset_catalog(
    path: str | Path | None = None,
    *,
    project_root: str | Path | None = None,
) -> AssetCatalog:
    """Load and validate the catalog, resolving model paths under the project root."""
    root = Path(project_root).expanduser().resolve() if project_root is not None else PROJECT_ROOT
    catalog_path = Path(path).expanduser().resolve() if path is not None else root / "assets" / "catalog.json"
    try:
        text = catalog_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise AssetCatalogError(f"Asset catalog not found: {catalog_path}") from exc
    except OSError as exc:
        raise AssetCatalogError(f"Could not read asset catalog {catalog_path}: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AssetCatalogError(
            f"Asset catalog is not valid JSON: {catalog_path} ({exc.msg} at line {exc.lineno}, column {exc.colno})"
        ) from exc
    if not isinstance(payload, dict):
        raise AssetCatalogError("Asset catalog: top-level JSON value must be an object")

    errors: list[str] = []
    unknown = sorted(set(payload) - TOP_LEVEL_FIELDS)
    if unknown:
        errors.append("catalog: unknown field(s): " + ", ".join(unknown))
    version = payload.get("version")
    if version != ASSET_CATALOG_VERSION:
        errors.append(
            f"catalog.version: expected '{ASSET_CATALOG_VERSION}', got {version!r}"
        )
    raw_models = payload.get("models")
    if not isinstance(raw_models, list):
        errors.append("catalog.models: expected a list")
        raw_models = []

    entries: list[AssetEntry] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for index, raw in enumerate(raw_models):
        prefix = f"catalog.models[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{prefix}: expected an object")
            continue
        unknown = sorted(set(raw) - ASSET_FIELDS)
        if unknown:
            errors.append(f"{prefix}: unknown field(s): {', '.join(unknown)}")

        asset_id = raw.get("id")
        if not isinstance(asset_id, str) or not re.fullmatch(ID_PATTERN, asset_id):
            errors.append(f"{prefix}.id: expected a valid identifier")
            asset_id = f"asset_{index}"
        elif asset_id in seen_ids:
            errors.append(f"{prefix}.id: duplicate asset id '{asset_id}'")
        else:
            seen_ids.add(asset_id)

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{prefix}.name: expected a non-empty string")
            name = asset_id

        kind = raw.get("kind")
        if not isinstance(kind, str) or not re.fullmatch(KIND_PATTERN, kind):
            errors.append(f"{prefix}.kind: expected a lower-case kind such as 'character' or 'prop'")
            kind = "prop"

        tags = raw.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(tag, str) and tag.strip() for tag in tags):
            errors.append(f"{prefix}.tags: expected a list of non-empty strings")
            tags = []

        description = raw.get("description", "")
        if not isinstance(description, str):
            errors.append(f"{prefix}.description: expected a string")
            description = ""

        animated = raw.get("animated", False)
        rigged = raw.get("rigged", False)
        if not isinstance(animated, bool):
            errors.append(f"{prefix}.animated: expected true or false")
            animated = False
        if not isinstance(rigged, bool):
            errors.append(f"{prefix}.rigged: expected true or false")
            rigged = False

        animations = raw.get("animations", [])
        if not isinstance(animations, list) or not all(
            isinstance(name, str) and name.strip() for name in animations
        ):
            errors.append(f"{prefix}.animations: expected a list of non-empty strings")
            animations = []
        elif len({name for name in animations}) != len(animations):
            errors.append(f"{prefix}.animations: clip names must be unique")
            animations = []

        model_path = raw.get("path")
        resolved_path: Path | None = None
        if not isinstance(model_path, str) or not model_path.strip():
            errors.append(f"{prefix}.path: expected a relative model path")
        else:
            relative = Path(model_path)
            if relative.is_absolute():
                errors.append(f"{prefix}.path: absolute paths are not allowed")
            elif ".." in relative.parts:
                errors.append(f"{prefix}.path: '..' path components are not allowed")
            else:
                candidate = (root / relative).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    errors.append(f"{prefix}.path: path must stay inside the project")
                else:
                    if candidate.suffix.lower() not in IMPORTABLE_EXTENSIONS:
                        errors.append(
                            f"{prefix}.path: unsupported model format '{candidate.suffix}'"
                        )
                    elif not candidate.is_file():
                        errors.append(f"{prefix}.path: model file not found: {model_path}")
                    else:
                        normalized = candidate.relative_to(root).as_posix()
                        if normalized in seen_paths:
                            errors.append(f"{prefix}.path: duplicate model path '{normalized}'")
                        else:
                            seen_paths.add(normalized)
                            resolved_path = candidate

        if resolved_path is not None:
            entries.append(
                AssetEntry(
                    id=asset_id,
                    name=name,
                    path=resolved_path,
                    relative_path=resolved_path.relative_to(root).as_posix(),
                    kind=kind,
                    tags=tuple(tags),
                    description=description,
                    animated=animated,
                    rigged=rigged,
                    animations=tuple(animations),
                )
            )

    if errors:
        raise AssetCatalogError("Asset catalog validation failed:\n- " + "\n- ".join(errors))
    return AssetCatalog(path=catalog_path, version=version, models=tuple(entries))
