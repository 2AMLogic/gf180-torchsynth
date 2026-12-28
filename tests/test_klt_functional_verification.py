"""Guards for the ``klt functional-verification`` cocotb lanes (issue #388).

These tests do not run a simulator (``tb/klt/run_lanes.py run`` does, in
``.github/workflows/tb-sim.yml``). They pin the properties that make the
committed record trustworthy: a vacuous or partial run is refused, every lane
has a registered negative control whose mutation site still exists, the
default (non-cocotb) bench behaviour is intact, and the committed record's
hashes match the tree.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
KLT_DIR = ROOT / "tb" / "klt"
RECORD = ROOT / "sim/evidence/functional-verification-modules-v1.json"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tb"))

_spec = importlib.util.spec_from_file_location("run_lanes", KLT_DIR / "run_lanes.py")
run_lanes = importlib.util.module_from_spec(_spec)
sys.modules["run_lanes"] = run_lanes
_spec.loader.exec_module(run_lanes)


def _good_report(**overrides):
    report = {
        "status": "pass",
        "test_count": 1,
        "passed_count": 1,
        "failed_count": 0,
        "skipped_count": 0,
        "tests": [{"name": "t", "status": "passed"}],
        "environment": {},
    }
    report.update(overrides)
    return report


class VerdictRefusesAnythingButACleanPassTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.xml = Path(self._dir.name) / "results.xml"
        self.xml.write_text("<testsuites/>", encoding="utf-8")

    def test_a_clean_pass_is_accepted(self):
        run_lanes.verdict(_good_report(), self.xml)

    def test_failed_status_is_refused(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(
                _good_report(status="fail", passed_count=0, failed_count=1,
                             tests=[{"name": "t", "status": "failed"}]),
                self.xml,
            )

    def test_zero_tests_is_not_a_pass(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(_good_report(test_count=0, passed_count=0, tests=[]), self.xml)

    def test_a_skipped_test_is_refused(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(
                _good_report(test_count=2, passed_count=1, skipped_count=1,
                             tests=[{"name": "a", "status": "passed"},
                                    {"name": "b", "status": "skipped"}]),
                self.xml,
            )

    def test_a_failed_test_is_refused_even_if_the_counts_claim_a_pass(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(_good_report(tests=[{"name": "t", "status": "failed"}]), self.xml)

    def test_a_klt_error_envelope_is_refused(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict({"error": {"message": "build failed"}}, self.xml)

    def test_missing_or_empty_results_xml_is_refused(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(_good_report(), self.xml.with_name("absent.xml"))
        self.xml.write_text("", encoding="utf-8")
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(_good_report(), self.xml)
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(_good_report(), None)


class ResultsXmlEnvelopeTest(unittest.TestCase):
    """klt 0.10 names ``results.xml`` as a ``{path, scope, sha256}`` envelope."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.outdir = Path(self._dir.name)
        self.xml = self.outdir / "results_icarus.xml"
        self.xml.write_text("<testsuites/>", encoding="utf-8")

    def _report(self, **results_xml):
        report = _good_report()
        report["environment"] = {"engine": "icarus", "results_xml": {
            "path": None, "scope": "external",
            "sha256": "sha256:" + hashlib.sha256(self.xml.read_bytes()).hexdigest(),
        }}
        report["environment"]["results_xml"].update(results_xml)
        return report

    def test_the_file_is_found_by_klt_layout_and_its_digest_returned(self):
        path, digest = run_lanes.results_xml_file(self._report(), self.outdir)
        self.assertEqual(path, self.xml)
        self.assertEqual(digest, hashlib.sha256(self.xml.read_bytes()).hexdigest())

    def test_a_digest_that_differs_from_the_report_is_refused(self):
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.results_xml_file(
                self._report(sha256="sha256:" + "0" * 64), self.outdir
            )

    def test_a_report_without_the_envelope_is_refused(self):
        # klt < 0.10 named the file by a bare path; nothing is assumed about it.
        report = _good_report()
        report["environment"] = {"engine": "icarus", "results_xml": str(self.xml)}
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.results_xml_file(report, self.outdir)

    def test_a_missing_file_is_refused(self):
        report = self._report()
        self.xml.unlink()
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.results_xml_file(report, self.outdir)

    def test_an_empty_file_the_report_agrees_on_still_fails_the_verdict(self):
        self.xml.write_text("", encoding="utf-8")
        report = self._report()
        path, digest = run_lanes.results_xml_file(report, self.outdir)
        self.assertEqual(digest, hashlib.sha256(b"").hexdigest())
        with self.assertRaises(run_lanes.LaneRefused):
            run_lanes.verdict(report, path)


class NegativeControlEvidenceTest(unittest.TestCase):
    def test_only_the_expected_comparison_failure_counts_as_a_detection(self):
        lane = "adsr"
        test = {
            "name": "test_adsr_sample_exact",
            "status": "failed",
            "error_type": "RtlMismatch",
            "error_message": "attack-sweep: first mismatch at sample 4",
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            xml = out / "results_icarus.xml"
            self.write_failure_xml(xml, test)
            report = self.failure_report(xml, test)
            self.assertEqual(run_lanes.control_failure(lane, report, out), {
                "test": test["name"],
                "type": test["error_type"],
                "message": test["error_message"],
                "results_xml_sha256": hashlib.sha256(xml.read_bytes()).hexdigest(),
            })
            for updates in (
                {"error_type": "FileNotFoundError", "error_message": "capture.txt"},
                {"error_type": "AssertionError", "error_message": "unrelated failure"},
                {"name": "test_unrelated"},
                {"error_message": ""},
            ):
                with self.subTest(updates=updates), self.assertRaises(run_lanes.LaneRefused):
                    other_test = dict(test, **updates)
                    self.write_failure_xml(xml, other_test)
                    run_lanes.control_failure(lane, self.failure_report(xml, other_test), out)
            with self.assertRaises(run_lanes.LaneRefused):
                run_lanes.control_failure(lane, report, out)
            xml.unlink()
            with self.assertRaises(run_lanes.LaneRefused):
                run_lanes.control_failure(lane, report, out)

    @staticmethod
    def write_failure_xml(path, test):
        path.write_text(
            '<testsuites><testsuite><testcase name="%s">'
            '<failure type="%s" message="%s"/>'
            '</testcase></testsuite></testsuites>'
            % (test["name"], test["error_type"], test["error_message"]),
            encoding="utf-8",
        )

    @staticmethod
    def failure_report(path, test):
        return _good_report(
            status="fail", passed_count=0, failed_count=1, testbench="test_adsr",
            tests=[test], environment={
                "engine": "icarus", "results_xml": {
                    "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                },
            },
        )


class LaneRegistryTest(unittest.TestCase):
    def test_the_ten_named_lanes_are_present_or_declared(self):
        # `patch` is two lanes (one bench elaboration per NOISE_CLIP_BYTES).
        named = {"anchor", "vco", "vco2", "adsr", "patch", "patch_small", "lfo",
                 "modmatrix", "noise", "mix", "normreplay"}
        self.assertEqual(named - set(run_lanes.lanes_available()), set())

    def test_every_lane_has_module_vectors_and_a_negative_control(self):
        for lane in run_lanes.lanes_available():
            with self.subTest(lane=lane):
                self.assertTrue((KLT_DIR / ("test_%s.py" % lane)).is_file())
                self.assertTrue(run_lanes.vector_files(lane), "no vector inputs")
                self.assertIn(lane, run_lanes.NEGATIVE_CONTROLS)

    def test_every_negative_control_site_exists_exactly_once(self):
        for lane, (source, old, new) in run_lanes.NEGATIVE_CONTROLS.items():
            with self.subTest(lane=lane):
                text = (ROOT / source).read_text(encoding="utf-8")
                self.assertEqual(text.count(old), 1)
                self.assertNotEqual(old, new)
                self.assertIn(
                    (ROOT / source).resolve(), run_lanes.request_sources(lane),
                    "the mutated file is not one of the lane's request sources",
                )

    def test_patch_lanes_hash_the_included_table_and_anchor_vector(self):
        cases = {
            "rtl_sha256": "tb/sv/gf180_patch_table.svh",
            "vector_sha256": "sim/reference/golden-vector-fixed-anchor.json",
        }
        sha256_file = run_lanes.sha256_file
        identities = {lane: run_lanes.lane_identity(lane)
                      for lane in ("patch", "patch_small", "lfo")}
        with tempfile.TemporaryDirectory() as tmp:
            for key, relative_path in cases.items():
                original = ROOT / relative_path
                edited = Path(tmp) / original.name
                edited.write_bytes(original.read_bytes() + b"\n")

                def hash_with_edit(path):
                    return sha256_file(edited if path == original else path)

                with mock.patch.object(run_lanes, "sha256_file", side_effect=hash_with_edit):
                    for lane in ("patch", "patch_small"):
                        with self.subTest(lane=lane, path=relative_path):
                            before = identities[lane][key][relative_path]
                            after = run_lanes.lane_identity(lane)[key][relative_path]
                            self.assertEqual(before, sha256_file(original))
                            self.assertEqual(after, sha256_file(edited))
                            self.assertNotEqual(before, after)
                    self.assertEqual(run_lanes.lane_identity("lfo"), identities["lfo"])

    def test_editing_the_directed_fixture_invalidates_mix_and_normreplay(self):
        fixture = ROOT / "spec/reference/directed-voice-v1.json"
        original_hash = run_lanes.sha256_file
        edited_hash = hashlib.sha256(fixture.read_bytes() + b"\n").hexdigest()

        def hash_with_edit(path):
            return edited_hash if path == fixture else original_hash(path)

        with mock.patch.object(run_lanes, "sha256_file", side_effect=hash_with_edit):
            self.assertEqual(run_lanes.check_record(RECORD), [
                "mix: vector_sha256 is stale against the tree",
                "normreplay: vector_sha256 is stale against the tree",
            ])

    def test_every_request_defines_the_cocotb_switch_and_a_toplevel(self):
        for lane in run_lanes.lanes_available():
            with self.subTest(lane=lane):
                request = json.loads(
                    (KLT_DIR / ("%s.request.json" % lane)).read_text(encoding="utf-8")
                )
                self.assertEqual(request["engine"], "icarus")
                self.assertEqual(request["options"]["defines"].get("KLT_COCOTB"), "1")
                self.assertEqual(request["testbench"]["module"], "test_%s" % lane)
                self.assertIn(request["hdl_toplevel"], ("tb", "tb_patch_control"))

    #: DUT modules that load a table from the ``+lut=`` plusarg, and the bare
    #: name the lane's test module stages in the simulator's working directory.
    ROM_READERS = {
        "anchor": ("lut_sine_dut.sv", "lut_quarter_cos.memh"),
        "vco": ("sine_vco_engine.sv", "lut_quarter_cos.memh"),
        "vco2": ("quarter_wave_lut.sv", "lut_quarter_cos.memh"),
        "lfo": ("lfo_vca_engine.sv", "lut.memh"),
    }
    PLUSARG_CHARS = 128  # ``reg [1023:0] lut_file`` in every ROM reader (#278)

    def test_every_rom_reading_lane_passes_the_lut_plusarg_and_only_those_do(self):
        # The plusarg is klt's (``testbench.plusargs``, klayout-tools#6906):
        # no DUT carries a cocotb-only LUT fallback.
        for lane in run_lanes.lanes_available():
            request = json.loads(
                (KLT_DIR / ("%s.request.json" % lane)).read_text(encoding="utf-8")
            )
            plusargs = request["testbench"].get("plusargs", [])
            readers = [self.ROM_READERS[name][0] for name in self.ROM_READERS
                       if any(s.endswith("/" + self.ROM_READERS[name][0])
                              for s in request["sources"])]
            with self.subTest(lane=lane):
                if lane in self.ROM_READERS:
                    self.assertIn(self.ROM_READERS[lane][0],
                                  [Path(s).name for s in request["sources"]])
                    self.assertEqual(readers, [self.ROM_READERS[lane][0]])
                    staged = self.ROM_READERS[lane][1]
                    self.assertEqual(plusargs, ["+lut=" + staged])
                    # The test module stages that very name in the simulator cwd.
                    self.assertIn(staged, re.findall(
                        r'"([^"\n]*)"',
                        (KLT_DIR / ("test_%s.py" % lane)).read_text("utf-8")))
                else:
                    self.assertEqual(readers, [])
                    self.assertEqual(plusargs, [])

    def test_no_plusarg_is_absolute_or_longer_than_the_dut_buffer(self):
        for lane in run_lanes.lanes_available():
            request = json.loads(
                (KLT_DIR / ("%s.request.json" % lane)).read_text(encoding="utf-8")
            )
            for plusarg in request["testbench"].get("plusargs", []):
                with self.subTest(lane=lane, plusarg=plusarg):
                    self.assertRegex(plusarg, r"^\+[A-Za-z_][A-Za-z0-9_]*=")
                    value = plusarg.split("=", 1)[1]
                    self.assertNotIn("/", value)
                    self.assertNotIn("..", value)
                    self.assertLessEqual(len(plusarg), self.PLUSARG_CHARS)

    def test_the_rom_reading_duts_carry_no_cocotb_fallback(self):
        # Byte-identical to the ``tb/run_tb.py`` flow: without ``+lut=`` the
        # DUT must still report the missing plusarg and finish.
        for lane, (dut, _name) in self.ROM_READERS.items():
            text = (ROOT / "tb/sv" / dut).read_text(encoding="utf-8")
            with self.subTest(dut=dut):
                self.assertNotIn("KLT_COCOTB", text)
                self.assertIn("$value$plusargs(\"lut=%s\"", text)
                self.assertIn("reg [1023:0] lut_file", text)

    def test_every_helper_the_lanes_read_off_run_tb_is_re_exported(self):
        # ``tb/run_tb.py`` re-exports the lane helpers (#583); a name dropped
        # from that list would only surface inside a cocotb run.
        import run_tb

        for path in sorted(KLT_DIR.glob("*.py")):
            for name in sorted(set(re.findall(r"\brt\.([A-Za-z_][A-Za-z_0-9]*)",
                                              path.read_text("utf-8")))):
                with self.subTest(path=path.name, name=name):
                    self.assertTrue(hasattr(run_tb, name))


class BenchesKeepTheirDefaultFinishTest(unittest.TestCase):
    def test_done_flag_is_confined_to_the_cocotb_define(self):
        # Without KLT_COCOTB every bench must still end in $finish; the flag
        # declaration and the replaced finish both sit inside `ifdef blocks.
        for path in sorted((ROOT / "tb/sv").glob("tb_*.sv")):
            text = path.read_text(encoding="utf-8")
            if "klt_done" not in text:
                continue
            if path.name == "tb_patch_control.sv":
                # The multi-run variant keeps the whole original initial
                # block verbatim in the `else branch (see the bench).
                with self.subTest(bench=path.name):
                    self.assertIn("`ifdef KLT_COCOTB", text)
                    self.assertIn("`else", text)
                continue
            with self.subTest(bench=path.name):
                self.assertRegex(
                    text,
                    r"`ifdef KLT_COCOTB\s*\n\s*reg klt_done = 1'b0;\s*\n`endif|"
                    r"`ifdef KLT_COCOTB[^`]*reg klt_done[^`]*`endif",
                )
                self.assertRegex(
                    text,
                    r"`ifdef KLT_COCOTB\s*\n\s*klt_done = 1'b1;\s*\n`else\s*\n\s*\$finish;\s*\n`endif",
                )

    def test_every_lane_bench_has_a_done_flag(self):
        benches = {
            "adsr": "tb_adsr_engine", "anchor": "tb_lut_sine_dut",
            "lfo": "tb_lfo_vca_engine", "modmatrix": "tb_mod_matrix_upsample",
            "mix": "tb_audio_mix_engine", "noise": "tb_noise_stream_dut",
            "normreplay": "tb_normalization_replay_engine",
            "vco": "tb_sine_vco_engine", "vco2": "tb_square_saw_vco",
            "patch": "tb_patch_control",
        }
        for lane, bench in benches.items():
            with self.subTest(lane=lane):
                self.assertIn(
                    "klt_done",
                    (ROOT / "tb/sv" / (bench + ".sv")).read_text(encoding="utf-8"),
                )


class LaneSelectionTest(unittest.TestCase):
    def test_malformed_lists_are_refused_before_starting_any_lane(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runs"
            previous = out / "adsr" / "previous.json"
            previous.parent.mkdir(parents=True)
            previous.write_text("prior evidence", encoding="utf-8")
            for command in ("run", "negative-controls"):
                for lanes in ("", "adsr,", "adsr,unknown", "adsr,../runs", "adsr,adsr"):
                    with self.subTest(command=command, lanes=lanes):
                        with mock.patch.object(run_lanes, "require_tools") as require_tools:
                            with contextlib.redirect_stderr(io.StringIO()):
                                with self.assertRaises(SystemExit) as refused:
                                    run_lanes.main([command, "--out", str(out), "--lanes", lanes])
                            self.assertEqual(refused.exception.code, 2)
                            require_tools.assert_not_called()
                        self.assertEqual(previous.read_text("utf-8"), "prior evidence")

    def test_scoped_control_merge_preserves_the_full_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            original = RECORD.read_bytes()
            path.write_bytes(original)
            with mock.patch.object(run_lanes, "require_tools"), mock.patch.object(
                run_lanes, "run_klt"
            ) as simulate, contextlib.redirect_stdout(io.StringIO()):
                status = run_lanes.main(["negative-controls", "--lanes", "adsr",
                                         "--out", tmp, "--merge", str(path)])
            self.assertNotEqual(status, 0)
            simulate.assert_not_called()
            self.assertEqual(path.read_bytes(), original)

    def test_control_merge_refuses_a_different_harness_without_updating_the_report(self):
        lane = "adsr"
        current = {"lane": lane, "status": "pass", **run_lanes.lane_identity(lane)}
        stale = dict(current, test_module_sha256="0" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "report.json"
            original = json.dumps({"lanes": [stale], "negative_controls": []})
            target.write_text(original, encoding="utf-8")
            with mock.patch.object(run_lanes, "run_klt") as simulate:
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    status = run_lanes.main(["negative-controls", "--lanes", lane,
                                             "--out", tmp, "--merge", str(target)])
                self.assertEqual(status, 1)
                self.assertIn("input mismatch for adsr: test_module_sha256", output.getvalue())
                simulate.assert_not_called()
            self.assertEqual(target.read_text("utf-8"), original)

    def test_comparison_rejects_aliases_before_running_or_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reference = out / "reference.json"
            original = RECORD.read_bytes()
            reference.write_bytes(original)
            symlink = out / "symlink.json"
            symlink.symlink_to(reference)
            hardlink = out / "hardlink.json"
            hardlink.hardlink_to(reference)
            for target in (reference, symlink, hardlink):
                with self.subTest(target=target), mock.patch.object(
                    run_lanes, "run_lane"
                ) as simulate, contextlib.redirect_stdout(io.StringIO()):
                    status = run_lanes.main(["run", "--lanes", "adsr", "--out", tmp,
                                             "--compare", str(reference), "--write", str(target)])
                    self.assertEqual(status, 1)
                    simulate.assert_not_called()
                    self.assertEqual(reference.read_bytes(), original)
                    self.assertEqual(target.read_bytes(), original)

    def test_cleanup_refuses_unregistered_names_even_without_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runs"
            out.mkdir()
            for lane in ("", ".", "..", "../runs", "unregistered"):
                with self.subTest(lane=lane):
                    with self.assertRaises(run_lanes.LaneRefused):
                        run_lanes.run_lane(lane, out)
                    self.assertTrue(out.is_dir())

    def test_cleanup_refuses_a_registered_lane_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runs"
            out.mkdir()
            (out / "adsr").symlink_to(out, target_is_directory=True)
            with self.assertRaises(run_lanes.LaneRefused):
                run_lanes.run_lane("adsr", out)
            self.assertTrue((out / "adsr").is_symlink())


#: lane -> the ``tb/lane_*.py`` modules its ``harness_sha256`` must cover.
#: ``anchor`` picks up mix/vco because ``anchor_mirror`` has locals of those names.
EXPECTED_LANE_MODULES = {
    "adsr": {"lane_adsr", "lane_lfo"},  # test_adsr reads ``rt.ag`` via lane_lfo
    "anchor": {"lane_mix", "lane_vco"},
    "lfo": {"lane_lfo"},
    "mix": {"lane_mix", "lane_vco"},  # lane_mix loads the vco receipt
    "modmatrix": {"lane_modmatrix"},
    "noise": {"lane_noise"},
    "normreplay": {"lane_noise", "lane_normreplay", "lane_patch"},
    "patch": {"lane_patch"},
    "patch_small": {"lane_patch"},
    "vco": {"lane_vco"},
    "vco2": {"lane_vco2"},
}


class HarnessScopeTest(unittest.TestCase):
    """``harness_sha256`` covers what a lane reaches, and nothing unrelated."""

    def _lane_modules(self, lane):
        return {p.stem for p in run_lanes.harness_files(lane)
                if p.stem.startswith("lane_")}

    def test_each_lane_hashes_exactly_the_lane_modules_it_reaches(self):
        expected = EXPECTED_LANE_MODULES
        self.assertEqual(sorted(expected), run_lanes.lanes_available())
        for lane, modules in expected.items():
            with self.subTest(lane=lane):
                self.assertEqual(self._lane_modules(lane), modules)

    def test_the_shared_core_and_helpers_are_always_hashed(self):
        for lane in run_lanes.lanes_available():
            with self.subTest(lane=lane):
                names = {p.name for p in run_lanes.harness_files(lane)}
                self.assertLessEqual({"klt_lane.py", "run_tb.py", "tb_harness.py"}, names)
                self.assertEqual("patch_lane.py" in names, lane.startswith("patch"))

    def test_a_name_that_cannot_be_traced_hashes_every_lane_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            klt = Path(tmp)
            (klt / "test_x.py").write_text("rt.not_bound_in_run_tb()\n", "utf-8")
            with mock.patch.object(run_lanes, "KLT_DIR", klt):
                self.assertEqual(
                    self._lane_modules("x"),
                    {p.stem for p in (ROOT / "tb").glob("lane_*.py")},
                )


class CommittedRecordTest(unittest.TestCase):
    def test_record_exists_and_is_fresh_against_the_tree(self):
        self.assertTrue(RECORD.is_file(), "%s is missing" % RECORD)
        self.assertEqual(run_lanes.check_record(RECORD), [])

    def test_harness_edits_invalidate_the_affected_lanes(self):
        original_hash = run_lanes.sha256_file
        for source, affected in (
            ("run_tb.py", run_lanes.lanes_available()),
            ("lane_patch.py", ["normreplay", "patch", "patch_small"]),
        ):
            harness = ROOT / "tb" / source
            edited_hash = hashlib.sha256(harness.read_bytes() + b"\n").hexdigest()

            def hash_with_edit(path):
                return edited_hash if path == harness else original_hash(path)

            with self.subTest(source=source), mock.patch.object(
                run_lanes, "sha256_file", side_effect=hash_with_edit
            ):
                self.assertEqual(run_lanes.check_record(RECORD), [
                    f"{lane}: harness_sha256 is stale against the tree" for lane in affected
                ])

    def test_removing_tied_max_breaks_freshness_and_comparison(self):
        import normreplay_plan

        reference = json.loads(RECORD.read_text("utf-8"))
        lane = next(row for row in reference["lanes"] if row["lane"] == "normreplay")
        without_tied_max = normreplay_plan.rt.nr.directed_cases()
        del without_tied_max["fixed:tied-max"]
        with mock.patch.object(normreplay_plan.rt.nr, "directed_cases",
                               return_value=without_tied_max):
            self.assertEqual(run_lanes.check_record(RECORD), [
                "normreplay: case_plan_sha256 is stale against the tree",
            ])
            current = run_lanes.lane_identity("normreplay")

        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp) / "reference.json"
            baseline.write_text(json.dumps(dict(reference, lanes=[lane])), encoding="utf-8")
            output = Path(tmp) / "output.json"
            saved_baseline = baseline.read_bytes()
            with mock.patch.object(run_lanes, "require_tools"), mock.patch.object(
                run_lanes, "run_lane", return_value={**lane, **current}
            ), contextlib.redirect_stdout(io.StringIO()):
                status = run_lanes.main(["run", "--lanes", "normreplay", "--out", tmp,
                                         "--compare", str(baseline), "--write", str(output)])
            self.assertEqual(status, 1)
            self.assertEqual(baseline.read_bytes(), saved_baseline)
            fresh = json.loads(output.read_text("utf-8"))
            self.assertEqual(fresh["lanes"][0]["case_plan_sha256"], current["case_plan_sha256"])

    def test_record_refuses_a_lane_summary_without_its_native_envelope(self):
        record = json.loads(RECORD.read_text("utf-8"))
        lane = record["lanes"][0]
        del lane["klt_report"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / RECORD.name
            path.write_text(json.dumps(record), encoding="utf-8")
            self.assertEqual(run_lanes.check_record(path), [
                "%s: missing native klt report" % lane["lane"],
            ])

    def test_check_refuses_incomplete_duplicate_and_mismatched_controls(self):
        record = json.loads(RECORD.read_text("utf-8"))
        first, *others = record["negative_controls"]
        invalid_lists = {
            "missing": others,
            "duplicate": [first, first, *others],
            "undetected": [dict(first, detected=False), *others],
            "passing": [dict(first, observed="pass"), *others],
            "wrong mutation": [dict(first, mutation=others[0]["mutation"]), *others],
            "wrong source": [dict(first, mutated_source=others[0]["mutated_source"]), *others],
            "wrong inputs": [dict(first, input_sha256="0" * 64), *others],
            "missing diagnostic": [dict(first, failure={}), *others],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            for case, controls in invalid_lists.items():
                with self.subTest(case=case):
                    path.write_text(json.dumps(dict(record, negative_controls=controls)), "utf-8")
                    with mock.patch.object(run_lanes, "grade_record") as grade:
                        with contextlib.redirect_stdout(io.StringIO()):
                            status = run_lanes.main(["check", str(path), "--grade"])
                        self.assertEqual(status, 1)
                        grade.assert_not_called()

    def test_record_declares_gaps_and_makes_no_synthesis_claim(self):
        record = json.loads(RECORD.read_text(encoding="utf-8"))
        gaps = " ".join(g["item"] for g in record["declared_gaps"])
        for needle in ("whole-voice", "tail", "render binding", "synthesis"):
            self.assertIn(needle, gaps)
        self.assertRegex(record["scope"], r"No synthesis, SDF")
        self.assertEqual(record["result"], "pass")

    def test_record_carries_provenance_and_negative_controls(self):
        record = json.loads(RECORD.read_text(encoding="utf-8"))
        tools = record["identity"]["tools"]
        for key in ("klt", "cocotb", "iverilog"):
            self.assertTrue(tools.get(key), key)
        self.assertFalse(record["identity"]["git_tree_dirty"])
        self.assertRegex(record["identity"]["git_head"], r"^[0-9a-f]{40}$")
        controlled = {c["lane"] for c in record["negative_controls"]}
        self.assertEqual(controlled, {l["lane"] for l in record["lanes"]})
        for control in record["negative_controls"]:
            self.assertTrue(control["detected"], control["lane"])
            self.assertEqual(control["observed"], "fail")
        for lane in record["lanes"]:
            self.assertRegex(lane["results_xml_sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(lane["rtl_sha256"] and lane["vector_sha256"])


if __name__ == "__main__":
    unittest.main()
