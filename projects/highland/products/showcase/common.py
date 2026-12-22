"""Shared helpers for the showcase scripts (Blender 5.3, env/). Imported from this folder only."""
import math
import time
from pathlib import Path

import bpy
from mathutils import Vector


def repo_root():
    """bmodels.paths.ROOT can't be imported here (the root project is Python 3.11, this env 3.13), so find
    the repository by its markers instead of counting parents."""
    for p in Path(__file__).resolve().parents:
        if (p/'uv.lock').is_file() and (p/'src/bmodels/paths.py').is_file():
            return p
    raise SystemExit('repository root not found above '+__file__)


ROOT = repo_root()
SOURCE = ROOT/'projects/highland/deliverables/exterior/Highland-exterior.blend'
STATUS = {'confirmed': (.12, .72, .28), 'provisional': (.95, .64, .05), 'assumed': (1, .24, .035)}
BUILDING = ('Envelope', 'Roof', 'Glazing', 'Balconies')


def open_generalized():
    """The exterior study with nothing identifying on screen: captions (address, sheet names) removed,
    and every camera but the ones the showcase makes."""
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    scene = bpy.context.scene
    for o in list(scene.objects):
        if o.type in ('FONT', 'CAMERA') or o.name.startswith('caption'):
            bpy.data.objects.remove(o, do_unlink=True)
    return scene


def building_bounds(scene):
    keep = [o for o in scene.objects if o.type == 'MESH' and o.users_collection[0].name in BUILDING]
    pts = [o.matrix_world@Vector(c) for o in keep for c in o.bound_box]
    lo = Vector(tuple(min(p[i] for p in pts) for i in range(3))); hi = Vector(tuple(max(p[i] for p in pts) for i in range(3)))
    return lo, hi


def aim(cam, pos, look, level=True):
    """Place a camera at pos looking at look; level keeps verticals vertical (pitch 0)."""
    d = look-pos
    pitch = 0 if level else math.atan2(d.z, math.hypot(d.x, d.y))
    cam.location = pos; cam.rotation_euler = (math.pi/2+pitch, 0, math.atan2(d.y, d.x)-math.pi/2)


def camera(scene, pos, look, lens=28, shift_y=.1, level=True, name='Showcase camera'):
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name+' lens'))
    scene.collection.objects.link(cam)
    cam.data.lens = lens; cam.data.shift_y = shift_y; cam.data.clip_end = 2000
    aim(cam, pos, look, level)
    scene.camera = cam
    bpy.context.view_layer.update()
    return cam


def settings(scene, w=960, h=540, samples=16):
    scene.render.engine = 'CYCLES'; scene.cycles.device = 'CPU'; scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = w, h, 100


def render(scene, path, **kw):
    settings(scene, **kw)
    scene.render.filepath = str(path)
    t = time.time(); bpy.ops.render.render(write_still=True)
    print(f'PROOF {Path(path).stem} {time.time()-t:.1f}s', flush=True)


def flat(name, color, emit=0.):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = .8
    if emit:
        b.inputs['Emission Color'].default_value = (*color, 1); b.inputs['Emission Strength'].default_value = emit
    return m


def slab_outlines(scene):
    """Top outline of every slab, in world space, closed: the plan of each level, from the model itself."""
    loops = []
    for o in scene.objects:
        if o.type == 'MESH' and o.name.startswith('slab-'):
            me = o.data; top = max(v.co.z for v in me.vertices)
            ring = [o.matrix_world@v.co for v in me.vertices if abs(v.co.z-top) < 1e-4]
            if len(ring) >= 3:
                loops.append(ring+[ring[0]])
    return sorted(loops, key=lambda r: r[0].z)


def ink(scene, frame_start=1, length=48, radius=.05):
    """Plan outlines as Grease Pencil v3 strokes, drawn on by the Build modifier (needs EGL headless)."""
    gp = bpy.data.grease_pencils.new('Ink')
    obj = bpy.data.objects.new('Ink', gp); scene.collection.objects.link(obj)
    mat = bpy.data.materials.new('Ink line'); bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.color = (1, 1, 1, 1); gp.materials.append(mat)
    layer = gp.layers.new('Plan'); drawing = layer.frames.new(1).drawing
    loops = slab_outlines(scene)
    drawing.add_strokes([len(r) for r in loops])
    for stroke, ring in zip(drawing.strokes, loops):
        for p, co in zip(stroke.points, ring):
            p.position = co; p.radius = radius
        stroke.material_index = 0
    build = obj.modifiers.new('Draw on', 'GREASE_PENCIL_BUILD')
    build.mode = 'SEQUENTIAL'; build.frame_start = frame_start; build.length = length
    return obj, layer, len(loops)
