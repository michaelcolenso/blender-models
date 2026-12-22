"""Showcase movement 3, Light: 9 s locked on the hero view, Blender 5.3 (env/).

  uv run --project projects/highland/products/showcase/env --frozen python projects/highland/products/showcase/light.py \
      [--out DIR] [--step 6] [--size 640x360] [--samples 12] [--save]

Picks up exactly where the opening lands (same camera, sun at 4.5 deg) and runs a sunset on a timelapse
clock: the sun sinks to -5 deg, exposure rides with it, and as the sun crosses the horizon the windows
come on one by one at their own lamp colours. A barely perceptible push-in keeps the hold alive.
Sky, sun, window lights and grade are illustrative; the geometry is the exterior study's own.
"""
import look
from common import building_bounds, camera, hero_view, open_generalized, render_sequence, scene_floor

FPS = 24
FRAMES = 216                  # 9 s = 12 beats at 80 BPM
SUN = (4.5, -5.0)             # deg, start (the opening's sun) to end (blue hour)
PUSH = .035                   # fraction of the distance to the target covered by the slow push-in


def build():
    scene = open_generalized()
    lo, hi = building_bounds(scene)
    scene.render.fps = FPS; scene.frame_start, scene.frame_end = 1, FRAMES
    sky, _ = look.sky(scene); lamp = look.sun_lamp(scene)
    on = look.windows(scene)
    look.grade(scene)
    look.ground(scene, scene_floor(scene)-.05)
    pos, target, lens, shift = hero_view(lo, hi)
    cam = camera(scene, pos, target, lens=lens, shift_y=shift, name='Light camera')
    for f in range(1, FRAMES+1, 2):
        t = (f-1)/(FRAMES-1)
        elev = SUN[0]+(SUN[1]-SUN[0])*t                      # linear: a timelapse clock, not an ease
        look.set_sun(sky, lamp, elev, frame=f, scene=scene)
        # Lights come on between the sun touching the horizon (+1 deg) and deep blue hour (-3.5 deg).
        on.outputs[0].default_value = max(0., min(1., (1-elev)/4.5)); on.outputs[0].keyframe_insert('default_value', frame=f)
        cam.location = pos.lerp(target, PUSH*t); cam.keyframe_insert('location', frame=f)
    print(f'LIGHT {FRAMES} frames, sun {SUN[0]} to {SUN[1]} deg', flush=True)
    return scene


def main():
    render_sequence(build, FRAMES, FPS, 'light', ('light.py', 'common.py', 'look.py'))


main()
