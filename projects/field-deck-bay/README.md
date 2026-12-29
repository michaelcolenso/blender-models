# Field deck bay (site photos 313, 316, 319, 320)

**Purpose:** existing-conditions model of one stacked deck bay (three levels, two projecting decks with wood guards),
built from four site photos. No drawings and no field measurements, so nothing is confirmed. Use it for visualization
and planning, not for ordering material or for a scope quantity. Method and accuracy: [takeoff](takeoff/README.md).

## Sources
Inventory in `sources/manifest.json` (sheet, detail, revision, scale, photo IDs). Files are not committed.

## Specs
`specs/*.yaml` — one per area or detail. Every element is `confirmed` (with `source`), `provisional`
(with `source` + reference/tolerance) or `assumed` (with `basis`). Build and verify:

```bash
uv run bm check
uv run bm build field-deck-bay            # all specs; or field-deck-bay/<spec>
```

## Products
`products/<name>/product.yaml` declares bespoke pipelines (film, viewer, report) and their steps:
`uv run bm run field-deck-bay/<name> <step>`.

## Releases
Outputs over 1 MB go to GitHub Releases, not git: `uv run bm publish field-deck-bay/<product> <files…>` uploads them, records checksums in the product's `release-assets.json`, keeps the local copies out of git, and prints links for the deliverable README. `uv run bm assets pull <manifest>` restores them.
