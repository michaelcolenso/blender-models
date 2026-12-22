"""The showcase look, Blender 5.3: physical sky with a keyed sun, lit windows, grade and compositor.

Everything here is a presentation treatment: sky, sun, window lights and grade are illustrative,
not documented. The building's geometry is never touched.
"""
import math
from itertools import pairwise

import bpy

# Site orientation is not asserted; the sun comes from the south-west of the model so the long east
# facade the cameras favour is in soft light, which reads best at blue hour.
SUN_ROTATION = math.radians(205)


def sky(scene):
    """Replace the study's flat daylight world with a multiple-scattering sky; returns (sky, background)."""
    nt = scene.world.node_tree
    bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
    for link in list(bg.inputs['Color'].links):
        nt.links.remove(link)
    s = nt.nodes.new('ShaderNodeTexSky'); s.sky_type = 'MULTIPLE_SCATTERING'
    s.sun_rotation = SUN_ROTATION; s.sun_disc = True; s.sun_size = math.radians(1.2)
    s.air_density = 1.0; s.aerosol_density = 1.6; s.ozone_density = 1.2; s.altitude = 50
    nt.links.new(s.outputs['Color'], bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 1.0
    return s, bg


def ground(scene, z, radius=15000.):
    """A plain ground plane out to the horizon: the physical sky is black below the horizon, and the
    study's own site ground stops short of it. Dressing, not building geometry."""
    me = bpy.data.meshes.new('Showcase horizon ground')
    r = radius
    me.from_pydata([(-r, -r, z), (r, -r, z), (r, r, z), (-r, r, z)], [], [(0, 1, 2, 3)]); me.update()
    m = bpy.data.materials.new('Showcase ground')
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (.07, .07, .068, 1); b.inputs['Roughness'].default_value = .9
    me.materials.append(m)
    o = bpy.data.objects.new('Showcase horizon ground', me); scene.collection.objects.link(o)
    return o


def sun_lamp(scene):
    lamp = next((o for o in scene.objects if o.type == 'LIGHT' and o.data.type == 'SUN'), None)
    if lamp is None:
        lamp = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')); scene.collection.objects.link(lamp)
    lamp.data.angle = math.radians(1.2); lamp.data.use_temperature = True
    return lamp


# Exposure a camera operator would ride through a sunset (sun elevation deg -> stops), measured on test
# stills: +9 deg clips at 0 EV, -4 deg loses the facade at 0 EV.
EXPOSURE = ((10, -1.5), (6, -1.1), (2, -.6), (0, -.25), (-2, .2), (-4, .9), (-6, 1.3))


def exposure_for(elevation_deg):
    pts = EXPOSURE
    if elevation_deg >= pts[0][0]:
        return pts[0][1]
    for (e0, x0), (e1, x1) in pairwise(pts):
        if e1 <= elevation_deg <= e0:
            return x0+(x1-x0)*(e0-elevation_deg)/(e0-e1)
    return pts[-1][1]


def set_sun(sky_node, lamp, elevation_deg, frame=None, scene=None):
    """Sun at an elevation: the sky and the lamp agree on direction; the lamp warms and fades near the
    horizon and is off once the sun has set (the sky alone lights blue hour)."""
    e = math.radians(elevation_deg)
    sky_node.sun_elevation = e
    # Lamp points away from the sun: tilt from zenith by (90 deg - elevation), heading opposite the sun.
    lamp.rotation_euler = (math.pi/2-e, 0, SUN_ROTATION+math.pi/2)
    k = max(0., min(1., (elevation_deg+0.5)/8))          # 0 below the horizon, 1 from about 7.5 deg up
    lamp.data.energy = 3.0*k
    lamp.data.temperature = 2200+2800*k
    if frame is not None:
        sky_node.keyframe_insert('sun_elevation', frame=frame)
        lamp.keyframe_insert('rotation_euler', frame=frame)
        lamp.data.keyframe_insert('energy', frame=frame); lamp.data.keyframe_insert('temperature', frame=frame)
    if scene is not None:
        scene.view_settings.exposure = exposure_for(elevation_deg)
        if frame is not None:
            scene.view_settings.keyframe_insert('exposure', frame=frame)


def windows(scene, share=.62):
    """Lit apartments: a shared 'Lights on' value (0..1) switches windows on one by one, each with its own
    lamp colour (2600-4000 K) and brightness; about `share` of them are ever lit. Returns the value node."""
    g = bpy.data.node_groups.new('Showcase lights on', 'ShaderNodeTree')
    g.interface.new_socket('Color', in_out='OUTPUT', socket_type='NodeSocketColor')
    g.interface.new_socket('Strength', in_out='OUTPUT', socket_type='NodeSocketFloat')
    n, link = g.nodes, g.links.new
    out = n.new('NodeGroupOutput'); info = n.new('ShaderNodeObjectInfo')
    on = n.new('ShaderNodeValue'); on.name = on.label = 'Lights on'; on.outputs[0].default_value = 0
    order = n.new('ShaderNodeMath'); order.operation = 'DIVIDE'; order.inputs[1].default_value = share
    link(info.outputs['Random'], order.inputs[0])
    lit = n.new('ShaderNodeMath'); lit.operation = 'LESS_THAN'; link(order.outputs[0], lit.inputs[0]); link(on.outputs[0], lit.inputs[1])
    second = n.new('ShaderNodeMath'); second.operation = 'MULTIPLY'; second.inputs[1].default_value = 7.31
    link(info.outputs['Random'], second.inputs[0])
    frac = n.new('ShaderNodeMath'); frac.operation = 'FRACT'; link(second.outputs[0], frac.inputs[0])
    kelvin = n.new('ShaderNodeMapRange'); kelvin.inputs['To Min'].default_value, kelvin.inputs['To Max'].default_value = 2600, 4000
    link(frac.outputs[0], kelvin.inputs['Value'])
    body = n.new('ShaderNodeBlackbody'); link(kelvin.outputs['Result'], body.inputs['Temperature'])
    level = n.new('ShaderNodeMapRange'); level.inputs['To Min'].default_value, level.inputs['To Max'].default_value = .9, 2.2
    link(frac.outputs[0], level.inputs['Value'])
    # Brighter toward the ceiling, as a room lit by a ceiling fixture reads from outside.
    coord = n.new('ShaderNodeTexCoord'); sep = n.new('ShaderNodeSeparateXYZ'); link(coord.outputs['Generated'], sep.inputs[0])
    fall = n.new('ShaderNodeMapRange'); fall.inputs['To Min'].default_value, fall.inputs['To Max'].default_value = .55, 1.15
    link(sep.outputs['Z'], fall.inputs['Value'])
    a = n.new('ShaderNodeMath'); a.operation = 'MULTIPLY'; link(lit.outputs[0], a.inputs[0]); link(level.outputs['Result'], a.inputs[1])
    b = n.new('ShaderNodeMath'); b.operation = 'MULTIPLY'; link(a.outputs[0], b.inputs[0]); link(fall.outputs['Result'], b.inputs[1])
    link(body.outputs['Color'], out.inputs['Color']); link(b.outputs[0], out.inputs['Strength'])
    glass = bpy.data.materials['glass']; nt = glass.node_tree
    bsdf = next(x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED')
    gn = nt.nodes.new('ShaderNodeGroup'); gn.node_tree = g
    nt.links.new(gn.outputs['Color'], bsdf.inputs['Emission Color']); nt.links.new(gn.outputs['Strength'], bsdf.inputs['Emission Strength'])
    return on


def key_lights(on_node, keys):
    """keys: [(frame, value 0..1)]."""
    for f, v in keys:
        on_node.outputs[0].default_value = v; on_node.outputs[0].keyframe_insert('default_value', frame=f)


def grade(scene, exposure=0.0):
    """AgX, an exposure trim, and a compositor that adds a soft glow on the windows and a gentle vignette."""
    vs = scene.view_settings; vs.view_transform = 'AgX'; vs.exposure = exposure
    try:
        vs.look = 'AgX - Medium High Contrast'
    except TypeError:
        pass  # pip bpy may ship without the look list; AgX base still applies
    tree = bpy.data.node_groups.new('Showcase grade', 'CompositorNodeTree')
    tree.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    n, link = tree.nodes, tree.links.new
    rl = n.new('CompositorNodeRLayers')
    glare = n.new('CompositorNodeGlare')
    glare.inputs['Type'].default_value = 'Fog Glow'; glare.inputs['Quality'].default_value = 'High'
    glare.inputs['Threshold'].default_value = 1.0; glare.inputs['Strength'].default_value = .35; glare.inputs['Size'].default_value = .55
    mask = n.new('CompositorNodeEllipseMask')
    mask.inputs['Size'].default_value = (.92, .82)
    blur = n.new('CompositorNodeBlur'); blur.inputs['Size'].default_value = (180, 180)
    shade = n.new('ShaderNodeMix'); shade.data_type = 'RGBA'; shade.blend_type = 'MULTIPLY'
    shade.inputs['Factor'].default_value = 1.0
    dark = n.new('ShaderNodeMapRange'); dark.inputs['To Min'].default_value = .72; dark.inputs['To Max'].default_value = 1.0
    out = n.new('NodeGroupOutput')
    link(rl.outputs['Image'], glare.inputs['Image'])
    link(mask.outputs['Mask'], blur.inputs['Image'])
    link(blur.outputs['Image'], dark.inputs['Value'])
    # ShaderNodeMix carries one socket set per data type; 6/7 and output 2 are the colour ones.
    link(glare.outputs['Image'], shade.inputs[6]); link(dark.outputs['Result'], shade.inputs[7])
    link(shade.outputs[2], out.inputs['Image'])
    scene.compositing_node_group = tree; scene.render.use_compositing = True
    return tree
