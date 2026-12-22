# Showcase film: "One Model"

## Preview: Ink, Assembly and Light (2026-12-22)

![Contact sheet: every 51st frame of the cut](Showcase-preview-sheet.png)

**[Watch the preview (MP4, 960 × 540 picture with the disclaimer strip below it, 28 s, with score, 1.0 MB)](Showcase-preview.mp4)**

This preview covers movements 1–3 of the planned seven. It's a web encode under 1 MiB; the full-quality master
(5.2 MB) is rebuilt with the commands below.

1. **Ink.** On black, the plan outline of every level draws itself in white ink.
2. **Assembly.** The building rises out of the lines as a physical sky and a low golden sun come up. The camera
   cranes down to a level three-quarter view.
3. **Light.** The camera holds that frame while the sun sets from 4.5° to −5°. The exposure follows it, and the
   windows light up one by one into blue hour.

The score is original and synthesized by `score.py`, timed to the picture from the scripts' own frame counts.
It's a piano figure under the ink, chords under the rise, and bells as the sun goes down.

Rendered in Blender 5.3.0 Cycles on CPU at 16 samples, 612 frames at 24 fps, then held for 2.5 s while the score
resolves. AgX view transform with a fog-glow and vignette grade. Every frame carries the "Illustrative · not a
contract document" strip below the picture, so excerpts and stills keep it.

**Checks** (measured by `finish.py` on the master, in `Showcase-opening-light.qc.json`):

- I looked at contact sheets of both shots and of the cut.
- 612 picture frames, 28.0 s.
- Luma is measured on the picture only, not the strip.
- The luma jump at the cut from Assembly to Light is 0.06 (on 0–255): the two shots meet on the same frame.
- The largest jump inside a shot is 6.4, at frame 220, where the cut passes the top terrace.
- No black frames after the ink.
- Loudness is −16.0 LUFS integrated, with a true peak of −3.5 dBFS.
- I can't listen to audio here: the score is checked by level and envelope, not by ear.

The building is generalized: no address, signage or sheet numbers on screen. All geometry comes from the
drawing-based exterior study, with nothing added or moved. Lit windows are a lighting effect, not occupancy
data.

During the rise the camera looks down into the building, which exposed an overlap in the source study:
`slab-R5` and `R5-terrace-surface` share a top plane and rendered black. The opening keeps `slab-R5` as a shadow
caster only (see the [product README](../../products/showcase/README.md)). The overlap itself is still in the
exterior study.

**Illustrative, not a contract document.**

## Rebuild

See the [product README](../../products/showcase/README.md). Full quality takes about 2 h on 8 CPU threads:

```bash
uv run bm run highland/showcase opening -- --step 1 --size 960x540 --samples 16 --out build/highland/showcase/final-opening
uv run bm run highland/showcase light -- --step 1 --size 960x540 --samples 16 --out build/highland/showcase/final-light
uv run bm run highland/showcase score
uv run python projects/highland/products/showcase/finish.py
```
