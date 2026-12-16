"""Canonical semantic types for the Construction Intelligence Engine."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Status(str, Enum):
    CONFIRMED = "confirmed"
    PROVISIONAL = "provisional"
    ASSUMED = "assumed"
    CONFLICTED = "conflicted"
    UNKNOWN = "unknown"
    DERIVED = "derived"


_STATUS_RANK = {
    Status.CONFIRMED: 4,
    Status.PROVISIONAL: 3,
    Status.ASSUMED: 2,
    Status.CONFLICTED: 1,
    Status.UNKNOWN: 0,
}


def weakest_status(statuses: Iterable[Status | str]) -> Status:
    """Return the weakest non-derived certainty status (unknown if none given)."""
    candidates: list[Status] = []
    for item in statuses:
        st = item if isinstance(item, Status) else Status(item)
        if st != Status.DERIVED:
            candidates.append(st)
    if not candidates:
        return Status.UNKNOWN
    return min(candidates, key=lambda st: _STATUS_RANK[st])


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    source: str
    locator: str | None = None
    description: str | None = None
    checksum: str | None = None


@dataclass(frozen=True)
class Claim:
    id: str
    subject_id: str
    predicate: str
    value: Any
    evidence_ids: tuple[str, ...] = ()
    status: Status = Status.UNKNOWN
    confidence: Confidence = Confidence.NONE
    rationale: str | None = None


@dataclass(frozen=True)
class Element:
    id: str
    kind: str
    name: str
    project_id: str
    parent_id: str | None = None
    source_ids: tuple[str, ...] = ()
    status: Status = Status.UNKNOWN
    properties: dict[str, Any] = field(default_factory=dict)
    geometry_ref: str | None = None


@dataclass(frozen=True)
class Relationship:
    id: str
    kind: str
    from_id: str
    to_id: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Quantity:
    id: str
    element_id: str
    measure: str
    value: float
    unit: str
    scenario_id: str | None = None
    source_claim_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Activity:
    id: str
    name: str
    phase: str
    element_ids: tuple[str, ...] = ()
    duration_working_days: float | None = None
    predecessor_ids: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Issue:
    id: str
    title: str
    description: str
    severity: str
    element_ids: tuple[str, ...] = ()
    claim_ids: tuple[str, ...] = ()
    resolution_status: str = "open"


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    inputs: dict[str, Any] = field(default_factory=dict)
    derived_from: str | None = None


@dataclass(frozen=True)
class ConstructionState:
    activity_id: str | None = None
    working_day: float | None = None
    element_states: dict[str, str] = field(default_factory=dict)


@dataclass
class ProjectState:
    schema_version: str
    project_id: str
    name: str
    evidence: list[Evidence] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    elements: list[Element] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    quantities: list[Quantity] = field(default_factory=list)
    activities: list[Activity] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    scenarios: list[Scenario] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ProjectState:
        return cls(
            schema_version=data["schema_version"],
            project_id=data["project_id"],
            name=data["name"],
            evidence=[
                Evidence(
                    id=e["id"],
                    kind=e["kind"],
                    source=e["source"],
                    locator=e.get("locator"),
                    description=e.get("description"),
                    checksum=e.get("checksum"),
                )
                for e in data.get("evidence", ())
            ],
            claims=[
                Claim(
                    id=c["id"],
                    subject_id=c["subject_id"],
                    predicate=c["predicate"],
                    value=c["value"],
                    evidence_ids=tuple(c.get("evidence_ids") or ()),
                    status=Status(c.get("status", Status.UNKNOWN.value)),
                    confidence=Confidence(c.get("confidence", Confidence.NONE.value)),
                    rationale=c.get("rationale"),
                )
                for c in data.get("claims", ())
            ],
            elements=[
                Element(
                    id=el["id"],
                    kind=el["kind"],
                    name=el["name"],
                    project_id=el["project_id"],
                    parent_id=el.get("parent_id"),
                    source_ids=tuple(el.get("source_ids") or ()),
                    status=Status(el.get("status", Status.UNKNOWN.value)),
                    properties=dict(el.get("properties") or {}),
                    geometry_ref=el.get("geometry_ref"),
                )
                for el in data.get("elements", ())
            ],
            relationships=[
                Relationship(
                    id=r["id"],
                    kind=r["kind"],
                    from_id=r["from_id"],
                    to_id=r["to_id"],
                    properties=dict(r.get("properties") or {}),
                )
                for r in data.get("relationships", ())
            ],
            quantities=[
                Quantity(
                    id=q["id"],
                    element_id=q["element_id"],
                    measure=q["measure"],
                    value=q["value"],
                    unit=q["unit"],
                    scenario_id=q.get("scenario_id"),
                    source_claim_ids=tuple(q.get("source_claim_ids") or ()),
                )
                for q in data.get("quantities", ())
            ],
            activities=[
                Activity(
                    id=a["id"],
                    name=a["name"],
                    phase=a["phase"],
                    element_ids=tuple(a.get("element_ids") or ()),
                    duration_working_days=a.get("duration_working_days"),
                    predecessor_ids=tuple(a.get("predecessor_ids") or ()),
                    assumptions=tuple(a.get("assumptions") or ()),
                )
                for a in data.get("activities", ())
            ],
            issues=[
                Issue(
                    id=i["id"],
                    title=i["title"],
                    description=i["description"],
                    severity=i["severity"],
                    element_ids=tuple(i.get("element_ids") or ()),
                    claim_ids=tuple(i.get("claim_ids") or ()),
                    resolution_status=i.get("resolution_status", "open"),
                )
                for i in data.get("issues", ())
            ],
            scenarios=[
                Scenario(
                    id=s["id"],
                    name=s["name"],
                    description=s["description"],
                    inputs=dict(s.get("inputs") or {}),
                    derived_from=s.get("derived_from"),
                )
                for s in data.get("scenarios", ())
            ],
            metadata=dict(data.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        def encode(value: Any) -> Any:
            if isinstance(value, Enum):
                return value.value
            if isinstance(value, dict):
                return {key: encode(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [encode(item) for item in value]
            return value

        return encode(asdict(self))
