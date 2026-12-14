# viewer

**What it produces:** a one-page interactive 3D viewer of 3505 E G St as modeled (exterior shell, the three floors,
the listing-photo furniture) with a guided first-person walkthrough, and that walkthrough recorded as an MP4.
Deliverables are in [../../deliverables/viewer](../../deliverables/viewer/).

**Sources:** the five committed specs, nothing else: `tacoma-3505-e-g-existing.yaml` (shell),
`-interior-lower`, `-interior-main`, `-interior-upper` and `-furniture`. They were scaled or inferred from the 16
MLS listing photos (`../../sources/manifest.json`, not committed). In the model 100 pieces are `provisional`
(scaled from a photo) and 190 are `assumed`, including all 69 furniture boxes; none is `confirmed`.

## Run

```bash
uv run bm run tacoma-3505-e-g/viewer            # list steps
uv run bm run tacoma-3505-e-g/viewer model      # needs bpy: specs -> deliverables/viewer/model.json
uv run bm run tacoma-3505-e-g/viewer video      # Node + FFmpeg + Chromium: route check, MP4, contact sheet
uv run bm run tacoma-3505-e-g/viewer check      # what CI runs: CPU only, no bpy
```

- `model.py` builds the specs with `bmodels.build --no-render`, loads them into one scene and exports a .glb with
  the spec metadata as glTF extras (`spec_id`, `status`, `trade`, `basis`, `source`, `level`). Furniture takes the
  level of the floor it stands on. The page fetches the .glb as base64 inside `model.json` because the claude.ai
  artifact host serves `.json` and not `.glb`. Regenerating gives the same bytes (checked 2026-12-14).
- `check.py` reads `model.json` without bpy and fails if any spec box is missing or differs in status, trade, level,
  position or size (0.01 in). After a spec change, run `model` and commit the new `model.json`.
- `route.cjs` samples the tour's camera path every 0.02 s and fails if the eye comes within 5 in of any interior or
  furniture box, or is less than 48 in above the surface below it. The `video` step runs it first.
- `walkthrough.cjs` records the tour with a virtual clock (`performance.now()` steps 1/24 s per frame), so slow
  software WebGL still gives an even 24 fps and every run gives the same frames. `make_video.sh` splits the frames
  over up to four browsers, encodes H.264 (CRF 21), makes the contact sheet and writes `validation.json` after a full
  decode. Three.js 0.147.0 and Playwright 1.63.0 are pinned in `package.json`.
- Large outputs go to Releases: `uv run bm publish tacoma-3505-e-g/viewer <file>` (see `release-assets.json`).

## The page

`deliverables/viewer/index.html` is hand-written (three.js r147 from jsDelivr, no build step). The tour is the
`TOUR` array between `/*TOUR-BEGIN*/` and `/*TOUR-END*/`: legs of camera keys `[eye, look-at]` in model inches
(x right from the street, y toward the rear with the front face at -274, z up from the main floor), a duration, an
optional `cut` (fade) and a caption. `route.cjs` and `walkthrough.cjs` evaluate that same block, so a route change
is checked against what the page plays. After editing it run `video`, look at the contact sheet, then publish the MP4.

## Limits

- Everything inside is inferred from photos; no room is measured. The lower level's location is inferred and conflicts
  with the exterior spec's slab on grade (see the flags in `tacoma-3505-e-g-interior-lower.yaml`).
- The walkthrough draws plain white ceilings so you don't see the underside of the floor above. The model has no
  ceilings. Window openings show the page background, not a view.
- Furniture is the seller's, as photographed, sized and placed by eye.
- Illustrative, not a contract document.
