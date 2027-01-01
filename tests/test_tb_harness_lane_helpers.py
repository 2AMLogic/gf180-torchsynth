"""Issue #472: the shared lane scaffold in ``tb/tb_harness.py``.

Four helpers replaced eleven copy-per-lane functions in ``tb/run_tb.py``.
A refactor is only safe if the lanes' observable behavior is unchanged, so
this module pins exactly what the duplicated bodies used to guarantee:

- the five ``*_load_vectors`` refusal strings, verbatim, including the
  directory and ``sine_load_vectors``' "run tools/generate_sine_vco_golden.py"
  hint -- a normalized wording would be a silent change to a refusal
  message the #68 anchor flow relies on;
- run-major op-counter row parsing;
- the owner-row budget report's byte-exact printed lines for both engine
  tables, including the ``None``-limit "n/a (reported)" branch and the
  "emission failed" path that must never read as a pass;
- the multi-run simulate wrapper's ``runs.txt`` write, forwarded
  executable/sources, and per-run capture/status parsing.

Nothing here runs a simulator: the compile/run seam is mocked, so this is
a PDK-free, iverilog-free unit check and makes no hardware claim.
"""

import contextlib
import io
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tb"))

import lane_adsr  # noqa: E402
import lane_lfo  # noqa: E402
import lane_mix  # noqa: E402
import lane_modmatrix  # noqa: E402
import lane_noise  # noqa: E402
import lane_normreplay  # noqa: E402
import lane_patch  # noqa: E402
import lane_vco  # noqa: E402
import lane_vco2  # noqa: E402
import run_tb  # noqa: E402
import tb_harness  # noqa: E402

#: Wrappers whose lane lives in its own module (``tb/lane_adsr.py`` #476,
#: ``tb/lane_lfo.py`` #561, ``tb/lane_modmatrix.py`` #573, ``tb/lane_vco.py``
#: #589, ``tb/lane_vco2.py`` #585): a re-exported function reads globals from
#: its defining module, so the patch target is the lane module.
LANE_MODULES = {
    "adsr_load_vectors": lane_adsr,
    "lfo_load_vectors": lane_lfo,
    "mm_load_vectors": lane_modmatrix,
    "sine_load_vectors": lane_vco,
    "vco_load_vectors": lane_vco2,
}


class LoadGoldenVectorsRefusalTest(unittest.TestCase):
    """Each lane's empty-directory refusal string, verbatim."""

    #: (run_tb wrapper, the ``*_VECTOR_DIR`` global it reads, expected text)
    LANES = (
        ("adsr_load_vectors", "ADSR_VECTOR_DIR",
         "no ADSR golden vectors found in %s"),
        ("lfo_load_vectors", "LFO_VECTOR_DIR",
         "no LFO golden vectors found in %s"),
        ("mm_load_vectors", "MM_VECTOR_DIR",
         "no mod-matrix golden vectors found in %s"),
        ("vco_load_vectors", "VCO_VECTOR_DIR",
         "no square/saw VCO golden vectors found in %s"),
        ("sine_load_vectors", "SINE_VECTOR_DIR",
         "no directed sine VCO golden vectors found in %s; run "
         "tools/generate_sine_vco_golden.py"),
    )

    def test_empty_directory_refuses_with_the_lane_s_own_message(self):
        for wrapper, global_name, template in self.LANES:
            with self.subTest(lane=wrapper), \
                    tempfile.TemporaryDirectory() as tmp:
                empty = Path(tmp)
                # A re-exported function reads globals from its defining
                # module, so patch each split-out lane where it now lives.
                target = LANE_MODULES.get(wrapper, run_tb)
                with mock.patch.object(target, global_name, empty):
                    with self.assertRaises(SystemExit) as caught:
                        getattr(run_tb, wrapper)()
                self.assertEqual(str(caught.exception), template % empty)

    def test_every_lane_message_is_distinct(self):
        self.assertEqual(
            len({template for _, _, template in self.LANES}), len(self.LANES)
        )


class LoadGoldenVectorsTest(unittest.TestCase):
    def test_sorted_by_stem_and_every_vector_contract_verified(self):
        verified = []
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for stem in ("b_case", "a_case"):
                (directory / (stem + ".json")).write_text("{}", encoding="utf-8")
            (directory / "ignored.txt").write_text("x", encoding="utf-8")
            with mock.patch.object(
                tb_harness.gv, "load_vector", lambda path: {"from": path.stem}
            ), mock.patch.object(
                tb_harness.gv, "verify_accepted_contract", verified.append
            ):
                vectors = tb_harness.load_golden_vectors(directory, "TEST")
        self.assertEqual(list(vectors), ["a_case", "b_case"])
        self.assertEqual(vectors["a_case"], {"from": "a_case"})
        self.assertEqual(verified, [{"from": "a_case"}, {"from": "b_case"}])

    def test_contract_refusal_propagates(self):
        def refuse(vector):
            raise SystemExit("contract refused")

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "case.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(
                tb_harness.gv, "load_vector", lambda path: {}
            ), mock.patch.object(
                tb_harness.gv, "verify_accepted_contract", refuse
            ):
                with self.assertRaises(SystemExit) as caught:
                    tb_harness.load_golden_vectors(directory, "TEST")
        self.assertEqual(str(caught.exception), "contract refused")


class ReadOpsRowsTest(unittest.TestCase):
    def test_run_major_rows_skipping_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            (workdir / "run0_ops.txt").write_text(
                "1 2 3\n\n4 5 6\n", encoding="utf-8"
            )
            (workdir / "run1_ops.txt").write_text("7 8 9\n", encoding="utf-8")
            rows = tb_harness.read_ops_rows(workdir, 2)
        self.assertEqual(rows, [[1, 2, 3], [4, 5, 6], [7, 8, 9]])

    def test_missing_ops_file_is_an_error_not_an_empty_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                tb_harness.read_ops_rows(Path(tmp), 1)


class CompletedCaptureTest(unittest.TestCase):
    """Completed captures can be read without staging or running a bench."""

    def setUp(self):
        self.workdir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, name, text):
        (self.workdir / name).write_text(text, encoding="utf-8")

    def test_mix_streams_cycles_and_counters(self):
        for run in range(2):
            self.write("run%d_captured.txt" % run, "\n1 -2 x 4 5 6\n")
            self.write("run%d_cycles.txt" % run, "%d\n" % (10 + run))
        self.write("run0_ops.txt", "ops 7 x\n")
        self.write("run1_ops.txt", " \n")

        first, second = lane_mix.mix_read_captures(self.workdir, 2)
        self.assertFalse((self.workdir / "runs.txt").exists())
        self.assertEqual(first, {
            "vco_1.post_vca": [1], "vco_2.post_vca": [-2], "noise.post_vca": [None],
            "mixer.pre_normalization": [4], "abs": [5], "peak": [6],
            "cycles": 10, "ops": [7, None],
        })
        self.assertEqual(second, dict(first, cycles=11, ops=None))

    def test_mix_rejects_short_rows(self):
        self.write("run0_captured.txt", "1 2 3\n")
        with self.assertRaisesRegex(SystemExit, "does not carry 6 words"):
            lane_mix.mix_read_captures(self.workdir, 1)

    def test_modmatrix_routes_and_counter_rows(self):
        self.write("runs.txt", "2\n")
        self.write("run0_matrix.txt", "1 2 3 4 5\n\n")
        self.write("run0_ops.txt", "matrix 1 2\n\naudio 3\n")
        routes = lane_modmatrix.MOD_MATRIX_OUTPUTS
        for index in range(len(routes)):
            self.write("run0_audio%d.txt" % index, "%d\n\nx\n" % index)

        (capture,) = lane_modmatrix.mm_read_captures(self.workdir, 1)
        self.assertEqual((self.workdir / "runs.txt").read_text(encoding="utf-8"), "2\n")
        self.assertEqual(capture["matrix"], [[1, 2, 3, 4, 5]])
        self.assertEqual(capture["audio"], {
            route: [index, None] for index, route in enumerate(routes)
        })
        self.assertEqual(capture["ops"], [["matrix", "1", "2"], ["audio", "3"]])

    def test_modmatrix_requires_every_route_file(self):
        self.write("run0_matrix.txt", "1 2 3 4 5\n")
        with self.assertRaisesRegex(FileNotFoundError, "run0_audio0.txt"):
            lane_modmatrix.mm_read_captures(self.workdir, 1)


class CheckOwnerRowBudgetTest(unittest.TestCase):
    #: The real tables and labels ``check_adsr_budget`` / ``check_lfo_budget``
    #: hand the shared loop, with the lines they printed before #472.
    ADSR_TABLE = {
        "multiply-class ops": (24, 30),
        "declared narrowings": (12, 30),
        "`**alpha` shadow words": (18, 18),
        "ramp divisions (declared extra)": (18, None),
    }
    ADSR_LINES = [
        "  budget: 24 multiply-class ops per control tick vs DR-0010 "
        "owner-row cap 30 -> OK",
        "  budget: 12 declared narrowings per control tick vs DR-0010 "
        "owner-row cap 30 -> OK",
        "  budget: 18 `**alpha` shadow words per control tick vs DR-0010 "
        "owner-row cap 18 -> OK",
        "  budget: 18 ramp divisions (declared extra) per control tick vs "
        "DR-0010 owner-row cap None -> n/a (reported)",
    ]
    LFO_TABLE = {
        "multiply-class ops": (12, 14),
        "declared narrowings": (20, None),
        "C5-class LUT interps": (2, 2),
        "phase steps": (2, 2),
    }
    LFO_LINES = [
        "  budget: 12 multiply-class ops per control tick vs DR-0010 #71 "
        "owner-row cap 14 -> OK",
        "  budget: 20 declared narrowings per control tick vs DR-0010 #71 "
        "owner-row cap None -> n/a (reported)",
        "  budget: 2 C5-class LUT interps per control tick vs DR-0010 #71 "
        "owner-row cap 2 -> OK",
        "  budget: 2 phase steps per control tick vs DR-0010 #71 "
        "owner-row cap 2 -> OK",
    ]

    def _run(self, table, label, constants_check):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = tb_harness.check_owner_row_budget(
                {"schedule": 1}, table, label, constants_check
            )
        return result, out.getvalue().splitlines()

    def test_adsr_table_prints_its_pre_refactor_lines(self):
        ok, lines = self._run(self.ADSR_TABLE, "DR-0010", lambda s: True)
        self.assertTrue(ok)
        self.assertEqual(lines, self.ADSR_LINES)

    def test_lfo_table_prints_its_pre_refactor_lines(self):
        ok, lines = self._run(self.LFO_TABLE, "DR-0010 #71", lambda s: True)
        self.assertTrue(ok)
        self.assertEqual(lines, self.LFO_LINES)

    def test_over_cap_counter_fails_and_says_so(self):
        ok, lines = self._run(
            {"multiply-class ops": (31, 30)}, "DR-0010", lambda s: True
        )
        self.assertFalse(ok)
        self.assertEqual(
            lines,
            ["  budget: 31 multiply-class ops per control tick vs DR-0010 "
             "owner-row cap 30 -> FAIL"],
        )

    def test_reported_only_counter_never_fails_the_budget(self):
        ok, _ = self._run(
            {"ramp divisions (declared extra)": (10 ** 9, None)},
            "DR-0010", lambda s: True,
        )
        self.assertTrue(ok)

    def test_failed_emission_check_fails_the_budget(self):
        ok, _ = self._run(self.ADSR_TABLE, "DR-0010", lambda s: False)
        self.assertFalse(ok)

    def test_raising_emission_check_is_reported_never_a_silent_pass(self):
        def explode(schedule):
            raise RuntimeError("codegen refused")

        ok, lines = self._run(self.ADSR_TABLE, "DR-0010", explode)
        self.assertFalse(ok)
        self.assertEqual(
            lines[-1], "  budget constants: emission failed -> codegen refused"
        )

    def test_schedule_is_forwarded_to_the_emission_check(self):
        seen = []
        ok, _ = self._run(
            {"multiply-class ops": (1, 2)}, "DR-0010",
            lambda schedule: seen.append(schedule) or True,
        )
        self.assertTrue(ok)
        self.assertEqual(seen, [{"schedule": 1}])


class SimulateRunsTest(unittest.TestCase):
    def test_runs_file_sources_and_per_run_parsing(self):
        compiled = {}

        def fake_compile(workdir, simulator, executable, sources):
            compiled["args"] = (workdir, simulator, executable, sources)
            return workdir / executable

        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            for run in range(2):
                (workdir / ("run%d_captured.txt" % run)).write_text(
                    "%d\n\n%d\n" % (run, run + 10), encoding="utf-8"
                )
                (workdir / ("run%d_status.txt" % run)).write_text(
                    "%d %d\n" % (run, run + 1), encoding="utf-8"
                )
            with mock.patch.object(
                tb_harness, "_compile_iverilog", fake_compile
            ), mock.patch.object(tb_harness, "_run") as runner:
                captures, statuses = tb_harness.simulate_runs(
                    workdir, "iverilog", 2, "lane.vvp",
                    [Path("pkg.sv"), Path("dut.sv"), Path("tb.sv")],
                )
            self.assertEqual(
                (workdir / "runs.txt").read_text(encoding="utf-8"), "2\n"
            )
            self.assertEqual(
                compiled["args"],
                (workdir, "iverilog", "lane.vvp",
                 [Path("pkg.sv"), Path("dut.sv"), Path("tb.sv")]),
            )
            runner.assert_called_once_with(
                ["vvp", "-n", str(workdir / "lane.vvp")], cwd=workdir
            )
        self.assertEqual(captures, [[0, 10], [1, 11]])
        self.assertEqual(statuses, [[0, 1], [1, 2]])


class ReExportTest(unittest.TestCase):
    def test_run_tb_re_exports_mix_lane_and_oneshot_dependencies(self):
        for name in (
            "mix", "MIX_DUT_SV", "MIX_FIXTURE_CASES", "MIX_RTL_MUTATIONS",
            "mix_derive_case", "mix_expected_ops", "mix_load_fixtures",
            "mix_load_receipt", "mix_write_case", "mix_simulate", "dr", "mx",
        ):
            with self.subTest(name=name):
                self.assertIs(getattr(run_tb, name), getattr(lane_mix, name))

    def test_run_tb_re_exports_mod_matrix_simulator_and_route_order(self):
        self.assertIs(run_tb.mm_simulate, lane_modmatrix.mm_simulate)
        self.assertIs(run_tb.MOD_MATRIX_INPUTS, lane_modmatrix.MOD_MATRIX_INPUTS)
        self.assertIs(run_tb.MOD_MATRIX_OUTPUTS, lane_modmatrix.MOD_MATRIX_OUTPUTS)

    def test_run_tb_re_exports_every_shared_lane_helper(self):
        for name in ("load_golden_vectors", "read_ops_rows", "simulate_runs",
                     "check_owner_row_budget"):
            with self.subTest(helper=name):
                self.assertIs(
                    getattr(run_tb, name), getattr(tb_harness, name)
                )

    def test_run_tb_re_exports_the_sine_vco_lane(self):
        # ``tb/lane_vco.py`` (#589): the names ``tb/run_voice.py`` /
        # ``tb/run_oneshot.py`` import off ``run_tb``, ``main``'s dispatch
        # table and ``except VcoCaptureIntegrityError`` handler resolve off
        # it.
        for name in ("VCO_DUT_SV", "VCO_RECEIPT_PATH",
                     "VcoCaptureIntegrityError", "vco", "vco_load_receipt",
                     "mm", "vg"):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(run_tb, name), getattr(lane_vco, name)
                )

    def test_run_tb_re_exports_vco2_lane_and_vco2_golden(self):
        # ``tb/run_voice.py`` imports VCO2_DUT_SV / VCO_LUT_SV / vc off
        # ``run_tb`` (#585), so every lane name re-exported there must be
        # the lane module's own object, never a second copy.
        for name in (
            "vco2", "vco_load_vectors", "vco2_derive_case", "vco2_write_case",
            "vco2_simulate", "vco_mismatch_trace_set",
            "vco_report_first_mismatch", "vco2_check_case",
            "vco2_expected_ops", "vco2_run_mutation",
            "vco_run_vector_mutation", "VCO2_DUT_SV", "VCO_LUT_SV",
            "VCO2_TB_SV", "VCO_VECTOR_DIR", "VCO_FROZEN_PREFIX",
            "VCO_SHAPE_MUTATION_CASE", "VCO_VECTOR_MUTATION_CASE",
            "VCO_SHADOW_MUTATION_INDEX", "VCO2_MUTATION_WALK_CAP",
            "VCO2_REPLAY_PAIR", "VCO_STREAM_NAMES", "vc",
        ):
            with self.subTest(name=name):
                self.assertIs(getattr(run_tb, name), getattr(lane_vco2, name))

    def test_run_tb_re_exports_the_patch_lane(self):
        # ``tb/lane_patch.py`` (#593): ``main``'s dispatch table resolves
        # ``patch`` off ``run_tb``. The ``normreplay`` lane's
        # ``render_binding_frames`` / ``render_binding_integration`` take the
        # frame builders straight from ``lane_patch`` (#597), so those names
        # are not re-exported here.
        for name in ("patch", "NOISE_CLIP_BYTES", "compare_run",
                     "crc16_ccitt_false", "frame", "paced"):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(run_tb, name), getattr(lane_patch, name)
                )

    def test_run_tb_re_exports_the_noise_lane(self):
        # ``tb/lane_noise.py`` (#604): ``main``'s dispatch table resolves
        # ``noise`` off ``run_tb``, ``tb/run_voice.py`` imports
        # ``NOISE_DUT_SV`` off it, ``tb/klt`` reads ``NOISE_RECEIPT_PATH``
        # off it, and
        # ``tests/test_noise_stream.py`` / ``tests/test_tb_emitted_constants.py``
        # read ``_noise_receipt_streams`` and ``nsg`` off it.
        for name in ("noise", "NOISE_DUT_SV", "NOISE_RECEIPT_PATH",
                     "_noise_receipt_streams", "nsg"):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(run_tb, name), getattr(lane_noise, name)
                )

    def test_run_tb_re_exports_the_normreplay_lane(self):
        # ``tb/lane_normreplay.py`` (#597): ``main``'s dispatch table
        # resolves ``normreplay`` off ``run_tb``, and ``tb/run_voice.py`` /
        # ``tb/run_oneshot.py`` import the other nine names off it.
        for name in ("normreplay", "NORMREPLAY_DUT_SV",
                     "NORMREPLAY_ALWAYS_ON_ANCHOR",
                     "NORMREPLAY_ALWAYS_ON_MUTANT",
                     "NORMREPLAY_ALWAYS_OFF_MUTANT",
                     "NORMREPLAY_WRONG_PEAK_ANCHOR",
                     "NORMREPLAY_WRONG_PEAK_MUTANT",
                     "NORMREPLAY_WRONG_RECIPROCAL_ANCHOR",
                     "NORMREPLAY_WRONG_RECIPROCAL_MUTANT", "nrg"):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(run_tb, name), getattr(lane_normreplay, name)
                )

    def test_lanes_import_without_the_runner(self):
        # Issue #622: every lane takes its shared symbols from the owner by
        # direct import, so none depends on ``run_tb`` being initialized.
        script = textwrap.dedent(
            """
            import sys

            sys.path.insert(0, sys.argv[1])
            import lane_adsr, lane_lfo, lane_mix, lane_modmatrix, lane_noise
            import lane_normreplay, lane_patch, lane_vco, lane_vco2

            assert "run_tb" not in sys.modules
            assert lane_mix.vco_load_receipt is lane_vco.vco_load_receipt
            assert (lane_normreplay.NOISE_RECEIPT_PATH
                    is lane_noise.NOISE_RECEIPT_PATH)
            """
        )
        proc = subprocess.run(
            [sys.executable, "-c", script, str(ROOT / "tb")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
