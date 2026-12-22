# Showcase: "One Model"

A marketing film for the studio: one building seen seven ways, each movement showing a Blender 5 capability on
real geometry. The plan is in [`shots.json`](shots.json) (about 60 s, 16:9 with a 9:16 cut, cut to 80 BPM).

| # | Movement | Capability | Status |
|---|---|---|---|
| 1 | Ink | Grease Pencil v3 draw-on | rendered with score (`opening.py`) |
| 2 | Assembly | one animated shader cut across every material, physical sky, camera crane | rendered with score (`opening.py`) |
| 3 | Light | physical sky with a keyed sun, exposure ride, per-window lamps, compositor | rendered with score (`light.py`) |
| 4 | Matter | Cycles, CC0 scans, bevel, depth of field | planned |
| 5 | X-ray | animated section, flow along curves | planned |
| 6 | Truth | Freestyle, clay, provenance colours | proof rendered |
| 7 | Release | the roof descent from the owner film | exists in `walkthrough` |

## The building is generalized

The canvas is the Highland exterior study, but nothing on screen identifies it: no address, sheet numbers,
signage, street names or OSM neighbours. `proto.py` deletes the caption objects, and `build.py --check` fails
if a movement's title or description names the site or a sheet. The massing itself is still the real
building's, so treat the film as public only with that accepted. Mirroring or re-cladding the facade is the
next step if it must not be recognizable at all.

The provenance colours in movement 6 follow each element's own `status`, as the exterior builder's provenance
pass does. On this model every element is `assumed`: 165 window positions are provisional and 3 roof datums
are confirmed, but those are attribute-level facts, so they don't turn the whole element yellow or green. Showing
them needs their own treatment (for example a marker at the confirmed datum), never a recoloured element.

## Blender 5.3, in its own environment

The rest of the repository runs Python 3.11 with bpy 5.0.1 (root `pyproject.toml`). bpy 5.3.0 wheels need
Python 3.13, so this product has its own uv project in [`env/`](env/pyproject.toml) with its own lock. Nothing
in it imports the root project. 5.3 also has Geometry Nodes bundles and the XPBD physics solver, which 5.0.1
lacks. The film doesn't use them yet.

```bash
uv sync --project projects/highland/products/showcase/env --frozen
uv run --project projects/highland/products/showcase/env --frozen --no-sync \
  python projects/highland/products/showcase/proto.py          # Truth and Ink stills -> build/highland/showcase/proof/
uv run bm run highland/showcase opening -- --step 1 --size 960x540 --samples 16 --out build/highland/showcase/final-opening
uv run bm run highland/showcase light -- --step 1 --size 960x540 --samples 16 --out build/highland/showcase/final-light
uv run python projects/highland/products/showcase/finish.py    # cut + score + caption + QC -> Showcase-opening-light.mp4
uv run bm run highland/showcase check                          # shot list check (bpy-free, root env)
```

**Grease Pencil needs EGL, even under Cycles.** Headless Blender composites Grease Pencil through the GPU module,
so without `libEGL.so.1` the process aborts. Software EGL works: `apt-get install libegl1 libegl-mesa0
libgl1-mesa-dri libgbm1`, then it renders with harmless `EGL_BAD_MATCH` warnings. RunPod's NVIDIA driver
provides EGL natively. Freestyle needs nothing extra.

## The opening (movements 1 and 2, 16.5 s)

One continuous shot. The plan outline of every level, taken from the model's own slabs, draws itself in
white Grease Pencil ink on black (frames 1–60). Then the building rises out of the lines (84–300). Every
material runs through one shared shader group whose animated height hides everything above it, with a glowing
band on vertical faces just below the cut. Meanwhile the sky and sun come up (120–300), the lines fade
(180–260), and the camera cranes from a high oblique to a level three-quarter view. It ends exactly level, so
verticals are vertical. Nothing is added to or moved in the model. `common.py` holds the helpers shared with
`proto.py`.

The cut looks straight down into the building, so it exposes what the finished exterior hides. In the exterior
study the top of `slab-R5` and the top of `R5-terrace-surface` lie in the same plane and overlap, and Cycles
renders that shared plane black. That's a modeling overlap in the source study, which only this view reveals. The
opening keeps the smaller mesh of any such pair as a shadow caster only (`coplanar_slabs()`; it finds just
`slab-R5`). Nothing is moved or removed. The finished building renders the same: SSIM 0.999 on the last frame,
at noise level.

## The look (`look.py`)

The look is a presentation treatment, not documentation. It has four parts.

- **Sky:** a multiple-scattering physical sky (5.x `ShaderNodeTexSky`). A sun lamp matches its direction,
  warms toward 2200 K and fades out as the sun sets. The site's orientation is not asserted: the sun comes
  from the model's south-west so that the facade the cameras favour is in soft light.
- **Exposure:** it rides with sun elevation, as a camera operator would through a sunset (`EXPOSURE`). Test
  stills set the values: +9° clipped at 0 EV, and −4° lost the facade.
- **Windows:** all 165 windows share one `glass` material. A shader group lights about 62% of them one by one as a
  shared "Lights on" value rises. Each gets its own lamp colour (blackbody 2600–4000 K, from Object Info
  random), its own brightness, and is brighter toward the ceiling.
- **Grade:** AgX, plus a compositor node group (5.x API) with a soft fog glow and a gentle vignette.

A plain ground plane runs out to the horizon, because the physical sky is black below it. It's dressing, not
building geometry.

## Light (movement 3, 9 s)

Light holds the hero view the opening lands on (`common.hero_view`). The cut between them is measured
seamless: SSIM 0.985 at proof size, a difference of render noise and the opening's motion blur. On a timelapse
clock, the sun sets from 4.5° to −5°. The windows come on between +1° and −3.5°, and a 3.5% push-in keeps
the hold alive.

## Score and finish

`score.py` writes an original score with numpy only. It reads every cue from the movement scripts' own
constants:

- one felt-piano note for each ink stroke as it draws on;
- chords on the 80 BPM bar grid;
- a low swell under the rising cut;
- bell tones while the windows come on;
- a resolve on D at the last frame.

`finish.py` builds the delivered cut:

- it joins the two shots into one sequence, holds the last frame for the score's 2.5 s tail and fades to black;
- it sets an "Illustrative · not a contract document" strip below the picture (not over it) on every frame;
- it normalizes loudness to −16 LUFS / −1.5 dBTP in two passes with linear gain, so the score keeps its
  dynamics;
- it measures the result into `*.qc.json`:
  - frames;
  - the luma jump at the cut and the largest jump inside each shot;
  - black frames (no pixel brighter than 40, so thin ink on black doesn't count);
  - loudness.

`build.py --check` fails if the scripts' frame counts drift from `shots.json`, because the score and the cut are
timed from them.

## Render speed (CPU, 960 × 540, 16 samples)

A surface above the cut is fully transparent, yet rays still pass through it. Switching each mesh off until the
cut reaches its lowest point leaves the picture unchanged (SSIM 0.995 against the reference) and cut render
time sharply:

| Frame | Before | After |
|---|---|---|
| Ink frame | 29.4 s | 6.1 s |
| Mid-rise | 27.4 s | 16.0 s |

A lower transparency-bounce cap was tried and rejected: at 12 bounces SSIM dropped to 0.82 against 32,
a visible change.

## Proof frames (2026-11-25, CPU, 960 × 540, 16 samples)

- Ink: frames 20 and 60 of the draw-on, all six slab outlines from the model.
- Truth: the same camera in shaded, line, clay and provenance looks.

They are in `build/` (git-ignored). Illustrative, not a contract document.
