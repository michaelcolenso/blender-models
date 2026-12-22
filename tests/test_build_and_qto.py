"""Blender (`bpy`) build, verification, QTO, blend-audit, and room-geometry tests."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")

from bmodels import blend_audit, build, house, qto, room, spec
from bmodels.paths import ROOT
from bmodels.util import IN, validate_image_nonblank


def _write_house_takeoff(path: Path) -> None:
    data = {
        "footprint": [[0, 0], [240, 0], [240, 180], [0, 180]],
        "wall_rects": [
            [0, 0, 240, 6],
            [0, 174, 240, 180],
            [0, 6, 6, 174],
            [234, 6, 240, 174],
        ],
    }
    path.write_text(json.dumps(data))


def _mini_house_spec(tmp_path: Path, openings: list[dict]) -> dict:
    takeoff = tmp_path / "takeoff.json"
    _write_house_takeoff(takeoff)
    s = {
        "project": "Synthetic Single-Family House",
        "tolerance_in": 0.25,
        "basis_of_record": {"documents": "A1", "kind": "design_intent", "field_verified": "unknown"},
        "sources": [{"id": "S1", "ref": "Sheet A1", "type": "drawing"}],
        "elements": [
            {
                "id": "house_main",
                "type": "house",
                "trade": "shell",
                "mirror": False,
                "takeoff": "takeoff.json",
                "plate_height_in": 96,
                "ext_wall_t_in": 6,
                "slab_t_in": 6,
                "walls_source": "S1",
                "provenance": {
                    "walls": {"status": "confirmed", "source": "S1"},
                    "foundation": {"status": "confirmed", "source": "S1"},
                    "roof": {"status": "confirmed", "source": "S1"},
                },
                "openings": openings,
                "roof": {
                    "source": "S1",
                    "eave_surface_z_in": 100,
                    "soffit_z_in": 92,
                    "thickness_in": 8,
                    "pieces": [
                        {"id": "main", "kind": "gable", "rect": [-1, -1, 21, 16], "ridge": "x", "pitch": 4}
                    ],
                },
            }
        ],
        "checks": [{"overall": [264, 204, None], "tol": 2.0, "source": "S1"}],
        "_dir": str(tmp_path),
        "_path": str(tmp_path / "mini-house.yaml"),
    }
    assert spec.check(s) == []
    return s


def test_sample_bay_build_preserves_materials_and_renders_nonblank(tmp_path):
    spec_path = ROOT / "projects/sample/specs/sample-bay.yaml"
    proc = subprocess.run(
        [sys.executable, "-m", "bmodels.build", str(spec_path), "--out", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    out_dir = tmp_path / "sample-bay"
    report = json.loads((out_dir / "report.json").read_text())
    assert report["passed"] is True
    assert len(report["checks"]) == 20
    assert all(c["ok"] for c in report["checks"])
    assert len(report["renders"]) == 4
    for png in report["renders"]:
        info = validate_image_nonblank(out_dir / png)
        assert info["nonblank"] is True

    bpy.ops.wm.open_mainfile(filepath=str(out_dir / "sample-bay.blend"), load_ui=False, use_scripts=False)
    assert "ground" not in bpy.data.objects
    decking = bpy.data.objects["decking"]
    ledger = bpy.data.objects["ledger"]
    assert decking.data.materials[0].name == "mat_df_lumber"
    assert ledger.data.materials[0].name == "mat_pt_lumber"

    from cie import ProjectState, validate_project_state, validate_schema

    state_path = out_dir / "project-state.json"
    assert state_path.exists()
    state_raw = json.loads(state_path.read_text())
    assert validate_schema(state_raw) == []
    assert validate_project_state(ProjectState.from_dict(state_raw)) == []


def test_detail_verify_catches_moved_blender_geometry():
    sp = ROOT / "projects/qp-cottage-a/specs/qp-rake-ah700-12.yaml"
    s = spec.load(sp)
    s["_dir"], s["_path"] = str(sp.parent), str(sp)
    build.PALETTE.clear()
    build.PALETTE.update(s.get("palette") or {})
    built, extra = build.build(s, sp.parent)

    results, _overall, _bounds = build.verify(s, built, extra)
    assert all(r["ok"] for r in results)

    between_chk = next(c for c in s["checks"] if "between" in c)
    target_id = between_chk["between"][0]
    for e, obj in built:
        if e["id"] == target_id or obj.name == target_id:
            obj.location.x += 2.0 * IN
    bpy.context.view_layer.update()

    mutated, _, _ = build.verify(s, built, extra)
    between_results = [r for r in mutated if "→" in r["check"]]
    assert between_results and any(not r["ok"] for r in between_results)


def test_unmirrored_house_and_qto_formulas(tmp_path):
    openings = [
        {
            "id": "G1",
            "kind": "garage",
            "axis": "x",
            "x0": 24,
            "x1": 120,
            "y0": 174,
            "y1": 180,
            "face": 1,
            "sill": 0,
            "head": 84,
            "status": "confirmed",
            "source": "S1",
        },
        {
            "id": "W1",
            "kind": "window",
            "axis": "x",
            "x0": 150,
            "x1": 190,
            "y0": 0,
            "y1": 6,
            "face": -1,
            "sill": 36,
            "head": 84,
            "status": "confirmed",
            "source": "S1",
        },
    ]
    s = _mini_house_spec(tmp_path, openings)
    build.PALETTE.clear()
    built, extra = build.build(s, tmp_path)
    results, _, _ = build.verify(s, built, extra)
    assert all(r["ok"] for r in results)

    names = {o.name for _, o in built}
    assert "slab" in names and "slab_R" not in names and "slab_L" not in names
    assert "G1_panel" in names and "G1_panel_L" not in names
    # Garage door face=1 (Y=177 wall center): seam at -(177 + 0.8) inches in Blender Y
    seam = bpy.data.objects["G1_seam1"]
    seam_y_in = sum((seam.matrix_world @ v.co).y for v in seam.data.vertices) / len(seam.data.vertices) / IN
    assert seam_y_in < -177.5

    xlsx_path, q_summary = qto.run(s, built, tmp_path, house)
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    assert {"Summary", "Openings", "Walls", "Roof", "Elements"} <= set(wb.sheetnames)
    summary_ws = wb["Summary"]
    headers = [summary_ws.cell(1, c).value for c in range(1, 8)]
    assert headers == ["Quantity", "Base", "Low", "High", "Unit", "Status", "Where"]
    # Row 6 (Net siding + gable panel) must carry live Excel Low/High formulas referencing uncertainty bands
    assert str(summary_ws.cell(6, 3).value).startswith("=B6*(1-")
    assert str(summary_ws.cell(6, 4).value).startswith("=B6*(1+")
    assert "ranges" in q_summary and "roof_plan_area_sf" in q_summary["ranges"]
    assert q_summary["ranges"]["roof_plan_area_sf"]["low"] < q_summary["ranges"]["roof_plan_area_sf"]["base"]
    assert q_summary["ranges"]["roof_plan_area_sf"]["high"] > q_summary["ranges"]["roof_plan_area_sf"]["base"]
    assert q_summary["ranges"]["roof_sloped_area_sf"]["status"] == "confirmed"

    cell_texts = [str(cell.value) for ws in wb.worksheets for row in ws.iter_rows() for cell in row if cell.value]
    assert any(v == "confirmed" for v in cell_texts)
    assert not any("documented" in v.lower() for v in cell_texts)

    # Zero-opening house must avoid inverted SUM(K2:K1) formulas
    no_op_dir = tmp_path / "empty_ops"
    no_op_dir.mkdir()
    s0 = _mini_house_spec(no_op_dir, [])
    built0, _ = build.build(s0, no_op_dir)
    xlsx0, _ = qto.run(s0, built0, no_op_dir, house)
    wb0 = openpyxl.load_workbook(xlsx0, data_only=False)
    all_vals0 = [str(c.value) for ws in wb0.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
    assert not any("K2:K1" in v or "E2:E1" in v for v in all_vals0)

    # Confirmed walls + assumed opening must downgrade Net siding + gable panel to 'assumed'
    mix_dir = tmp_path / "mixed_prov"
    mix_dir.mkdir()
    assumed_op = dict(openings[1], status="assumed", basis="estimated window size")
    s_mix = _mini_house_spec(mix_dir, [openings[0], assumed_op])
    s_mix["elements"][0]["provenance"]["roof"] = {"status": "provisional", "source": "S1"}
    built_mix, _ = build.build(s_mix, mix_dir)
    xlsx_mix, _ = qto.run(s_mix, built_mix, mix_dir, house)
    ws_mix = openpyxl.load_workbook(xlsx_mix, data_only=False)["Summary"]
    assert ws_mix.cell(6, 1).value == "Net siding + gable panel"
    assert ws_mix.cell(6, 6).value == "assumed"
    assert ws_mix.cell(6, 3).value == "=B6*(1-$B$17)"


def test_blend_audit_blocks_scripts_and_reports_missing_external_file(tmp_path):
    sentinel = tmp_path / "pwned.txt"
    blend_path = tmp_path / "test_scene.blend"

    bpy.ops.wm.read_factory_settings(use_empty=True)
    txt = bpy.data.texts.new("autorun.py")
    txt.from_string(f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('ran')\n")
    txt.use_module = True

    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.active_object
    mat = bpy.data.materials.new("mat_missing")
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.new("missing_img", width=4, height=4)
    img.source = "FILE"
    img.filepath = str(tmp_path / "absent_texture.png")
    tex.image = img
    obj.data.materials.append(mat)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    res = blend_audit.audit(blend_path)
    assert not sentinel.exists()
    assert res["external"] == 1
    assert res["missing"] == [str(tmp_path / "absent_texture.png")]


def test_room_verify_measures_built_mesh_bounds_and_convex_hulls():
    sp = ROOT / "projects/room-living-kitchen/specs/room-living-kitchen.yaml"
    s = spec.load(sp)
    room.build(s)
    results = room.verify(s)
    assert all(r["ok"] for r in results), results

    armchair_objs = [o for _n, o, iid, _g in room.Ctx.built if iid == "armchair"]
    orig_locs = [(o, o.location.copy()) for o in armchair_objs]

    # Push armchair past x < 0 wall
    for o, loc in orig_locs:
        o.location.x = loc.x - 10.0 * IN
    bpy.context.view_layer.update()
    wall_res = room.verify(s)
    env_chk = next(r for r in wall_res if r["check"] == "all items inside the room envelope")
    assert env_chk["ok"] is False and "armchair" in env_chk["actual"]

    # Move armchair directly onto coffee_table
    ct_objs = [o for _n, o, iid, _g in room.Ctx.built if iid == "coffee_table"]
    ct_lo, ct_hi = room.bbox_in(ct_objs)
    arm_lo, arm_hi = room.bbox_in(armchair_objs)
    dx_in = (ct_lo[0] + ct_hi[0]) / 2 - (arm_lo[0] + arm_hi[0]) / 2
    dy_in = (ct_lo[1] + ct_hi[1]) / 2 - (arm_lo[1] + arm_hi[1]) / 2
    for o, loc in orig_locs:
        o.location.x = loc.x + dx_in * IN
        o.location.y = loc.y + dy_in * IN
    bpy.context.view_layer.update()
    ov_res = room.verify(s)
    ov_chk = next(r for r in ov_res if r["check"] == "footprints do not intersect")
    assert ov_chk["ok"] is False
    assert any("armchair" in item and "coffee_table" in item for item in ov_chk["actual"])


def test_assemble_specs_to_glb(tmp_path):
    from bmodels import blender_util

    b1 = tmp_path / "part_a.blend"
    b2 = tmp_path / "part_b.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    bpy.context.active_object.name = "box_a"
    bpy.ops.wm.save_as_mainfile(filepath=str(b1))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(2, 0, 0))
    bpy.context.active_object.name = "box_b"
    bpy.ops.wm.save_as_mainfile(filepath=str(b2))

    out_glb = tmp_path / "combined.glb"
    count, glb_bytes = blender_util.assemble_specs_to_glb(
        [("part_a", b1), ("part_b", b2)],
        out_glb,
        tag_fn=lambda name, obj: obj.__setitem__("group_tag", name),
    )
    assert out_glb.exists() and len(glb_bytes) > 0
    assert count == 2
    assert bpy.data.objects["box_a"]["group_tag"] == "part_a"
    assert bpy.data.objects["box_b"]["group_tag"] == "part_b"

