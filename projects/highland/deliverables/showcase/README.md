# Showcase film: "One Model"

## Opening preview (2026-12-20)

![Contact sheet: every 33rd frame of the opening](Showcase-opening-preview-sheet.png)

**[Watch the opening preview (MP4, 960 × 540, 16.5 s, 0.97 MB)](Showcase-opening-preview.mp4)**

**Preview, proof quality, not the final film.** Movements 1 (Ink) and 2 (Assembly) as one continuous shot:
- the plan outline of every level draws itself in white ink;
- the building rises out of the lines as the sky comes up;
- the camera cranes down to a level three-quarter view.

Rendered in Blender 5.3.0 Cycles on CPU at 16 samples, 396 frames at 24 fps. There's no grade or sound yet.

**Checks:**
- I looked at the contact sheet.
- Frame-by-frame luma runs from 16.0 (black) to 115.8, with no black or dropped frames mid-shot.
- The largest frame-to-frame change (7.1 at frame 222) falls during the sky ramp-up, not a flicker.

The building is generalized: no address, signage or sheet numbers on screen. All geometry comes from the
drawing-based exterior study, with nothing added or moved. Both files are under 1 MB, so they're kept in git.
The final film will go to GitHub Releases.

**Illustrative, not a contract document.**

## Rebuild

See the [product README](../../products/showcase/README.md):

```bash
uv run bm run highland/showcase opening -- --step 1 --size 960x540 --samples 16
```
