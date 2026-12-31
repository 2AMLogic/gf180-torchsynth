"""Fast freshness and sample-identity checks on the full UART/I2S simulation receipt."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tb"))
import run_fpgaio as io
from torchsynth_voice.patch_control_model import READY, decode_rsp_frames


class HostScriptTest(unittest.TestCase):
    def test_patch_deadline_and_abort_recovery(self):
        script = io.Script()
        script.reset_model()
        io.check_patch_recovery(script)

        replies = decode_rsp_frames(bytes(script.rx))
        commits = [(kind, payload) for kind, cmd, _, payload in replies
                   if cmd == io.protocol.CMD_PATCH_COMMIT]
        timeout = (io.protocol.KIND_ERROR, bytes([io.protocol.ErrorCode.TX_TIMEOUT]))
        self.assertEqual(commits, [(io.protocol.KIND_RESPONSE, b""), timeout, timeout])
        # The first three recovery transactions each had their abort ACK dropped.
        aborts = [seq for _, cmd, seq, _ in replies if cmd == io.protocol.CMD_PATCH_ABORT]
        self.assertEqual(aborts[:6], [6, 6, 12, 12, 18, 18])
        self.assertEqual(script.receiver.session, READY)

    def test_contract_transaction_id_and_capability_guards(self):
        script = io.Script()
        script.reset_model()

        # Same order as the pin scenario, which leaves replay caches behind.
        io.check_patch_recovery(script)
        io.check_session_guards(script)

        self.assertEqual(script.receiver.session, READY)

    def test_patch_replay_leaves_fresh_slot_available_across_rollover(self):
        script = io.Script()
        client = script.reset_model(65532)
        client.negotiate()
        client.reset()
        name = min(script.receiver.names)
        original = io.protocol.encode_param_word(1)

        io.check_patch_replay(script, client, name, original)

        self.assertEqual(script.receiver.session, READY)
        fresh = script.mock.active_patch["values"][name]
        self.assertNotEqual(fresh, original)
        self.assertEqual(script.receiver.active_bank[script.receiver.slot_of[name]],
                         int.from_bytes(fresh, "little", signed=True))

    def test_gate_written_to_pin_script_tracks_applied_patch(self):
        script = io.Script()
        client = script.reset_model()
        values = dict.fromkeys(script.receiver.names, bytes(4))
        name = min(values)
        subpatch = {name: io.protocol.encode_param_word(1)}

        def check_gate(expected):
            # The pin bench reads field 4 after comparing all response bytes.
            self.assertEqual(int(script.commands[-1].split()[4]), expected)

        client.negotiate()
        hello = client.frames_sent[-1]
        ready = script.reply
        io.stage(client, values, b"full")
        client.commit_patch(values)
        check_gate(1)
        script.send(hello)
        self.assertEqual(script.reply, ready)
        check_gate(1)

        io.stage(client, subpatch, b"update")
        client.commit_patch(subpatch)
        check_gate(1)
        client.negotiate()
        check_gate(0)
        io.stage(client, subpatch, b"first")
        client.commit_patch(subpatch)
        check_gate(0)

    def test_incomplete_patch_rejection_preserves_committed_state(self):
        for active in (False, True):
            with self.subTest(active=active):
                script = io.Script()
                client = script.reset_model()
                client.negotiate()
                values = dict.fromkeys(script.receiver.names, io.protocol.encode_param_word(1))
                if active:
                    io.stage(client, values, b"full")
                    client.commit_patch(values)
                bank = script.receiver.active_bank.copy()
                identity = script.receiver.identity

                io.reject_incomplete_patch(script, client, values, b"incomplete")

                self.assertEqual(script.receiver.session, READY)
                self.assertEqual(script.receiver.active_bank, bank)
                self.assertEqual(script.receiver.identity, identity)
                self.assertIs(script.receiver.patch_active, active)


class FpgaIoEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((ROOT / "fpga/reports/uart-i2s-simulation.json").read_text())

    def test_record_identifies_the_current_integration_and_oracle(self):
        self.assertFalse(self.record["git_tree_dirty"])
        self.assertEqual(self.record["source_sha256"], io.source_hashes())
        self.assertEqual(self.record["sentinel"]["case"], io.CASE)

    def test_receipt_covers_every_direct_verilator_input(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(io.subprocess, "run") as run:
            run.return_value.returncode = 0
            io.compile_sim(Path(tmp))
        for argument in run.call_args.args[0]:
            source = Path(argument)
            if source.suffix in {".sv", ".v", ".vlt"}:
                with self.subTest(source=source.name):
                    key = source.relative_to(ROOT).as_posix()
                    self.assertIn(key, self.record["source_sha256"])
                    self.assertEqual(self.record["source_sha256"][key],
                                     hashlib.sha256(source.read_bytes()).hexdigest())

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

    def test_replayed_trigger_and_chunk_do_not_advance_the_render(self):
        events = {e["event"]: e for e in self.record["cases"]["binding-mismatch"]["events"]}
        for name, render, count in (("STALE_OFFSET", 1, 17), ("STALE_CHUNK", 2, 0)):
            with self.subTest(event=name):
                self.assertEqual(events[name]["render_number"], render)
                self.assertEqual(events[name]["pass_bytes"], count)
                self.assertEqual(events[name]["bind_rejects"], 1)
                self.assertEqual(events[name]["core_words"], 0)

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
                "PATCH_UNCHANGED 0 0 0 0 0 0 0 0\n"
                "STALE_OFFSET 1 0 1 17 0 0 0 1\n"
                "STALE_CHUNK 2 0 1 0 0 0 0 1\n"
                "COLLIDED 2 0 1 351 0 0 0 1\n"
                "peak 2 0 1 705600 0 0 0 2\n"
                "REJECTED 2 0 2 705600 0 0 0 3\n"
                "PATCH_UNCHANGED 2 0 2 705600 0 0 0 4\n"
                "PATCH_UNCHANGED 2 0 2 705600 0 0 0 5\n"
                "END 2 0 2 705600 0 0 0 6\n"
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
