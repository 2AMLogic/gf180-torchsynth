#!/usr/bin/env python3
"""Compare the measurements in two ``fpga-build-report.json`` files (DR-0017).

A match says nothing about the checkout state of either run; each report's
``git`` block records what was observed.

    rebuild_compare.py BASELINE_REPORT NEW_REPORT [--out JSON] [--check]

Checks the #80 synthesis and packing measurements, tool and device settings,
shim netlist digest, cycle schedule and RTL cycle-check output. Missing
measurements count as drift.

``--check`` is the check-only drift gate: exit ``0`` only when every compared
field is identical, ``1`` on any drift, ``2`` on a usage/parse error. It
simulates nothing and reads no build outputs; it only compares two committed
reports, so it can run in CI.

No tolerance exists anywhere: the toolchain is pinned
(``fpga/requirements.txt``) and Yosys is deterministic for identical inputs,
so any single-cell difference is real drift and must be quantified, not
absorbed.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ISSUE_80_REPORT = ("db787c6e33f17d04978be090a5b3351254c8c684:"
                   "fpga/reports/fpga-build-report.json")

COUNT_TABLES = {
    "synthesis_flat.raw_cell_types": "flat_cell",
    "synthesis_flat.cells": "summary",
    "synthesis_per_engine_standalone": "engine",
}
FIELDS_COMPARED = (
    *COUNT_TABLES, "engines_failed", "device", "device_capacity", "yosys",
    "nextpnr_banner", "python_packages_in_build_venv", "clock_constraint_mhz",
    "warnings", "place_and_route.nextpnr_exit", "place_and_route.utilisation_lines",
    "place_and_route.timing", "place_and_route.warning_count",
    "hashes_sha256.netlist_json", "cycles", "sim_cycle_check",
)


def _field(value, path, default=None):
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return default
        value = value[key]
    return value


def _head(report: dict) -> str:
    g = report.get("git", {})
    return "%s@%s%s" % (g.get("branch"), g.get("head"),
                        "-dirty" if g.get("dirty") else "")


def compare_reports(baseline: dict, new: dict) -> dict:
    """One comparison record; ``drift`` lists every differing field."""

    drift = []

    def num_block(kind, base, cur):
        for key in sorted(set(base) | set(cur)):
            b, c = base.get(key), cur.get(key)
            if b is None:
                drift.append("%s:+%s" % (kind, key))
            elif c is None:
                drift.append("%s:-%s" % (kind, key))
            elif b != c:
                drift.append("%s:%s" % (kind, key))

    missing = object()
    for field in FIELDS_COMPARED:
        old = _field(baseline, field, missing)
        current = _field(new, field, missing)
        if old is missing or current is missing:
            drift.append(field)
        elif field in COUNT_TABLES:
            if isinstance(old, dict) and isinstance(current, dict):
                num_block(COUNT_TABLES[field], old, current)
            else:
                drift.append(field)
        # Neither historical log contains a nextpnr version banner. Both
        # reports record null there and identify nextpnr in the package list.
        elif old != current or (field != "nextpnr_banner" and old in (None, "not run")):
            drift.append(field)

    old_cells = _field(baseline, "synthesis_flat.raw_cell_types") or {}
    new_cells = _field(new, "synthesis_flat.raw_cell_types") or {}
    return {
        "baseline": {"git_head": _head(baseline),
                     "decision_record": baseline.get("decision_record")},
        "rebuild": {"git_head": _head(new),
                    "decision_record": new.get("decision_record")},
        "flat_cell_counts": {
            key: {"baseline": old_cells.get(key), "rebuild": new_cells.get(key)}
            for key in sorted(set(old_cells) | set(new_cells))
        } if isinstance(old_cells, dict) and isinstance(new_cells, dict) else {},
        "fields_compared": list(FIELDS_COMPARED),
        "drift": drift,
        "verdict": "identical" if not drift else "drift",
        "nondeterminism_sources": (
            "none observed across the compared measurements. Toolchain "
            "pinned by fpga/requirements.txt and installed by build.sh env"
            if not drift else
            "see drift list; quantify before reusing any #80 number"),
    }


def compare_issue80_rebuild(root: Path, report: dict) -> dict:
    """Read the original #80 report from git, independently of the output tree."""
    baseline = subprocess.check_output(["git", "show", ISSUE_80_REPORT], cwd=root)
    return dict(compare_reports(json.loads(baseline), report),
                baseline_report=ISSUE_80_REPORT)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--out", type=Path, default=None,
                        help="write the comparison record here (JSON)")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 on any drift (check-only mode)")
    args = parser.parse_args(argv)
    try:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        new = json.loads(args.new.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print("rebuild_compare: cannot parse reports: %s" % error,
              file=sys.stderr)
        return 2
    record = compare_reports(baseline, new)
    text = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print("rebuild %s vs %s: %s%s"
          % (record["rebuild"]["git_head"],
             record["baseline"]["git_head"], record["verdict"],
             "" if not record["drift"] else
             " (%s)" % ", ".join(record["drift"][:10])))
    if args.check and record["drift"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
