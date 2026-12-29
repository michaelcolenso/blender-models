# Takeoff from photos

`fit_cameras.py` holds every pixel measurement and solves the P319 and P313 cameras together with the bay
dimensions. Results are in `fit_cameras.json`. scipy is not a repo dependency, so run it with:

```bash
uv run --no-project --with scipy --with numpy python projects/field-deck-bay/takeoff/fit_cameras.py
```

- **Scale:** the only fixed length is the temporary plywood in P313, taken as 96 in long.
- **Fit:** 3.7 px rms over both photos, 12.4 px worst point.
- **Independent check:** the sliding door solves to 114.9 in glass to glass with the glass top at 80.6 in, which suits a
  standard 10'-0" x 6'-8" unit. Door size was not an input.
- **Sensitivity:** moving the plywood 0 to 14 in behind the deck edge changes the dimensions by about 0.3%.

| Dimension | Solved (in) | 1 sigma from the fit |
|---|---|---|
| Recess width | 235.6 | 2.6 |
| Deck width | 274.0 | not solved separately (ends 2.1 and 3.2) |
| Floor to floor | 109.4 | 2.0 |
| Deck projection past the wall | 32.5 | 7.3 |
| Recess depth | 53.9 | 9.9 |

The sigmas describe the pixel fit only. They do not cover a wrong plywood assumption.

`photo_match.py` projects the built model onto P319 (overlay) and renders it from the same camera.
