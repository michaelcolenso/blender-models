"""Command-line entry point for the Construction Intelligence Engine (`python -m cie ...`)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .model import ProjectState
from .validate import validate_project_state, validate_schema


def cmd_validate(paths: list[Path]) -> int:
    failed = False
    for path in paths:
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f"FAIL {path}: unreadable JSON ({exc})")
            failed = True
            continue
        errors = validate_schema(data)
        if not errors:
            try:
                errors = validate_project_state(ProjectState.from_dict(data))
            except (KeyError, TypeError, ValueError) as exc:
                errors = [f"deserialization error: {exc}"]
        if errors:
            print(f"FAIL {path}")
            for err in errors:
                print(f"  - {err}")
            failed = True
        else:
            print(f"ok   {path}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m cie")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_val = sub.add_parser("validate", help="Validate project-state JSON against schema and CIE rules")
    p_val.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "validate":
        return cmd_validate(args.paths)
    return 1


if __name__ == "__main__":
    sys.exit(main())
