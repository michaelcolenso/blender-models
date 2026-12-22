"""Spec loading and provenance validation — no bpy, so it runs anywhere (bm check, CI planning)."""
from pathlib import Path

import yaml

FACE_ROT = {"+y": 0, "-x": 90, "-y": 180, "+x": -90}  # room items: facing direction -> yaw (deg)

STATUS_COLORS = {  # review renders: color by provenance, not by material
    "confirmed": (0.55, 0.72, 0.55, 1),
    "provisional": (0.95, 0.80, 0.25, 1),
    "assumed": (0.95, 0.45, 0.20, 1),
}
VALID_STATUS = set(STATUS_COLORS)

# What record a model reflects. Values avoid bare yes/no, which YAML 1.1 reads as booleans.
RECORD_KINDS = {"design_intent", "as_built", "field_photo", "field_survey", "mixed", "unknown"}
FIELD_VERIFIED = {"verified", "partial", "not_verified", "unknown"}
REVIEW_VERDICTS = {"pass", "fail", "n/a"}
ELEMENT_TYPES = {None, "detail", "house"}  # None = a plain box element
# House builder parts whose provenance a spec can set (`provenance.<part>`); default provisional from
# walls_source (walls, foundation) or roof.source (roof, gable panels, soffit).
HOUSE_PARTS = ("walls", "foundation", "roof")
# House takeoff citations (`qto.<key>`), so a workbook cites this spec's documents, not another project's.
QTO_KEYS = {
    "nominal_label", "nominal", "opening_basis", "wall_method",
    "corner_board_note", "roof_area_method", "plan_area_method",
    "confirmed_tol_pct", "provisional_tol_pct", "assumed_tol_pct",
}
QTO_CHECK_KEYS = {"plan_area_sf"}
# Checks build.verify() acts on, and the modifier keys they read. Anything else is a typo that would
# otherwise be skipped silently and let the spec pass with fewer checks.
CHECK_KINDS = {"count", "overall", "extents_trade", "ridge", "between", "drawn", "gap"}
CHECK_MODIFIERS = {"element", "expect", "tol", "label", "source", "from", "to", "axis", "min", "warn_tol", "note"}
ROOM_CHECK_KINDS = {"room_extents", "gap", "hall_width", "size_match", "no_overlap"}


class UniqueKeyLoader(yaml.SafeLoader):
    """YAML SafeLoader that rejects duplicate keys within any mapping."""


def _construct_mapping_no_dups(loader, node, deep=False):
    seen = set()
    for key_node, _value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            key_key = key
            hash(key_key)
        except TypeError:
            key_key = repr(key)
        if key_key in seen:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        seen.add(key_key)
    return loader.construct_mapping(node, deep=deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping_no_dups)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _triple(v):
    return isinstance(v, (list, tuple)) and len(v) == 3 and all(_num(x) for x in v)


def _quad(v):
    return isinstance(v, (list, tuple)) and len(v) == 4 and all(_num(x) for x in v)


def _check_not_photo(label, status, source_id, basis_kind, src_types, errors):
    if status != "confirmed":
        return
    if basis_kind == "field_photo":
        fail(f"{label}: status 'confirmed' is not allowed when basis_of_record.kind is 'field_photo'", errors)
    elif src_types.get(source_id) == "photo":
        fail(f"{label}: status 'confirmed' cannot rely on photo source '{source_id}'", errors)


def _check_provisional_meta(label, obj, errors):
    """Validate machine-readable provisional tolerance / calibration reference when present."""
    if not isinstance(obj, dict):
        return
    if "tolerance_in" in obj:
        tol = obj["tolerance_in"]
        if not _num(tol) or tol <= 0:
            fail(f"{label}: tolerance_in must be a number > 0", errors)
    if "scale_ref" in obj:
        ref = obj["scale_ref"]
        if not isinstance(ref, str) or not ref.strip():
            fail(f"{label}: scale_ref must be a non-empty string", errors)


def _collect_sources(spec, errors):
    sources = spec.get("sources")
    if sources is None:
        return [], set(), {}
    if not isinstance(sources, list):
        fail("sources: must be a list", errors)
        return [], set(), {}
    src_list = []
    src_types = {}
    for i, s in enumerate(sources):
        if not isinstance(s, dict) or not s.get("id"):
            fail(f"sources[{i}]: needs 'id'", errors)
            continue
        sid = s["id"]
        src_list.append(sid)
        src_types[sid] = s.get("type")
    for dup in sorted({s for s in src_list if src_list.count(s) > 1}, key=str):
        fail(f"sources: duplicate id '{dup}'", errors)
    return src_list, set(src_list), src_types


def validate_checks(spec, errors):
    """Every element spec needs at least one document-driven check, and every check must be one verify() runs."""
    checks = spec.get("checks") or []
    if not isinstance(checks, list):
        fail("checks: must be a list", errors)
        return
    qto_checks = spec.get("qto_checks")
    has_house = any(isinstance(e, dict) and e.get("type") == "house" for e in (spec.get("elements") or []))
    valid_qto_checks = False
    if qto_checks is not None:
        if not isinstance(qto_checks, dict) or not qto_checks:
            fail("qto_checks: must be a non-empty mapping", errors)
        else:
            unknown_q = sorted(set(qto_checks) - QTO_CHECK_KEYS)
            if unknown_q:
                fail(f"qto_checks: unknown key(s) {unknown_q}", errors)
            elif not has_house:
                fail("qto_checks: only valid on a spec with a 'house' element", errors)
            else:
                pa = qto_checks.get("plan_area_sf")
                if not isinstance(pa, dict) or not _num(pa.get("expect")):
                    fail("qto_checks.plan_area_sf: requires numeric 'expect'", errors)
                else:
                    valid_qto_checks = True
    if not checks and not valid_qto_checks:
        fail("checks: required; a spec with no document-driven check verifies only that the builder "
             "reproduced the spec", errors)
    for i, c in enumerate(checks):
        if not isinstance(c, dict) or not CHECK_KINDS & set(c):
            fail(f"checks[{i}]: needs one of {sorted(CHECK_KINDS)}", errors)
            continue
        unknown = set(c) - CHECK_KINDS - CHECK_MODIFIERS
        if unknown:
            fail(f"checks[{i}]: unknown key(s) {sorted(unknown)}", errors)
        if "count" in c and not c.get("element"):
            fail(f"checks[{i}]: count check requires 'element'", errors)
        if "overall" in c:
            ov = c.get("overall")
            if not (isinstance(ov, (list, tuple)) and len(ov) == 3 and all(v is None or _num(v) for v in ov) and any(_num(v) for v in ov)):
                fail(f"checks[{i}]: overall check requires [x, y, z] list (numbers or null)", errors)
        if "extents_trade" in c and "expect" not in c:
            fail(f"checks[{i}]: extents_trade check requires 'expect'", errors)
        if "ridge" in c and "expect" not in c:
            fail(f"checks[{i}]: ridge check requires 'expect'", errors)
        if "between" in c:
            b = c["between"]
            if not (isinstance(b, (list, tuple)) and len(b) == 4):
                fail(f"checks[{i}]: between requires [comp_a, face_a, comp_b, face_b]", errors)
            if "expect" not in c and "min" not in c:
                fail(f"checks[{i}]: between check requires 'expect' or 'min'", errors)
        if "drawn" in c:
            d = c["drawn"]
            if not isinstance(d, dict) or not d.get("component") or d.get("axis") not in ("x", "z") or not _num(d.get("drawn_in")):
                fail(f"checks[{i}]: drawn check requires {{component, axis: x|z, drawn_in}}", errors)
        if "gap" in c and (not c.get("from") or not c.get("to") or c.get("axis") not in ("x", "y", "z")):
            fail(f"checks[{i}]: gap check requires 'from', 'to', and 'axis' in x|y|z", errors)


def fail(msg, errors):
    errors.append(msg)


def validate_record(spec, src_ids, errors):
    """basis_of_record is required: a model reflects a record, not the building. The optional
    assumptions, conflicts and review blocks must be well-formed when present."""
    b = spec.get("basis_of_record")
    if not isinstance(b, dict):
        fail("basis_of_record: required; state what record this model reflects "
             "(documents, kind, field_verified)", errors)
    else:
        docs = b.get("documents")
        if not isinstance(docs, str) or not docs.strip():  # YAML `documents:` with no value loads as None
            fail("basis_of_record.documents: required (the drawings/photos the model is built from)", errors)
        if b.get("kind") not in RECORD_KINDS:
            fail(f"basis_of_record.kind must be one of {sorted(RECORD_KINDS)}", errors)
        if b.get("field_verified") not in FIELD_VERIFIED:
            fail(f"basis_of_record.field_verified must be one of {sorted(FIELD_VERIFIED)}", errors)
    for i, a in enumerate(spec.get("assumptions") or []):  # assumed parameters not tied to one element
        if not isinstance(a, dict) or not a.get("id") or not a.get("basis"):
            fail(f"assumptions[{i}]: needs 'id' and 'basis'", errors)
    for i, c in enumerate(spec.get("conflicts") or []):
        if not isinstance(c, dict) or not c.get("topic") or not c.get("note"):
            fail(f"conflicts[{i}]: needs 'topic' and 'note'", errors)
        elif c.get("modeled_per") not in src_ids:
            fail(f"conflicts[{i}]: modeled_per must be a source id from 'sources' (the governing document)", errors)
    r = spec.get("review")
    if r is not None:
        views = r.get("views") if isinstance(r, dict) else None
        if not isinstance(r, dict) or not r.get("date") or not r.get("by") or not isinstance(views, list) or not views:
            fail("review: needs 'date', 'by' and a non-empty 'views' list "
                 "(omit the block until the visual review has actually been done)", errors)
        else:
            for i, o in enumerate(r.get("overlays") or []):
                if not isinstance(o, dict) or not o.get("view") or o.get("verdict") not in REVIEW_VERDICTS:
                    fail(f"review.overlays[{i}]: needs 'view' and a verdict in {sorted(REVIEW_VERDICTS)}", errors)


def validate(spec):
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a YAML mapping"]
    _src_list, src_ids, src_types = _collect_sources(spec, errors)
    validate_record(spec, src_ids, errors)
    basis_kind = (spec.get("basis_of_record") or {}).get("kind") if isinstance(spec.get("basis_of_record"), dict) else None
    validate_checks(spec, errors)
    for key, rgb in (spec.get("palette") or {}).items():
        if not _triple(rgb) or not all(0 <= c <= 1 for c in rgb):
            fail(f"palette.{key}: must be [r, g, b] linear values in 0..1", errors)
    if not spec.get("elements"):
        fail("elements: required and non-empty", errors)
    seen = set()
    for e in spec.get("elements") or []:
        if not isinstance(e, dict):
            fail("elements: each element must be a mapping", errors)
            continue
        eid = e.get("id", "?")
        if e.get("type") not in ELEMENT_TYPES:
            fail(f"{eid}: unknown type '{e.get('type')}' (use 'detail', 'house', or omit for a box element)", errors)
            continue
        if eid in seen:
            fail(f"{eid}: duplicate id", errors)
        seen.add(eid)
        if e.get("type") == "detail":
            path = e.get("path")
            if not isinstance(path, dict) or not _num(path.get("length_in")) or path.get("length_in", 0) <= 0:
                fail(f"{eid}: detail path requires length_in > 0", errors)
            comp_seen = set()
            for c in e.get("components", []):
                cid = c.get("id", "?")
                if cid in comp_seen:
                    fail(f"{eid}/{cid}: duplicate component id", errors)
                comp_seen.add(cid)
                if c.get("status") not in VALID_STATUS:
                    fail(f"{eid}/{cid}: status must be one of {sorted(VALID_STATUS)}", errors)
                if c.get("status") in ("confirmed", "provisional") and c.get("source") not in src_ids:
                    fail(f"{eid}/{cid}: needs a source id from 'sources'", errors)
                if c.get("status") == "assumed" and not c.get("basis"):
                    fail(f"{eid}/{cid}: assumed component needs a 'basis'", errors)
                _check_not_photo(f"{eid}/{cid}", c.get("status"), c.get("source"), basis_kind, src_types, errors)
                _check_provisional_meta(f"{eid}/{cid}", c, errors)
                if "rect" not in c and "polygon" not in c:
                    fail(f"{eid}/{cid}: needs rect or polygon", errors)
                if "rect" in c:
                    r = c["rect"]
                    if not _quad(r) or r[2] <= r[0] or r[3] <= r[1]:
                        fail(f"{eid}/{cid}: rect must be [x0, z0, x1, z1] with x1 > x0 and z1 > z0", errors)
                if "repeat" in c:
                    rep = c["repeat"]
                    if not isinstance(rep, dict) or not _num(rep.get("width_in")) or rep.get("width_in", 0) <= 0 or not _num(rep.get("spacing_in")) or rep.get("spacing_in", 0) <= 0:
                        fail(f"{eid}/{cid}: repeat requires width_in > 0 and spacing_in > 0", errors)
            continue
        if e.get("type") == "house":
            for k in ("takeoff", "walls_source", "plate_height_in", "roof", "openings"):
                if k not in e:
                    fail(f"{eid}: missing '{k}'", errors)
            for o in e.get("openings", []):
                ost = o.get("status", "provisional")
                osrc = o.get("source", e.get("walls_source"))
                if ost not in VALID_STATUS:
                    fail(f"{eid}/{o.get('id')}: status must be one of {sorted(VALID_STATUS)}", errors)
                if ost in ("confirmed", "provisional") and osrc not in src_ids:
                    fail(f"{eid}/{o.get('id')}: source not in 'sources'", errors)
                if ost == "assumed" and not o.get("basis"):
                    fail(f"{eid}/{o.get('id')}: assumed opening needs 'basis'", errors)
                _check_not_photo(f"{eid}/{o.get('id')}", ost, osrc, basis_kind, src_types, errors)
                _check_provisional_meta(f"{eid}/{o.get('id')}", o, errors)
            for k in ("walls_source",):
                if e.get(k) not in src_ids:
                    fail(f"{eid}: {k} must reference a source id", errors)
            if e.get("roof", {}).get("source") not in src_ids:
                fail(f"{eid}: roof.source must reference a source id", errors)
            prov = e.get("provenance") or {}
            for part, p in prov.items() if isinstance(prov, dict) else []:
                if part not in HOUSE_PARTS:
                    fail(f"{eid}: provenance.{part}: unknown part (use {', '.join(HOUSE_PARTS)})", errors)
                    continue
                st = (p or {}).get("status")
                if st not in VALID_STATUS:
                    fail(f"{eid}: provenance.{part}.status must be one of {sorted(VALID_STATUS)}", errors)
                elif st == "assumed" and not p.get("basis"):
                    fail(f"{eid}: provenance.{part} is assumed and needs a 'basis'", errors)
                elif (st == "confirmed" or (st != "assumed" and "source" in p)) and p.get("source") not in src_ids:
                    fail(f"{eid}: provenance.{part}.source must reference a source id", errors)
                default_src = e.get("roof", {}).get("source") if part == "roof" else e.get("walls_source")
                _check_not_photo(
                    f"{eid}: provenance.{part}", st, (p or {}).get("source", default_src), basis_kind, src_types, errors
                )
                _check_provisional_meta(f"{eid}: provenance.{part}", p, errors)
            if not isinstance(prov, dict):
                fail(f"{eid}: provenance must map parts ({', '.join(HOUSE_PARTS)}) to a status", errors)
            q = e.get("qto") or {}
            if not isinstance(q, dict):
                fail(f"{eid}: qto must be a mapping of takeoff citations", errors)
            else:
                for k in sorted(set(q) - QTO_KEYS):
                    fail(f"{eid}: qto.{k}: unknown key (use {', '.join(sorted(QTO_KEYS))})", errors)
                if "nominal" in q and not isinstance(q["nominal"], dict):
                    fail(f"{eid}: qto.nominal must map opening mark to a schedule description (dict)", errors)
                for tk in ("confirmed_tol_pct", "provisional_tol_pct", "assumed_tol_pct"):
                    if tk in q and (not _num(q[tk]) or not (0 <= q[tk] <= 100)):
                        fail(f"{eid}: qto.{tk} must be a number in 0..100", errors)
            continue
        for k in ("size", "at", "status", "trade"):
            if k not in e:
                fail(f"{eid}: missing '{k}'", errors)
        if e.get("status") not in VALID_STATUS:
            fail(f"{eid}: status must be one of {sorted(VALID_STATUS)}", errors)
        if e.get("status") in ("confirmed", "provisional") and e.get("source") not in src_ids:
            fail(f"{eid}: status '{e.get('status')}' requires a source id from 'sources'", errors)
        if e.get("status") == "assumed" and not e.get("basis"):
            fail(f"{eid}: assumed elements need a 'basis' explaining the assumption", errors)
        _check_not_photo(eid, e.get("status"), e.get("source"), basis_kind, src_types, errors)
        _check_provisional_meta(eid, e, errors)
        for k in ("size", "at"):
            if k in e and not _triple(e[k]):
                fail(f"{eid}: '{k}' must be three numbers [x, y, z] in inches", errors)
        if _triple(e.get("size")) and any(v <= 0 for v in e["size"]):
            fail(f"{eid}: size values must be > 0", errors)
    return errors


def validate_room(spec):
    errs = []
    if not isinstance(spec, dict):
        return ["spec must be a YAML mapping"]
    _src_list, src, src_types = _collect_sources(spec, errs)
    validate_record(spec, src, errs)
    basis_kind = (spec.get("basis_of_record") or {}).get("kind") if isinstance(spec.get("basis_of_record"), dict) else None
    room = spec.get("room")
    if not isinstance(room, dict):
        errs.append("room: required mapping")
    else:
        for dim in ("width_in", "depth_in", "ceiling_in", "wall_t_in"):
            val = room.get(dim)
            if not _num(val) or val <= 0:
                errs.append(f"room: {dim} must be > 0")
    groups = spec.get("groups")
    if not isinstance(groups, dict):
        errs.append("groups: required mapping")
        groups = {}
    for gid, g in groups.items():
        if not isinstance(g, dict):
            errs.append(f"group {gid}: must be a mapping")
            continue
        if g.get("status") not in STATUS_COLORS:
            errs.append(f"group {gid}: bad status")
        if g.get("status") in ("confirmed", "provisional") and g.get("source") not in src:
            errs.append(f"group {gid}: needs source id")
        if g.get("status") == "assumed" and not g.get("basis"):
            errs.append(f"group {gid}: assumed needs basis")
        if "trade" not in g:
            errs.append(f"group {gid}: missing trade")
        _check_not_photo(f"group {gid}", g.get("status"), g.get("source"), basis_kind, src_types, errs)
        _check_provisional_meta(f"group {gid}", g, errs)
    items = spec.get("items")
    if not isinstance(items, list) or not items:
        errs.append("items: required non-empty list")
        items = []
    ids = set()
    for i, it in enumerate(items):
        if not isinstance(it, dict) or not it.get("id"):
            errs.append(f"items[{i}]: needs 'id'")
            continue
        iid = it["id"]
        if iid in ids:
            errs.append(f"{iid}: duplicate")
        ids.add(iid)
        if it.get("group") not in groups:
            errs.append(f"{iid}: unknown group {it.get('group')}")
        if it.get("faces") not in FACE_ROT:
            errs.append(f"{iid}: faces must be one of {list(FACE_ROT)}")
        if not _triple(it.get("at")):
            errs.append(f"{iid}: 'at' must be three numbers [x, y, z] in inches")
        if not _triple(it.get("size")) or any(v <= 0 for v in it["size"]):
            errs.append(f"{iid}: size must be three numbers > 0")
    checks = spec.get("checks")
    if not isinstance(checks, list) or not checks:
        errs.append("checks: required non-empty list")
        checks = []
    for i, c in enumerate(checks):
        if not isinstance(c, dict) or c.get("kind") not in ROOM_CHECK_KINDS:
            errs.append(f"checks[{i}]: kind must be one of {sorted(ROOM_CHECK_KINDS)}")
            continue
        k = c["kind"]
        if k == "gap":
            for end in ("a", "b"):
                if c.get(end) not in ids:
                    errs.append(f"checks[{i}]: unknown item '{c.get(end)}'")
            if c.get("axis") not in ("x", "y"):
                errs.append(f"checks[{i}]: gap axis must be 'x' or 'y'")
            if not _num(c.get("expect")):
                errs.append(f"checks[{i}]: gap requires numeric 'expect'")
        elif k == "no_overlap":
            chk_items = c.get("items")
            if not isinstance(chk_items, list) or not chk_items:
                errs.append(f"checks[{i}]: no_overlap requires non-empty 'items' list")
            else:
                for iid in chk_items:
                    if iid not in ids:
                        errs.append(f"checks[{i}]: unknown item '{iid}'")
        elif k == "room_extents":
            if not _triple(c.get("expect")):
                errs.append(f"checks[{i}]: room_extents requires [width, depth, ceiling] expect")
        elif k == "hall_width" and not _num(c.get("expect")):
            errs.append(f"checks[{i}]: hall_width requires numeric 'expect'")
    return errs


def load_yaml_text(text):
    return yaml.load(text, Loader=UniqueKeyLoader)


def load(path):
    return load_yaml_text(Path(path).read_text())


def kind(spec):
    """Model type of a spec: room (photo-derived interior) or the element types it builds."""
    if "items" in spec:
        return "room"
    types = sorted({e.get("type") or "element" for e in spec.get("elements", [])})
    return "+".join(types) or "empty"


def check(spec):
    """Provenance and structure errors for any spec type (empty list = valid)."""
    if not isinstance(spec, dict):
        return ["spec must be a YAML mapping"]
    return validate_room(spec) if "items" in spec else validate(spec)
