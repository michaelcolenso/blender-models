"""Build the viewer's model.json: the exterior shell, the three interior floors and the furniture in one .glb.

  uv run bm run tacoma-3505-e-g/viewer model        (needs bpy)

Builds the five specs with `bmodels.build --no-render` into build/tacoma-3505-e-g/viewer/specs/, loads their meshes
into one scene, tags each mesh with its level (shell, L0, L1, L2; furniture takes the floor it stands on) and exports
a .glb with the spec metadata as extras (spec_id, status, trade, basis, source). The page fetches it as base64 in
model.json because the claude.ai artifact host serves .json but not .glb.
"""
import base64
import json
import subprocess
import sys

from bmodels.blender_util import assemble_specs_to_glb
from bmodels.paths import ROOT
from bmodels.util import IN

SITE = "tacoma-3505-e-g"
SPECS = {"shell": f"{SITE}-existing", "L0": f"{SITE}-interior-lower", "L1": f"{SITE}-interior-main",
         "L2": f"{SITE}-interior-upper", "furn": f"{SITE}-furniture"}
OUT = ROOT / "build" / SITE / "viewer"
DEST = ROOT / "projects" / SITE / "deliverables" / "viewer" / "model.json"


def level_of_furniture(zmin_in):
    """Floor tops are -102 (lower), 0 (main) and 105 in (upper); a piece belongs to the floor it stands on."""
    return "L0" if zmin_in < -12 else ("L1" if zmin_in < 93 else "L2")


def main():
    specs = OUT / "specs"
    for name in SPECS.values():
        spec = ROOT / "projects" / SITE / "specs" / f"{name}.yaml"
        subprocess.run([sys.executable, "-m", "bmodels.build", str(spec), "--out", str(specs), "--no-render"],
                       check=True, cwd=ROOT, stdout=subprocess.DEVNULL)

    def tag_level(key, obj):
        if key == "furn":  # matrix_world is not evaluated yet: use the location and the mesh itself
            obj["level"] = level_of_furniture((obj.location.z + min(v.co.z for v in obj.data.vertices)) / IN)
        else:
            obj["level"] = key

    spec_blends = {key: specs / name / f"{name}.blend" for key, name in SPECS.items()}
    n, data = assemble_specs_to_glb(spec_blends, OUT / "model.glb", tag_fn=tag_level)
    DEST.write_text(json.dumps({"format": "glb-base64", "bytes": len(data), "glb": base64.b64encode(data).decode()}))
    print(f"{n} meshes, {len(data)} B glb -> {DEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
