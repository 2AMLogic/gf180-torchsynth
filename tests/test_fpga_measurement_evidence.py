"""Check the toolchain input binding of the committed FPGA measurement."""

import hashlib
import json
import unittest
from pathlib import Path


FPGA = Path(__file__).resolve().parents[1] / "fpga"


class FpgaMeasurementEvidenceTests(unittest.TestCase):
    def test_requirements_match_the_measured_build(self):
        report = json.loads(
            (FPGA / "reports/fpga-build-report.json").read_text(encoding="utf-8")
        )
        requirements = (FPGA / "requirements.txt").read_bytes()
        self.assertEqual(
            hashlib.sha256(requirements).hexdigest(),
            report["hashes_sha256"]["requirements"],
            "fpga/requirements.txt differs from the measured toolchain inputs. "
            "Retain the measured pins or qualify the change under DR-0017.",
        )
