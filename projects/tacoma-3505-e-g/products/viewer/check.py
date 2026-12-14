"""Check the committed viewer against the committed specs (CPU only, no bpy).

  uv run bm run tacoma-3505-e-g/viewer check

1. Every box element of the five specs (exterior trim, interior lower/main/upper, furniture; arrays expanded) is a
   mesh in deliverables/viewer/model.json with the same spec_id, status, trade and level, and the same position and
   size within 0.01 in. The only other meshes are the house shell's (spec_id 'house', level 'shell').
2. The page still says the walkthrough is illustrative and not a contract document, keeps its tour block, and loads
   model.json.

On failure after a spec change: uv run bm run tacoma-3505-e-g/viewer model (needs bpy), then commit model.json.
"""
import base64
import json
import struct
import sys

import yaml

from bmodels.paths import ROOT

SITE = "tacoma-3505-e-g"
HERE = ROOT / "projects" / SITE
VIEWER = HERE / "deliverables" / "viewer"
LEVEL_SPECS = {"shell": "existing", "L0": "interior-lower", "L1": "interior-main", "L2": "interior-upper", None: "furniture"}
IN = 0.0254
TOL = 0.01  # in


def furniture_level(zmin):  # same rule as model.py: floor tops at -102, 0 and 105 in
    return "L0" if zmin < -12 else ("L1" if zmin < 93 else "L2")


def expected():
    """name -> (spec_id, status, trade, level, lo, hi) in model inches, x right, y toward the rear, z up."""
    out = {}
    for level, stem in LEVEL_SPECS.items():
        spec = yaml.safe_load((HERE / "specs" / f"{SITE}-{stem}.yaml").read_text())
        for e in spec["elements"]:
            if e.get("type") == "house":  # built by house.py: its meshes are checked by spec_id below
                continue
            arr = e.get("array") or {"count": 1, "step": [0, 0, 0]}
            for i in range(arr["count"]):
                lo = [a + i * s for a, s in zip(e["at"], arr["step"])]
                hi = [a + s for a, s in zip(lo, e["size"])]
                name = e["id"] if arr["count"] == 1 else f"{e['id']}.{i + 1:02d}"
                out[name] = (e["id"], e["status"], e["trade"], level or furniture_level(lo[2]), lo, hi)
    return out


def model_boxes():
    """Mesh nodes of the .glb in model.json: name -> (extras, lo, hi) in model inches (glTF is y-up metres)."""
    d = json.loads((VIEWER / "model.json").read_text())
    glb = base64.b64decode(d["glb"])
    if glb[:4] != b"glTF" or len(glb) != d["bytes"]:
        sys.exit("model.json does not hold a whole .glb")
    n = struct.unpack("<I", glb[12:16])[0]
    g = json.loads(glb[20:20 + n])
    out = {}
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        if any(k in node for k in ("rotation", "scale", "matrix")):
            sys.exit(f"{node['name']}: transformed node, this check expects translation only")
        acc = g["accessors"][g["meshes"][node["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
        t = node.get("translation", [0, 0, 0])
        lo3 = [t[i] + acc["min"][i] for i in range(3)]
        hi3 = [t[i] + acc["max"][i] for i in range(3)]
        # glTF (x, y, z) = Blender (x, z, -y)
        lo = [lo3[0] / IN, -hi3[2] / IN, lo3[1] / IN]
        hi = [hi3[0] / IN, -lo3[2] / IN, hi3[1] / IN]
        out[node["name"]] = (node.get("extras", {}), lo, hi)
    return out


def main():
    errors = []
    exp, got = expected(), model_boxes()
    for name, (sid, status, trade, level, lo, hi) in exp.items():
        if name not in got:
            errors.append(f"{name}: in the spec, missing from model.json")
            continue
        x, glo, ghi = got[name]
        want = {"spec_id": sid, "status": status, "trade": trade, "level": level}
        have = {k: x.get(k) for k in want}
        if have != want:
            errors.append(f"{name}: model.json has {have}, spec says {want}")
        off = max(abs(a - b) for a, b in zip(lo + hi, glo + ghi))
        if off > TOL:
            errors.append(f"{name}: position/size differs from the spec by {off:.3f} in")
    shell = 0
    for name, (x, _, _) in got.items():
        if name in exp:
            continue
        if x.get("spec_id") == "house" and x.get("level") == "shell":
            shell += 1
        else:
            errors.append(f"{name}: in model.json but in no spec ({x.get('spec_id')}, {x.get('level')})")
    if not shell:
        errors.append("model.json has no exterior shell meshes (spec_id 'house')")

    page = (VIEWER / "index.html").read_text()
    for must in ("not a contract document", "/*TOUR-BEGIN*/", "/*TOUR-END*/", "fetch('model.json')"):
        if must not in page:
            errors.append(f"index.html: missing {must!r}")

    for e in errors:
        print("FAIL", e)
    print(f"{len(exp)} spec boxes, {shell} shell meshes, {len(got)} meshes in model.json: "
          + ("FAILED" if errors else "ok"))
    if errors:
        print("If a spec changed: uv run bm run tacoma-3505-e-g/viewer model (needs bpy), then commit model.json.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
