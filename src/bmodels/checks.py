"""Repo checks behind `bm check`: spec provenance, site/product metadata, file sizes, markdown links, ruff lint."""
import fnmatch
import json
import re
import subprocess
import sys

import yaml

from bmodels import project, spec
from bmodels.paths import ROOT

CONFIG = ROOT / ".bmcheck.yaml"
LINK = re.compile(r'\]\(<?([^)\s>]+)>?(?:\s+"[^"]*")?\)')


def config():
    return yaml.safe_load(CONFIG.read_text()) if CONFIG.exists() else {}


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")


def specs():
    errors = []
    for sp in project.all_specs():
        try:
            errs = spec.check(spec.load(sp))
        except (yaml.YAMLError, KeyError, TypeError, AttributeError) as e:  # malformed YAML / missing top-level keys
            errs = [f"unreadable: {e}"]
        errors += [f"{sp.relative_to(ROOT)}: {e}" for e in errs]
    return errors


def cie_states():
    from cie.model import ProjectState
    from cie.validate import validate_project_state, validate_schema

    errors = []
    for path in sorted((ROOT / "projects").glob("*/state/project-state.json")):
        rel = path.relative_to(ROOT)
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as e:
            errors.append(f"{rel}: unreadable JSON: {e}")
            continue
        schema_errs = validate_schema(data)
        if schema_errs:
            errors += [f"{rel}: {e}" for e in schema_errs]
            continue
        try:
            errs = validate_project_state(ProjectState.from_dict(data))
        except (KeyError, TypeError, ValueError) as e:
            errs = [f"invalid state: {e}"]
        errors += [f"{rel}: {e}" for e in errs]
    return errors


def product_specs():
    from bmodels import product_checks
    return product_checks.check_all(ROOT)


def metadata():
    errors = []
    refs = {p.ref for s in project.sites() for p in s.products}
    for s in project.sites():
        if not s.meta.get("name"):
            errors.append(f"{s.dir.relative_to(ROOT)}/project.yaml: needs 'name'")
        for p in s.products:
            where = f"{p.dir.relative_to(ROOT)}/product.yaml"
            if not p.meta.get("kind"):
                errors.append(f"{where}: needs 'kind'")
            steps = p.meta.get("steps") or {}
            if not isinstance(steps, dict) or not steps:
                errors.append(f"{where}: needs 'steps' (name -> command or list of commands)")
            elif "check" not in steps and not p.meta.get("check_unavailable"):
                errors.append(f"{where}: needs a `check` step (CPU, no source PDFs; CI runs it) "
                              "or `check_unavailable: <reason>`")
            deps = p.meta.get("depends_on") or []
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                errors.append(f"{where}: 'depends_on' must be a list of <site>/<product> refs")
            else:
                errors += [f"{where}: depends_on '{d}' is not a product" for d in deps if d not in refs or d == p.ref]
            for name, cmd in (steps.items() if isinstance(steps, dict) else []):
                if not (isinstance(cmd, str) or (isinstance(cmd, list) and all(isinstance(c, str) for c in cmd))):
                    errors.append(f"{where}: step '{name}' must be a command or list of commands")
    return errors


def changed_files(staged=False, base=None):
    """(status, path) for added (A) or modified (M) files: staged ones, or the diff since base."""
    if staged:
        out = _git("diff", "--cached", "--name-status", "--diff-filter=AM")
    elif base:
        out = _git("diff", "--name-status", "--diff-filter=AM", f"{base}...HEAD")
    else:
        return []
    return [tuple(line.split("\t", 1)) for line in out if line]


def large_files(files):
    """Files over the limit. Updates to files already in Git LFS pass; new ones go to Releases."""
    cfg = config()
    limit = cfg.get("large_file_mb", 1) * 1024 * 1024
    allow = cfg.get("large_file_allow") or []
    errors = []
    for status, f in (x if isinstance(x, tuple) else ("A", x) for x in files):
        p = ROOT / f
        if not p.is_file() or p.stat().st_size <= limit or any(fnmatch.fnmatch(f, g) for g in allow):
            continue
        if status == "M" and _git("check-attr", "filter", "--", f)[0].endswith(": lfs"):
            continue
        errors.append(f"{f}: {p.stat().st_size / 1e6:.1f} MB — publish with `bm publish <site>/<product> <file>` "
                      "and link the release, or add to large_file_allow in .bmcheck.yaml with a reason")
    return errors


def links():
    allow = set(config().get("broken_link_allow") or [])
    errors = []
    for f in _git("ls-files", "*.md"):
        if not f or f in allow or f.startswith("templates/"):  # templates hold {{placeholder}} links
            continue
        path = ROOT / f
        if not path.is_file():
            continue
        text = re.sub(r"```.*?```", "", path.read_text(errors="ignore"), flags=re.DOTALL)
        for m in LINK.finditer(text):
            url = m.group(1)
            if re.match(r"[a-z][a-z0-9+.-]*:", url) or url.startswith("#"):
                continue
            target = url.split("#")[0].split("?")[0]
            if target and not (ROOT / f).parent.joinpath(target).exists():
                errors.append(f"{f}: broken link {url}")
    return errors


def lint(paths=("src", "tests")):
    """Run ruff over shared code and tests (configured in pyproject.toml)."""
    p = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--output-format=concise", *paths],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if p.returncode == 0:
        return []
    lines = [line for line in (p.stdout + "\n" + p.stderr).splitlines() if line.strip()]
    return lines or [f"ruff exited with code {p.returncode}"]
