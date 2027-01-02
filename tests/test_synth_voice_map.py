"""Issue #82: the whole-voice map record and the audition renderer stay honest.

No synthesis tool, simulator, PDK or Torch is needed. The record is re-derived
where it is arithmetic (totals, slots, savings) and its source hashes must match
the tree, so an edited engine cannot inherit an old area.
"""

import collections
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import render_fixed_audition as audition  # noqa: E402
import synth_view  # noqa: E402
import synth_voice_map as vm  # noqa: E402

RECORD = json.loads(vm.DEFAULT_RECORD.read_text(encoding="utf-8"))


class TestWholeVoiceRecord(unittest.TestCase):
    def test_label_and_claims(self):
        self.assertEqual(RECORD["label"], "synthesis feasibility")
        self.assertEqual([k for k, v in RECORD["claims"].items() if v], ["synthesis_feasibility"])

    def test_sources_are_the_ones_in_the_tree(self):
        for name, digest in RECORD["identity"]["rtl_sha256"].items():
            self.assertEqual(synth_view.sha256_file(synth_view.SV / name), digest, name)
        self.assertEqual(synth_view.sha256_file(Path(vm.__file__)),
                         RECORD["identity"]["tool_sha256"])

    def test_every_engine_is_mapped_within_the_bound_and_matches_its_rtl(self):
        self.assertEqual(set(RECORD["engines"]), set(vm.ENGINES))
        for name, engine in RECORD["engines"].items():
            with self.subTest(name):
                self.assertEqual(engine["status"], "ok")
                self.assertLess(engine["elapsed_s"], vm.YOSYS_TIMEOUT_S)
                sim = engine["lockstep"]
                self.assertEqual((sim["status"], sim["bits_mismatched"]), ("pass", 0))
                self.assertGreaterEqual(sim["distinct_output_rows"], vm.MIN_DISTINCT_ROWS)

    def test_total_is_the_sum_of_its_instances(self):
        top = RECORD["whole_voice"]
        for key in ("area_um2", "cells"):
            total = sum(e[key] * e["instances"] for e in RECORD["engines"].values())
            glue = top["glue_area_um2"] if key == "area_um2" else top["cells"] - total
            self.assertAlmostEqual(top[key], total + glue, delta=5)
            self.assertLess(0 if key == "area_um2" else glue, 100)

    def test_derived_tables_recompute(self):
        area = RECORD["whole_voice"]["area_um2"]
        self.assertEqual(RECORD["slots"]["fit"], vm.slot_table(area))
        estimates = RECORD["estimates_not_measured"]
        self.assertEqual(estimates["area_reductions"], vm.savings(RECORD["engines"]))
        saved = sum(r["estimated_saving_um2"] for r in estimates["area_reductions"][:3])
        self.assertAlmostEqual(estimates["whole_voice_after_top_three_um2"], area - saved, delta=1)

    def test_timing_is_met_only_with_slack_at_every_corner(self):
        for sta in [RECORD["whole_voice"]["sta"]] + [
                e["sta"] for e in RECORD["engines"].values()]:
            if sta["verdict"] == "met":
                self.assertEqual(set(sta["corners"]), set(vm.so.STA_CORNERS))
                for corner in sta["corners"].values():
                    self.assertGreaterEqual(corner["worst_slack_ns"], 0)
                    self.assertEqual(corner["constraint_completeness"], "complete")

    def test_no_host_path(self):
        self.assertNotIn(str(Path.home()), json.dumps(RECORD))


class TestComparison(unittest.TestCase):
    ROWS = [format(i, "08b") for i in range(40)]

    def test_one_flipped_bit_fails(self):
        bad = list(self.ROWS)
        bad[7] = "1" + bad[7][1:]
        self.assertEqual(vm.compare_rows(self.ROWS, self.ROWS)["status"], "pass")
        result = vm.compare_rows(self.ROWS, bad)
        self.assertEqual((result["status"], result["first_mismatch_cycle"]), ("fail", 7))

    def test_unknown_gate_bit_is_a_mismatch_and_idle_outputs_do_not_pass(self):
        self.assertEqual(vm.compare_rows(self.ROWS, ["x" * 8] * 40)["status"], "fail")
        self.assertEqual(vm.compare_rows(["0000"] * 40, ["0000"] * 40)["status"], "fail")
        self.assertEqual(vm.compare_rows(self.ROWS, self.ROWS[:-1])["status"], "error")

    def test_fanout_tree_keeps_connectivity_and_the_clock(self):
        cell = "  %s__inv_1 u%d (\n    .I(%s),\n    .ZN(o%d)\n  );\n"
        text = "module m(a, clk);\n%s%sendmodule\n" % (
            "".join(cell % (vm.LIB, i, "a", i) for i in range(600)),
            "".join(cell % (vm.LIB, i, "clk", i) for i in range(600, 640)))
        out, added = vm.limit_fanout(text)
        self.assertEqual(added, 38 + 3)
        driver = dict((z, i) for i, z in re.findall(
            r"__buf_4 \S+ \(\s*\.I\((\w+)\),\s*\.Z\((\w+)\)", out))
        sinks = re.findall(r"__inv_1 \S+ \(\s*\.I\((\w+)\)", out)
        self.assertEqual(sinks.count("clk"), 40)
        for net in sinks[:600]:
            while net in driver:
                net = driver[net]
            self.assertEqual(net, "a")
        loads = collections.Counter(list(driver.values()) + sinks[:600])
        self.assertLessEqual(max(loads.values()), vm.MAX_FANOUT)

    def test_label_parameters_must_all_be_present(self):
        text = (synth_view.SV / "one_shot_voice_top.sv").read_text(encoding="utf-8")
        stripped = vm.strip_labels(text)
        self.assertNotIn("#(", stripped)
        with self.assertRaises(vm.MapError):
            vm.strip_labels(stripped)


class TestAudition(unittest.TestCase):
    def test_holdout_and_beyond_are_refused(self):
        for text in ("96", "127", "41,100", "-1", "4000"):
            with self.subTest(text), self.assertRaises(SystemExit):
                audition.parse_sounds(text)
        self.assertEqual(audition.parse_sounds("0,95"), [0, 95])

    def test_sound_without_a_golden_case_is_refused(self):
        with self.assertRaises(SystemExit):
            audition.receipt_case(1)

    def test_wrong_parameters_write_nothing(self):
        out = ROOT / "out" / "never-created-audition"
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            audition.render([41], {"41": {"physical": {"a": 1.0}, "normalized": {}}}, out)
        self.assertFalse(list(out.glob("*")))
        out.rmdir()

    def test_pcm_is_lossless_below_full_scale(self):
        data, clipped = audition.pcm24([0, 1, -1, 1 << 21, -(1 << 21)])
        values = [int.from_bytes(data[i:i + 3], "little", signed=True) for i in range(0, 15, 3)]
        self.assertEqual(values, [0, 4, -4, (1 << 23) - 1, -(1 << 23)])
        self.assertEqual(clipped, 1)


if __name__ == "__main__":
    unittest.main()
