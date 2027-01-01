"""cocotb lane: mod matrix + endpoint-aligned upsample vs golden vectors (#388).

Covers the sample-exact RTL-vs-vector check only (matrix words, audio
streams, audio digests). The reset/replay, op-budget and RTL-mutation stages
of ``tb/run_tb.py modmatrix`` are not covered.
"""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import cocotb

from klt_lane import lane_modmatrix
from klt_lane import run_tb as rt
from klt_lane import RtlMismatch, wait_for_bench

WORKDIR = Path.cwd()

_formats = rt.AcceptedFormats()
_fcp = rt.FixedControlPath(_formats.control_spec)
VECTORS = rt.mm_load_vectors()
CASE_IDS = sorted(VECTORS)
CASES = {
    case_id: rt.mm_derive_case(_fcp, _formats, VECTORS[case_id])
    for case_id in CASE_IDS
}
for _run, _case_id in enumerate(CASE_IDS):
    rt.mm_write_case(WORKDIR, _run, CASES[_case_id])
(WORKDIR / "runs.txt").write_text("%d\n" % len(CASE_IDS), encoding="utf-8")


@cocotb.test()
async def test_modmatrix_sample_exact(dut):
    """Every committed mod-matrix vector: matrix + upsampled audio exact."""
    await wait_for_bench(dut)
    captures = lane_modmatrix.mm_read_captures(WORKDIR, len(CASE_IDS))
    failed = []
    log = io.StringIO()
    for run, case_id in enumerate(CASE_IDS):
        capture, case = captures[run], CASES[case_id]
        matrix = capture["matrix"]
        if (len(matrix) != len(next(iter(case["matrix"].values())))
                or any(len(row) != len(case["matrix"]) for row in matrix)):
            raise ValueError("%s: invalid matrix capture shape" % case_id)
        for route, expected in case["audio"].items():
            if len(capture["audio"][route]) != len(expected):
                raise ValueError("%s: invalid capture length for %s" % (case_id, route))
        with contextlib.redirect_stdout(log):
            ok = rt.mm_check_case(capture, case, VECTORS[case_id], case_id)
        if not ok:
            failed.append(case_id)
    if failed:
        raise RtlMismatch("RTL disagrees with golden vectors %s:\n%s" % (failed, log.getvalue()))
