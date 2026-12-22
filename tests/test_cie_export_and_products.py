"""Pure-Python tests for bmodels.cie_export, bmodels.product_checks, and bmodels.cold_run."""
from __future__ import annotations

import json
from pathlib import Path

from bmodels import cie_export, cold_run, product_checks, spec
from bmodels.paths import PROJECTS, ROOT
from cie import ProjectState, ScenarioEngine, Status, validate_project_state, validate_schema
from cie.scenario import DerivationNode, allowance_delta


def test_cie_export_valid_for_all_committed_specs():
    specs = sorted(PROJECTS.glob("*/specs/*.yaml"))
    assert len(specs) >= 11
    for sp in specs:
        state = cie_export.spec_to_project_state(spec.load(sp), sp)
        assert validate_schema(state.to_dict()) == [], f"{sp}: schema errors"
        assert validate_project_state(state) == [], f"{sp}: kernel errors"
        assert state.evidence, f"{sp}: expected evidence"
        assert state.elements, f"{sp}: expected elements"


def test_qp_cottage_a_committed_state_and_scenario_engine():
    state_path = PROJECTS / "qp-cottage-a" / "state" / "project-state.json"
    assert state_path.exists()
    committed = json.loads(state_path.read_text(encoding="utf-8"))
    qp_spec = PROJECTS / "qp-cottage-a" / "specs" / "qp-cottage-a.yaml"
    regenerated = cie_export.spec_to_project_state(spec.load(qp_spec), qp_spec).to_dict()
    assert committed == regenerated

    assert validate_schema(committed) == []
    state = ProjectState.from_dict(committed)
    assert validate_project_state(state) == []

    # Run a live ScenarioEngine sensitivity test on the second CIE site
    roof_claim = next(c for c in state.claims if "roof" in c.id)
    engine = ScenarioEngine(
        [
            DerivationNode(
                id="base_roof_sf",
                fn=lambda _: 2200.0,
                status=roof_claim.status,
                source_ids=tuple(roof_claim.evidence_ids),
            ),
            DerivationNode(id="waste_factor", fn=lambda _: 1.10, status=Status.ASSUMED),
            DerivationNode(id="unit_cost_usd", fn=lambda _: 8.5, status=Status.ASSUMED),
            DerivationNode(
                id="order_roof_sf",
                fn=lambda v: v["base_roof_sf"] * v["waste_factor"],
                deps=("base_roof_sf", "waste_factor"),
            ),
            DerivationNode(
                id="roof_cost_usd",
                fn=lambda v: v["order_roof_sf"] * v["unit_cost_usd"],
                deps=("order_roof_sf", "unit_cost_usd"),
            ),
        ]
    )
    baseline = engine.evaluate()
    high_waste = engine.evaluate(overrides={"waste_factor": 1.18})
    assert high_waste.value("roof_cost_usd") > baseline.value("roof_cost_usd")
    cmp = allowance_delta(high_waste.value("roof_cost_usd"), allowance=21000.0)
    assert cmp["within_allowance"] is False
    assert baseline.status("roof_cost_usd") == Status.ASSUMED
    assert baseline.explain("roof_cost_usd")["target"] == "roof_cost_usd"


def test_product_spec_validator_passes_repo_and_catches_errors(tmp_path: Path):
    assert product_checks.check_all() == []

    bad_photo = {
        "project": "Test Site",
        "basis_of_record": {"kind": "field_photo", "documents": "Photo 1"},
        "sources": [{"id": "P1", "type": "photo"}],
        "items": [{"id": "a", "status": "confirmed", "source": "P1"}],
    }
    errs = product_checks.validate_product_spec_data(bad_photo, "bad_photo.spec.json")
    assert any("field_photo" in e for e in errs)

    bad_status = {
        "project": "Test Site",
        "sources": [{"id": "S1"}],
        "parts": [{"id": "x", "status": "guessed"}],
    }
    errs2 = product_checks.validate_product_spec_data(bad_status, "bad_status.spec.json")
    assert any("invalid provenance status" in e for e in errs2)

    bad_assumed = {
        "project": "Test Site",
        "sources": [{"id": "S1"}],
        "parts": [{"id": "y", "status": "assumed"}],
    }
    errs3 = product_checks.validate_product_spec_data(bad_assumed, "bad_assumed.spec.json")
    assert any("requires a basis/note" in e for e in errs3)

    missing_anchor = {"items": [{"id": "z", "status": "confirmed"}]}
    errs4 = product_checks.validate_product_spec_data(missing_anchor, "missing.spec.json")
    assert any("project" in e for e in errs4)
    assert any("sources" in e for e in errs4)

    # Mixed-record product spec must still reject confirmed items referencing a photo source
    mixed_photo = {
        "project": "Test Site",
        "basis_of_record": {"kind": "mixed", "documents": "A1 + Photo 1"},
        "sources": [{"id": "A1", "type": "drawing"}, {"id": "P1", "type": "photo"}],
        "items": [{"id": "a", "status": "confirmed", "source": "P1"}],
    }
    errs_mixed = product_checks.validate_product_spec_data(mixed_photo, "mixed.spec.json")
    assert any("photo source" in e for e in errs_mixed)

    # Multi-word prose on *_status keys is allowed (e.g. flight.spec.json)
    prose_ok = {
        "project": "Test Site",
        "sources": [{"id": "S1"}],
        "meta": {"corridor_width_status": "estimated from site photos — not field verified"},
    }
    assert product_checks.validate_product_spec_data(prose_ok, "prose.spec.json") == []


def test_cold_run_summary_and_field_csv(tmp_path: Path):
    csv_path = tmp_path / "field.csv"
    csv_path.write_text(
        "label,model_in,field_in,tolerance_in\n"
        "overall_x,96.0,96.25,0.5\n"
        "overall_y,48.0,47.5,0.5\n"
        "joist_depth,9.25,9.25,0.25\n"
        "rim_height,9.25,10.0,0.5\n",
        encoding="utf-8",
    )

    summary = cold_run.summarize_site("sample", field_csv=csv_path)
    assert summary["site"] == "sample"
    assert summary["provenance"] == {"confirmed": 4, "provisional": 1, "assumed": 1}
    assert summary["field"]["count"] == 4
    assert summary["field"]["max_abs_in"] == 0.75
    assert summary["field"]["median_abs_in"] == 0.375
    assert summary["field"]["within_tol_count"] == 3
    assert summary["field"]["checked_tol_count"] == 4

    md = cold_run.render_markdown(summary)
    assert "| Elements: confirmed / provisional / assumed | 4 confirmed / 1 provisional / 1 assumed |" in md
    assert "max 0.75 in, median 0.375 in (n=4); 3/4 within spec tolerance" in md
    assert "[FAIL > ±0.5 in]" in md
    assert "| Attention hours, stages 1 to 6 | |" in md

    # Photo-only room specs must not count internal consistency checks as document-driven
    fake_build = tmp_path / "build"
    room_rep = fake_build / "room-living-kitchen" / "room-living-kitchen" / "report.json"
    room_rep.parent.mkdir(parents=True)
    room_rep.write_text(
        json.dumps({
            "checks": [
                {"check": "all items inside the room envelope", "ok": True, "source": "P1"},
                {"check": "footprints do not intersect", "ok": True},
            ]
        }),
        encoding="utf-8",
    )
    room_summary = cold_run.summarize_site("room-living-kitchen", build_dir=fake_build)
    assert room_summary["checks"]["declared"] == 0
    assert room_summary["checks"]["doc_total"] == 0
    assert room_summary["checks"]["internal_passed"] == 2
    assert room_summary["checks"]["internal_total"] == 2
    assert "0/0 document-driven passing" in cold_run.render_markdown(room_summary)

    # Ensure sample-bay spec itself still validates cleanly with its new provisional tolerance metadata
    assert spec.check(spec.load(ROOT / "projects/sample/specs/sample-bay.yaml")) == []
