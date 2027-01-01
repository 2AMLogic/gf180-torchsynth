"""Shared signal/timing runtime adapter helpers (#405, #463, #541). Stdlib-only.

These tests establish that the two family adapters agree on the helpers they
share, and that the places where they deliberately differ are the only places
they differ. They render, measure and qualify nothing: a passing run says the
adapters' shared mechanics are consistent, never that any fault was detected
in the actual Voice.

The cross-family row-shape test is the standing regression guard for #463.
``paired_exactness`` had drifted -- signal reported ``mean_error`` and timing
did not, from otherwise identical bodies -- and nothing failed. Both families
now route through one body, and a future one-sided edit fails here.

The unified fail-closed guard tests are the standing regression guard for
#541: five verification checks existed only in the signal copy of the two
``evaluate_process`` bodies (sham consumed replacements, duplicate and
undeclared-instance consumed evidence, the module-event operator/trace/slot
binding, and the non-empty mandatory-detector predicate). Both families now
route through the shared helpers, and each guard below refuses for BOTH
families.

The shared voice-ops helper tests are the standing regression guard for #633:
the two adapters each carried an identical copy of the refusal, manifest-digest
and binary32 slot-codec helpers. They now have one definition in the
stdlib-only leaf ``voice_ops_common``, and the pinned workers must still load
their adapter by file path on a host with no Torch and no importable package.
"""

import ast
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from torchsynth_voice import mutations  # noqa: E402
from torchsynth_voice import mutation_family_runtime as family  # noqa: E402
from torchsynth_voice import mutations_signal_runtime as sr  # noqa: E402
from torchsynth_voice import mutations_timing_runtime as tr  # noqa: E402
from torchsynth_voice import signal_voice_ops as sops  # noqa: E402
from torchsynth_voice import timing_voice_ops as tops  # noqa: E402
from torchsynth_voice import voice_ops_common  # noqa: E402
from torchsynth_voice.mutations import MutationError  # noqa: E402

import test_mutations_signal_runtime as signal_fixtures  # noqa: E402
import test_mutations_timing_runtime as timing_fixtures  # noqa: E402

REFERENCE = [0.0, 0.25, -0.5, 1.0, 0.125, -0.125, 0.0, 0.75]

_REGISTRY_SNAPSHOT = None


def setUpModule():
    # Scope the operators the guard tests register to this module: the full
    # suite shares one process, and test_mutations_matrix pins the global
    # registry count (same contract as the two family test modules).
    global _REGISTRY_SNAPSHOT
    _REGISTRY_SNAPSHOT = dict(mutations.OPERATORS)


def tearDownModule():
    mutations.OPERATORS.clear()
    mutations.OPERATORS.update(_REGISTRY_SNAPSHOT)


# The shared paired-exactness row. Named explicitly so that adding or dropping
# a key is a deliberate edit to this list, not a silent drift in one family.
ROW_KEYS = (
    "trace",
    "pair_status",
    "time_origin",
    "framing_match",
    "exact_equal",
    "max_abs_error",
    "mean_error",
    "first_divergence_index",
    "verdict",
)


class SharedVoiceDataflowTests(unittest.TestCase):
    """One pinned-Voice dataflow table and route tuple for both adapters (#481).

    The two adapters used to carry hand-maintained copies of the 32-entry
    ``DATAFLOW`` table, and the signal adapter a hardcoded route-name literal;
    both ``test_dataflow_covers_the_registry`` tests compare only the trace
    *names*, so a divergence inside a value list -- exactly what the route
    literal feeds -- stayed green with the drift in place. The table and the
    tuple now live once in the shared family module and the adapters alias
    them; these tests are the guards that keep it that way.
    """

    def test_adapters_share_one_dataflow_object(self):
        # Identity, not equality: a reintroduced literal copy in either
        # adapter fails here even while the copy is still byte-identical.
        self.assertIs(sr.DATAFLOW, tr.DATAFLOW)
        self.assertIs(sr.DATAFLOW, family.VOICE_DATAFLOW)

    def test_timing_ops_route_traces_match_the_shared_tuple(self):
        # ``timing_voice_ops`` keeps its own operator-facing ROUTE_TRACES (the
        # release-era worker loads that module by file path, so it cannot
        # import the family module); this equality is what keeps it aligned.
        self.assertEqual(tops.ROUTE_TRACES, family.VOICE_ROUTE_TRACES)

    def test_dataflow_route_values_come_from_the_shared_tuple(self):
        routes = list(family.VOICE_ROUTE_TRACES)
        for producer in ("adsr_1.output", "adsr_2.output",
                         "lfo_1.post_control_vca", "lfo_2.post_control_vca"):
            self.assertEqual(family.VOICE_DATAFLOW[producer], routes)


# The helpers the two adapters share. Named explicitly so that adding or
# dropping one is a deliberate edit here, not a silent drift in one adapter.
SHARED_HELPERS = (
    "RealisationRefused",
    "require",
    "sha256",
    "canonical",
    "frozen_inventory_digest",
    "_require_little_endian",
    "floats",
    "pack",
    "to_binary32",
    "numerically_equal",
)
VOICE_OPS_DIR = ROOT / "src/torchsynth_voice"
COMMON_PATH = VOICE_OPS_DIR / "voice_ops_common.py"
ADAPTER_PATHS = {
    "signal": VOICE_OPS_DIR / "signal_voice_ops.py",
    "timing": VOICE_OPS_DIR / "timing_voice_ops.py",
}
MANIFEST_REFUSAL = (
    "campaign manifest is not runtime-family-campaign-v1 revision 3 with the"
    " frozen inventory digest this {family} adapter realises"
)

# Runs in a fresh interpreter started with ``-I -S``: no ``src`` on sys.path,
# no site-packages and no environment, so the package cannot be imported and
# the only way to the shared helpers is the adapter's own by-path load.
BY_PATH_PROBE = r"""
import json
import sys

sys.modules["torch"] = None  # any ``import torch`` now raises ImportError
root, worker_name = sys.argv[1], sys.argv[2]
shared = sys.argv[3:]
sys.path.insert(0, root + "/env/release-era")
worker = __import__(worker_name)
ops = worker.ops

facts = {
    "adapter": ops.__name__,
    "adapter_package": ops.__package__,
    "adapter_file": ops.__file__,
    "registered": sys.modules.get(ops.__name__) is ops,
    "defined_in": {},
    "defined_as": {},
}
for name in shared:
    value = getattr(ops, name)
    if isinstance(value, type):
        # The class ``require`` raises is the one the adapter re-exports.
        home = ops.require.__globals__
        facts["refusal_class_is_shared"] = home["RealisationRefused"] is value
        facts["refusal_is_value_error"] = issubclass(value, ValueError)
    else:
        home = value.__globals__
    facts["defined_in"][name] = home["__file__"]
    facts["defined_as"][name] = home["__name__"]

try:
    ops.floats(b"\x00\x00\x00")
    facts["slot_refusal"] = None
except ops.RealisationRefused as refusal:
    facts["slot_refusal"] = [type(refusal).__name__, str(refusal)]
facts["slot_round_trip"] = list(ops.floats(ops.pack([0.5, -0.25]), 2))

manifest, _ = worker.load_manifest()
facts["manifest_accepted"] = (
    ops.frozen_inventory_digest(manifest) == ops.MANIFEST_FROZEN_SHA256
)
manifest["cases"] = []
try:
    ops.require_manifest_binding(manifest)
    facts["manifest_refusal"] = None
except ValueError as refusal:
    facts["manifest_refusal"] = [type(refusal).__name__, str(refusal)]

facts["torch_blocked"] = sys.modules.get("torch", "absent") is None
facts["foreign_modules"] = sorted(
    name for name in sys.modules
    if name.split(".")[0] in ("torchsynth", "torchsynth_voice", "numpy")
)
print(json.dumps(facts))
"""


def _top_level_definitions(path):
    """Every name a top-level ``def``/``class`` binds, repeats included."""
    return [node.name for node in ast.parse(path.read_text()).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]


class SharedVoiceOpsHelpersTests(unittest.TestCase):
    """One definition of the helpers both voice-ops adapters use (#633).

    ``canonical``, ``frozen_inventory_digest`` and ``floats`` decide whether a
    manifest is accepted and how slot bytes are decoded; two copies could
    drift without any test failing. These tests keep the single definition in
    place and keep it reachable the two ways it is actually reached: through
    the package on the host, and by file path from the pinned workers.
    """

    def test_each_shared_helper_has_exactly_one_definition(self):
        self.assertEqual(sorted(_top_level_definitions(COMMON_PATH)), sorted(SHARED_HELPERS))
        for family_name, path in ADAPTER_PATHS.items():
            with self.subTest(adapter=family_name):
                redefined = set(_top_level_definitions(path)) & set(SHARED_HELPERS)
                self.assertEqual(redefined, set())

    def test_both_adapters_re_export_the_one_definition(self):
        # Identity, not equality: a reintroduced copy in either adapter fails
        # here even while the copy is still byte-identical.
        for name in SHARED_HELPERS:
            with self.subTest(helper=name):
                shared = getattr(voice_ops_common, name)
                self.assertIs(getattr(sops, name), shared)
                self.assertIs(getattr(tops, name), shared)
        self.assertIs(sr.ops, sops)
        self.assertIs(tr.ops, tops)

    def test_the_shared_module_is_a_stdlib_only_leaf(self):
        tree = ast.parse(COMMON_PATH.read_text(), feature_version=(3, 9))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "package-relative import in the shared leaf")
                imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
        self.assertEqual(imported, {"array", "hashlib", "json", "math", "struct", "sys"})

    def test_adapters_stay_python39_and_free_of_package_relative_imports(self):
        for family_name, path in ADAPTER_PATHS.items():
            with self.subTest(adapter=family_name):
                tree = ast.parse(path.read_text(), feature_version=(3, 9))
                relative = [node for node in ast.walk(tree)
                            if isinstance(node, ast.ImportFrom) and node.level]
                self.assertEqual(relative, [])

    def test_refusals_raised_by_shared_helpers_are_the_adapters_own_class(self):
        for ops in (sops, tops):
            with self.subTest(adapter=ops.FAMILY):
                self.assertTrue(issubclass(ops.RealisationRefused, ValueError))
                with self.assertRaises(ops.RealisationRefused) as caught:
                    ops.require(False, "declared precondition")
                self.assertEqual(str(caught.exception), "declared precondition")
                with self.assertRaises(ops.RealisationRefused) as caught:
                    ops.floats(b"\x00\x00\x00")
                self.assertEqual(str(caught.exception), "slot bytes are not binary32")
                with self.assertRaises(ops.RealisationRefused) as caught:
                    ops.floats(ops.pack([0.0, 1.0]), 3)
                self.assertEqual(str(caught.exception),
                                 "slot frame mismatch: declared 3 samples, observed 2")
                with self.assertRaises(ops.RealisationRefused) as caught:
                    ops.pack([float("inf")])
                self.assertEqual(str(caught.exception), "nonfinite replacement value")

    def test_manifest_binding_refusal_messages_are_unchanged(self):
        for module, ops in ((sr, sops), (tr, tops)):
            with self.subTest(adapter=ops.FAMILY):
                manifest, _ = module.load_manifest(ROOT)
                ops.require_manifest_binding(manifest)
                expected = MANIFEST_REFUSAL.format(family=ops.FAMILY)
                for tamper in (lambda m: m.update(revision=m["revision"] + 1),
                               lambda m: m["frozen_inventory_digest"].update(sha256="0" * 64),
                               lambda m: m.update(cases=[])):
                    tampered = copy.deepcopy(manifest)
                    tamper(tampered)
                    # The binding refusal is a plain ValueError, never the
                    # realisation refusal the worker turns into an event.
                    with self.assertRaises(ValueError) as caught:
                        ops.require_manifest_binding(tampered)
                    self.assertIs(type(caught.exception), ValueError)
                    self.assertEqual(str(caught.exception), expected)
                    with self.assertRaises(MutationError) as wrapped:
                        family.manifest_binding(tampered, "0" * 64, ops)
                    self.assertEqual(str(wrapped.exception), expected)

    def test_workers_load_their_adapter_by_path_without_torch(self):
        for family_name in ("signal", "timing"):
            with self.subTest(worker=family_name):
                completed = subprocess.run(
                    [sys.executable, "-I", "-S", "-c", BY_PATH_PROBE, str(ROOT),
                     "mutation_worker_" + family_name, *SHARED_HELPERS],
                    capture_output=True, text=True, timeout=120)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                facts = json.loads(completed.stdout)
                adapter = family_name + "_voice_ops"
                # Loaded by path under a bare name: no parent package exists.
                self.assertEqual(facts["adapter"], adapter)
                self.assertEqual(facts["adapter_package"], "")
                self.assertEqual(Path(facts["adapter_file"]), ADAPTER_PATHS[family_name])
                self.assertTrue(facts["registered"])
                self.assertEqual(facts["foreign_modules"], [])
                self.assertTrue(facts["torch_blocked"])
                # Every shared helper came from the one sibling file.
                self.assertEqual(sorted(facts["defined_in"]), sorted(SHARED_HELPERS))
                for name in SHARED_HELPERS:
                    self.assertEqual(Path(facts["defined_in"][name]), COMMON_PATH, name)
                    self.assertEqual(facts["defined_as"][name], "voice_ops_common", name)
                self.assertTrue(facts["refusal_class_is_shared"])
                self.assertTrue(facts["refusal_is_value_error"])
                self.assertEqual(facts["slot_refusal"],
                                 ["RealisationRefused", "slot bytes are not binary32"])
                self.assertEqual(facts["slot_round_trip"], [0.5, -0.25])
                self.assertTrue(facts["manifest_accepted"])
                self.assertEqual(
                    facts["manifest_refusal"],
                    ["ValueError", MANIFEST_REFUSAL.format(family=family_name)])


class PairedExactnessRowTests(unittest.TestCase):
    """One row shape for both families, including ``mean_error`` (#463)."""

    def test_both_families_report_the_same_row_keys(self):
        for candidate in (list(REFERENCE),                      # exactly equal
                          [0.0] + REFERENCE[:-1],               # one-sample delay
                          [x + 0.5 for x in REFERENCE],         # dc offset
                          REFERENCE[:-1]):                      # frame mismatch
            signal_row = sr.paired_exactness(REFERENCE, candidate, 441.0, "probe.trace")
            timing_row = tr.paired_exactness(REFERENCE, candidate, 441.0, "probe.trace")
            self.assertEqual(tuple(signal_row), ROW_KEYS)
            self.assertEqual(tuple(timing_row), ROW_KEYS)
            self.assertEqual(signal_row, timing_row)

    def test_mean_error_is_reported_by_both_families(self):
        # Before #463 the timing row omitted this key entirely.
        offset = [x + 0.5 for x in REFERENCE]
        for module in (sr, tr):
            row = module.paired_exactness(REFERENCE, offset, 441.0, "probe.trace")
            self.assertIn("mean_error", row)
            self.assertEqual(row["mean_error"], 0.5)
            self.assertEqual(row["verdict"], "FAIL")

    def test_mean_error_is_none_on_an_unmeasured_pair(self):
        for module in (sr, tr):
            row = module.paired_exactness(REFERENCE, REFERENCE[:-1], 441.0, "probe.trace")
            self.assertEqual(row["pair_status"], "frame_mismatch")
            self.assertIsNone(row["mean_error"])

    def test_the_row_never_aligns(self):
        # Aligning would mask exactly the faults the time-locked detectors
        # exist to catch, so a delayed candidate must still FAIL.
        delayed = [0.0] + REFERENCE[:-1]
        for module in (sr, tr):
            row = module.paired_exactness(REFERENCE, delayed, 441.0, "probe.trace")
            self.assertEqual((row["verdict"], row["time_origin"], row["framing_match"]),
                             ("FAIL", "index-zero", 1))
            self.assertGreater(row["max_abs_error"], 0)


class SeamTraceTests(unittest.TestCase):
    """``seam_traces`` / ``blast_radius`` carry the timing-only ``partner``."""

    def test_partner_is_collected_after_its_trace(self):
        realised = [("op", {"trace": "a", "partner": "b"})]
        self.assertEqual(family.seam_traces(realised), ["a", "b"])

    def test_targets_without_a_partner_are_unaffected(self):
        realised = [("op", {"trace": "a"}), ("op", {"trace": "a"}), ("op", {"parameter": "p"})]
        self.assertEqual(family.seam_traces(realised), ["a"])

    def test_blast_radius_walks_the_partner_branch(self):
        dataflow = {"a": ["a_out"], "b": ["b_out"], "a_out": [], "b_out": []}
        without = family.blast_radius([("op", {"trace": "a"})], dataflow, {})
        with_partner = family.blast_radius(
            [("op", {"trace": "a", "partner": "b"})], dataflow, {})
        self.assertEqual(without, ["a_out"])
        self.assertEqual(with_partner, ["a_out", "b_out"])

    def test_blast_radius_resolves_a_parameter_through_its_root(self):
        dataflow = {"r": ["r_out"], "r_out": []}
        self.assertEqual(
            family.blast_radius([("op", {"parameter": "p"})], dataflow, {"p": "r"}),
            ["r", "r_out"])

    def test_no_signal_realisation_declares_a_partner(self):
        # The timing bodies are supersets only because this holds.
        for realised in sr.REALISATIONS.values():
            for _, target in realised:
                self.assertNotIn("partner", target)


class RequestIdentityTests(unittest.TestCase):
    """Each family keeps its own prefix, domain and bound keys."""

    def test_prefixes_stay_distinct(self):
        manifest, _ = sr.load_manifest(ROOT)
        case = sr.case_record(manifest, "global-0")
        self.assertTrue(sr.request_identity(manifest, case).startswith("srq1-"))
        timing_manifest, _ = tr.load_manifest(ROOT)
        timing_case = tr.case_record(timing_manifest, "global-0")
        self.assertTrue(tr.request_identity(timing_manifest, timing_case).startswith("trq1-"))

    def test_the_two_families_bind_different_identities(self):
        manifest, _ = sr.load_manifest(ROOT)
        case = sr.case_record(manifest, "global-0")
        self.assertNotEqual(sr.request_identity(manifest, case)[5:],
                            tr.request_identity(manifest, case)[5:])

    def test_extra_keys_change_the_digest(self):
        manifest, _ = tr.load_manifest(ROOT)
        case = tr.case_record(manifest, "global-0")
        bare = family.request_identity(manifest, case, __import__(
            "torchsynth_voice.timing_voice_ops", fromlist=["x"]),
            prefix="x-", domain=b"d\n")
        extended = family.request_identity(manifest, case, __import__(
            "torchsynth_voice.timing_voice_ops", fromlist=["x"]),
            prefix="x-", domain=b"d\n", extra={"family": "timing"})
        self.assertNotEqual(bare, extended)


class ExpectedAttemptsTests(unittest.TestCase):
    """The optional ``case_record`` precheck is the families' one asymmetry."""

    def test_both_families_order_controls_then_entries_then_clean_rerun(self):
        for module in (sr, tr):
            manifest, _ = module.load_manifest(ROOT)
            names = module.expected_attempts(manifest, "global-0")
            self.assertEqual(names[:3], list(module.CONTROL_ATTEMPTS))
            self.assertEqual(names[-1], "clean_rerun")
            self.assertEqual(len(names), len(set(names)))

    def test_signal_refuses_an_unknown_case_and_timing_does_not(self):
        # Pre-existing, now an explicit argument rather than two near-copies
        # that happen to differ by one line (#463).
        signal_manifest, _ = sr.load_manifest(ROOT)
        with self.assertRaises(MutationError):
            sr.expected_attempts(signal_manifest, "no-such-case")
        timing_manifest, _ = tr.load_manifest(ROOT)
        self.assertEqual(tr.expected_attempts(timing_manifest, "no-such-case"),
                         list(tr.CONTROL_ATTEMPTS) + ["clean_rerun"])


class RuntimeDefinitionTests(unittest.TestCase):
    """The ``configure`` hook is the only trace-seam difference."""

    def test_summaries_name_their_own_family_and_provenance(self):
        for module, label, provenance in ((sr, "signal", "signal_voice_ops"),
                                          (tr, "timing", "timing_voice_ops")):
            definitions = module.runtime_definitions()
            self.assertTrue(definitions)
            for definition in definitions.values():
                self.assertTrue(definition["summary"].startswith(label + "-family voice-runtime"))
            # The sham summary names no realisation, so it carries no
            # provenance or campaign binding tail -- as in both originals.
            (sham,) = [d for d in definitions.values() if d["sham"]]
            self.assertEqual(
                sham["summary"],
                label + "-family voice-runtime sham: traverse the family dispatch"
                " and return the original slot")
            non_sham = [d for d in definitions.values() if not d["sham"]]
            self.assertTrue(non_sham)
            for definition in non_sham:
                self.assertIn(provenance, definition["summary"])
                self.assertTrue(definition["summary"].endswith(
                    f"); bound to {module.ops.MANIFEST_IDENTITY} revision {module.ops.MANIFEST_REVISION}"))

    def test_only_timing_declares_control_trace_and_partner(self):
        signal_configurations = [d["configuration"] for d in sr.runtime_definitions().values()]
        for configuration in signal_configurations:
            self.assertNotIn("control_trace", configuration)
            self.assertNotIn("partner", configuration)
        timing_configurations = [d["configuration"] for d in tr.runtime_definitions().values()]
        self.assertTrue(any("control_trace" in c for c in timing_configurations))
        self.assertTrue(any("partner" in c for c in timing_configurations))

    def test_every_definition_carries_the_shared_shape(self):
        for module in (sr, tr):
            for definition in module.runtime_definitions().values():
                self.assertEqual(tuple(definition),
                                 ("version", "seam", "sham", "magnitude", "configuration",
                                  "composes_with", "summary"))
                self.assertEqual(definition["version"], 1)
                self.assertEqual(definition["configuration"]["slot"],
                                 {"type": "integer", "minimum": 0})


class UnifiedFailClosedGuardsTests(unittest.TestCase):
    """The five verification gates that had drifted signal-only (#541).

    Signal and timing validated worker reports through two copies of the same
    gate logic, and five fail-closed checks existed only in the signal copy.
    Both ``evaluate_process`` bodies now route through the shared helpers, so
    each guard below refuses for BOTH families; a future one-sided removal
    fails here twice instead of silently weakening one family's report. The
    synthetic processes come from the two family test modules: unit fixtures
    exercise adapter mechanics only and never qualify actual-Voice coverage.
    """

    CELL = {"signal": "signal:gain.db", "timing": "timing:route-sign-flip"}

    @classmethod
    def setUpClass(cls):
        cls.signal = signal_fixtures.SyntheticProcess("global-0")
        cls.timing = timing_fixtures.SyntheticProcess("global-31")

    def process(self, label):
        return self.signal if label == "signal" else self.timing

    def evaluate(self, label, records, schedules):
        process = self.process(label)
        if label == "signal":
            return sr.evaluate_process(
                signal_fixtures.MANIFEST, signal_fixtures.MANIFEST_SHA256,
                signal_fixtures.DOCUMENT, signal_fixtures.INVENTORY,
                signal_fixtures.CATALOG, process.case_id, 1, schedules, records,
                process.store.__getitem__, estimator=signal_fixtures.refusing_estimator)
        return tr.evaluate_process(
            timing_fixtures.MANIFEST, timing_fixtures.MANIFEST_SHA256,
            timing_fixtures.DOCUMENT, timing_fixtures.INVENTORY,
            timing_fixtures.CATALOG, process.case_id, 1, schedules, records,
            process.store.__getitem__)

    def assertBothRefuse(self, mutate, pattern):
        for label in ("signal", "timing"):
            with self.subTest(family=label):
                process = self.process(label)
                records = copy.deepcopy(process.records)
                schedules = copy.deepcopy(process.schedules)
                mutate(label, records, schedules)
                with self.assertRaisesRegex(MutationError, pattern):
                    self.evaluate(label, records, schedules)

    def test_the_sham_control_may_not_consume_replacements(self):
        # Signal always refused this; timing's copy omitted the guard even
        # though the shared worker records the field identically.
        self.assertBothRefuse(
            lambda label, r, s: r["sham"].update(consumed_replacements=[
                {"instance_id": "drifted", "trace": "vco_1.post_vca", "slot": 0,
                 "sha256": "0" * 64, "file": "nowhere"}]),
            "sham consumed a replacement")

    def test_duplicate_consumed_replacement_evidence_refuses(self):
        # Timing's dict comprehension silently overwrote duplicates.
        self.assertBothRefuse(
            lambda label, r, s: r[self.CELL[label]]["consumed_replacements"].append(
                r[self.CELL[label]]["consumed_replacements"][0]),
            "duplicate consumed replacement evidence")

    def test_consumed_replacement_for_an_undeclared_instance_refuses(self):
        # Timing's copy never checked the evidence against the schedule.
        self.assertBothRefuse(
            lambda label, r, s: r[self.CELL[label]]["consumed_replacements"][0].update(
                instance_id="undeclared-instance"),
            "consumed replacement evidence for an undeclared instance")

    def test_module_event_detail_is_bound_to_its_schedule_row(self):
        # Timing's evaluator never verified operator/trace/slot even though
        # the real timing worker populates all three; only the synthetic
        # fixture omitted them because nothing checked.
        for field, value in (("operator", "drifted.op"), ("trace", "foreign.trace"),
                             ("slot", None)):
            self.assertBothRefuse(
                lambda label, r, s, field=field, value=value:
                    r[self.CELL[label]]["events"][0]["detail"].update({field: value}),
                "not bound to its scheduled operator/trace/slot")

    def test_an_empty_mandatory_detector_set_is_never_vacuously_detected(self):
        # Timing's predicate was bare ``all(...)`` over the row set, which is
        # vacuously True when a cell has no mandatory detector rows.
        cell = {"mandatory_detectors": []}
        entry = {"detector_ids": [], "runtime_truth": {"compared_traces": []}}
        self.assertFalse(family.evaluate_mandatory_detectors(
            cell, entry, {}, {}, {}, {}, {"traces": []}, lambda record, trace: []))


if __name__ == "__main__":
    unittest.main()
