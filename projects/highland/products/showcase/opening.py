"""Showcase opening (movements 1 Ink + 2 Assembly) as one continuous shot, Blender 5.3 (env/).

  uv run --project projects/highland/products/showcase/env --frozen python projects/highland/products/showcase/opening.py \
      [--out DIR] [--step 6] [--size 640x360] [--samples 12] [--save]

Black frame; the plan outline of every level draws itself in white ink (Grease Pencil v3, Build modifier).
Then the building rises out of the lines: every material is cut by a shared, animated height, with a
white edge where the cut passes, while the dusk sky comes up and the camera cranes down to a level
three-quarter view. All geometry is the exterior study's own; nothing is added or moved.
"""
import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

import bpy
from common import ROOT, aim, building_bounds, ink, open_generalized, settings
from mathutils import Vector

FPS = 24
FRAMES = 396                 # 16.5 s = movements 1 (7.5 s) + 2 (9 s), whole beats at 80 BPM
INK = (1, 60)                # lines draw on
RISE = (84, 300)             # cut height sweeps from the ground to above the roof
SKY = (120, 300)             # world light comes up
INK_FADE = (180, 260)        # lines fade once the walls have passed them
EDGE = .12                   # m, glowing band at the cut


def ease(t):
    t = max(0., min(1., t))
    return t*t*(3-2*t)


def rise_group(lo, hi):
    """Shader group shared by every material: Hide = above the cut, Edge = the band just below it.
    Its Height value node carries the animation, so one curve drives the whole building."""
    g = bpy.data.node_groups.new('Showcase rise', 'ShaderNodeTree')
    g.interface.new_socket('Hide', in_out='OUTPUT', socket_type='NodeSocketFloat')
    g.interface.new_socket('Edge', in_out='OUTPUT', socket_type='NodeSocketFloat')
    n, link = g.nodes, g.links.new
    out = n.new('NodeGroupOutput'); geo = n.new('ShaderNodeNewGeometry'); sep = n.new('ShaderNodeSeparateXYZ')
    h = n.new('ShaderNodeValue'); h.name = h.label = 'Height'
    link(geo.outputs['Position'], sep.inputs[0])
    above = n.new('ShaderNodeMath'); above.operation = 'GREATER_THAN'
    link(sep.outputs['Z'], above.inputs[0]); link(h.outputs[0], above.inputs[1])
    depth = n.new('ShaderNodeMath'); depth.operation = 'SUBTRACT'
    link(h.outputs[0], depth.inputs[0]); link(sep.outputs['Z'], depth.inputs[1])
    band = n.new('ShaderNodeMath'); band.operation = 'LESS_THAN'; band.inputs[1].default_value = EDGE
    link(depth.outputs[0], band.inputs[0])
    below = n.new('ShaderNodeMath'); below.operation = 'SUBTRACT'; below.inputs[0].default_value = 1
    link(above.outputs[0], below.inputs[1])
    edge = n.new('ShaderNodeMath'); edge.operation = 'MULTIPLY'
    link(band.outputs[0], edge.inputs[0]); link(below.outputs[0], edge.inputs[1])
    # Only walls glow: weight the band by how vertical the surface is, so slabs and the ground
    # don't flash white as the cut passes through them.
    nrm = n.new('ShaderNodeSeparateXYZ'); link(geo.outputs['Normal'], nrm.inputs[0])
    flat = n.new('ShaderNodeMath'); flat.operation = 'ABSOLUTE'; link(nrm.outputs['Z'], flat.inputs[0])
    wall = n.new('ShaderNodeMath'); wall.operation = 'LESS_THAN'; wall.inputs[1].default_value = .3
    link(flat.outputs[0], wall.inputs[0])
    edge_wall = n.new('ShaderNodeMath'); edge_wall.operation = 'MULTIPLY'
    link(edge.outputs[0], edge_wall.inputs[0]); link(wall.outputs[0], edge_wall.inputs[1]); edge = edge_wall
    link(above.outputs[0], out.inputs['Hide']); link(edge.outputs[0], out.inputs['Edge'])
    start, end = lo.z-1, hi.z+1
    for f in range(RISE[0], RISE[1]+1, 2):
        h.outputs[0].default_value = start+(end-start)*ease((f-RISE[0])/(RISE[1]-RISE[0]))
        h.outputs[0].keyframe_insert('default_value', frame=f)
    return g


def cut(mat, group):
    """Route a material's surface through the rise: glowing edge, then transparent above the cut."""
    nt = mat.node_tree
    out = next((x for x in nt.nodes if x.type == 'OUTPUT_MATERIAL' and x.is_active_output), None)
    if not out or not out.inputs['Surface'].is_linked:
        return False
    src = out.inputs['Surface'].links[0].from_socket
    gn = nt.nodes.new('ShaderNodeGroup'); gn.node_tree = group
    glow = nt.nodes.new('ShaderNodeEmission'); glow.inputs['Strength'].default_value = 4
    edge = nt.nodes.new('ShaderNodeMixShader'); gone = nt.nodes.new('ShaderNodeMixShader')
    clear = nt.nodes.new('ShaderNodeBsdfTransparent')
    nt.links.new(gn.outputs['Edge'], edge.inputs[0]); nt.links.new(src, edge.inputs[1]); nt.links.new(glow.outputs[0], edge.inputs[2])
    nt.links.new(gn.outputs['Hide'], gone.inputs[0]); nt.links.new(edge.outputs[0], gone.inputs[1]); nt.links.new(clear.outputs[0], gone.inputs[2])
    nt.links.new(gone.outputs[0], out.inputs['Surface'])
    return True


def key_world(scene):
    bg = next(x for x in scene.world.node_tree.nodes if x.type == 'BACKGROUND')
    full = bg.inputs['Strength'].default_value
    for f in range(SKY[0]-1, SKY[1]+1, 3):
        bg.inputs['Strength'].default_value = full*ease((f-SKY[0])/(SKY[1]-SKY[0]))
        bg.inputs['Strength'].keyframe_insert('default_value', frame=f)
    for o in scene.objects:      # the sun fades with the sky, so nothing is lit in the black opening
        if o.type == 'LIGHT':
            e = o.data.energy
            for f in range(SKY[0]-1, SKY[1]+1, 3):
                o.data.energy = e*ease((f-SKY[0])/(SKY[1]-SKY[0])); o.data.keyframe_insert('energy', frame=f)


def key_camera(scene, lo, hi):
    """Crane from a high oblique plan view down to a level three-quarter view; one key per frame
    with continuous yaw, so Euler interpolation never wraps."""
    c = (lo+hi)/2; size = (hi-lo).length
    cam = bpy.data.objects.new('Opening camera', bpy.data.cameras.new('Opening lens'))
    scene.collection.objects.link(cam); scene.camera = cam
    cam.data.lens = 30; cam.data.clip_end = 2000
    a_pos, a_look = Vector((c.x+size*.30, lo.y-size*.50, lo.z+size*.95)), c
    b_pos, b_look = Vector((hi.x+size*.55, lo.y-size*.45, lo.z+1.6)), Vector((c.x, c.y, lo.z+1.6))
    prev = None
    for f in range(1, FRAMES+1):
        t = ease((f-40)/(FRAMES-40))
        pos = a_pos.lerp(b_pos, t); look = a_look.lerp(b_look, t)
        aim(cam, pos, look, level=False)
        pitch_level = math.pi/2
        rx = cam.rotation_euler.x
        cam.rotation_euler.x = rx+(pitch_level-rx)*t          # end exactly level (verticals vertical)
        if prev is not None:
            cam.rotation_euler.z += 2*math.pi*round((prev-cam.rotation_euler.z)/(2*math.pi))
        prev = cam.rotation_euler.z
        cam.data.shift_y = .12*t
        cam.keyframe_insert('location', frame=f); cam.keyframe_insert('rotation_euler', frame=f)
        cam.data.keyframe_insert('shift_y', frame=f)
    return cam


def build():
    scene = open_generalized()
    lo, hi = building_bounds(scene)
    scene.render.fps = FPS; scene.frame_start, scene.frame_end = 1, FRAMES
    group = rise_group(lo, hi)
    mats = {s.material for o in scene.objects if o.type == 'MESH' for s in o.material_slots if s.material}
    done = sum(cut(m, group) for m in mats)
    key_world(scene)
    _, layer, strokes = ink(scene, frame_start=INK[0], length=INK[1]-INK[0], radius=.14)
    for f in (INK_FADE[0], INK_FADE[1]):
        layer.opacity = 1. if f == INK_FADE[0] else 0.; layer.keyframe_insert('opacity', frame=f)
    key_camera(scene, lo, hi)
    scene.cycles.transparent_max_bounces = 32
    scene.render.use_motion_blur = True; scene.render.motion_blur_shutter = .5
    print(f'OPENING {done}/{len(mats)} materials cut, {strokes} ink strokes, {FRAMES} frames', flush=True)
    return scene


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', type=Path, default=ROOT/'build/highland/showcase/opening')
    p.add_argument('--step', type=int, default=6)
    p.add_argument('--size', default='640x360')
    p.add_argument('--samples', type=int, default=12)
    p.add_argument('--save', action='store_true', help='save the scene as opening.blend beside the frames')
    import sys
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
    scene = build()
    a.out.mkdir(parents=True, exist_ok=True)
    w, h = (int(x) for x in a.size.split('x'))
    settings(scene, w, h, a.samples)
    if a.save:  # after settings, so the saved scene renders at the requested size and samples
        bpy.ops.wm.save_as_mainfile(filepath=str(a.out/'opening.blend'), compress=True)
    frames = list(range(1, FRAMES+1, a.step))
    # Frame files are named by sample index, so reuse them only for the same frames, size, samples and
    # scene code; anything else would splice renders from another configuration into the sequence.
    code = hashlib.sha256(b''.join((Path(__file__).parent/n).read_bytes() for n in ('opening.py', 'common.py'))).hexdigest()
    want = {'frames': frames, 'size': [w, h], 'samples': a.samples, 'code_sha256': code, 'blender': bpy.app.version_string}
    manifest = a.out/'frames.json'
    if not manifest.exists() or json.loads(manifest.read_text()) != want:
        stale = list(a.out.glob('[0-9][0-9][0-9][0-9].png'))
        for old in stale:
            old.unlink()
        if stale:
            print(f'CLEARED {len(stale)} frames from another configuration', flush=True)
        manifest.write_text(json.dumps(want)+'\n')
    for i, f in enumerate(frames):
        path = a.out/f'{i:04d}.png'
        if path.exists():
            continue
        scene.frame_set(f); scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        print(f'FRAME {f}', flush=True)
    # Real-time proof: every step-th frame held for step frames.
    mp4 = a.out.with_suffix('.mp4')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS/a.step), '-i', str(a.out/'%04d.png'),
                    '-r', str(FPS), '-pix_fmt', 'yuv420p', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', str(mp4)], check=True)
    print('PROOF', mp4, flush=True)


main()
