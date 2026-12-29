"""Render the built model from the solved P319 camera and draw its edges over the photo.
Usage: uv run python projects/field-deck-bay/takeoff/photo_match.py   (after bm build; needs sources/photos/319.jpg)"""
import json
import math

import bpy
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw

from bmodels import record, spec
from bmodels.paths import ROOT

SITE = ROOT / "projects/field-deck-bay"
OUT = ROOT / "build/field-deck-bay/field-deck-bay-existing"
IN = 0.0254
W, H = 1680, 2209
f, cx, cy, cz, yaw, pit, rol = json.loads((SITE / "takeoff/fit_cameras.json").read_text())["cam"]
rot_y = Matrix(((math.cos(yaw), -math.sin(yaw), 0), (math.sin(yaw), math.cos(yaw), 0), (0, 0, 1)))
rot_p = Matrix(((1, 0, 0), (0, math.cos(pit), math.sin(pit)), (0, -math.sin(pit), math.cos(pit))))
rot_r = Matrix(((math.cos(rol), 0, math.sin(rol)), (0, 1, 0), (-math.sin(rol), 0, math.cos(rol))))
M = rot_r @ rot_p @ rot_y            # rows: right, forward, up
C = Vector((cx, cy, cz)) * 10        # inches


def px(p):
    r, d, u = M @ (p - C)
    return W / 2 + f * 1000 * r / d, H / 2 - f * 1000 * u / d


bpy.ops.wm.open_mainfile(filepath=str(OUT / "field-deck-bay-existing.blend"))
sc = bpy.context.scene
photo = Image.open(SITE / "sources/photos/319.jpg").convert("RGB")
d = ImageDraw.Draw(photo)
COLORS = {"guards": (255, 230, 0), "framing": (0, 255, 255), "openings": (255, 80, 255), "decks": None,
          "drainage": (90, 255, 90), "roof": (255, 140, 0), "cladding": (255, 90, 60), "site": (255, 255, 255)}
for o in sc.objects:
    col = COLORS.get(o.get("trade"))
    if o.type != "MESH" or not col or str(o.get("spec_id", "")).startswith("shingles"):
        continue
    for e in o.data.edges:
        a, b = (px(o.matrix_world @ o.data.vertices[i].co / IN) for i in e.vertices)
        d.line((*a, *b), fill=col, width=2)
photo.save(OUT / "photo319_overlay.jpg", quality=88)

cd = bpy.data.cameras.new("P319")
cd.sensor_fit, cd.sensor_width, cd.lens, cd.clip_end = "HORIZONTAL", 36, f * 1000 / W * 36, 500
cam = bpy.data.objects.new("P319", cd)
right, fwd, up = M[0], M[1], M[2]
cam.matrix_world = Matrix.Translation(C * IN) @ Matrix((right, up, -fwd)).transposed().to_4x4()
sc.collection.objects.link(cam)
sc.camera = cam
for o in [o for o in sc.objects if o.type == "LIGHT"]:
    bpy.data.objects.remove(o)
sun = bpy.data.objects.new("sky_sun", bpy.data.lights.new("sky_sun", "SUN"))
sun.data.energy, sun.data.angle = 1.5, 0.6
sun.rotation_euler = (math.radians(45), 0, math.radians(-20))
sc.collection.objects.link(sun)
sc.world = bpy.data.worlds.new("overcast")
bg = sc.world.node_tree.nodes["Background"].inputs
bg[0].default_value, bg[1].default_value = (0.8, 0.83, 0.88, 1), 1.6
sc.render.engine, sc.cycles.device, sc.cycles.samples, sc.cycles.use_denoising = "CYCLES", "CPU", 48, True
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 60
sc.render.filepath = str(OUT / "photo319_match.png")
bpy.ops.render.render(write_still=True)

model = spec.load(SITE / "specs/field-deck-bay-existing.yaml")
counts = {}
for o in sc.objects:
    if o.get("status"):
        counts[o["status"]] = counts.get(o["status"], 0) + 1
record.stamp_render(OUT / "photo319_overlay.jpg", model, counts, "review")
record.stamp_render(OUT / "photo319_match.png", model, counts, "realistic")
