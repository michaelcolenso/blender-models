"""Tests for CIE v2 extensions: schema validation, weakest-link status, ScenarioEngine DAG, CLI, and GLB bridge."""
import importlib.util
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from cie import (
    SCHEMA_VERSION,
    Activity,
    Element,
    Evidence,
    ProjectState,
    Quantity,
    Scenario,
    ScenarioEngine,
    Status,
    allowance_delta,
    explain,
    validate_project_state,
    validate_schema,
    weakest_status,
)
from cie.scenario import aggregate_unit_case

ROOT = Path(__file__).parents[1]
MEYDENBAUER_STATE = ROOT / "projects/meydenbauer-b/state/project-state.json"
MEYDENBAUER_TAKEOFF = ROOT / "projects/meydenbauer-b/deliverables/underslab/takeoff.json"
MEYDENBAUER_BLEND = ROOT / "projects/meydenbauer-b/deliverables/underslab/Meydenbauer-B-underslab.blend"


def _minimal_state(**overrides) -> ProjectState:
    base = ProjectState(
        schema_version=SCHEMA_VERSION,
        project_id="demo",
        name="Demo Project",
        evidence=[Evidence(id="demo:ev:1", kind="drawing", source="A1.01")],
        elements=[Element(id="demo:el:1", kind="pipe", name="P1", project_id="demo", source_ids=("demo:ev:1",))],
    )
    for k, v in overrides.items():
        setattr(base, k, v)
    return base


def test_weakest_status_precedence_and_new_statuses():
    assert Status.CONFLICTED.value == "conflicted"
    assert Status.DERIVED.value == "derived"
    assert weakest_status([Status.CONFIRMED, Status.PROVISIONAL]) == Status.PROVISIONAL
    assert weakest_status([Status.CONFIRMED, Status.ASSUMED, Status.DERIVED]) == Status.ASSUMED
    assert weakest_status([Status.PROVISIONAL, Status.CONFLICTED]) == Status.CONFLICTED
    assert weakest_status([Status.CONFLICTED, Status.UNKNOWN]) == Status.UNKNOWN
    assert weakest_status([Status.DERIVED]) == Status.UNKNOWN
    assert weakest_status([]) == Status.UNKNOWN


def test_project_state_from_dict_roundtrip_on_meydenbauer():
    raw = json.loads(MEYDENBAUER_STATE.read_text())
    state = ProjectState.from_dict(raw)
    assert state.to_dict() == raw


def test_validate_schema_passes_and_catches_contract_errors():
    raw = json.loads(MEYDENBAUER_STATE.read_text())
    assert validate_schema(raw) == []

    missing_key = dict(raw)
    missing_key.pop("claims")
    assert any("claims" in e for e in validate_schema(missing_key))

    extra_key = dict(raw)
    extra_key["unexpected_field"] = 123
    assert any("unexpected" in e for e in validate_schema(extra_key))

    bad_ver = dict(raw)
    bad_ver["schema_version"] = "9.9.9"
    assert any("schema_version" in e for e in validate_schema(bad_ver))

    bad_status = json.loads(MEYDENBAUER_STATE.read_text())
    bad_status["elements"][0]["status"] = "documented"
    assert any("documented" in e for e in validate_schema(bad_status))

    neg_dur = json.loads(MEYDENBAUER_STATE.read_text())
    neg_dur["activities"][0]["duration_working_days"] = -1
    assert any("minimum" in e for e in validate_schema(neg_dur))


def test_validate_project_state_expanded_rules_and_cycles():
    bad_ver = _minimal_state(schema_version="0.0.0")
    assert any("schema_version" in e for e in validate_project_state(bad_ver))

    blank_name = _minimal_state(name="  ")
    assert any("name" in e for e in validate_project_state(blank_name))

    bad_proj = _minimal_state(
        elements=[Element(id="demo:el:1", kind="pipe", name="P1", project_id="other")]
    )
    assert any("mismatched project_id" in e for e in validate_project_state(bad_proj))

    unsourced_conf = _minimal_state(
        elements=[Element(id="demo:el:1", kind="pipe", name="P1", project_id="demo", status=Status.CONFIRMED)]
    )
    assert any("confirmed element" in e for e in validate_project_state(unsourced_conf))

    dangling_scen = _minimal_state(
        scenarios=[Scenario(id="s2", name="S2", description="d", derived_from="s1")]
    )
    assert any("missing scenario s1" in e for e in validate_project_state(dangling_scen))

    bad_qty = _minimal_state(
        quantities=[Quantity(id="q1", element_id="demo:el:1", measure="len", value=math.nan, unit="ft")]
    )
    assert any("non-finite" in e for e in validate_project_state(bad_qty))

    neg_act = _minimal_state(
        activities=[Activity(id="a1", name="A1", phase="p1", duration_working_days=-2)]
    )
    assert any("duration_working_days" in e for e in validate_project_state(neg_act))

    cyc_elems = _minimal_state(
        elements=[
            Element(id="e1", kind="pipe", name="E1", project_id="demo", parent_id="e2"),
            Element(id="e2", kind="pipe", name="E2", project_id="demo", parent_id="e1"),
        ]
    )
    assert any("element hierarchy cycle" in e for e in validate_project_state(cyc_elems))

    cyc_acts = _minimal_state(
        activities=[
            Activity(id="a1", name="A1", phase="p", predecessor_ids=("a2",)),
            Activity(id="a2", name="A2", phase="p", predecessor_ids=("a1",)),
        ]
    )
    assert any("activity predecessor cycle" in e for e in validate_project_state(cyc_acts))


def test_allowance_delta_zero_allowance_returns_none():
    res = allowance_delta(50.0, 0.0)
    assert res["utilization"] is None
    assert res["within_allowance"] is False
    json.dumps(res)


def test_scenario_engine_errors_provenance_and_meydenbauer_dag():
    # Cycle and missing dep detection
    cyc = ScenarioEngine()
    cyc.add_node("a", lambda d: d["b"], deps=("b",))
    cyc.add_node("b", lambda d: d["a"], deps=("a",))
    with pytest.raises(ValueError, match="cycle"):
        cyc.evaluate()

    missing = ScenarioEngine()
    missing.add_node("a", lambda d: d["nope"], deps=("nope",))
    with pytest.raises(KeyError, match="nope"):
        missing.evaluate()

    with pytest.raises(ValueError, match="duplicate"):
        cyc.add_node("a", lambda _: 1)

    # Live Meydenbauer POC-depth allowance DAG
    takeoff = json.loads(MEYDENBAUER_TAKEOFF.read_text())
    allowance_sf = float(takeoff["inputs"]["allowance_7_sf"])

    def slab_for_depth(depth_ft: float) -> float:
        key = "S2@3.5" if depth_ft <= 3.5 else "S3@4.5"
        return aggregate_unit_case(takeoff["units"], key, ("slab_cut_sf",))["slab_cut_sf"]

    dag = ScenarioEngine()
    dag.add_node(
        "poc_depth_ft",
        lambda _: 3.5,
        status=Status.ASSUMED,
        source_ids=("assumption:poc-depth",),
        description="Assumed building exit POC depth (ft)",
    )
    dag.add_node(
        "allowance_sf",
        lambda _: allowance_sf,
        status=Status.CONFIRMED,
        source_ids=("contract:exhibit-a",),
        description="Contract 7% slab-cut allowance (SF)",
    )
    dag.add_node(
        "slab_cut_sf",
        lambda ctx: slab_for_depth(ctx["poc_depth_ft"]),
        deps=("poc_depth_ft",),
        status=Status.PROVISIONAL,
        source_ids=("drawing:P1.02",),
        description="Projected slab sawcut area from trench geometry",
    )
    dag.add_node(
        "allowance_status",
        lambda ctx: allowance_delta(ctx["slab_cut_sf"], ctx["allowance_sf"]),
        deps=("slab_cut_sf", "allowance_sf"),
        description="Contract slab allowance headroom",
    )

    s2 = dag.evaluate()
    assert s2.value("allowance_status")["within_allowance"] is True
    assert s2.status("allowance_status") == Status.ASSUMED
    exp = explain(s2, "allowance_status")
    assert exp["limiting_nodes"] == ["poc_depth_ft"]
    assert [n["id"] for n in exp["chain"]][-1] == "allowance_status"

    s3 = dag.evaluate(overrides={"poc_depth_ft": 4.5}, override_statuses={"poc_depth_ft": Status.PROVISIONAL})
    assert s3.value("allowance_status")["within_allowance"] is False
    assert round(s3.value("slab_cut_sf")) == 991
    assert s3.status("allowance_status") == Status.PROVISIONAL


def test_explain_stops_at_overrides_and_reports_intermediate_constraints():
    # Confirmed leaf -> provisional intermediate estimate -> unannotated total
    eng = ScenarioEngine()
    eng.add_node("source", lambda _: 10, status=Status.CONFIRMED, source_ids=("doc:A1",))
    eng.add_node(
        "estimate",
        lambda ctx: ctx["source"] * 2,
        deps=("source",),
        status=Status.PROVISIONAL,
        source_ids=("photo:P1",),
    )
    eng.add_node("total", lambda ctx: ctx["estimate"] + 5, deps=("estimate",))

    base = eng.evaluate()
    assert base.status("total") == Status.PROVISIONAL
    base_exp = explain(base, "total")
    assert base_exp["limiting_nodes"] == ["estimate"]
    assert [n["id"] for n in base_exp["chain"]] == ["source", "estimate", "total"]

    # Overridden intermediate node cuts off upstream dependencies
    eng2 = ScenarioEngine()
    eng2.add_node("source", lambda _: 10, status=Status.ASSUMED, source_ids=("assumption:A",))
    eng2.add_node("estimate", lambda ctx: ctx["source"] * 2, deps=("source",), status=Status.PROVISIONAL)
    eng2.add_node("total", lambda ctx: ctx["estimate"] + 5, deps=("estimate",))

    over_default = eng2.evaluate(overrides={"estimate": 40})
    exp_default = explain(over_default, "total")
    assert [n["id"] for n in exp_default["chain"]] == ["estimate", "total"]
    assert exp_default["limiting_nodes"] == ["estimate"]
    assert exp_default["chain"][0]["deps"] == ()

    over_conf = eng2.evaluate(overrides={"estimate": 40}, override_statuses={"estimate": Status.CONFIRMED})
    assert over_conf.status("total") == Status.CONFIRMED
    exp_conf = explain(over_conf, "total")
    assert [n["id"] for n in exp_conf["chain"]] == ["estimate", "total"]
    assert exp_conf["limiting_nodes"] == ["estimate"]

    # Diamond DAG: assumed root feeding an overridden branch AND a live branch remains visible via the live branch
    diamond = ScenarioEngine()
    diamond.add_node("root", lambda _: 1, status=Status.ASSUMED)
    diamond.add_node("overridden_branch", lambda ctx: ctx["root"] + 1, deps=("root",), status=Status.CONFIRMED)
    diamond.add_node("live_branch", lambda ctx: ctx["root"] + 2, deps=("root",), status=Status.CONFIRMED)
    diamond.add_node(
        "out",
        lambda ctx: ctx["overridden_branch"] + ctx["live_branch"],
        deps=("overridden_branch", "live_branch"),
    )
    res_d = diamond.evaluate(overrides={"overridden_branch": 99}, override_statuses={"overridden_branch": Status.CONFIRMED})
    exp_d = explain(res_d, "out")
    assert "root" in [n["id"] for n in exp_d["chain"]]
    assert exp_d["limiting_nodes"] == ["root"]


def test_python_m_cie_validate_cli(tmp_path):
    ok_proc = subprocess.run(
        [sys.executable, "-m", "cie", "validate", str(MEYDENBAUER_STATE)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_proc.returncode == 0, ok_proc.stdout + ok_proc.stderr

    bad_file = tmp_path / "bad-state.json"
    bad_file.write_text('{"schema_version": "0.1.0", "project_id": ""}')
    bad_proc = subprocess.run(
        [sys.executable, "-m", "cie", "validate", str(bad_file)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_proc.returncode == 1


def _load_glb_json(glb_path: Path) -> dict:
    data = glb_path.read_bytes()
    magic, _version, _total_len = struct.unpack("<3I", data[:12])
    assert magic == 0x46546C67
    chunk_len, chunk_type = struct.unpack("<2I", data[12:20])
    assert chunk_type == 0x4E4F534A
    return json.loads(data[20 : 20 + chunk_len].decode("utf-8"))


def test_tag_blender_semantics_glb_roundtrip(tmp_path):
    pytest.importorskip("bpy")
    from bmodels.util import LFS_POINTER

    if not MEYDENBAUER_BLEND.exists() or MEYDENBAUER_BLEND.read_bytes()[: len(LFS_POINTER)] == LFS_POINTER:
        pytest.skip("Meydenbauer-B-underslab.blend is an LFS pointer or absent")

    blend_copy = tmp_path / "underslab.blend"
    blend_copy.write_bytes(MEYDENBAUER_BLEND.read_bytes())
    glb_out = tmp_path / "underslab.glb"

    bridge_path = ROOT / "projects/meydenbauer-b/state/tag_blender_semantics.py"
    spec = importlib.util.spec_from_file_location("meydenbauer_semantic_bridge", bridge_path)
    assert spec and spec.loader
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)

    bridge.main(["--blend", str(blend_copy), "--glb", str(glb_out)])
    gltf = _load_glb_json(glb_out)
    pipe_nodes = [n for n in gltf.get("nodes", []) if isinstance(n.get("extras"), dict) and "cie_id" in n["extras"]]
    assert len(pipe_nodes) == 136
    sample = pipe_nodes[0]["extras"]
    assert sample["cie_kind"] == "pipe"
    assert sample["cie_type"] == "pipe"
    assert sample["cie_system"] == "underslab-waste"
    assert sample["cie_source"] == "P1.02"
    assert sample["cie_location"]
