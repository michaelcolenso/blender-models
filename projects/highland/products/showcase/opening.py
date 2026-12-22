"""Showcase opening (movements 1 Ink + 2 Assembly) as one continuous shot, Blender 5.3 (env/).

  uv run --project projects/highland/products/showcase/env --frozen python projects/highland/products/showcase/opening.py \
      [--out DIR] [--step 6] [--size 640x360] [--samples 12] [--save]

Black frame; the plan outline of every level draws itself in white ink (Grease Pencil v3, Build modifier).
Then the building rises out of the lines: every material is cut by a shared, animated height, with a
white edge where the cut passes, while a physical sky and a low golden sun come up and the camera
cranes down to the level hero view that movement 3 (Light) holds. All geometry is the exterior study's own; nothing is added or moved.
"""
import math

import bpy
import look
from common import aim, building_bounds, hero_view, ink, open_generalized, render_sequence, scene_floor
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


def cut_height(f, lo, hi):
    start, end = lo.z-1, hi.z+1
    return start+(end-start)*ease((f-RISE[0])/(RISE[1]-RISE[0]))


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
    for f in range(RISE[0], RISE[1]+1, 2):
        h.outputs[0].default_value = cut_height(f, lo, hi)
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


SUN = 4.5                    # deg: the golden late sun the opening lands in and Light starts from


def key_world(scene):
    """Black until the building starts rising, then the physical sky and a low golden sun come up together."""
    sky, bg = look.sky(scene); lamp = look.sun_lamp(scene)
    look.set_sun(sky, lamp, SUN, scene=scene)
    full = lamp.data.energy
    look.grade(scene)
    vs = scene.view_settings
    for f in range(SKY[0]-1, SKY[1]+1, 3):
        k = ease((f-SKY[0])/(SKY[1]-SKY[0]))
        bg.inputs['Strength'].default_value = k; bg.inputs['Strength'].keyframe_insert('default_value', frame=f)
        lamp.data.energy = full*k; lamp.data.keyframe_insert('energy', frame=f)
        # Neutral exposure for the white ink on black; ease into the sunset trim as the light arrives.
        vs.exposure = look.exposure_for(SUN)*k; vs.keyframe_insert('exposure', frame=f)


def key_camera(scene, lo, hi):
    """Crane from a high oblique plan view down to a level three-quarter view; one key per frame
    with continuous yaw, so Euler interpolation never wraps."""
    c = (lo+hi)/2; size = (hi-lo).length
    cam = bpy.data.objects.new('Opening camera', bpy.data.cameras.new('Opening lens'))
    scene.collection.objects.link(cam); scene.camera = cam
    b_pos, b_look, lens, shift = hero_view(lo, hi)     # where Light (movement 3) holds
    cam.data.lens = lens; cam.data.clip_end = 40000
    a_pos, a_look = Vector((c.x+size*.30, lo.y-size*.50, lo.z+size*.95)), c
    prev = None
    for f in range(1, FRAMES+1):
        t = ease((f-40)/(FRAMES-40))
        pos = a_pos.lerp(b_pos, t); target = a_look.lerp(b_look, t)
        aim(cam, pos, target, level=False)
        pitch_level = math.pi/2
        rx = cam.rotation_euler.x
        cam.rotation_euler.x = rx+(pitch_level-rx)*t          # end exactly level (verticals vertical)
        if prev is not None:
            cam.rotation_euler.z += 2*math.pi*round((prev-cam.rotation_euler.z)/(2*math.pi))
        prev = cam.rotation_euler.z
        cam.data.shift_y = shift*t
        cam.keyframe_insert('location', frame=f); cam.keyframe_insert('rotation_euler', frame=f)
        cam.data.keyframe_insert('shift_y', frame=f)
    return cam


def meshes_of(scene):
    return [o for o in scene.objects if o.type == 'MESH']


def hidden_until(objects, frame):
    for o in objects:
        o.hide_render = True; o.keyframe_insert('hide_render', frame=1)
        o.hide_render = False; o.keyframe_insert('hide_render', frame=frame)


SHADOW_ONLY = ('visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter')


def coplanar_slabs(meshes, tol=.002):
    """Thin horizontal meshes whose top faces lie in one plane and overlap in plan (in the study, a floor slab
    under the roof-terrace surface that covers it). Hidden inside the finished building, the cut looks straight
    down on them and Cycles renders the shared plane black. Keep each pair's smaller mesh as a shadow caster
    only: nothing is moved or removed, and the finished building renders the same (measured SSIM .999)."""
    boxes = []
    for o in meshes:
        pts = [o.matrix_world@Vector(c) for c in o.bound_box]
        lo = Vector(min(p[i] for p in pts) for i in range(3)); hi = Vector(max(p[i] for p in pts) for i in range(3))
        if hi.z-lo.z < .3 and (hi.x-lo.x)*(hi.y-lo.y) > 4:
            boxes.append((o, lo, hi))
    found = []
    for i, (a, alo, ahi) in enumerate(boxes):
        for b, blo, bhi in boxes[i+1:]:
            ox = min(ahi.x, bhi.x)-max(alo.x, blo.x); oy = min(ahi.y, bhi.y)-max(alo.y, blo.y)
            big = max((ahi.x-alo.x)*(ahi.y-alo.y), (bhi.x-blo.x)*(bhi.y-blo.y))
            # most of both in plan, so small parts sharing a slab's top (balcony decks) keep their look
            if abs(ahi.z-bhi.z) < tol and ox > 0 and oy > 0 and ox*oy > .5*big:
                keep = a if (ahi.x-alo.x)*(ahi.y-alo.y) <= (bhi.x-blo.x)*(bhi.y-blo.y) else b
                for attr in SHADOW_ONLY:
                    setattr(keep, attr, False)
                found.append(f'{keep.name} (under {(b if keep is a else a).name})')
    return found


def build():
    scene = open_generalized()
    lo, hi = building_bounds(scene)
    scene.render.fps = FPS; scene.frame_start, scene.frame_end = 1, FRAMES
    group = rise_group(lo, hi)
    mats = {s.material for o in scene.objects if o.type == 'MESH' for s in o.material_slots if s.material}
    done = sum(cut(m, group) for m in mats)
    shadow_only = coplanar_slabs(meshes_of(scene))
    print('OPENING shadow-only (coplanar with a surface above):', ', '.join(shadow_only) or 'none', flush=True)
    key_world(scene)
    # A surface above the cut is fully transparent, yet every ray still passes through it. Switch each mesh
    # off until the cut reaches its lowest point (two frames early, to be safe): the picture is unchanged and
    # rays skip the invisible layers (measured at 960x540: ink frame 29.4 -> 6.1 s). Then the horizon ground, added after the cut pass so it is not part of
    # the rise, which only matters once the sky comes up.
    for o in meshes_of(scene):
        bottom = min((o.matrix_world@Vector(c)).z for c in o.bound_box)
        reached = next((f for f in range(RISE[0], RISE[1]+1) if cut_height(f, lo, hi) >= bottom), RISE[1])
        hidden_until([o], max(RISE[0], reached-2))
    hidden_until([look.ground(scene, scene_floor(scene)-.05)], SKY[0]-1)
    _, layer, strokes = ink(scene, frame_start=INK[0], length=INK[1]-INK[0], radius=.14)
    for f in (INK_FADE[0], INK_FADE[1]):
        layer.opacity = 1. if f == INK_FADE[0] else 0.; layer.keyframe_insert('opacity', frame=f)
    key_camera(scene, lo, hi)
    scene.cycles.transparent_max_bounces = 32
    scene.render.use_motion_blur = True; scene.render.motion_blur_shutter = .5
    print(f'OPENING {done}/{len(mats)} materials cut, {strokes} ink strokes, {FRAMES} frames', flush=True)
    return scene


def main():
    render_sequence(build, FRAMES, FPS, 'opening', ('opening.py', 'common.py', 'look.py'))


if __name__ == '__main__':
    main()
