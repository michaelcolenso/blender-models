"""VDC scope quantities adopted into canonical state (owner decision, 2026-11-05).

Read by `state/build_from_artifacts.py`. Returns per-unit quantities for scope items the
canonical under-slab takeoff does not carry, summed from the retained VDC phase-4 element-level
takeoff backing joined to the element register's status in `state/vdc_scope/`.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCOPE_DIR = HERE / "vdc_scope"
BACKING_FILE = "Meydenbauer_VDC_Phase4_Takeoff_Backing.csv"
REGISTER_FILE = "Meydenbauer_VDC_Element_Register.csv.gz"
BACKING = f"deliverables/meydenbauer-b/vdc/{BACKING_FILE}"
REGISTER = "deliverables/meydenbauer-b/vdc/Meydenbauer_VDC_Element_Register.csv"
RAISED_FLOOR = "NEW_ABS_B103_4in_RAISED_FLOOR"

# (component_type, register status, unit of measure) -> canonical measure
ADOPTED = {
    ("FIXTURE", "REINSTALLED", "EA"): "fixtures_reinstalled",
    ("CASEWORK", "REINSTALLED", "EA"): "casework_reinstalled",
    ("FINISH", "REINSTALLED", "EA"): "finishes_reinstalled",
    ("CLEANOUT", "NEW", "EA"): "cleanouts_new",
    ("FIRESTOP", "NEW", "EA"): "firestops_new",
    ("FITTING", "NEW", "EA"): "fittings_new",
    ("FRAMING_MEMBER", "NEW", "EA"): "framing_members_new",
    ("PATCH_AREA", "NEW", "SF"): "patch_area_new",
    ("WALL_OPENING_AREA", "DEMOLITION", "SF"): "wall_opening_demolition",
    ("PROTECTION_AREA", "TEMPORARY", "SF"): "protection_area_temporary",
}


def scope_quantities():
    """[(unit 'B101', measure, value, uom)], evidence checksums {source_path: sha256}."""
    backing_bytes = (SCOPE_DIR / BACKING_FILE).read_bytes()
    register_bytes = gzip.decompress((SCOPE_DIR / REGISTER_FILE).read_bytes())
    register = {row["element_id"]: row for row in csv.DictReader(io.StringIO(register_bytes.decode()))}
    backing = csv.DictReader(io.StringIO(backing_bytes.decode()))
    totals: dict[tuple[str, str, str], float] = defaultdict(float)
    for row in backing:
        element = register.get(row["Element ID"])
        if element is None or RAISED_FLOOR in (element["name"], element["parent_route_name"]):
            continue  # no register entry (the phase-2 sleeve) or on the excluded route
        measure = ADOPTED.get((element["component_type"], element["status"], row["Qty Unit"]))
        if measure:
            totals[(element["unit"], measure, row["Qty Unit"])] += float(row["Qty"])
    rows = [(unit, measure, round(value, 4), uom) for (unit, measure, uom), value in sorted(totals.items())]
    evidence = {
        BACKING: hashlib.sha256(backing_bytes).hexdigest(),
        REGISTER: hashlib.sha256(register_bytes).hexdigest(),
    }
    return rows, evidence
