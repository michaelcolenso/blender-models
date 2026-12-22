"""Strict provenance, YAML, check modifier, detail, house, and room spec validation tests."""
import copy

import pytest
import yaml

from bmodels import spec
from bmodels.paths import ROOT


def _sample_spec():
    return spec.load(ROOT / "projects/sample/specs/sample-bay.yaml")


def _detail_spec():
    return spec.load(ROOT / "projects/qp-cottage-a/specs/qp-rake-ah700-12.yaml")


def _house_spec():
    return spec.load(ROOT / "projects/qp-cottage-a/specs/qp-cottage-a.yaml")


def _room_spec():
    return spec.load(ROOT / "projects/room-living-kitchen/specs/room-living-kitchen.yaml")


def test_duplicate_yaml_keys_rejected_top_and_nested(tmp_path):
    top_dup = "a: 1\na: 2\n"
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate"):
        spec.load_yaml_text(top_dup)

    nested_dup = "outer:\n  peel: 1\n  peel: 2\n"
    p = tmp_path / "dup.yaml"
    p.write_text(nested_dup)
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate"):
        spec.load(p)


def test_confirmed_rejected_for_field_photo_or_photo_source_across_spec_types():
    # Element spec with photo source and field_photo basis
    el_photo = _sample_spec()
    el_photo["elements"][0]["status"] = "confirmed"
    el_photo["elements"][0]["source"] = "S2"  # S2 is type: photo
    assert any("photo" in e for e in spec.check(el_photo))

    el_kind = _sample_spec()
    el_kind["basis_of_record"]["kind"] = "field_photo"
    assert any("field_photo" in e for e in spec.check(el_kind))

    # Detail spec with photo source
    det = _detail_spec()
    det["sources"].append({"id": "P1", "ref": "photo", "type": "photo"})
    det["elements"][0]["components"][0]["source"] = "P1"
    assert any("photo" in e for e in spec.check(det))

    # House spec openings and provenance parts with photo source
    house = _house_spec()
    house["sources"].append({"id": "P1", "ref": "photo", "type": "photo"})
    house["elements"][0]["openings"][0]["status"] = "confirmed"
    house["elements"][0]["openings"][0]["source"] = "P1"
    assert any("photo" in e for e in spec.check(house))

    house2 = _house_spec()
    house2["sources"].append({"id": "P1", "ref": "photo", "type": "photo"})
    house2["elements"][0]["provenance"] = {"walls": {"status": "confirmed", "source": "P1"}}
    assert any("photo" in e for e in spec.check(house2))

    # Room spec with confirmed group
    room = _room_spec()
    room["groups"]["living"]["status"] = "confirmed"
    room["groups"]["living"]["source"] = "P1"
    assert any("confirmed" in e or "photo" in e for e in spec.check(room))


def test_review_views_validation():
    empty_views = _sample_spec()
    empty_views["review"] = {"date": "2026-12-16", "by": "tester", "views": []}
    assert any("views" in e for e in spec.check(empty_views))

    bad_type = _sample_spec()
    bad_type["review"] = {"date": "2026-12-16", "by": "tester", "views": "iso"}
    assert any("views" in e for e in spec.check(bad_type))

    good = _sample_spec()
    good["review"] = {"date": "2026-12-16", "by": "tester", "views": ["iso"]}
    assert spec.check(good) == []


@pytest.mark.parametrize(
    ("check_entry", "msg"),
    [
        ({"count": 3}, "count"),
        ({"overall": [10, 20]}, "overall"),
        ({"overall": [10, "x", 20]}, "overall"),
        ({"overall": [None, None, None]}, "overall"),
        ({"extents_trade": "framing"}, "extents_trade"),
        ({"ridge": "main"}, "ridge"),
        ({"between": ["a", "x1", "b"]}, "between"),
        ({"between": ["a", "x1", "b", "x0"]}, "between"),
        ({"drawn": {"component": "a", "axis": "y", "drawn_in": 1.0}}, "drawn"),
        ({"gap": 10, "from": "a", "axis": "x"}, "gap"),
        ({"gap": 10, "from": "a", "to": "b", "axis": "w"}, "gap"),
    ],
)
def test_check_modifier_completeness(check_entry, msg):
    s = _sample_spec()
    s["checks"] = [check_entry]
    errs = spec.check(s)
    assert any(msg in e for e in errs), errs


def test_partial_null_overall_check_is_allowed():
    s = _sample_spec()
    s["checks"] = [{"overall": [97.5, None, None], "source": "S1"}]
    assert spec.check(s) == []


def test_qto_checks_validation():
    # Rejected on non-house spec
    s = _sample_spec()
    s["qto_checks"] = {"plan_area_sf": {"expect": 100}}
    assert any("house" in e for e in spec.check(s))

    # Unknown key and missing expect
    h_bad_key = _house_spec()
    h_bad_key["qto_checks"] = {"plan_area_sf": {"expect": 100}, "bogus": {}}
    assert any("unknown key" in e for e in spec.check(h_bad_key))

    h_no_exp = _house_spec()
    h_no_exp["qto_checks"] = {"plan_area_sf": {"tol": 5}}
    assert any("expect" in e for e in spec.check(h_no_exp))

    # Valid qto_checks satisfies checks requirement without checks list
    h_only_qto = _house_spec()
    h_only_qto.pop("checks", None)
    assert spec.check(h_only_qto) == []


def test_detail_validation_guards():
    d = _detail_spec()
    d["elements"][0]["path"]["length_in"] = 0
    assert any("length_in" in e for e in spec.check(d))

    d2 = _detail_spec()
    c0 = copy.deepcopy(d2["elements"][0]["components"][0])
    d2["elements"][0]["components"].append(c0)
    assert any("duplicate component id" in e for e in spec.check(d2))

    d3 = _detail_spec()
    d3["elements"][0]["components"][0]["rect"] = [5, 0, 5, 2]
    assert any("rect" in e for e in spec.check(d3))

    d4 = _detail_spec()
    d4["elements"][0]["components"][0]["repeat"] = {"width_in": 4, "spacing_in": 0}
    assert any("repeat" in e for e in spec.check(d4))


def test_room_validation_missing_keys_and_bad_refs():
    errs = spec.validate_room({})
    assert errs
    assert any("basis_of_record" in e for e in errs)
    assert any("room:" in e for e in errs)
    assert any("groups:" in e for e in errs)
    assert any("items:" in e for e in errs)
    assert any("checks:" in e for e in errs)

    bad_at = _room_spec()
    bad_at["items"][0]["at"] = [0, 0]
    assert any("'at'" in e for e in spec.check(bad_at))

    bad_grp = _room_spec()
    bad_grp["items"][0]["group"] = "missing_grp"
    assert any("unknown group" in e for e in spec.check(bad_grp))

    bad_chk = _room_spec()
    bad_chk["checks"].append({"kind": "gap", "a": "sofa", "b": "nope", "axis": "x", "expect": 10})
    assert any("unknown item" in e for e in spec.check(bad_chk))


def test_provisional_tolerance_and_scale_ref_validation():
    s = _detail_spec()
    s["elements"][0]["components"][0]["tolerance_in"] = 0.25
    s["elements"][0]["components"][0]["scale_ref"] = "2x10 depth (9.25 in)"
    assert spec.check(s) == []

    bad_tol = copy.deepcopy(s)
    bad_tol["elements"][0]["components"][0]["tolerance_in"] = 0
    assert any("tolerance_in" in e for e in spec.check(bad_tol))

    bad_bool = copy.deepcopy(s)
    bad_bool["elements"][0]["components"][0]["tolerance_in"] = True
    assert any("tolerance_in" in e for e in spec.check(bad_bool))

    bad_ref = copy.deepcopy(s)
    bad_ref["elements"][0]["components"][0]["scale_ref"] = "   "
    assert any("scale_ref" in e for e in spec.check(bad_ref))

    r = _room_spec()
    next(iter(r["groups"].values()))["tolerance_in"] = -1
    assert any("tolerance_in" in e for e in spec.check(r))


def test_qto_tolerance_pct_validation():
    s = spec.load(ROOT / "projects/qp-cottage-a/specs/qp-cottage-a.yaml")
    h = next(e for e in s["elements"] if e.get("type") == "house")
    h.setdefault("qto", {})["confirmed_tol_pct"] = 0.5
    h["qto"]["provisional_tol_pct"] = 4.0
    h["qto"]["assumed_tol_pct"] = 12.5
    assert spec.check(s) == []

    bad = copy.deepcopy(s)
    bh = next(e for e in bad["elements"] if e.get("type") == "house")
    bh["qto"]["provisional_tol_pct"] = 150
    assert any("provisional_tol_pct" in e for e in spec.check(bad))

