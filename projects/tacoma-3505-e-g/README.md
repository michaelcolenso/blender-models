# 3505 E G St, Tacoma WA (listing photos)

**Purpose:** massing model of the existing exterior shell of a two-story single-family house, built from the MLS
listing photos (NWMLS 2458543) for visualization. Not a survey: no drawings and no site visit. One near-frontal
photo is scaled through an assumed 7 in siding exposure, and the depth, roof pitch, rear and right side are assumed.
See `specs/tacoma-3505-e-g-existing.yaml` (`assumptions`, `field_verify`, `flags`) and the hand takeoff in
`takeoff/tacoma-3505-e-g.json`.

**Interior** (architecture only, no furniture or contents): one spec per floor, in the shell's frame so they stack
on it: `specs/tacoma-3505-e-g-interior-lower.yaml`, `-interior-main.yaml` and `-interior-upper.yaml`. The listing has
no floor plan, so the room arrangement is read from the interior photos (P02-P14) and every room size is an
assumption fitted inside the shell. Only the front wall and its openings (P00) and the living-room partition at the
front door (P04) are located from a photo. The lower level is inferred: P12-P14 show a windowless tiled room with a
second stair. Its `flags` record that this conflicts with the shell's slab-on-grade massing. Field-verify before
using any room dimension.

**Furniture** (separate spec, `specs/tacoma-3505-e-g-furniture.yaml`): the main pieces the listing photos show
(sofas, beds, desks, cabinets, crates), each simplified to a few boxes and placed in the interior specs' frame. All
are `assumed`: a photo shows each piece, but its size is typical and its position is estimated by eye. It was the
seller's furniture and shows how the rooms were used, not what conveys with the house.

## Sources
Inventory in `sources/manifest.json` (sheet, detail, revision, scale, photo IDs). Files are not committed.

## Specs
`specs/*.yaml` — one per area or detail. Every element is `confirmed` (with `source`), `provisional`
(with `source` + reference/tolerance) or `assumed` (with `basis`). Build and verify:

```bash
uv run bm check
uv run bm build tacoma-3505-e-g            # all specs; or tacoma-3505-e-g/<spec>
```

## Products
`products/<name>/product.yaml` declares bespoke pipelines (film, viewer, report) and their steps:
`uv run bm run tacoma-3505-e-g/<name> <step>`.

- [`viewer`](products/viewer/README.md): interactive 3D viewer of the shell, floors and furniture, with a guided
  first-person walkthrough and its MP4 ([deliverable](deliverables/viewer/README.md)).

## Releases
Outputs over 1 MB go to GitHub Releases, not git: `uv run bm publish tacoma-3505-e-g/<product> <files…>` uploads them, records checksums in the product's `release-assets.json`, keeps the local copies out of git, and prints links for the deliverable README. `uv run bm assets pull <manifest>` restores them.
