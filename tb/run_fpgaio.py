#!/usr/bin/env python3
"""PDK-free UART -> one-shot Voice -> I2S integration and capture comparison."""
import argparse
import hashlib
import json
import platform
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import lane_patch as patch
import run_voice as voice
from torchsynth_voice import core_protocol as protocol
from torchsynth_voice.core_protocol_mock import MockCore
from torchsynth_voice.protocol_client import HostClient, ProtocolError, ProtocolTimeout

ROOT = voice.ROOT
RTL = ROOT / "fpga/rtl"
VERILATOR_CONFIG = voice.TB_ROOT / "fpgaio.vlt"
CASE = "voice:binding-distinct"
IDENTITY = b"voice:binding-distinct/q10.21/slot0"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packed(words, width):
    """First lane occupies the low bits of the SV packed port."""
    return sum((int(word) & ((1 << width) - 1)) << (width * i)
               for i, word in enumerate(words))


def write_hex(path, words, digits):
    with path.open("w") as f:
        for word in words:
            f.write(f"{word:0{digits}x}\n")


def fixture(work):
    ctx = voice.voice_context("full")
    physical, normalized = voice.voice_resolve_case(CASE, ctx, None)
    values = {key: protocol.encode_param_word(value) for key, value in physical.items()}
    # Exactly representable binary fractions. The frozen model and all shadows
    # see what the patch bank can actually store, including its time precision.
    decoded = {key: float(protocol.decode_param_word(word)) for key, word in values.items()}
    case = voice.voice_derive_case(ctx["formats"], ctx["fcp"], CASE, decoded, normalized)
    ctl = (packed((env["shadow"][stage][tick] for env in case["adsr"]
                   for stage in ("attack", "decay", "release")), 32)
           for tick in range(voice.CONTROL_SAMPLES))
    write_hex(work / "ctl.hex", ctl, 18 * 8)
    audio = zip(case["fq1"], case["fq2"], case["square_q"], case["left_q"])
    write_hex(work / "audio.hex", (packed(row, 32) for row in audio), 4 * 8)
    statics = [case["eps60"] & 0xffffffff, case["eps60"] >> 32,
               case["statics"]["vco2_partials"], case["statics"]["vco1_init"],
               case["statics"]["vco2_init"]]
    for lfo in case["lfo"]:
        statics.extend([lfo["init"], *lfo["weights"]])
    write_hex(work / "static.hex", (w & 0xffffffff for w in statics), 8)
    write_hex(work / "bank.hex",
              (int.from_bytes(values[k], "little") for k in sorted(values)), 8)
    voice.write_lut_memh(ctx["formats"].table, work / "audio_lut.hex")
    voice.write_lut_memh(ctx["fcp"].table, work / "ctl_lut.hex")
    noise = case["noise_bytes"]
    (work / "noise.bin").write_bytes(noise)
    expected = case["traces"]["mixer.output"]
    if len(expected) != voice.AUDIO_SAMPLES or not any(expected):
        raise ValueError("expected a non-silent, full-length sentinel")
    (work / "expected.s24le").write_bytes(
        b"".join(w.to_bytes(3, "little", signed=True) for w in expected))
    return values, noise


class Script:
    """HostClient transport. Save each request and its independent reply for the pin bench."""
    max_frame_bytes = 1035

    def __init__(self):
        self.receiver = patch.patch_build_model()
        self.receiver.timeout_cycles = 200_000  # 2 ms at the pin bench's 100 MHz
        self.commands = []
        self.tx = bytearray()
        self.rx = bytearray()
        self.noise_count = 0
        self.pipeline_reset = False

    def reset_model(self, sequence_start=1):
        self.receiver.reset()
        self.clock_cycles = 0
        self.next_interval = None
        self.drop_reply = False
        self.mock = MockCore(name_table=self.receiver.names, name_table_sha256=self.receiver.table_sha256,
                             rx_queue_depth=1, patch_timeout_s=Fraction(2, 1000),
                             clock=lambda: Fraction(self.clock_cycles, 100_000_000),
                             require_full_patch=True)
        return self.client(sequence_start)

    def client(self, sequence_start):
        return HostClient(self, name_table_sha256=self.receiver.table_sha256, profile_id=patch.CORE_PROFILE_ID,
                          source_version=patch.SOURCE_VERSION, capabilities=7, sequence_start=sequence_start)

    def exchange(self, data, response):
        state = self.receiver.session
        active = int(self.receiver.patch_active)
        self.commands.append(f"F {len(data)} {len(response)} {state} {active} {self.noise_count}")
        self.tx.extend(data)
        self.rx.extend(response)

    def raw(self, data):
        # Junk, truncated frames and damaged CRCs need the byte parser.
        reply = self.receiver.receive(data)
        self.exchange(data, reply)
        return reply

    def send(self, data):
        interval = self.next_interval
        self.next_interval = None
        if interval is not None:
            self.clock_cycles += interval
            self.commands.append(f"INTERVAL {interval}")
        self.reply = self.mock.handle_frame(data)
        if self.receiver.receive(data, interval_cycles=interval) != self.reply:
            raise ValueError("receiver and protocol mock disagree on the UART reply")
        if protocol.decode_frame(self.reply).kind == protocol.KIND_RESPONSE:
            frame = protocol.decode_frame(data)
            if frame.command == protocol.CMD_NOISE_STREAM:
                self.noise_count += len(protocol.decode_noise_stream(frame.payload).data)
        if self.pipeline_reset:
            # A RESET behind the chunk, unawaited: the receiver is still
            # streaming, so it rejects it (ahead of the ACK on a shared edge).
            self.pipeline_reset = False
            reset = patch.frame(protocol.CMD_RESET, 502)
            busy = protocol.encode_frame(protocol.KIND_ERROR, protocol.CMD_RESET, 502,
                                         bytes([protocol.ErrorCode.BUSY]))
            self.exchange(data + reset, busy + self.reply)
        else:
            self.exchange(data, self.reply)

    def recv(self):
        if self.drop_reply:
            self.drop_reply = False
            raise ProtocolTimeout("deliberately dropped first abort ACK")
        return self.reply

    def bad_crc(self, frame):
        bad = frame[:-1] + bytes([frame[-1] ^ 1])
        decoded = protocol.decode_frame(self.raw(bad))
        if decoded.kind != protocol.KIND_ERROR or decoded.payload != bytes([protocol.ErrorCode.BAD_FRAME]):
            raise ValueError("receiver mirror did not reject the corrupted CRC")

    def reject_replay(self, frame):
        self.send(frame)
        reply = protocol.decode_frame(self.reply)
        if reply.kind != protocol.KIND_ERROR or reply.payload != bytes([protocol.ErrorCode.BAD_SEQUENCE]):
            raise ValueError("replayed frame did not receive BAD_SEQUENCE")

    def save(self, directory):
        (directory / "commands.txt").write_text("\n".join(self.commands + ["END"]) + "\n")
        (directory / "uart_in.bin").write_bytes(self.tx)
        (directory / "uart_expected.bin").write_bytes(self.rx)


def expect_error(code, method, *args):
    try:
        method(*args)
    except ProtocolError as error:
        if error.code == code:
            return
        raise
    raise ValueError(f"{method.__name__} unexpectedly accepted {code.name} case")


def stage(client, values, transaction):
    client.open_patch(transaction, IDENTITY, len(values))
    for name, word in sorted(values.items()):
        client.declare_name(name)
        client.stage_value(name, word)


def check_patch_replay(script, client, name, word):
    original = {name: word}
    stage(client, original, b"replay-old")
    old_name, old_value = client.frames_sent[-2:]
    for retry in (old_name, old_value):
        script.send(retry)
        if protocol.decode_frame(script.reply).kind != protocol.KIND_RESPONSE:
            raise ValueError("identical patch retry in the open transaction was not acknowledged")
    client.declare_name(name)  # duplicate declaration counts only once
    client.commit_patch(original)
    old_commit = client.frames_sent[-1]

    client.open_patch(b"one-name", IDENTITY, 1)
    script.reject_replay(old_name)
    expect_error(protocol.ErrorCode.UNKNOWN_NAME, client.stage_value, name, word)
    client.declare_name(name)
    script.reject_replay(old_value)
    # A different fresh word must stage successfully. If the rejected frame
    # filled this slot, the receiver would reject it as a conflicting retry.
    fresh_word = bytes([word[0] ^ 1]) + word[1:]
    client.stage_value(name, fresh_word)
    script.reject_replay(old_commit)
    client.commit_patch({name: fresh_word})


def check_patch_recovery(script):
    client = script.client(0)
    client.negotiate()
    name = "keyboard.midi_f0"
    slot = script.receiver.names.index(name)
    applied = 0
    for i, interval in enumerate((199_999, 200_000, 200_001), start=1):
        # Different words expose any partial apply on the two expired commits.
        word = protocol.encode_param_word(i / 2)
        values = {name: word}
        stage(client, values, f"edge-{i}".encode())
        script.next_interval = interval
        if interval < 200_000:
            client.commit_patch(values)
            applied = int.from_bytes(word, "little")
        else:
            expect_error(protocol.ErrorCode.TX_TIMEOUT, client.commit_patch, values)
        if (script.receiver.active_bank[slot] != applied
                or int.from_bytes(script.mock.active_patch["values"][name], "little") != applied):
            raise ValueError(f"active bank after commit at {interval} clocks")
        script.commands.append(f"BANK_WORD {slot} {applied}")
        client.open_patch(f"fresh-{i}".encode(), b"recovery", 1)
        # Exercise HostClient's normal retransmission after losing the response.
        script.drop_reply = True
        client.abort_patch()

    # Each forward step is in [1, 32767]. A's abort has the same bytes as C's,
    # but B's abort replaced that cache entry; C must actually close.
    client.reset()
    client = script.client(0)
    client.negotiate()
    def send_ack(command, sequence, payload=b""):
        script.send(patch.frame(command, sequence, payload))
        if script.reply != protocol.encode_frame(protocol.KIND_RESPONSE, command, sequence):
            raise ValueError(f"expected ACK for command {command} at sequence {sequence}")

    def open_one(tx, sequence):
        send_ack(protocol.CMD_PATCH_OPEN, sequence, protocol.encode_patch_open(
            tx, b"rollover", script.receiver.table_sha256, 1))

    for tx, opened, aborted in ((b"A", 1, 2), (b"B", 20_000, 40_000), (b"C", 60_000, 2)):
        open_one(tx, opened)
        send_ack(protocol.CMD_PATCH_ABORT, aborted)
    open_one(b"D", 3)
    send_ack(protocol.CMD_PATCH_ABORT, 2)  # cached ACK must leave D open
    send_ack(protocol.CMD_PATCH_ABORT, 4)
    rejected_abort = patch.frame(protocol.CMD_PATCH_ABORT, 5)
    script.reject_replay(rejected_abort)  # ready, no transaction
    open_one(b"E", 6)
    script.reject_replay(rejected_abort)  # cached error must leave E open
    send_ack(protocol.CMD_PATCH_ABORT, 7)


def check_session_guards(script):
    """Contract mismatch, transaction-ID identity and capability gating."""
    client = script.client(0)
    name = "keyboard.midi_f0"
    slot = script.receiver.names.index(name)
    contract = client.numeric_contract_version

    def exchange(command, sequence, payload=b"", error=None):
        script.send(patch.frame(command, sequence, payload))
        reply = protocol.decode_frame(script.reply)
        got = reply.payload[0] if reply.kind == protocol.KIND_ERROR else None
        if got != error:
            raise ValueError(f"command {command} at sequence {sequence}: error {got}, expected {error}")

    def hello(sequence, caps=7, version=contract, error=None):
        exchange(protocol.CMD_HELLO, sequence, protocol.encode_hello(
            patch.CORE_PROFILE_ID, patch.SOURCE_VERSION, version, caps), error)

    def open_one(sequence, transaction, error=None):
        exchange(protocol.CMD_PATCH_OPEN, sequence, protocol.encode_patch_open(
            transaction, b"guards", script.receiver.table_sha256, 1), error)

    def stage_word(sequence, word, error=None):
        exchange(protocol.CMD_PATCH_NAME, sequence, protocol.encode_patch_name(name), error)
        exchange(protocol.CMD_PATCH_VALUE, sequence + 1, protocol.encode_patch_value(name, word), error)

    def commit(sequence, word, error=None):
        digest = protocol.patch_hash({name: word}, numeric_contract_version=contract)
        exchange(protocol.CMD_PATCH_COMMIT, sequence, protocol.encode_patch_commit(digest), error)

    def bank(word):
        applied = int.from_bytes(word, "little")
        if script.receiver.active_bank[slot] != applied:
            raise ValueError(f"active bank {script.receiver.active_bank[slot]}, expected {applied}")
        script.commands.append(f"BANK_WORD {slot} {applied}")

    half, one, none = protocol.encode_param_word(0.5), protocol.encode_param_word(1), bytes(4)
    errors = protocol.ErrorCode
    # A mismatched contract is fatal even when it reuses the HELLO sequence.
    # Sequence 100 differs from any HELLO an earlier check left in the cache.
    hello(100)
    open_one(101, b"stale")
    stage_word(102, half)
    hello(100)  # identical retry replays READY and keeps the transaction
    hello(100, version=bytes(32), error=errors.PROTOCOL_VERSION)
    commit(104, half, errors.BAD_STATE)
    bank(none)

    # IDs compare by length and bytes, independently of earlier frames.
    hello(10)
    for sequence, transaction in ((11, b"A"), (13, b"\x00")):
        open_one(sequence, transaction)
        script.next_interval = 200_001
        open_one(sequence + 1, transaction, errors.TX_TIMEOUT)
    open_one(15, b"\x00\x00")  # distinct from the expired one-byte ID
    stage_word(16, half)
    commit(18, half)
    bank(half)
    open_one(19, b"B")
    exchange(protocol.CMD_PATCH_ABORT, 20)
    open_one(21, b"B", errors.BAD_SEQUENCE)
    bank(half)

    # Patch loading only: RESET must not discard the transaction or the bank.
    hello(30, caps=protocol.CAP_NAME_KEYED_PATCH_LOAD)
    open_one(31, b"patch-only")
    stage_word(32, one)
    commit(34, one)
    open_one(35, b"held")
    exchange(protocol.CMD_RESET, 36, error=errors.UNSUPPORTED_COMMAND)
    bank(one)
    exchange(protocol.CMD_PATCH_ABORT, 37)

    # Reset only: no patch command may change anything.
    hello(40, caps=protocol.CAP_RESET)
    open_one(41, b"reset-only", errors.UNSUPPORTED_COMMAND)
    stage_word(42, half, errors.UNSUPPORTED_COMMAND)
    commit(44, half, errors.UNSUPPORTED_COMMAND)
    exchange(protocol.CMD_PATCH_ABORT, 45, error=errors.UNSUPPORTED_COMMAND)
    bank(none)
    exchange(protocol.CMD_RESET, 46)


def reject_incomplete_patch(script, client, values, transaction):
    script.commands.append("SAVE_PATCH")
    client.open_patch(transaction, b"incomplete-patch", len(values))
    staged = {**values, "keyboard.midi_f0": protocol.encode_param_word(0)}
    del staged["keyboard.duration"]
    for name in sorted(values):
        client.declare_name(name)
        if name in staged:
            client.stage_value(name, staged[name])
    # Even the correct hash of the words actually staged must be rejected.
    expect_error(protocol.ErrorCode.PATCH_INCOMPLETE, client.commit_patch, staged)
    script.commands.append("PATCH_UNCHANGED")
    # The rejection discarded the transaction: a fresh one opens without RESET.
    client.open_patch(transaction.replace(b"incomplete", b"fresh"), b"incomplete-patch", len(values))
    # A repeated declaration is a no-op; the transaction stays abortable.
    client.declare_name(min(values))
    client.declare_name(min(values))
    client.abort_patch()


def feed_peak_pass(client, noise, start=0):
    step = client.noise_chunk_limit()
    for offset in range(start, len(noise), step):
        client.send_noise(1, offset, noise[offset:offset + step])


def host_script(directory, scenario, values, noise):
    script = Script()
    # The first one-name transaction crosses 65535 -> 0 between name and value.
    client = script.reset_model(65532 if scenario == "binding-mismatch" else 1)
    digest = hashlib.sha256(noise).digest()
    if scenario == "binding-mismatch":
        # Junk before sync, then a stale peer.
        script.raw(b"\x00\xf1\x67\xff")
        script.send(patch.frame_v1(protocol.CMD_HELLO, 0))
        # The longest rejected frame: nothing is answered before its last byte.
        oversize = patch.frame(protocol.CMD_HELLO, 600, bytes(0xFFFF))
        if script.raw(oversize[:-1]):
            raise ValueError("receiver mirror answered inside a rejected frame")
        script.raw(oversize[-1:])
        check_patch_recovery(script)
        check_session_guards(script)
        client.negotiate()
        client.reset()
        name = min(values)
        subpatch = {name: values[name]}
        check_patch_replay(script, client, name, values[name])
        # A one-name commit from cold leaves the render gate closed.
        expect_error(protocol.ErrorCode.BAD_STATE, client.render_trigger, 1, IDENTITY, digest)
        client.reset()
        reset = client.frames_sent[-1]
        script.commands.append("SAVE_PATCH")
        stage(client, subpatch, b"one-name")  # the retired ID belongs to the old session
        script.send(reset)  # cached ACK preserves the open transaction
        client.declare_name("lfo_1.frequency")
        expect_error(protocol.ErrorCode.PATCH_INCOMPLETE, client.commit_patch, subpatch)
        script.commands.append("PATCH_UNCHANGED")
        stage(client, values, b"partial")
        commit = patch.frame(protocol.CMD_PATCH_COMMIT, 500, protocol.encode_patch_commit(
            protocol.patch_hash(values, numeric_contract_version=client.numeric_contract_version)))
        script.raw(commit[:-1])
        script.commands.append("HARD")
        # The trigger (65534) and first chunk (65535) precede the discard (0).
        client = script.reset_model(65535 - (2 * len(values) + 4))
    client.negotiate()
    hello = client.frames_sent[-1]
    stage(client, values, b"main")
    if scenario == "binding-mismatch":
        script.bad_crc(commit)
    client.commit_patch(values)
    if scenario == "binding-mismatch":
        script.send(hello)
        client.render_trigger(1, IDENTITY, digest)
        old_trigger = client.frames_sent[-1]
        client.send_noise(1, 0, noise[:17])
        old_chunk = client.frames_sent[-1]
        expect_error(protocol.ErrorCode.NOISE_STREAM, client.send_noise, 1, 0, noise[:17])
        script.reject_replay(old_trigger)
        script.commands.append("STALE_OFFSET")
        client.render_trigger(1, IDENTITY, digest)
        script.reject_replay(old_chunk)
        script.commands.append("STALE_CHUNK")
        # At four clocks per bit, 351 bytes drain on the edge that admits the
        # header of a back-to-back RESET; both replies must survive.
        script.pipeline_reset = True
        client.send_noise(1, 0, noise[:351])
        script.commands.append("COLLIDED")
        script.send(hello)
        bad_noise = patch.frame(protocol.CMD_NOISE_STREAM, 501,
                                protocol.encode_noise_stream(1, 351, noise[351:368]))
        script.bad_crc(bad_noise)
        feed_peak_pass(client, noise, 351)
        script.commands.append("PASS1")
        expect_error(protocol.ErrorCode.RENDER_BINDING, client.render_trigger, 2, IDENTITY, bytes(32))
        expect_error(protocol.ErrorCode.BAD_SEQUENCE, client.send_noise, 2, 0, noise[:17])
        script.commands.append("REJECTED")
        reject_incomplete_patch(script, client, values, b"incomplete-warm")
        client.reset()
        # So does RESET after a full commit.
        expect_error(protocol.ErrorCode.BAD_STATE, client.render_trigger, 1, IDENTITY, digest)
        reject_incomplete_patch(script, client, values, b"incomplete-cold")
    elif scenario == "reset-repeat":
        client.render_clip(IDENTITY, noise)
        script.commands.append("STALL")  # pause BCLK after several stereo frames
        client.reset()
        expect_error(protocol.ErrorCode.BAD_SEQUENCE, client.send_noise, 2, 0, noise[:17])
        expect_error(protocol.ErrorCode.BAD_SEQUENCE, client.render_trigger, 2, IDENTITY, digest)
        script.commands.append("DISCARDED")
        stage(client, values, b"mid-pass")
        client.commit_patch(values)
        client.render_trigger(1, IDENTITY, digest)
        feed_peak_pass(client, noise)
        client.render_trigger(2, IDENTITY, digest)
        client.send_noise(2, 0, noise[:1017])
        stale = client.frames_sent[-1]
        script.commands.append("PARTIAL")
        client.reset()
        reset = client.frames_sent[-1]
        script.reject_replay(stale)  # same sequence, offset and payload as before RESET
        script.commands.append("RESET_PARTIAL")
        stage(client, values, b"recovery")
        client.commit_patch(values)
        script.send(reset)  # cached ACK must preserve the recovered patch
        for _ in range(2):
            client.render_clip(IDENTITY, noise)
            script.commands.append("COMPLETE")
    else:
        raise ValueError(scenario)
    script.save(directory)


def rtl_sources():
    return [voice.CONSTANTS_PKG_SV, *voice.VOICE_ENGINE_SV, voice.VOICE_TOP_SV,
            patch.PATCH_DUT_SV, RTL / "uart_8n1.sv", RTL / "i2s_clip_tx.sv",
            RTL / "uart_voice_i2s.sv", voice.TB_ROOT / "sv/i2s_slot_monitor.sv",
            voice.TB_ROOT / "sv/tb_fpgaio.sv"]


def compile_sim(work):
    command = ["verilator", "--binary", "--timing", "--hierarchical", "-j", "4", "-MAKEFLAGS", "OPT_FAST=-O3", "--top-module", "tb_fpgaio",
               "--Mdir", str(work / "obj"), "-Wno-fatal", "-Werror-PINMISSING", "-I" + str(voice.TB_ROOT / "sv"),
               VERILATOR_CONFIG, *rtl_sources()]
    log = work / "compile.log"
    with log.open("w") as out:
        result = subprocess.run(command, cwd=work, stdout=out, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"Verilator compilation failed (see {log})\n{log.read_text()[-2000:]}")
    return work / "obj/Vtb_fpgaio"


class CaptureMismatch(ValueError):
    pass


def compare_words(label, actual, expected):
    if len(actual) != len(expected):
        raise CaptureMismatch(f"{label}: {len(actual)} bytes, expected {len(expected)}")
    if actual != expected:
        pos = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
        offset = pos - pos % 3
        got, want = [int.from_bytes(data[offset:offset+3], "little", signed=True)
                     for data in (actual, expected)]
        raise CaptureMismatch(f"{label}: sample {offset//3} is {got}, expected {want}")


def negative_comparisons(core, left, expected):
    # Pick two different adjacent words. Substituting one for the other then
    # tests ordering even when the capture keeps its original length.
    i = next(i for i in range(3, len(left), 3) if left[i:i+3] != left[i-3:i])
    faults = {
        "missing_core_word": core[:i] + core[i+3:],
        "duplicate_i2s_word": left[:i] + left[i-3:i] + left[i:],
        "stale_i2s_word_same_count": left[:i] + left[i-3:i] + left[i+3:],
    }
    results = {}
    for label, damaged in faults.items():
        try:
            compare_words(label, damaged, expected)
        except CaptureMismatch as mismatch:
            results[label] = {"result": "detected", "word_index": i//3, "comparison": str(mismatch)}
        else:
            raise RuntimeError(f"undetected fault {label}")
    return results


def check_scenario(directory, scenario, expected):
    """Read *every required* file, including the deliberately empty captures."""
    comparator = (directory / "uart_expected.bin").read_bytes()
    if not comparator or comparator != (directory / "uart_capture.bin").read_bytes():
        raise CaptureMismatch("UART pin capture differs from the oracle")
    events = []
    fields = ("render_number", "pass2_triggers", "bind_rejects", "pass_bytes",
              "core_words", "left_words", "right_words", "sim_time_ns")
    for row in (directory / "status.txt").read_text().splitlines():
        name, *numbers = row.split()
        events.append({"event": name, **dict(zip(fields, map(int, numbers), strict=True))})
    result = {"result": "pass", "uart_response_bytes": len(comparator), "events": events}
    if scenario == "binding-mismatch":
        names = ["PATCH_UNCHANGED", "STALE_OFFSET", "STALE_CHUNK", "COLLIDED", "peak", "REJECTED",
                 "PATCH_UNCHANGED", "PATCH_UNCHANGED", "END"]
        for clip in (1, 2):
            for tap in ("core", "left", "right"):
                compare_words(tap, (directory / f"{tap}{clip}.s24le").read_bytes(), b"")
    else:
        names = ["peak", "replay", "STALL", "DISCARDED", "peak", "PARTIAL", "RESET_PARTIAL",
                 "peak", "replay", "COMPLETE", "peak", "replay", "COMPLETE", "END"]
        if [e["event"] for e in events] != names:
            raise ValueError(f"missing status or incomplete run in {directory}")
        for clip in (1, 2, 3, 4):
            core, left, right = [(directory / f"{tap}{clip}.s24le").read_bytes()
                                 for tap in ("core", "left", "right")]
            # Bound prefixes to the *observed* state at the injection edge.
            left_n = events[2]["left_words"] if clip == 1 else (0 if clip == 2 else voice.AUDIO_SAMPLES)
            right_n = events[2]["right_words"] if clip == 1 else left_n
            compare_words("core", core, expected[:254*3] if clip == 2 else expected)
            compare_words("I2S left", left, expected[:left_n*3])
            compare_words("I2S right", right, bytes(right_n*3))
        result["capture_faults"] = negative_comparisons(core, left, expected)
    if [e["event"] for e in events] != names:
        raise ValueError(f"missing status or incomplete run in {directory}")
    result["sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(directory.iterdir())
                        if p.suffix in {".bin", ".s24le", ".txt"}}
    return result


def run_scenario(work, binary, scenario, values, noise, expected):
    started = time.monotonic()
    directory = work / scenario
    directory.mkdir()
    host_script(directory, scenario, values, noise)
    subprocess.run([binary, "+lut=../audio_lut.hex", "+ctl_lut=../ctl_lut.hex"],
                   cwd=directory, check=True)
    result = check_scenario(directory, scenario, expected)
    result["runtime_seconds"] = round(time.monotonic() - started, 3)
    print(f"{scenario} passed in {result['runtime_seconds']} seconds", flush=True)
    return result


def run_pattern(work):
    started = time.monotonic()
    sources = [RTL / "i2s_clip_tx.sv", voice.TB_ROOT / "sv/i2s_slot_monitor.sv",
               voice.TB_ROOT / "sv/tb_i2s_clip.sv"]
    subprocess.run(["iverilog", "-g2012", "-s", "tb_i2s_clip", "-o", "pattern.vvp", *sources],
                   cwd=work, check=True)
    subprocess.run(["vvp", "-n", "pattern.vvp"], cwd=work, check=True)
    capture = (work / "pattern.txt").read_bytes()
    clip = ["0 800001", "1 400002", "0 7fffff", "1 ffffff", "0 012345", "1 fedcba"]
    if capture.decode().splitlines() != [
        "FIRST", *clip, "REPEAT", *clip, "UNDERRUN", *clip[:2], "RECOVERY", *clip,
        "ABORT", "0 800001", "RESTART", "1 400000", *clip,
    ]:
        raise CaptureMismatch("directed I2S pattern or underrun capture differs")
    return {"result": "pass", "frames": 3, "underrun_after_frames": 1,
            "underrun_clip_complete": False, "capture_sha256": sha(capture),
            "runtime_seconds": round(time.monotonic() - started, 3)}


def version(*command):
    return subprocess.check_output(command, stderr=subprocess.STDOUT, text=True).splitlines()[0]


def source_hashes():
    sources = [VERILATOR_CONFIG, *rtl_sources(), voice.TB_ROOT / "sv/tb_i2s_clip.sv",
               voice.TB_ROOT / "sv/gf180_patch_table.svh", Path(__file__),
               voice.TB_ROOT / "run_voice.py", voice.TB_ROOT / "lane_patch.py",
               patch.gv.INVENTORY_PATH, protocol.CHOICES_PATH, voice.dr.MANIFEST_PATH,
               voice.VCO_RECEIPT_PATH]
    sources.extend(ROOT / "src/torchsynth_voice" / f"{name}.py" for name in (
        "fixed_voice", "core_protocol", "core_protocol_mock", "patch_control_model", "protocol_client"))
    return {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sources}


def run(work):
    started = time.monotonic()
    print(f"Writing simulation artifacts in {work}", flush=True)
    inputs = source_hashes()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(
        ["git", "status", "--porcelain", "--", "src", "tb", "fpga/rtl", "spec", "sim/reference"],
        cwd=ROOT))
    values, noise = fixture(work)
    expected = (work / "expected.s24le").read_bytes()
    pattern = run_pattern(work)
    binary = compile_sim(work)
    scenarios = ("binding-mismatch", "reset-repeat")
    with ThreadPoolExecutor(max_workers=len(scenarios)) as pool:
        jobs = {case: pool.submit(run_scenario, work, binary, case, values, noise, expected)
                for case in scenarios}
        results = {case: job.result() for case, job in jobs.items()}
    if source_hashes() != inputs:
        raise ValueError("source or reference input changed during simulation")
    return {
        "scope": "PDK-free source RTL simulation",
        "command": "python3 tb/run_fpgaio.py --workdir out/fpgaio --record fpga/reports/uart-i2s-simulation.json",
        "git_head": head, "git_tree_dirty": dirty,
        "tools": {"verilator": version("verilator", "--version"), "cxx": version("g++", "--version"),
                  "iverilog": version("iverilog", "-V"), "vvp": version("vvp", "-V"),
                  "python": platform.python_version()},
        "source_sha256": inputs,
        "sentinel": {"case": CASE, "derivative": IDENTITY.decode(), "sample_rate_hz": 44100,
                     "signed_q2_21_words": voice.AUDIO_SAMPLES, "c8_bytes_per_pass": len(noise),
                     "patch_entries": len(values), "sound_index": 0,
                     "patch_hash": protocol.patch_hash(values, numeric_contract_version=
                                                       protocol.numeric_contract_version_bound()).hex(),
                     "host_inputs": ["C8 bytes via admitted UART frames",
                                     "ADSR powers and Q2.60 epsilon", "LFO shape weights",
                                     "initial turns for LFOs and VCOs", "both exp2 frequency streams",
                                     "VCO2 partials constant and tanh square/left streams"],
                     "fixture_sha256": {p.name: sha(p.read_bytes()) for p in sorted(work.iterdir())
                                        if p.suffix in {".hex", ".bin", ".s24le"}}},
        "cases": {"i2s-pattern-underrun": pattern, **results},
        "runtime_seconds": round(time.monotonic() - started, 3),
        "not_run": ["FPGA synthesis and netlist simulation of this wrapper", "board playback",
                    "analog capture", "gf180mcu implementation", "sound fidelity"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, help="retain a fresh run directory under this path")
    parser.add_argument("--record", type=Path, help="write the evidence JSON after every check passes")
    args = parser.parse_args()
    if args.workdir:
        args.workdir.mkdir(parents=True, exist_ok=True)
        report = run(Path(tempfile.mkdtemp(prefix="fpgaio-", dir=args.workdir)).resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="fpgaio-") as directory:
            report = run(Path(directory).resolve())
    if args.record:
        args.record.write_text(json.dumps(report, indent=2) + "\n")
    print(f"FPGA I/O passed in {report['runtime_seconds']} seconds")


if __name__ == "__main__":
    main()
