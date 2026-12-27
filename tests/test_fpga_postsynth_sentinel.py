"""Exercise the post-synthesis verdict path with a one-sample simulator fixture."""
import contextlib
import io
import json
import sys
import tempfile
import time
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

        with patch.object(sentinel, "run_timed", side_effect=run_timed):
            return self.run_main()

    def run_main(self):
        with contextlib.redirect_stdout(io.StringIO()):
            exit_code = sentinel.main([
                "--root", str(ROOT), "--venv", str(self.out), "--out", str(self.out),
                "--rep", str(self.reports)])
        record = json.loads((self.reports / "post-synth-sim.json").read_bytes())
        return exit_code, record

    def test_missing_timer_is_inconclusive(self):
        code, record = self.run_main()
        self.assertEqual((code, record["verdict"]), (3, "inconclusive"))
        self.assertIn("GNU time unavailable", record["reason"])
        compile_run = record["simulators_considered"]["iverilog"]["compile"]
        self.assertIsNone(compile_run["rc"])
        self.assertIsNone(compile_run["elapsed_s"])

    def test_unattributed_compile_failure_is_inconclusive(self):
        compile_run = {"rc": 2, "timed_out": False, "elapsed_s": 0.0,
                       "unknown_modules": [], "tail": ["syntax error near LUT4"]}
        with patch.object(sentinel, "run_timed", return_value=compile_run):
            code, record = self.run_main()
        self.assertEqual((code, record["verdict"]), (3, "inconclusive"))

    def test_refusal_requires_compiler_diagnostic_for_inventoried_gap(self):
        gaps = {"DSP": "blackbox"}
        run = {"rc": 1, "timed_out": False, "unknown_modules": [],
               "tail": ["syntax error at DSP"]}
        self.assertEqual(sentinel.compile_failure(run, gaps)[0], "inconclusive")
        run["unknown_modules"] = ["bench"]
        self.assertEqual(sentinel.compile_failure(run, gaps)[0], "inconclusive")
        run["unknown_modules"] = ["DSP"]
        self.assertEqual(sentinel.compile_failure(run, gaps)[0], "refused")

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


class TestTimedCommand(unittest.TestCase):
    def test_compile_memory_refusal_requires_a_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            wrapper = work / "time"
            wrapper.write_text('#!/bin/sh\nshift 3\nexec "$@"\n')
            wrapper.chmod(0o755)
            with patch.object(sentinel.shutil, "which", return_value=str(wrapper)):
                for diagnostic, verdict in (
                    ("virtual memory exhausted: Cannot allocate memory", "refused"),
                    ("Killed", "inconclusive"),
                ):
                    cmd = [sys.executable, "-c", "import sys; print(sys.argv[1]); sys.exit(1)",
                           diagnostic]
                    result = sentinel.run_timed(cmd, work, 5, work / "time.log")
                    self.assertEqual(sentinel.compile_failure(result, {})[0], verdict)

    def test_timeout_stops_the_wrapped_tools_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # Like GNU time, the wrapper waits for its tool. The tool spawns
            # another process that would write a capture after the deadline.
            wrapper = work / "time"
            wrapper.write_text('#!/bin/sh\nshift 3\n"$@" &\nwait $!\n')
            wrapper.chmod(0o755)
            delayed_capture = ("from pathlib import Path; import time; "
                               "Path('started').touch(); time.sleep(1.5); "
                               "Path('late-capture').touch()")
            tool = [sys.executable, "-c",
                    "import subprocess, sys; subprocess.run(sys.argv[1:])",
                    sys.executable, "-c", delayed_capture]
            with patch.object(sentinel.shutil, "which", return_value=str(wrapper)):
                result = sentinel.run_timed(tool, work, 1, work / "time.log")
            self.assertTrue((work / "started").is_file())
            self.assertTrue(result["timed_out"])
            self.assertIsNone(result["rc"])
            self.assertEqual(sentinel.compile_failure(result, {})[0], "refused")
            time.sleep(1.6)
            self.assertFalse((work / "late-capture").exists())
