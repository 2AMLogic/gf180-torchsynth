#!/usr/bin/env python3
"""Stdlib-only parallel unittest runner across test modules.

Discovers every test module under ``--start-dir`` matching ``--pattern``
(matching ``python -m unittest discover`` semantics, including putting
``--start-dir`` on ``sys.path``, honouring ``load_tests``, and running
module/class fixtures once per module/class) and executes each module in an
isolated worker process via ``concurrent.futures.ProcessPoolExecutor``.

Fails closed: zero discovered tests, module import/load errors, worker
crashes, test failures, errors, or unexpected successes all exit non-zero.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import fnmatch
import io
import os
import sys
import time
import unittest
from pathlib import Path

#: Scheduling hint only (Longest Processing Time first on multi-core runners).
#: Never filters or omits tests; every discovered module always runs.
_SCHEDULE_FIRST = (
    "test_oneshot_voice.py",
    "test_square_saw_vco_engine.py",
    "test_holdout_seal.py",
    "test_mutations_timing_runtime.py",
    "test_mutations_signal.py",
    "test_normalization_replay_engine.py",
    "test_noise_stream.py",
    "test_mod_matrix_engine.py",
    "test_directed_trace_paths.py",
    "test_envelope_estimators.py",
)


def _discover_module_files(start_dir: Path, pattern: str) -> list[Path]:
    """Return every test file under ``start_dir`` matching ``pattern`` in the
    same package tree ``unittest discover`` traverses."""

    found: list[Path] = []

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            if entry.is_file() and fnmatch.fnmatch(entry.name, pattern):
                found.append(entry)
            elif (
                entry.is_dir()
                and entry.name != "__pycache__"
                and (entry / "__init__.py").is_file()
            ):
                walk(entry)

    walk(start_dir)
    return found


def _schedule_order(files: list[Path]) -> list[Path]:
    rank = {name: i for i, name in enumerate(_SCHEDULE_FIRST)}
    return sorted(files, key=lambda p: (rank.get(p.name, len(rank)), str(p)))


def _run_module(args: tuple[str, str, str, int]) -> dict:
    """Discover and execute a single test file inside an isolated process."""

    start_dir, rel_dir, filename, verbosity = args
    start_path = str(Path(start_dir).resolve())
    if start_path not in sys.path:
        sys.path.insert(0, start_path)

    target_dir = str((Path(start_dir) / rel_dir).resolve())
    t0 = time.monotonic()
    stream = io.StringIO()
    loader = unittest.TestLoader()
    suite = loader.discover(
        start_dir=target_dir,
        pattern=filename,
        top_level_dir=start_path,
    )
    discovered = suite.countTestCases()
    runner = unittest.TextTestRunner(
        stream=stream,
        verbosity=verbosity,
        buffer=False,
    )
    result = runner.run(suite)
    elapsed = time.monotonic() - t0
    return {
        "module": str(Path(rel_dir) / filename) if rel_dir != "." else filename,
        "discovered": discovered,
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
        "ok": result.wasSuccessful() and discovered > 0,
        "elapsed": elapsed,
        "output": stream.getvalue(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "-s", "--start-dir", default="tests",
        help="directory to start discovery (default: tests)",
    )
    parser.add_argument(
        "-p", "--pattern", default="test_*.py",
        help="pattern to match test files (default: test_*.py)",
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=None,
        help="worker process count (default: os.cpu_count())",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="verbose per-test output",
    )
    args = parser.parse_args(argv)
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be >= 1")

    start_dir = Path(args.start_dir).resolve()
    if not start_dir.is_dir():
        print(f"ERROR: start directory does not exist: {start_dir}", file=sys.stderr)
        return 1

    files = _discover_module_files(start_dir, args.pattern)
    if not files:
        print(
            f"ERROR: no test files matching {args.pattern!r} under {start_dir}",
            file=sys.stderr,
        )
        return 1

    jobs = args.jobs if args.jobs is not None else max(1, os.cpu_count() or 1)
    verbosity = 2 if args.verbose else 1
    scheduled = _schedule_order(files)
    tasks = [
        (
            str(start_dir),
            str(path.parent.relative_to(start_dir)),
            path.name,
            verbosity,
        )
        for path in scheduled
    ]

    t0 = time.monotonic()
    results_by_module: dict[str, dict] = {}
    worker_count = min(jobs, len(tasks))
    with concurrent.futures.ProcessPoolExecutor(max_workers=worker_count) as pool:
        for res in pool.map(_run_module, tasks):
            results_by_module[res["module"]] = res

    wall = time.monotonic() - t0
    ordered = [results_by_module[k] for k in sorted(results_by_module)]

    total_discovered = sum(r["discovered"] for r in ordered)
    total_run = sum(r["tests_run"] for r in ordered)
    total_fail = sum(r["failures"] for r in ordered)
    total_err = sum(r["errors"] for r in ordered)
    total_skip = sum(r["skipped"] for r in ordered)
    total_xfail = sum(r["expected_failures"] for r in ordered)
    total_xpass = sum(r["unexpected_successes"] for r in ordered)
    failed_modules = [r for r in ordered if not r["ok"]]

    for res in ordered:
        if args.verbose or not res["ok"]:
            sys.stderr.write(f"=== {res['module']} ({res['elapsed']:.2f}s) ===\n")
            sys.stderr.write(res["output"])
            if not res["output"].endswith("\n"):
                sys.stderr.write("\n")

    if failed_modules:
        sys.stderr.write("\nFAILED MODULES:\n")
        for res in failed_modules:
            sys.stderr.write(
                f"  - {res['module']}: discovered={res['discovered']} "
                f"run={res['tests_run']} failures={res['failures']} "
                f"errors={res['errors']} "
                f"unexpected_successes={res['unexpected_successes']}\n"
            )

    summary_parts = [
        f"Ran {total_run} tests ({total_discovered} discovered) across "
        f"{len(ordered)} modules in {wall:.2f}s ({worker_count} workers)"
    ]
    extras = []
    if total_fail:
        extras.append(f"failures={total_fail}")
    if total_err:
        extras.append(f"errors={total_err}")
    if total_skip:
        extras.append(f"skipped={total_skip}")
    if total_xfail:
        extras.append(f"expected failures={total_xfail}")
    if total_xpass:
        extras.append(f"unexpected successes={total_xpass}")
    status = "OK" if (not failed_modules and total_discovered > 0) else "FAILED"
    suffix = f" ({', '.join(extras)})" if extras else ""
    sys.stderr.write(f"\n{'-' * 70}\n{summary_parts[0]}\n\n{status}{suffix}\n")
    return 0 if (not failed_modules and total_discovered > 0) else 1


if __name__ == "__main__":
    sys.exit(main())
