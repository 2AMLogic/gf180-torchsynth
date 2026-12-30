"""Fast freshness and sample-identity checks on the full UART/I2S simulation receipt."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tb"))
import run_fpgaio as io


class FpgaIoEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((ROOT / "fpga/reports/uart-i2s-simulation.json").read_text())

    def test_record_identifies_the_current_integration_and_oracle(self):
        self.assertFalse(self.record["git_tree_dirty"])
        self.assertEqual(self.record["source_sha256"], io.source_hashes())
        self.assertEqual(self.record["sentinel"]["case"], io.CASE)

    def test_record_identifies_the_current_fixture_and_expected_words(self):
        # Regenerate: the stimulus and oracle depend on far more than any
        # hand-written source list (float_sources.py generates the C8 stream).
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            io.fixture(work)
            digests = {p.name: io.sha(p.read_bytes()) for p in work.iterdir()}
        self.assertEqual(self.record["sentinel"]["fixture_sha256"], digests)

    def test_fresh_renders_match_both_independent_captures(self):
        expected = self.record["sentinel"]["fixture_sha256"]["expected.s24le"]
        silence = hashlib.sha256(bytes(176400 * 3)).hexdigest()
        self.assertNotEqual(expected, silence)
        case = self.record["cases"]["reset-repeat"]
        complete = [e for e in case["events"] if e["event"] == "COMPLETE"]
        self.assertEqual(len(complete), 2)
        self.assertNotEqual(complete[0]["render_number"], complete[1]["render_number"])
        for event in complete:
            self.assertEqual(event["pass_bytes"], 705600)
            clip = event["render_number"]
            for tap, digest in (("core", expected), ("left", expected), ("right", silence)):
                self.assertEqual(event[tap + "_words"], 176400)
                self.assertEqual(case["sha256"][f"{tap}{clip}.s24le"], digest)

    def test_binding_rejection_releases_no_words(self):
        case = self.record["cases"]["binding-mismatch"]
        rejected, = [e for e in case["events"] if e["event"] == "REJECTED"]
        for tap in ("core", "left", "right"):
            self.assertEqual(rejected[tap + "_words"], 0)
            file = f"{tap}{rejected['render_number']}.s24le"
            self.assertEqual(case["sha256"][file], hashlib.sha256(b"").hexdigest())

    def test_checker_requires_empty_captures_for_a_rejected_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in ("uart_expected.bin", "uart_capture.bin"):
                (directory / name).write_bytes(b"reply")
            (directory / "status.txt").write_text(
                "STALE_OFFSET 1 0 1 17 0 0 0 1\n"
                "COLLIDED 2 0 1 351 0 0 0 1\n"
                "peak 2 0 1 705600 0 0 0 2\n"
                "REJECTED 2 0 2 705600 0 0 0 3\n"
                "END 2 0 2 705600 0 0 0 4\n"
            )
            missing = directory / "left2.s24le"
            for clip in (1, 2):
                for tap in ("core", "left", "right"):
                    capture = directory / f"{tap}{clip}.s24le"
                    if capture != missing:
                        capture.touch()
            with self.assertRaises(FileNotFoundError) as failure:
                io.check_scenario(directory, "binding-mismatch", b"")
            self.assertEqual(Path(failure.exception.filename), missing)
