"""Proof stills for the showcase Truth movement and the Ink draw-on, headless, Blender 5.3 (env/).

  uv run --project projects/highland/products/showcase/env --frozen python projects/highland/products/showcase/proto.py [out_dir]

1 Ink:   Grease Pencil v3 strokes trace the plan outlines and draw on (Build modifier).
6 Truth: one camera, four looks: shaded, Freestyle line drawing, clay, provenance colours.
"""
import sys
from pathlib import Path

from common import ROOT, STATUS, building_bounds, camera, flat, ink, open_generalized, render
from mathutils import Vector

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT/'build/highland/showcase/proof'
OUT.mkdir(parents=True, exist_ok=True)


def main():
    scene = open_generalized()
    lo, hi = building_bounds(scene); c = (lo+hi)/2; size = (hi-lo).length
    print('BUILDING', tuple(round(x, 1) for x in lo), tuple(round(x, 1) for x in hi), flush=True)

    # --- 6 Truth: four looks through one camera --------------------------------------------
    camera(scene, Vector((hi.x+size*.55, lo.y-size*.45, lo.z+size*.18)), Vector((c.x, c.y, lo.z+size*.18)), lens=28, shift_y=.12)
    render(scene, OUT/'6a-shaded.png')
    originals = {o: [s.material for s in o.material_slots] for o in scene.objects if o.type == 'MESH'}
    clay = flat('Clay', (.62, .6, .57))
    for o in originals:
        for s in o.material_slots:
            s.material = clay
    render(scene, OUT/'6c-clay.png')
    scene.render.use_freestyle = True
    ls = scene.view_layers[0].freestyle_settings.linesets[0]
    ls.linestyle.color = (.05, .05, .06); ls.linestyle.thickness = 1.4
    paper = flat('Paper', (.92, .9, .86))
    for o in originals:
        for s in o.material_slots:
            s.material = paper
    render(scene, OUT/'6b-line.png')
    scene.render.use_freestyle = False
    mats = {k: flat('Status '+k, v) for k, v in STATUS.items()}
    for o in originals:
        # Element status only, as the exterior builder's provenance pass does: a confirmed datum or a
        # provisional position does not make the element's geometry documented.
        st = o.get('status', 'assumed')
        for s in o.material_slots:
            s.material = mats.get(st, mats['assumed'])
    render(scene, OUT/'6d-provenance.png')

    # --- 1 Ink: Grease Pencil draw-on, rendered through Cycles ---------------------------------
    for o in originals:
        o.hide_render = True
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0
    _, _, n = ink(scene)
    print('INK strokes', n, flush=True)
    camera(scene, Vector((c.x+size*.35, lo.y-size*.55, lo.z+size*.75)), c, lens=35, shift_y=0, level=False)
    for f in (20, 60):
        scene.frame_set(f); render(scene, OUT/f'1-ink-f{f:03d}.png')


main()
