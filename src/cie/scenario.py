"""Small, deterministic scenario evaluation helpers.

The kernel does not own project-specific engineering formulas. It can, however,
normalize already-computed scenario cases from project adapters so downstream
surfaces do not need to understand each project's takeoff JSON shape.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .model import Status, weakest_status


def aggregate_unit_case(
    units: list[dict[str, Any]],
    case_key: str,
    measures: tuple[str, ...],
) -> dict[str, float]:
    """Sum named measures across unit-level case dictionaries.

    Raises rather than silently treating missing case data as zero. In construction
    intelligence, missing is not zero.
    """
    totals = {measure: 0.0 for measure in measures}
    for unit in units:
        unit_name = unit.get("unit", "<unknown>")
        cases = unit.get("cases")
        if not isinstance(cases, dict) or case_key not in cases:
            raise KeyError(f"{unit_name}: missing scenario case {case_key}")
        case = cases[case_key]
        for measure in measures:
            if measure not in case:
                raise KeyError(f"{unit_name}: {case_key} missing measure {measure}")
            totals[measure] += float(case[measure])
    return totals


def allowance_delta(value: float, allowance: float) -> dict[str, float | bool | None]:
    """Return a decision-oriented allowance comparison."""
    delta = allowance - value
    return {
        "value": float(value),
        "allowance": float(allowance),
        "delta": delta,
        "within_allowance": delta >= 0,
        "utilization": (value / allowance) if allowance else None,
    }


@dataclass(frozen=True)
class DerivationNode:
    id: str
    fn: Callable[[Mapping[str, Any]], Any]
    deps: tuple[str, ...] = ()
    description: str = ""
    status: Status | None = None
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScenarioResult:
    values: dict[str, Any]
    statuses: dict[str, Status]
    deps: dict[str, tuple[str, ...]]
    order: tuple[str, ...]
    overrides: dict[str, Any] = field(default_factory=dict)
    descriptions: dict[str, str] = field(default_factory=dict)
    sources: dict[str, tuple[str, ...]] = field(default_factory=dict)
    node_statuses: dict[str, Status | None] = field(default_factory=dict)

    def value(self, node_id: str) -> Any:
        return self.values[node_id]

    def status(self, node_id: str) -> Status:
        return self.statuses[node_id]

    def explain(self, target_id: str) -> dict[str, Any]:
        return explain(self, target_id)


def explain(result: ScenarioResult, target_id: str) -> dict[str, Any]:
    """Trace upstream causal dependencies and limiting certainty provenance for `target_id`."""
    if target_id not in result.values:
        raise KeyError(f"unknown scenario target: {target_id}")

    ancestors: set[str] = set()
    stack = [target_id]
    while stack:
        nid = stack.pop()
        if nid in ancestors:
            continue
        ancestors.add(nid)
        if nid not in result.overrides:
            stack.extend(result.deps.get(nid, ()))

    ordered = [nid for nid in result.order if nid in ancestors]
    target_status = result.statuses[target_id]
    limiting: list[str] = []
    for nid in ordered:
        if result.statuses[nid] != target_status:
            continue
        is_causal_root = not result.deps[nid] or nid in result.overrides
        explicit_status = result.node_statuses.get(nid)
        introduces_constraint = (
            explicit_status is not None
            and explicit_status != Status.DERIVED
            and explicit_status == target_status
        )
        if is_causal_root or introduces_constraint:
            limiting.append(nid)
    chain = [
        {
            "id": nid,
            "value": result.values[nid],
            "status": result.statuses[nid].value,
            "deps": () if nid in result.overrides else result.deps[nid],
            "overridden": nid in result.overrides,
            "sources": result.sources.get(nid, ()),
            "description": result.descriptions.get(nid, ""),
        }
        for nid in ordered
    ]
    return {
        "target": target_id,
        "value": result.values[target_id],
        "status": target_status.value,
        "limiting_nodes": limiting or [target_id],
        "chain": chain,
    }


class ScenarioEngine:
    """Topological DAG evaluator with override evaluation and weakest-link provenance."""

    def __init__(self, nodes: list[DerivationNode] | None = None) -> None:
        self._nodes: dict[str, DerivationNode] = {}
        for node in nodes or ():
            self.add(node)

    def add(self, node: DerivationNode) -> None:
        if node.id in self._nodes:
            raise ValueError(f"duplicate scenario node id: {node.id}")
        self._nodes[node.id] = node

    def add_node(
        self,
        id: str,
        fn: Callable[[Mapping[str, Any]], Any],
        deps: tuple[str, ...] | list[str] = (),
        *,
        description: str = "",
        status: Status | None = None,
        source_ids: tuple[str, ...] | list[str] = (),
    ) -> DerivationNode:
        node = DerivationNode(
            id=id,
            fn=fn,
            deps=tuple(deps),
            description=description,
            status=status,
            source_ids=tuple(source_ids),
        )
        self.add(node)
        return node

    def topological_order(self) -> tuple[str, ...]:
        state: dict[str, int] = {}
        order: list[str] = []

        def dfs(nid: str, path: list[str]) -> None:
            mark = state.get(nid, 0)
            if mark == 2:
                return
            if mark == 1:
                cycle = path[path.index(nid):] + [nid]
                raise ValueError(f"scenario dependency cycle: {' -> '.join(cycle)}")
            node = self._nodes[nid]
            state[nid] = 1
            path.append(nid)
            for dep in node.deps:
                if dep not in self._nodes:
                    raise KeyError(f"scenario node {nid} depends on missing node {dep}")
                dfs(dep, path)
            path.pop()
            state[nid] = 2
            order.append(nid)

        for nid in self._nodes:
            if state.get(nid, 0) == 0:
                dfs(nid, [])
        return tuple(order)

    def evaluate(
        self,
        overrides: Mapping[str, Any] | None = None,
        override_statuses: Mapping[str, Status] | None = None,
    ) -> ScenarioResult:
        ov = dict(overrides or {})
        ov_stat = dict(override_statuses or {})
        for key in ov:
            if key not in self._nodes:
                raise KeyError(f"override references unknown node {key}")
        for key in ov_stat:
            if key not in self._nodes:
                raise KeyError(f"override_statuses references unknown node {key}")

        order = self.topological_order()
        values: dict[str, Any] = {}
        statuses: dict[str, Status] = {}

        for nid in order:
            node = self._nodes[nid]
            if nid in ov:
                values[nid] = ov[nid]
                statuses[nid] = ov_stat.get(nid, node.status if node.status and not node.deps else Status.ASSUMED)
                continue
            values[nid] = node.fn(values)
            if node.deps:
                upstream = [statuses[d] for d in node.deps]
                if node.status is not None and node.status != Status.DERIVED:
                    upstream.append(node.status)
                statuses[nid] = weakest_status(upstream)
            else:
                statuses[nid] = node.status if node.status is not None else Status.UNKNOWN

        return ScenarioResult(
            values=values,
            statuses=statuses,
            deps={nid: node.deps for nid, node in self._nodes.items()},
            order=order,
            overrides=ov,
            descriptions={nid: node.description for nid, node in self._nodes.items()},
            sources={nid: node.source_ids for nid, node in self._nodes.items()},
            node_statuses={nid: node.status for nid, node in self._nodes.items()},
        )

    @staticmethod
    def explain(result: ScenarioResult, target_id: str) -> dict[str, Any]:
        return explain(result, target_id)
