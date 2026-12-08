"""Load data-type catalogs from JSON files. A new file is a new type."""

from __future__ import annotations

import json
from pathlib import Path

KINDS = {"text", "date", "amount", "category"}


class CatalogError(ValueError):
    pass


def load_types(directory: Path) -> dict[str, dict]:
    if not directory.is_dir():
        raise CatalogError(f"Type directory does not exist: {directory}")
    found: dict[str, dict] = {}
    for path in sorted(directory.glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        _validate(spec, path.name)
        if spec["id"] in found:
            raise CatalogError(f"Duplicate type id '{spec['id']}' in {path.name}")
        found[spec["id"]] = spec
    return found


def _validate(spec: dict, filename: str) -> None:
    for field in ("id", "title", "key", "labels"):
        if field not in spec:
            raise CatalogError(f"{filename} is missing '{field}'")
    names = [label["name"] for label in spec["labels"]]
    if len(names) != len(set(names)):
        raise CatalogError(f"{filename} repeats a label name")
    if spec["key"] not in names:
        raise CatalogError(f"{filename} key '{spec['key']}' is not a label")
    for label in spec["labels"]:
        if label.get("kind") not in KINDS:
            raise CatalogError(f"{filename} label '{label.get('name')}' has an unknown kind")
        if "required" not in label or "meaning" not in label:
            raise CatalogError(f"{filename} label '{label.get('name')}' needs meaning and required")
    key_label = next(label for label in spec["labels"] if label["name"] == spec["key"])
    if not key_label["required"] or key_label["kind"] != "text":
        raise CatalogError(f"{filename} key must be a required text label")
    for check in spec.get("checks") or []:
        if check.get("rule") != "date_order":
            raise CatalogError(f"{filename} has an unknown check")
        for side in ("earlier", "later"):
            label = next((item for item in spec["labels"] if item["name"] == check.get(side)), None)
            if label is None or label["kind"] != "date":
                raise CatalogError(f"{filename} date check '{check.get(side)}' is not a date label")
