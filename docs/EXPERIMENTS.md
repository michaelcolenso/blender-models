# Experiment log

This repo is a testbed. An experiment that leaves outputs but no conclusion has to be run again, so every
product and every workflow trial gets one entry here: what was tried, what it cost, and whether to keep it.

Rules:

- One entry per experiment, added when it ends, not when it starts.
- The verdict is the owner's call. Agents fill in the facts and leave the verdict blank.
- Costs are measured or marked `not recorded`; never estimated after the fact as if measured.
- `keep` means it goes into the repeatable workflow. `kill` means stop maintaining it (delete or archive).
  `fold` means the idea survives but moves into `src/bmodels/`.

## Template

```markdown
### <date> <site>/<product or trial name>
- **Question:** what this was meant to find out.
- **Inputs:** documents and their quality (sheet count, dimensioned or NTS, photos).
- **Method:** the path taken, in one or two lines.
- **Cost:** hours of attention, compute (CPU/GPU hours, RunPod spend), number of iterations.
- **Result:** what came out, and how it was verified (checks, visual review, field measurement).
- **Used by:** who outside saw or used it, and what decision it informed. `nobody yet` is a valid answer.
- **Verdict:** keep | kill | fold, and one sentence why.
```

## Existing work, verdicts recorded (2026-12-23)

Facts are from each `product.yaml`. Cost and use were not recorded at the time; verdicts recorded by owner triage on 2026-12-23.

| Experiment | What it tried | Verdict | Why |
|---|---|---|---|
| highland/water | Unit 107 domestic-water pipe model from P3.02/P4.01, 3D viewer and review | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/risers | Existing risers and mains traced from drawings, proposed PEX-A replacement, review renders | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/exterior | Exterior massing study from drawings and photos | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/exterior-reconciliation | Source controls and native Blender rebuild compared with historical delivery records | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/installation | Repipe installation method model, 90-second film, immersive and studio cuts | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/repipe | Parallel-install, unit-by-unit cutover sequence (interactive page and MP4) | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/showcase | One Model: a Blender 5.3 showcase film on the generalized Highland massing (shot list and proof renders) | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| highland/walkthrough | Lobby-to-corridor walkthrough: drone tour, native Blender film, archviz stills, RunPod cinema cut | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| meydenbauer-b/underslab | Under-slab waste re-pipe bid model: takeoff, slab allowance, realism views, 4D films | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| meydenbauer-b/agency-film | 75-second presentation film of the re-pipe approach | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| meydenbauer-b/explorer | Evidence-first interactive explorer on the CIE state | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| meydenbauer-b/b101-review | B-101 v4 acceptance review and v4.1 revision | `kill` | Owner triage (2026-12-23): archived / removed |
| meydenbauer-b/vdc-recovery | Recovered VDC and B101 v4 data reconciled against canonical state | `kill` | Owner triage (2026-12-23): archived / removed (adopted VDC scope CSVs moved to `state/vdc_scope/`) |
| tacoma-3505-e-g/viewer | Multi-spec GLB assembly and interactive three.js viewer for 3505 E G St | `keep` | Owner triage (2026-12-23): maintain as part of repeatable workflow |
| spec pipeline (`bm build`) | YAML spec → verified model, review renders, report, CIE state, range-aware QTO; 11 specs across 5 sites | `keep` | Owner triage (2026-12-23): core repeatable workflow |
| CIE kernel (`src/cie/`) | One canonical state feeding takeoff, model, explorer and film; Meydenbauer + spec-driven sites (`qp-cottage-a` committed, auto-emitted by `bm build` / `bm cie-export`) | `keep` | Owner triage (2026-12-23): core repeatable workflow |

## Entries

None yet. The first should be the cold run in [COLD_RUN.md](COLD_RUN.md).
