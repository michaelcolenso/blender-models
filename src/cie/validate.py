"""Referential and provenance validation for canonical project state."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from .model import ProjectState, Status
from .version import SCHEMA_VERSION

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "project-state.schema.json"


class ValidationError(ValueError):
    pass


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    return True


def _validate_node(value: Any, node: dict[str, Any], defs: dict[str, Any], path: str, errors: list[str]) -> None:
    if "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/$defs/"):
            errors.append(f"{path}: unsupported schema ref {ref}")
            return
        target = defs.get(ref.removeprefix("#/$defs/"))
        if target is None:
            errors.append(f"{path}: unresolved schema ref {ref}")
            return
        _validate_node(value, target, defs, path, errors)
        return

    if "const" in node and value != node["const"]:
        errors.append(f"{path}: expected {node['const']!r}, got {value!r}")
        return

    if "enum" in node and value not in node["enum"]:
        errors.append(f"{path}: value {value!r} not in {node['enum']}")
        return

    if "type" in node:
        allowed = [node["type"]] if isinstance(node["type"], str) else list(node["type"])
        if not any(_matches_type(value, t) for t in allowed):
            errors.append(f"{path}: expected type {'|'.join(allowed)}, got {type(value).__name__}")
            return

    if isinstance(value, str) and "minLength" in node and len(value) < node["minLength"]:
        errors.append(f"{path}: string length {len(value)} < minLength {node['minLength']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool) and "minimum" in node and value < node["minimum"]:
        errors.append(f"{path}: value {value} < minimum {node['minimum']}")

    if isinstance(value, list) and "items" in node:
        item_schema = node["items"]
        for index, item in enumerate(value):
            _validate_node(item, item_schema, defs, f"{path}[{index}]", errors)

    if isinstance(value, dict):
        props = node.get("properties") or {}
        for req in node.get("required") or ():
            if req not in value:
                errors.append(f"{path}: missing required key {req!r}")
        if node.get("additionalProperties") is False:
            extra = sorted(k for k in value if k not in props)
            if extra:
                errors.append(f"{path}: unexpected properties {extra}")
        for key, prop_schema in props.items():
            if key in value:
                _validate_node(value[key], prop_schema, defs, f"{path}.{key}", errors)


def validate_schema(data: Any, schema_path: str | Path | None = None) -> list[str]:
    """Validate raw JSON data against project-state.schema.json using stdlib Python."""
    schema = json.loads(Path(schema_path or DEFAULT_SCHEMA_PATH).read_text())
    errors: list[str] = []
    _validate_node(data, schema, schema.get("$defs") or {}, "$", errors)
    return errors


def _unique(label: str, ids: list[str]) -> list[str]:
    duplicates = sorted(k for k, n in Counter(ids).items() if n > 1)
    return [f"duplicate {label} id: {item}" for item in duplicates]


def _find_cycles(label: str, graph: dict[str, tuple[str, ...]]) -> list[str]:
    state: dict[str, int] = {}
    errors: list[str] = []
    seen_cycles: set[tuple[str, ...]] = set()

    def dfs(node: str, stack: list[str]) -> None:
        mark = state.get(node, 0)
        if mark == 2:
            return
        if mark == 1:
            start = stack.index(node)
            cyc = tuple(stack[start:])
            canon = min(cyc[i:] + cyc[:i] for i in range(len(cyc)))
            if canon not in seen_cycles:
                seen_cycles.add(canon)
                errors.append(f"{label} cycle detected: {' -> '.join([*cyc, node])}")
            return
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, ()):
            if nxt in graph:
                dfs(nxt, stack)
        stack.pop()
        state[node] = 2

    for nid in graph:
        if state.get(nid, 0) == 0:
            dfs(nid, [])
    return errors


def validate_project_state(state: ProjectState) -> list[str]:
    """Return all validation errors; empty means the state is internally coherent."""
    errors: list[str] = []
    if state.schema_version != SCHEMA_VERSION:
        errors.append(f"schema_version {state.schema_version!r} != expected {SCHEMA_VERSION!r}")
    if not state.project_id or not state.project_id.strip():
        errors.append("project_id must be non-empty")
    if not state.name or not state.name.strip():
        errors.append("name must be non-empty")

    groups = {
        "evidence": state.evidence,
        "claim": state.claims,
        "element": state.elements,
        "relationship": state.relationships,
        "quantity": state.quantities,
        "activity": state.activities,
        "issue": state.issues,
        "scenario": state.scenarios,
    }
    for label, records in groups.items():
        errors.extend(_unique(label, [r.id for r in records]))

    evidence_ids = {x.id for x in state.evidence}
    claim_ids = {x.id for x in state.claims}
    element_ids = {x.id for x in state.elements}
    activity_ids = {x.id for x in state.activities}
    scenario_ids = {x.id for x in state.scenarios}
    subject_ids = evidence_ids | element_ids | activity_ids | scenario_ids

    for claim in state.claims:
        if claim.subject_id not in subject_ids:
            errors.append(f"claim {claim.id} has missing subject {claim.subject_id}")
        for ref in claim.evidence_ids:
            if ref not in evidence_ids:
                errors.append(f"claim {claim.id} has missing evidence {ref}")
        if claim.status == Status.CONFIRMED and not claim.evidence_ids:
            errors.append(f"confirmed claim {claim.id} has no evidence")

    for element in state.elements:
        if element.project_id != state.project_id:
            errors.append(f"element {element.id} has mismatched project_id {element.project_id!r}")
        if element.parent_id and element.parent_id not in element_ids:
            errors.append(f"element {element.id} has missing parent {element.parent_id}")
        for ref in element.source_ids:
            if ref not in evidence_ids:
                errors.append(f"element {element.id} has missing source {ref}")
        if element.status == Status.CONFIRMED and not element.source_ids:
            errors.append(f"confirmed element {element.id} has no source evidence")

    for rel in state.relationships:
        if rel.from_id not in element_ids:
            errors.append(f"relationship {rel.id} has missing from element {rel.from_id}")
        if rel.to_id not in element_ids:
            errors.append(f"relationship {rel.id} has missing to element {rel.to_id}")

    for qty in state.quantities:
        if qty.element_id not in element_ids:
            errors.append(f"quantity {qty.id} has missing element {qty.element_id}")
        if qty.scenario_id and qty.scenario_id not in scenario_ids:
            errors.append(f"quantity {qty.id} has missing scenario {qty.scenario_id}")
        if isinstance(qty.value, bool) or not isinstance(qty.value, (int, float)) or not math.isfinite(qty.value):
            errors.append(f"quantity {qty.id} has non-finite value {qty.value!r}")
        for ref in qty.source_claim_ids:
            if ref not in claim_ids:
                errors.append(f"quantity {qty.id} has missing source claim {ref}")

    for activity in state.activities:
        if activity.duration_working_days is not None:
            d = activity.duration_working_days
            if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) or d < 0:
                errors.append(f"activity {activity.id} has invalid duration_working_days {d!r}")
        for ref in activity.element_ids:
            if ref not in element_ids:
                errors.append(f"activity {activity.id} has missing element {ref}")
        for ref in activity.predecessor_ids:
            if ref not in activity_ids:
                errors.append(f"activity {activity.id} has missing predecessor {ref}")

    for scenario in state.scenarios:
        if scenario.derived_from and scenario.derived_from not in scenario_ids:
            errors.append(f"scenario {scenario.id} derives from missing scenario {scenario.derived_from}")

    for issue in state.issues:
        for ref in issue.element_ids:
            if ref not in element_ids:
                errors.append(f"issue {issue.id} has missing element {ref}")
        for ref in issue.claim_ids:
            if ref not in claim_ids:
                errors.append(f"issue {issue.id} has missing claim {ref}")

    errors.extend(
        _find_cycles("element hierarchy", {e.id: (e.parent_id,) if e.parent_id else () for e in state.elements})
    )
    errors.extend(
        _find_cycles("activity predecessor", {a.id: tuple(a.predecessor_ids) for a in state.activities})
    )

    return errors


def assert_valid_project_state(state: ProjectState) -> None:
    errors = validate_project_state(state)
    if errors:
        raise ValidationError("invalid project state:\n- " + "\n- ".join(errors))
