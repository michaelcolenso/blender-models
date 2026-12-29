# 3505 E G St — 3D viewer and walkthrough

**An interactive model of the house and a 2-minute guided walkthrough through it**, inferred from the 16 MLS listing
photos. Nothing was measured and there are no drawings.

**Illustrative, not a contract document.** Every room size, the stair and the lower level are inferred. All the
furniture is the seller's, as photographed, sized and placed by eye.

![The walkthrough, one frame every 5 seconds: street, living room, rear-centre space, front room, kitchen, stair, bedrooms 1 to 3, lower level](walkthrough-contact-sheet.jpg)

## Downloads and files

- **Walkthrough video (MP4, 2:01, 1280 × 720, 24 fps): not published yet.** It is too large for git and goes to
  the GitHub release `tacoma-3505-e-g-viewer-2026-12-14`, which doesn't exist yet. To publish it, from a checkout
  with `gh` signed in:

  ```bash
  uv run bm run tacoma-3505-e-g/viewer video   # writes tacoma-3505-e-g-walkthrough.mp4 into this folder
  uv run bm publish tacoma-3505-e-g/viewer projects/tacoma-3505-e-g/deliverables/viewer/tacoma-3505-e-g-walkthrough.mp4
  ```

  Then commit [`release-assets.json`](../../products/viewer/release-assets.json), which `bm publish` fills in with
  the file's size and checksum, and replace this item with the download link `bm publish` prints.
- [`index.html`](index.html) and [`model.json`](model.json): the viewer. Serve the folder, then open
  http://127.0.0.1:8000/ (it loads three.js from jsDelivr, so it needs a connection):

  ```bash
  uv run python -m http.server 8000 -d projects/tacoma-3505-e-g/deliverables/viewer
  ```

- [`validation.json`](validation.json): frame count, full-decode result, and the route check (clearance from every
  wall, floor, stair and piece of furniture; lowest eye height).

## Using the viewer

Orbit and zoom the dollhouse, pick a floor, cut away the front walls, show or hide the furniture, and switch between
finish colours and **What's known**, which colours each piece by status. Tap any surface to see its source photo and
reasoning. **Walk through** starts the guided tour: play or pause, step back or forward by room, drag to look around,
and Exit returns to the dollhouse. With reduced motion set on the device, it jumps between rooms instead of gliding.

The walkthrough goes from the street, in at the front door, through the living room, the rear-centre space, the front
room and the kitchen. It then climbs the stair to bedrooms 1, 2 and 3 and goes down to the lower level's tiled room
and carpeted area. Each room's caption names the photos it comes from and what is assumed.

## What is shown, and what is not

| | Scaled from a photo (`provisional`) | Inferred (`assumed`) |
|---|---|---|
| Exterior shell | 75 | 8 |
| Upper floor | 13 | 35 |
| Main floor | 12 | 56 |
| Lower level | 0 | 22 |
| Furniture | 0 | 69 boxes (28 pieces) |

- **Lower level:** its location below the main floor is inferred and **conflicts with the exterior model**, which
  shows a slab on grade. Only a site visit can settle whether it exists.
- **Stair:** photo 05 shows its first risers. Its position and direction are assumed.
- **Ceilings:** the walkthrough draws plain white ones. The model has none.
- **Windows** are openings with no view outside.
- **Bathroom:** there is no bathroom photo, so its fixtures are a placeholder layout.

## Rebuild

```bash
uv run bm run tacoma-3505-e-g/viewer model   # needs bpy
uv run bm run tacoma-3505-e-g/viewer video   # Node, FFmpeg, Chromium
uv run bm run tacoma-3505-e-g/viewer check
```

See the [product README](../../products/viewer/README.md) for the steps and the tour format.
