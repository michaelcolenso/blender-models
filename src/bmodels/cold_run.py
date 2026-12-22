"""Generate a docs/COLD_RUN.md result table from a site's specs, build reports, and field CSV."""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

from bmodels import spec as spec_mod
from bmodels.paths import BUILD, PROJECTS


def count_spec_provenance(spec_data: dict) -> dict[str, int]:
    """Count confirmed / provisional / assumed geometry items in any spec kind."""
    counts = {"confirmed": 0, "provisional": 0, "assumed": 0}
    if "items" in spec_data:
        groups = spec_data.get("groups") or {}
        for item in spec_data.get("items") or []:
            st = (groups.get(item.get("group")) or {}).get("status")
            if st in counts:
                counts[st] += 1
        return counts

    for elem in spec_data.get("elements") or []:
        etype = elem.get("type")
        if etype == "detail":
            for comp in elem.get("components") or []:
                st = comp.get("status")
                if st in counts:
                    counts[st] += 1
        elif etype == "house":
            prov = elem.get("provenance") or {}
            for part in spec_mod.HOUSE_PARTS:
                st = (prov.get(part) or {}).get("status", "provisional")
                if st in counts:
                    counts[st] += 1
            for opening in elem.get("openings") or []:
                st = opening.get("status", "provisional")
                if st in counts:
                    counts[st] += 1
        else:
            st = elem.get("status")
            if st in counts:
                counts[st] += 1
    return counts


def _declared_doc_check_count(spec_data: dict) -> int:
    if spec_mod.kind(spec_data) == "room":
        return 0  # room checks are internal consistency / builder fidelity only
    count = len(spec_data.get("checks") or [])
    if isinstance(spec_data.get("qto_checks"), dict):
        count += len(spec_data["qto_checks"])
    return count


def _is_doc_driven_check(chk: dict, spec_kind: str) -> bool:
    if spec_kind == "room":
        return False
    src = str(chk.get("source") or "").strip()
    return bool(src) and src not in ("—", "-", "render")


def load_field_csv(path: Path) -> list[dict]:
    """Read field measurements CSV (`label,model_in,field_in[,tolerance_in]`)."""
    rows: list[dict] = []
    with Path(path).open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"{path}: CSV has no header row")
        fields = {f.strip().lower(): f for f in reader.fieldnames}
        for req in ("label", "model_in", "field_in"):
            if req not in fields:
                raise ValueError(f"{path}: missing required column '{req}'")
        tol_key = fields.get("tolerance_in") or fields.get("tol_in")

        for idx, raw in enumerate(reader, start=2):
            label = (raw[fields["label"]] or "").strip()
            if not label:
                continue
            try:
                model_in = float(raw[fields["model_in"]])
                field_in = float(raw[fields["field_in"]])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{idx}: model_in and field_in must be numbers") from exc
            tol_in = None
            if tol_key and (raw.get(tol_key) or "").strip():
                try:
                    tol_in = float(raw[tol_key])
                except ValueError as exc:
                    raise ValueError(f"{path}:{idx}: tolerance_in must be a number") from exc
                if tol_in <= 0:
                    raise ValueError(f"{path}:{idx}: tolerance_in must be > 0")
            delta_in = round(field_in - model_in, 4)
            abs_delta_in = round(abs(delta_in), 4)
            rows.append({
                "label": label,
                "model_in": model_in,
                "field_in": field_in,
                "delta_in": delta_in,
                "abs_delta_in": abs_delta_in,
                "tolerance_in": tol_in,
                "within_tol": (abs_delta_in <= tol_in) if tol_in is not None else None,
            })
    return rows


def summarize_field_deltas(rows: list[dict]) -> dict:
    """Compute max/median absolute delta and tolerance pass rate for field measurements."""
    if not rows:
        return {
            "count": 0,
            "max_abs_in": None,
            "median_abs_in": None,
            "within_tol_count": 0,
            "checked_tol_count": 0,
            "rows": [],
        }
    abs_deltas = [r["abs_delta_in"] for r in rows]
    checked = [r for r in rows if r["within_tol"] is not None]
    passed = [r for r in checked if r["within_tol"]]
    return {
        "count": len(rows),
        "max_abs_in": round(max(abs_deltas), 4),
        "median_abs_in": round(float(statistics.median(abs_deltas)), 4),
        "within_tol_count": len(passed),
        "checked_tol_count": len(checked),
        "rows": rows,
    }


def summarize_site(
    site: str,
    *,
    field_csv: Path | None = None,
    projects_dir: Path = PROJECTS,
    build_dir: Path = BUILD,
) -> dict:
    """Collect spec provenance, build check results, and optional field deltas for a site."""
    site_dir = Path(projects_dir) / site
    if not site_dir.is_dir():
        raise FileNotFoundError(f"site '{site}' not found under {projects_dir}")

    meta = spec_mod.load(site_dir / "project.yaml") if (site_dir / "project.yaml").exists() else {}
    manifest_path = site_dir / "sources" / "manifest.json"
    manifest_files = []
    if manifest_path.exists():
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(raw_manifest, dict):
            manifest_files = raw_manifest.get("files") or raw_manifest.get("sources") or []
        elif isinstance(raw_manifest, list):
            manifest_files = raw_manifest

    totals = {"confirmed": 0, "provisional": 0, "assumed": 0}
    spec_rows = []
    declared_doc_checks = 0
    doc_passed = 0
    doc_total = 0
    internal_passed = 0
    internal_total = 0
    built_specs = 0
    source_ids: set[str] = set()

    for sp in sorted((site_dir / "specs").glob("*.yaml")):
        data = spec_mod.load(sp)
        skind = spec_mod.kind(data)
        counts = count_spec_provenance(data)
        for k, v in counts.items():
            totals[k] += v
        declared_doc_checks += _declared_doc_check_count(data)
        for src in data.get("sources") or []:
            if isinstance(src, dict) and src.get("id"):
                source_ids.add(str(src["id"]))

        report_path = Path(build_dir) / site / sp.stem / "report.json"
        rep_doc_passed = None
        rep_doc_total = None
        rep_int_passed = None
        rep_int_total = None
        if report_path.exists():
            rep = json.loads(report_path.read_text(encoding="utf-8"))
            checks_list = rep.get("checks") or []
            doc_list = [c for c in checks_list if _is_doc_driven_check(c, skind)]
            int_list = [c for c in checks_list if not _is_doc_driven_check(c, skind)]
            rep_doc_total = len(doc_list)
            rep_doc_passed = sum(1 for c in doc_list if c.get("ok"))
            rep_int_total = len(int_list)
            rep_int_passed = sum(1 for c in int_list if c.get("ok"))
            doc_passed += rep_doc_passed
            doc_total += rep_doc_total
            internal_passed += rep_int_passed
            internal_total += rep_int_total
            built_specs += 1

        spec_rows.append({
            "name": sp.stem,
            "kind": skind,
            "reviewed": bool(data.get("review")),
            "provenance": counts,
            "doc_passed": rep_doc_passed,
            "doc_total": rep_doc_total,
            "internal_passed": rep_int_passed,
            "internal_total": rep_int_total,
        })

    products = sorted(p.parent.name for p in (site_dir / "products").glob("*/product.yaml"))
    field_summary = summarize_field_deltas(load_field_csv(field_csv)) if field_csv is not None else None

    return {
        "site": site,
        "name": meta.get("name", site),
        "scope": meta.get("scope", ""),
        "manifest_count": len(manifest_files),
        "spec_source_count": len(source_ids),
        "specs": spec_rows,
        "products": products,
        "provenance": totals,
        "checks": {
            "declared": declared_doc_checks,
            "doc_passed": doc_passed,
            "doc_total": doc_total,
            "internal_passed": internal_passed,
            "internal_total": internal_total,
            "built_specs": built_specs,
            "total_specs": len(spec_rows),
        },
        "field": field_summary,
    }


def render_markdown(summary: dict) -> str:
    """Format a cold-run summary into the docs/COLD_RUN.md Result table."""
    prov = summary["provenance"]
    chk = summary["checks"]
    site_scope = summary["name"]
    if summary["scope"]:
        site_scope = f"{site_scope} — {summary['scope']}"

    docs_str = f"{summary['manifest_count']} manifest file(s), {summary['spec_source_count']} spec source id(s)"
    prov_str = f"{prov['confirmed']} confirmed / {prov['provisional']} provisional / {prov['assumed']} assumed"

    if chk["built_specs"]:
        checks_str = (
            f"{chk['doc_passed']}/{chk['doc_total']} document-driven passing "
            f"({chk['built_specs']}/{chk['total_specs']} spec(s) built; {chk['declared']} declared"
        )
        if chk["internal_total"]:
            checks_str += f"; {chk['internal_passed']}/{chk['internal_total']} builder/internal)"
        else:
            checks_str += ")"
    else:
        checks_str = f"{chk['declared']} declared (run `bm build {summary['site']}` to populate pass counts)"

    field = summary["field"]
    if field and field["count"]:
        parts = []
        for r in field["rows"]:
            sign = "+" if r["delta_in"] > 0 else ""
            tol_tag = ""
            if r["tolerance_in"] is not None:
                tol_tag = " [PASS]" if r["within_tol"] else f" [FAIL > ±{r['tolerance_in']:g} in]"
            parts.append(
                f"{r['label']}: model {r['model_in']:g} in, field {r['field_in']:g} in "
                f"({sign}{r['delta_in']:g} in){tol_tag}"
            )
        field_deltas_str = "; ".join(parts)
        stats_str = f"max {field['max_abs_in']:g} in, median {field['median_abs_in']:g} in (n={field['count']})"
        if field["checked_tol_count"]:
            stats_str += f"; {field['within_tol_count']}/{field['checked_tol_count']} within spec tolerance"
    else:
        field_deltas_str = ""
        stats_str = ""

    lines = [
        f"# Cold run result — {summary['site']}",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Site and scope | {site_scope} |",
        f"| Documents (sheets, dimensioned or NTS, photos) | {docs_str} |",
        "| Attention hours, stages 1 to 6 | |",
        "| Wall hours, stages 1 to 6 | |",
        f"| Elements: confirmed / provisional / assumed | {prov_str} |",
        f"| Document-driven checks passing | {checks_str} |",
        "| Code reused unchanged from `src/bmodels/` (modules) | |",
        "| Code copied from product folders (files, lines) | |",
        "| New code written (lines) | |",
        "| Friction-log entries | |",
        f"| Field deltas: each measured dimension, model value, field value, difference | {field_deltas_str} |",
        f"| Largest and median absolute field delta (in) | {stats_str} |",
        "| Assumed items upgraded or corrected by the field check | |",
        "| Outside person who used the stage-8 output, and what they did with it | |",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bm cold-run",
        description="Populate a docs/COLD_RUN.md result table from a site's specs, build reports, and field CSV.",
    )
    parser.add_argument("site", help="Site folder name under projects/")
    parser.add_argument(
        "--field-csv",
        type=Path,
        default=None,
        help="Optional CSV of physical measurements (columns: label,model_in,field_in[,tolerance_in])",
    )
    parser.add_argument("--out", type=Path, default=None, help="Write Markdown table to this path")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON instead of Markdown")
    args = parser.parse_args(argv)

    try:
        summary = summarize_site(args.site, field_csv=args.field_csv)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    output = json.dumps(summary, indent=2) + "\n" if args.json else render_markdown(summary)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
