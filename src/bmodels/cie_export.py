"""Export any bmodels YAML spec (+ optional build/QTO results) into canonical CIE ProjectState.

No bpy required: runs cleanly during `bm build`, `bm room`, or standalone via
`python -m bmodels.cie_export <spec.yaml> [--out project-state.json]`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from bmodels import project
from bmodels import spec as spec_mod
from bmodels.paths import ROOT
from cie.ids import semantic_id
from cie.model import (
    Claim,
    Confidence,
    Element,
    Evidence,
    Issue,
    ProjectState,
    Quantity,
    Status,
)
from cie.validate import assert_valid_project_state, validate_schema
from cie.version import SCHEMA_VERSION

_STATUS_MAP = {
    "confirmed": Status.CONFIRMED,
    "provisional": Status.PROVISIONAL,
    "assumed": Status.ASSUMED,
}

_CONFIDENCE_MAP = {
    Status.CONFIRMED: Confidence.HIGH,
    Status.PROVISIONAL: Confidence.MEDIUM,
    Status.ASSUMED: Confidence.LOW,
    Status.UNKNOWN: Confidence.NONE,
}


def _to_status(raw: str | None) -> Status:
    return _STATUS_MAP.get(raw or "", Status.UNKNOWN)


def _site_id(spec_path: Path, site_name: str | None = None) -> str:
    if site_name:
        return site_name
    s = project.site_of(spec_path)
    return s.name if s else spec_path.stem


def spec_to_project_state(
    spec: dict[str, Any],
    spec_path: str | Path,
    *,
    site_name: str | None = None,
    qto_summary: dict[str, Any] | None = None,
) -> ProjectState:
    """Convert a validated bmodels spec dictionary into a validated CIE ProjectState."""
    sp = Path(spec_path)
    project_id = _site_id(sp, site_name)
    spec_stem = sp.stem
    kind = spec_mod.kind(spec)

    evidence: list[Evidence] = []
    ev_by_src: dict[str, str] = {}
    for src in spec.get("sources") or ():
        sid = str(src["id"])
        eid = semantic_id(project_id, "evidence", spec_stem, sid)
        ev_by_src[sid] = eid
        evidence.append(
            Evidence(
                id=eid,
                kind=str(src.get("type") or "document"),
                source=sid,
                locator=str(src.get("ref") or ""),
                description=src.get("limits") or src.get("scale_refs"),
            )
        )

    basis = spec.get("basis_of_record") or {}
    basis_ev_id = semantic_id(project_id, "evidence", spec_stem, "basis-of-record")
    evidence.append(
        Evidence(
            id=basis_ev_id,
            kind=str(basis.get("kind") or "unknown"),
            source="basis_of_record",
            locator=str(basis.get("documents") or ""),
            description=basis.get("note"),
        )
    )

    elements: list[Element] = []
    claims: list[Claim] = []
    quantities: list[Quantity] = []
    issues: list[Issue] = []

    def add_element_and_claim(
        *,
        local_id: str,
        el_kind: str,
        name: str,
        status_raw: str | None,
        source_key: str | None,
        basis_text: str | None,
        props: dict[str, Any],
        parent_id: str | None = None,
    ) -> tuple[str, str]:
        st = _to_status(status_raw)
        src_ids: tuple[str, ...] = ()
        if source_key and source_key in ev_by_src:
            src_ids = (ev_by_src[source_key],)
        elif st == Status.CONFIRMED:
            src_ids = (basis_ev_id,)
        el_id = semantic_id(project_id, el_kind, spec_stem, local_id)
        elements.append(
            Element(
                id=el_id,
                kind=el_kind,
                name=name,
                project_id=project_id,
                parent_id=parent_id,
                source_ids=src_ids,
                status=st,
                properties=props,
                geometry_ref=local_id,
            )
        )
        cl_id = semantic_id(project_id, "claim", spec_stem, local_id, "provenance")
        claims.append(
            Claim(
                id=cl_id,
                subject_id=el_id,
                predicate="provenance_and_geometry",
                value={"status": st.value, **{k: v for k, v in props.items() if k in ("size_in", "rect_in", "trade")}},
                evidence_ids=src_ids,
                status=st,
                confidence=_CONFIDENCE_MAP[st],
                rationale=basis_text,
            )
        )
        return el_id, cl_id

    if "items" in spec:
        groups = spec.get("groups") or {}
        for it in spec.get("items") or ():
            grp = groups.get(it["group"], {})
            props: dict[str, Any] = {
                "group": it["group"],
                "trade": grp.get("trade", ""),
                "size_in": list(it["size"]),
                "at_in": list(it["at"]),
            }
            if grp.get("tolerance_in") is not None:
                props["tolerance_in"] = grp["tolerance_in"]
            add_element_and_claim(
                local_id=it["id"],
                el_kind="room-item",
                name=it["id"],
                status_raw=grp.get("status"),
                source_key=grp.get("source"),
                basis_text=grp.get("basis") or grp.get("note"),
                props=props,
            )
    else:
        for e in spec.get("elements") or ():
            etype = e.get("type")
            if etype == "detail":
                for c in e.get("components") or ():
                    props = {
                        "trade": c.get("trade", ""),
                        "material": c.get("material", ""),
                    }
                    if "rect" in c:
                        props["rect_in"] = list(c["rect"])
                    if c.get("tolerance_in") is not None:
                        props["tolerance_in"] = c["tolerance_in"]
                    if c.get("scale_ref"):
                        props["scale_ref"] = c["scale_ref"]
                    add_element_and_claim(
                        local_id=f"{e['id']}-{c['id']}",
                        el_kind="detail-component",
                        name=c.get("label") or c["id"],
                        status_raw=c.get("status"),
                        source_key=c.get("source"),
                        basis_text=c.get("basis") or c.get("callout"),
                        props=props,
                    )
            elif etype == "house":
                prov = e.get("provenance") or {}
                part_ids: dict[str, tuple[str, str]] = {}
                for part_name, default_src in (
                    ("walls", e.get("walls_source")),
                    ("foundation", e.get("walls_source")),
                    ("roof", (e.get("roof") or {}).get("source")),
                ):
                    pinfo = prov.get(part_name) or {}
                    st_raw = pinfo.get("status", "provisional")
                    src_key = pinfo.get("source", None if st_raw == "assumed" else default_src)
                    part_ids[part_name] = add_element_and_claim(
                        local_id=f"{e['id']}-{part_name}",
                        el_kind=f"house-{part_name}",
                        name=f"{e['id']} {part_name}",
                        status_raw=st_raw,
                        source_key=src_key,
                        basis_text=pinfo.get("basis"),
                        props={"trade": part_name, "mirror": bool(e.get("mirror", True))},
                    )
                for op in e.get("openings") or ():
                    op_props: dict[str, Any] = {
                        "trade": "openings",
                        "opening_kind": op.get("kind"),
                        "sill_in": op.get("sill"),
                        "head_in": op.get("head"),
                    }
                    if op.get("tolerance_in") is not None:
                        op_props["tolerance_in"] = op["tolerance_in"]
                    add_element_and_claim(
                        local_id=f"{e['id']}-{op['id']}",
                        el_kind="opening",
                        name=op["id"],
                        status_raw=op.get("status", "provisional"),
                        source_key=op.get("source", e.get("walls_source")),
                        basis_text=op.get("basis"),
                        props=op_props,
                        parent_id=part_ids["walls"][0],
                    )
                if qto_summary:
                    roof_el_id, roof_cl_id = part_ids["roof"]
                    if "plan_area_sf" in qto_summary:
                        quantities.append(
                            Quantity(
                                id=semantic_id(project_id, "qty", spec_stem, "roof-plan-area"),
                                element_id=roof_el_id,
                                measure="roof_plan_area_sf",
                                value=float(qto_summary["plan_area_sf"]),
                                unit="sf",
                                source_claim_ids=(roof_cl_id,),
                            )
                        )
                    if "sloped_area_sf" in qto_summary:
                        quantities.append(
                            Quantity(
                                id=semantic_id(project_id, "qty", spec_stem, "roof-sloped-area"),
                                element_id=roof_el_id,
                                measure="roof_sloped_area_sf",
                                value=float(qto_summary["sloped_area_sf"]),
                                unit="sf",
                                source_claim_ids=(roof_cl_id,),
                            )
                        )
            else:
                props = {
                    "trade": e.get("trade", ""),
                    "material": e.get("material", ""),
                    "size_in": list(e["size"]),
                    "at_in": list(e["at"]),
                }
                if e.get("tolerance_in") is not None:
                    props["tolerance_in"] = e["tolerance_in"]
                if e.get("scale_ref"):
                    props["scale_ref"] = e["scale_ref"]
                count = int((e.get("array") or {}).get("count", 1))
                props["count"] = count
                el_id, cl_id = add_element_and_claim(
                    local_id=e["id"],
                    el_kind="element",
                    name=e["id"],
                    status_raw=e.get("status"),
                    source_key=e.get("source"),
                    basis_text=e.get("basis") or e.get("note"),
                    props=props,
                )
                vol_cuft = (e["size"][0] * e["size"][1] * e["size"][2] * count) / 1728.0
                quantities.append(
                    Quantity(
                        id=semantic_id(project_id, "qty", spec_stem, e["id"], "volume"),
                        element_id=el_id,
                        measure="volume_cuft",
                        value=round(vol_cuft, 4),
                        unit="cuft",
                        source_claim_ids=(cl_id,),
                    )
                )

    for idx, c in enumerate(spec.get("conflicts") or (), start=1):
        issues.append(
            Issue(
                id=semantic_id(project_id, "issue", spec_stem, f"conflict-{idx}"),
                title=str(c.get("topic") or f"Conflict {idx}"),
                description=str(c.get("note") or ""),
                severity="high",
                resolution_status="open",
            )
        )
    for idx, flag in enumerate(spec.get("flags") or (), start=1):
        issues.append(
            Issue(
                id=semantic_id(project_id, "issue", spec_stem, f"flag-{idx}"),
                title=f"Scope flag {idx}",
                description=str(flag),
                severity="medium",
                resolution_status="open",
            )
        )

    rel_spec = str(sp.resolve().relative_to(ROOT)) if sp.resolve().is_relative_to(ROOT) else str(sp)
    state = ProjectState(
        schema_version=SCHEMA_VERSION,
        project_id=project_id,
        name=str(spec.get("project") or project_id),
        evidence=evidence,
        claims=claims,
        elements=elements,
        quantities=quantities,
        issues=issues,
        metadata={
            "spec_path": rel_spec,
            "spec_kind": kind,
            "basis_of_record": basis,
            "adapter": "bmodels.cie_export",
        },
    )
    assert_valid_project_state(state)
    schema_errs = validate_schema(state.to_dict())
    if schema_errs:
        raise ValueError("CIE schema validation failed: " + "; ".join(schema_errs))
    return state


def write_project_state(
    spec: dict[str, Any],
    spec_path: str | Path,
    out_path: str | Path,
    *,
    site_name: str | None = None,
    qto_summary: dict[str, Any] | None = None,
) -> Path:
    """Export and write a validated CIE project-state.json file."""
    state = spec_to_project_state(spec, spec_path, site_name=site_name, qto_summary=qto_summary)
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(state.to_dict(), indent=2, default=str) + "\n")
    return dest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec", type=Path, help="Path to a bmodels YAML spec")
    ap.add_argument("--out", type=Path, required=True, help="Output project-state.json path")
    ap.add_argument("--site", default=None, help="Optional site/project_id override")
    args = ap.parse_args(argv)
    sp = args.spec
    data = spec_mod.load(sp)
    errs = spec_mod.check(data)
    if errs:
        print("SPEC INVALID:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 1
    out = write_project_state(data, sp, args.out, site_name=args.site)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
