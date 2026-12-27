"""Exercise the post-synthesis verdict path with a one-sample simulator fixture."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tb"))
sys.path.insert(0, str(ROOT / "fpga/scripts"))

import run_postsynth_sentinel as sentinel
import run_voice as rv


class TestSentinelRetries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.reports = self.out / "reports"
        (self.out / "one_shot_voice_top.json").write_text('{"modules": {}}')
        (self.out / "one_shot_voice_top.v").touch()
        share = self.out / "lib/python3/site-packages/yowasp_yosys/share/ecp5"
        share.mkdir(parents=True)
        (share / "cells_sim.v").touch()

        self.captures = {
            "ctlcap": " ".join(["0"] * 16),
            "audiocap": "\n".join(f"0 {p} {p} " + " ".join(["0"] * 12)
                                  for p in (1, 2)),
            "linkcap": "0 1 0\n0 2 0",
            "outcap": "0 0",
            "status": "0",
            "ops": "M 1",
        }
        expected = {
            "ctl": {trace: [0] for trace in rv.VOICE_CTL_TRACES},
            "audio": {trace: [0] for trace in rv.VOICE_AUDIO_TRACES},
            "out": [0], "full": True, "status": [0], "ops": {("M",): [1]},
        }
        self.enterContext(patch.multiple(
            rv, CONTROL_SAMPLES=1, AUDIO_SAMPLES=1, voice_context=Mock(),
            voice_derive_case_cached=Mock(), voice_write_case=Mock(),
            voice_expected=Mock(return_value=expected)))
        self.enterContext(patch.object(sentinel.shutil, "which", return_value=None))
        self.enterContext(patch.object(sys, "path", sys.path.copy()))

    def attempt(self, captures, rc=0, timed_out=False):
        def run_timed(cmd, cwd, timeout, log):
            if cmd[0] == "vvp":
                for name, data in captures.items():
                    (cwd / f"run0_{name}.txt").write_text(data + "\n")
                return {"rc": rc, "timed_out": timed_out, "elapsed_s": 1.0}
            self.assertEqual(cmd[0], "iverilog")
            return {"rc": 0, "timed_out": False, "tail": []}

        with (patch.object(sentinel, "run_timed", side_effect=run_timed),
              contextlib.redirect_stdout(io.StringIO())):
            exit_code = sentinel.main([
                "--root", str(ROOT), "--venv", str(self.out), "--out", str(self.out),
                "--rep", str(self.reports)])
        record = json.loads((self.reports / "post-synth-sim.json").read_bytes())
        return exit_code, record

    def test_successful_retry_without_new_captures_is_inconclusive(self):
        exit_code, record = self.attempt(self.captures)
        self.assertEqual((exit_code, record["verdict"]), (0, "passed"))
        exit_code, record = self.attempt({})
        self.assertEqual((exit_code, record["verdict"]), (3, "inconclusive"))
        self.assertIn("run0_outcap.txt", record["reason"])
        self.assertNotIn("mismatch_count", record["sentinel"])

    def test_nonzero_exit_even_with_exact_new_captures_is_inconclusive(self):
        exit_code, record = self.attempt(self.captures, rc=17)
        self.assertEqual((exit_code, record["verdict"]), (3, "inconclusive"))
        self.assertIn("rc=17", record["reason"])
        self.assertNotIn("mismatch_count", record["sentinel"])

    def test_timeout_with_partial_captures_records_the_time_refusal(self):
        exit_code, record = self.attempt({"ctlcap": "7", "outcap": "4 0"},
                                         rc=None, timed_out=True)
        self.assertEqual((exit_code, record["verdict"]), (0, "refused"))
        self.assertIn("4 observed cycles", record["reason"])

    def test_fresh_disagreement_still_counts_as_a_mismatch(self):
        exit_code, record = self.attempt(dict(self.captures, outcap="0 1"))
        self.assertEqual((exit_code, record["verdict"]), (1, "mismatch"))
        self.assertEqual(record["sentinel"]["mismatch_count"], 1)
