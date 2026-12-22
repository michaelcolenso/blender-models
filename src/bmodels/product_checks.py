"""Shared provenance validation for product-local `*.spec.json` files (no bpy).

Products under `projects/<site>/products/<name>/` use domain-specific JSON specs
that sit outside `spec.py`'s YAML schema. This validator enforces the repo's
non-negotiable provenance invariants across all of them:
  - valid JSON object with a non-empty `project` string and at least one source anchor;
  - every `status` / `*_status` field uses the repo vocabulary
    (`confirmed`, `provisional`, `assumed`, `unknown`, `conflicted`, `derived`);
  - `confirmed` is never paired with a `field_photo` basis or photo-only source;
  - `assumed` items carry an explanation (`basis`, `note`, `rationale`, `limitations`,
    or top-level `assumptions`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bmodels.paths import ROOT

VALID_PRODUCT_STATUSES = {"confirmed", "provisional", "assumed", "unknown", "conflicted", "derived"}
SOURCE_ANCHOR_KEYS = ("sources", "basis_of_record", "source_sheets", "source_pdf_sha256", "provenance")
BASIS_KEYS = ("basis", "note", "rationale", "limitations", "reason", "description")


def _has_basis(node: dict[str, Any], top_has_assumptions: bool) -> bool:
    for key in BASIS_KEYS:
        val = node.get(key)
        if isinstance(val, str) and val.strip():
            return True
    for key, val in node.items():
        if key.endswith(("_basis", "_note", "_reason")) and isinstance(val, str) and val.strip():
            return True
    return top_has_assumptions


def _collect_photo_source_ids(data: dict[str, Any]) -> set[str]:
    photo_ids: set[str] = set()
    sources = data.get("sources")
    if isinstance(sources, list):
        for s in sources:
            if isinstance(s, dict) and str(s.get("type", "")).strip().lower() == "photo" and s.get("id"):
                photo_ids.add(str(s["id"]))
    elif isinstance(sources, dict):
        for sid, meta in sources.items():
            if isinstance(meta, dict) and str(meta.get("type", "")).strip().lower() == "photo":
                photo_ids.add(str(sid))
    return photo_ids


def _node_photo_sources(node: dict[str, Any], photo_source_ids: set[str]) -> list[str]:
    if not photo_source_ids:
        return []
    hits: list[str] = []
    src = node.get("source")
    if isinstance(src, str) and src in photo_source_ids:
        hits.append(src)
    srcs = node.get("sources")
    if isinstance(srcs, list):
        for s in srcs:
            if isinstance(s, str) and s in photo_source_ids and s not in hits:
                hits.append(s)
    return hits


def _walk_status(
    node: Any,
    path: str,
    *,
    is_field_photo: bool,
    photo_source_ids: set[str],
    top_has_assumptions: bool,
    errors: list[str],
) -> None:
    if isinstance(node, list):
        for i, item in enumerate(node):
            _walk_status(
                item,
                f"{path}[{i}]",
                is_field_photo=is_field_photo,
                photo_source_ids=photo_source_ids,
                top_has_assumptions=top_has_assumptions,
                errors=errors,
            )
        return
    if not isinstance(node, dict):
        return

    for key, val in node.items():
        if (key == "status" or key.endswith("_status")) and isinstance(val, str):
            norm = val.strip().lower()
            # Ignore non-provenance workflow/review status labels (e.g., resolution_status="open", schedule status)
            if key in ("resolution_status", "review_status", "schedule_status", "logistics_status", "adapter_status"):
                continue
            # Descriptive multi-word notes on *_status (e.g. flight.spec.json) are allowed; exact `status` and
            # single-token `*_status` fields must use the repo provenance vocabulary.
            if key != "status" and " " in norm:
                continue
            if norm not in VALID_PRODUCT_STATUSES:
                errors.append(
                    f"{path}.{key}: invalid provenance status {val!r} "
                    f"(use one of {sorted(VALID_PRODUCT_STATUSES)})"
                )
            elif norm == "confirmed" and is_field_photo:
                errors.append(f"{path}.{key}: cannot be 'confirmed' on a field_photo spec")
            elif norm == "confirmed" and _node_photo_sources(node, photo_source_ids):
                hits = ", ".join(_node_photo_sources(node, photo_source_ids))
                errors.append(f"{path}.{key}: cannot be 'confirmed' when relying on photo source ({hits})")
            elif norm == "assumed" and not _has_basis(node, top_has_assumptions):
                errors.append(f"{path}.{key}: 'assumed' requires a basis/note or top-level assumptions")
        elif isinstance(val, (dict, list)):
            _walk_status(
                val,
                f"{path}.{key}",
                is_field_photo=is_field_photo,
                photo_source_ids=photo_source_ids,
                top_has_assumptions=top_has_assumptions,
                errors=errors,
            )


def validate_product_spec_data(data: Any, label: str = "<spec.json>") -> list[str]:
    """Validate one parsed product-local spec.json mapping."""
    if not isinstance(data, dict):
        return [f"{label}: must be a JSON object"]
    errors: list[str] = []
    if not isinstance(data.get("project"), str) or not data["project"].strip():
        errors.append(f"{label}: missing non-empty 'project'")
    if not any(data.get(k) for k in SOURCE_ANCHOR_KEYS):
        errors.append(f"{label}: needs a source anchor ({', '.join(SOURCE_ANCHOR_KEYS)})")
    basis = data.get("basis_of_record")
    is_field_photo = isinstance(basis, dict) and basis.get("kind") == "field_photo"
    photo_source_ids = _collect_photo_source_ids(data)
    top_has_assumptions = bool(data.get("assumptions") or data.get("limitations"))
    _walk_status(
        data,
        label,
        is_field_photo=is_field_photo,
        photo_source_ids=photo_source_ids,
        top_has_assumptions=top_has_assumptions,
        errors=errors,
    )
    return errors


def validate_product_spec(path: str | Path) -> list[str]:
    p = Path(path)
    label = str(p.resolve().relative_to(ROOT)) if p.resolve().is_relative_to(ROOT) else str(p)
    try:
        data = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{label}: unreadable JSON ({exc})"]
    return validate_product_spec_data(data, label=label)


def check_all(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in sorted((root / "projects").glob("*/products/*/*.spec.json")):
        errors.extend(validate_product_spec(path))
    return errors
