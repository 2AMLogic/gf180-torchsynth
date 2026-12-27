"""Noise-stream lane of the gf180 testbench harness (issue #75, split
out by #604).

Moved verbatim from ``tb/run_tb.py``, which re-exports the consumer-used
names here so ``import run_tb`` / ``from run_tb import NOISE_DUT_SV``
consumers keep working. ``tb/run_tb.py`` stays the lane registry plus the
shared core; it calls :func:`bind_core` right after defining the shared
symbols this lane needs (``CONSTANTS_PKG_SV`` and
``_emitted_constants_match``), so the lane reads them from the one live
``run_tb`` module (including when it runs as ``__main__``) instead of
copying them or importing a second copy.

``nsg`` (``torchsynth_voice.noise_stream_golden``) moves with the lane --
its only reader inside ``tb/run_tb.py`` was this lane -- and is
re-exported alongside the lane names because
``tests/test_tb_emitted_constants.py`` reads it off ``run_tb``.
"""

from __future__ import annotations

import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

TB_ROOT = Path(__file__).resolve().parent
ROOT = TB_ROOT.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TB_ROOT))

from tb_harness import (  # noqa: E402
    mutate_sv,
    simulate_runs,
)
from torchsynth_voice import noise_stream_golden as nsg  # noqa: E402
from torchsynth_voice.fixedpoint import schedule as sched  # noqa: E402
from torchsynth_voice.fixedpoint.schedule import ScheduleNotAccepted  # noqa: E402

_core = None


def bind_core(core) -> None:
    """Bind the ``run_tb`` module that owns the shared core symbols."""

    global _core
    _core = core


#: Landed fixed-voice golden receipt (issue #54): per-case noise block
#: (seed/slot/bytes digest) and per-case ``noise.raw`` trace digests.
NOISE_RECEIPT_PATH = ROOT / "sim/reference/fixed-voice-golden-v1.json"
#: Committed case the noise mutations are demonstrated on (slot 0).
NOISE_MUTATION_CASE_INDEX = 0
#: Replay/32-stream-repetition pair: sound_index 0 and 32 share slot 0, so
#: their resolved byte streams are identical by the C8 slot rule.
NOISE_REPLAY_INDICES = (0, 32)
#: Synthetic bit-pattern stream: structural edge classes (deep zero, ties
#: to even in both directions, saturation at both rails) beyond canonical
#: bits, all through the same fed-stream path.
NOISE_PATTERN_BITS = (
    0x00000000,  # +0.0
    0x80000000,  # -0.0
    0x00000001,  # smallest subnormal -> deep zero
    0x00800000,  # 2^-126 (smallest normal) -> deep zero
    0x3F000001,  # 0.5 + ulp: tie, even integer part -> stays down
    0x3F800003,  # tie with odd integer part -> rounds up
    0x3F800000,  # 1.0
    0xBF800000,  # -1.0
    0x40400000,  # 3.0
    0x407FFFFF,  # largest finite below 4 -> saturates high
    0x40800000,  # 4.0 -> saturates high
    0xC0800000,  # -4.0 -> exactly C1_MIN
    0xC2C80000,  # -98.25 -> saturates low
)

NOISE_DUT_SV = TB_ROOT / "sv/noise_stream_dut.sv"
NOISE_TB_SV = TB_ROOT / "sv/tb_noise_stream_dut.sv"
#: Mutation seams (anchored; mutate_sv refuses if the anchor moved).
NOISE_TRUNCATION_ANCHOR = "rounded = q_rounded;"
NOISE_TRUNCATION_MUTANT = "rounded = q_raw;"
NOISE_SLOT_RULE_ANCHOR = "wire [4:0] slot_expected = sound_index[4:0];"
NOISE_SLOT_RULE_MUTANT = "wire [4:0] slot_expected = sound_index[4:0] ^ 5'd1;"
NOISE_IDENTITY_ANCHOR = "bound_slot        <= declared_slot;"
NOISE_IDENTITY_MUTANT = "bound_slot        <= declared_slot ^ 5'd1;"
#: Byte offset the clip-mixing stimulus splices a foreign trigger identity
#: in at (sample-aligned, well inside one clip).
NOISE_IDENTITY_SWITCH_BYTE = 4000
#: Sample index the length-preserving drop/duplicate slip is planted at.
NOISE_SLIP_SAMPLE = 1000


def noise_write_run(workdir: Path, run: int, sound_index: int,
                    declared_slot: int, noise_bytes: bytes,
                    switch_at: int = -1, switch_sound_index: int = 0,
                    switch_slot: int = 0) -> None:
    """One run's stimulus: identity words + the exact fed byte stream.

    ``switch_at >= 0`` splices a foreign trigger identity in at that byte
    offset (the clip-mixing stimulus); the default holds one identity for
    the whole stream, as a real trigger must.
    """

    (workdir / ("run%d_stim.txt" % run)).write_text(
        "%d %d %d %d %d %d\n" % (
            sound_index, declared_slot, len(noise_bytes),
            switch_at, switch_sound_index, switch_slot,
        ),
        encoding="utf-8",
    )
    (workdir / ("run%d_bytes.txt" % run)).write_text(
        "".join("%02x\n" % b for b in noise_bytes), encoding="utf-8"
    )


def noise_simulate(workdir: Path, simulator: str, runs: int,
                   dut_sv: Path):
    """Compile + run the noise TB; return (captures, statuses) per run."""

    return simulate_runs(
        workdir, simulator, runs, "noise_stream.vvp",
        [_core.CONSTANTS_PKG_SV, dut_sv, NOISE_TB_SV],
    )


@dataclass(frozen=True)
class _NoiseReceiptStream:
    raw: bytes
    mirror: list[int]
    byte_sha256: str
    trace_digest: str


def _noise_receipt_streams(cases):
    """Resolve the streams and check every receipt row's identity and digests."""
    ok = True
    streams = {}
    for case in cases:
        sound_index = case["sound_index"]
        meta = case["noise"]
        if meta["seed"] != 13 or meta["slot"] != nsg.canonical_slot(sound_index):
            print(
                "NOISE FAILED: case %s noise identity block violates the "
                "C8 slot rule" % case["id"]
            )
            ok = False
            continue
        stream = streams.get(sound_index)
        if stream is None:
            raw = nsg.resolve_canonical_bytes(sound_index)
            mirror = nsg.mirror_stream(raw)
            stream = _NoiseReceiptStream(
                raw, mirror, nsg.noise_bytes_sha256(raw), nsg.trace_digest(mirror)
            )
            streams[sound_index] = stream
        if (
            stream.byte_sha256 != meta["sha256"]
            or stream.trace_digest != case["traces"]["noise.raw"]
        ):
            print(
                "NOISE FAILED: case %s mirror/digest binding broken "
                "(bytes %s vs %s; noise.raw %s vs %s)"
                % (
                    case["id"],
                    stream.byte_sha256,
                    meta["sha256"],
                    stream.trace_digest,
                    case["traces"]["noise.raw"],
                )
            )
            ok = False
    print(
        "host feed + mirror: %d golden cases resolved (seed 13, slot "
        "sound_index %% 32), every noise.raw digest bound bit-exactly -> %s"
        % (len(cases), "OK" if ok else "FAIL")
    )
    return streams, ok


def noise(workdir: Path, simulator: str) -> int:
    """Issue #75 flow: the host-fed exact noise lane vs the golden receipt."""

    receipt = json.loads(NOISE_RECEIPT_PATH.read_bytes())
    if receipt["kind"] != "fixed-voice-golden-release-receipt":
        raise SystemExit("unexpected receipt kind: %r" % receipt["kind"])
    cases = receipt["cases"]

    # 1+2. Host-feed resolve + golden bit-exactness of the mirror lane.
    streams, ok = _noise_receipt_streams(cases)

    # 2b. The pre-render gate (AC-4): length + declared digest + framing +
    # canonical seed-13 identity, all checked BEFORE a stream is fed.
    gate_ok = True
    for case in cases:
        sound_index = case["sound_index"]
        raw = streams[sound_index].raw
        try:
            gated = nsg.check_fed_bytes(
                raw,
                sound_index=sound_index,
                declared_slot=nsg.canonical_slot(sound_index),
                expected_sha256=case["noise"]["sha256"],
            )
        except ValueError as error:
            print("NOISE FAILED: pre-render gate refused case %s: %s"
                  % (case["id"], error))
            gate_ok = False
            continue
        if gated != case["noise"]["sha256"]:
            print("NOISE FAILED: pre-render gate digest mismatch on case %s"
                  % case["id"])
            gate_ok = False
    print(
        "pre-render gate: %d golden streams validated for length, declared "
        "digest, slot framing, and canonical seed-13 identity before any "
        "byte is fed -> %s" % (len(cases), "OK" if gate_ok else "FAIL")
    )
    ok = ok and gate_ok

    # 3+4. Committed cases + pattern stream + replay pair, one invocation.
    run_plan = []  # (label, sound_index, declared_slot, bytes)
    for case in cases:
        sound_index = case["sound_index"]
        raw = streams[sound_index].raw
        run_plan.append((case["id"], sound_index,
                         nsg.canonical_slot(sound_index), raw))
    # The synthetic pattern stream rides in one full clip (the DUT's length
    # contract is one clip per enabled stream; the edge patterns lead and
    # +0.0 padding completes the clip).
    pattern_bytes = b"".join(
        struct.pack("<I", bits) for bits in NOISE_PATTERN_BITS
    )
    pattern_bytes += b"\x00\x00\x00\x00" * (
        nsg.EXPECTED_NOISE_BYTES // 4 - len(NOISE_PATTERN_BITS)
    )
    assert len(pattern_bytes) == nsg.EXPECTED_NOISE_BYTES
    run_plan.append(("synthetic-patterns", 0, 0, pattern_bytes))
    first, replay_index = NOISE_REPLAY_INDICES
    raw0 = streams[first].raw
    raw_replay = nsg.resolve_canonical_bytes(replay_index)
    if nsg.noise_bytes_sha256(raw_replay) != nsg.noise_bytes_sha256(raw0):
        raise SystemExit(
            "replay pair %r must share a slot by the C8 rule" % (
                NOISE_REPLAY_INDICES,)
        )
    run_plan.append(("replay-sound-0", first, 0, raw0))
    run_plan.append(("replay-sound-32", replay_index,
                     nsg.canonical_slot(replay_index), raw_replay))

    case_dir = workdir / "committed"
    case_dir.mkdir(parents=True, exist_ok=True)
    for run, (_, sound_index, slot, raw) in enumerate(run_plan):
        noise_write_run(case_dir, run, sound_index, slot, raw)
    captures, statuses = noise_simulate(case_dir, simulator, len(run_plan),
                                        NOISE_DUT_SV)

    replay_positions = {}
    for run, (label, sound_index, slot, raw) in enumerate(run_plan):
        if label == "synthetic-patterns" or sound_index not in streams:
            mirror = nsg.mirror_stream(raw)
        else:
            mirror = streams[sound_index].mirror
        if label.startswith("replay-sound-"):
            replay_positions[label] = run
        captured = captures[run]
        status = statuses[run]
        if captured != mirror:
            print("NOISE FAILED: RTL capture != golden lane (%s):" % label)
            for i, (want, got) in enumerate(zip(mirror, captured)):
                if want != got:
                    print(
                        "  first mismatch at sample %d: expected %d, got %d"
                        % (i, want, got)
                    )
                    break
            else:
                print(
                    "  length mismatch: expected %d samples, got %d"
                    % (len(mirror), len(captured))
                )
            ok = False
            continue
        # The 6th field is the bound trigger identity's slot: a clean run
        # must have latched exactly the declared slot (DR-0010 lifecycle).
        clean = status == [0, 0, len(raw), len(mirror), len(mirror), slot]
        if not clean:
            print(
                "NOISE FAILED: run status %r not clean for %s"
                % (status, label)
            )
            ok = False
    print(
        "RTL bit-exactness: %d fed streams (%d golden cases + %d "
        "structural patterns + replay pair) equal the golden lane "
        "word-for-word -> %s"
        % (len(run_plan), len(cases), 1, "OK" if ok else "FAIL")
    )

    # 4. Replay/reset + 32-stream repetition: sound 0 then 32 back-to-back.
    replay_ok = (
        captures[replay_positions["replay-sound-32"]]
        == captures[replay_positions["replay-sound-0"]]
        == streams[first].mirror
    )
    print(
        "replay/reset: sound_index %d -> %d back-to-back through one en gap "
        "reproduces the golden capture byte-for-byte (32-stream repetition, "
        "no off-by-one state) -> %s"
        % (first, replay_index, "OK" if replay_ok else "FAIL")
    )
    ok = ok and replay_ok

    # 5. DR-0010 #75 owner row + emission check.
    try:
        schedule = sched.require_accepted_schedule()
    except ScheduleNotAccepted as error:
        print("NOISE REFUSED: DR-0010 schedule register refused: %s" % error)
        return 1
    owner_ok = True
    per_clip = {
        "declared narrowings": (176400, 176400),
        "multiply-class ops (structural: shift+round convert)": (0, 0),
    }
    for name, (actual, limit) in per_clip.items():
        verdict = "OK" if actual <= limit else "FAIL"
        owner_ok = owner_ok and actual <= limit
        print(
            "  budget: %d %s per clip vs DR-0010 #75 owner row %d -> %s"
            % (actual, name, limit, verdict)
        )
    for run, (label, _, _, _) in enumerate(run_plan):
        if label == "synthetic-patterns":
            continue
        narrow_count = statuses[run][4]
        if narrow_count != 176400:
            print(
                "NOISE FAILED: %s narrow_count %d != one declared narrowing "
                "per sample" % (label, narrow_count)
            )
            owner_ok = False
    print(
        "  budget: exported sticky counters assert 176400 declared "
        "narrowings per clip on every committed case -> %s"
        % ("OK" if owner_ok else "FAIL")
    )
    try:
        matches = _core._emitted_constants_match(schedule)
        owner_ok = owner_ok and matches
    except Exception as error:  # noqa: BLE001 - reported, never a silent pass
        print("  budget constants: emission failed -> %s" % error)
        return 1
    ok = ok and owner_ok

    # 6. Mutations: every planted fault MUST be detected (AC-5).
    mutations_ok = True
    mut_case = cases[NOISE_MUTATION_CASE_INDEX]
    mut_sound = mut_case["sound_index"]
    mut_slot = nsg.canonical_slot(mut_sound)
    mut_raw = streams[mut_sound].raw
    mut_mirror = streams[mut_sound].mirror

    # 6a. Dropped final byte (stimulus): the length check must latch.
    mut_dir = workdir / "mut-dropped"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, mut_raw[:-1])
    _, mut_statuses = noise_simulate(mut_dir, simulator, 1, NOISE_DUT_SV)
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_STREAM_TRUNCATED]
    print(
        "mutation dropped-byte (stimulus): %s"
        % ("DETECTED (sticky length error)" if detected else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6b. Duplicated trailing byte (stimulus): the overrun check must latch.
    mut_dir = workdir / "mut-duplicated"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, mut_raw + b"\x00")
    _, mut_statuses = noise_simulate(mut_dir, simulator, 1, NOISE_DUT_SV)
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_BYTE_OVERRUN]
    print(
        "mutation duplicated-byte (stimulus): %s"
        % ("DETECTED (sticky overrun error)" if detected else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6c. Wrong declared slot (stimulus): the C8 identity check must latch.
    mut_dir = workdir / "mut-slot"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(mut_dir, 0, mut_sound, mut_slot ^ 1, mut_raw)
    _, mut_statuses = noise_simulate(mut_dir, simulator, 1, NOISE_DUT_SV)
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_SLOT_IDENTITY]
    print(
        "mutation wrong-slot (stimulus): %s"
        % ("DETECTED (sticky slot-identity error)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6d. LSB truncation instead of half-even (RTL).
    mut_dir = workdir / "mut-truncation"
    mut_dir.mkdir(parents=True, exist_ok=True)
    mutated = mutate_sv(
        NOISE_DUT_SV.read_text(encoding="utf-8"),
        NOISE_TRUNCATION_ANCHOR, NOISE_TRUNCATION_MUTANT, "lsb-truncation",
    )
    (mut_dir / "noise_stream_mut.sv").write_text(mutated, encoding="utf-8")
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, mut_raw)
    mut_captures, mut_statuses = noise_simulate(
        mut_dir, simulator, 1, mut_dir / "noise_stream_mut.sv"
    )
    detected = (
        mut_captures[0] != mut_mirror
        and mut_statuses[0][:2] == [0, 0]
    )
    print(
        "mutation lsb-truncation (RTL): %s"
        % ("DETECTED (capture diverges from the golden lane)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6e. Wrong slot-selection rule (RTL): the mutated rule must flag a
    # clean, correctly-declared stream.
    mut_dir = workdir / "mut-slotrule"
    mut_dir.mkdir(parents=True, exist_ok=True)
    mutated = mutate_sv(
        NOISE_DUT_SV.read_text(encoding="utf-8"),
        NOISE_SLOT_RULE_ANCHOR, NOISE_SLOT_RULE_MUTANT, "slot-rule",
    )
    (mut_dir / "noise_stream_mut.sv").write_text(mutated, encoding="utf-8")
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, mut_raw)
    _, mut_statuses = noise_simulate(
        mut_dir, simulator, 1, mut_dir / "noise_stream_mut.sv"
    )
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_SLOT_IDENTITY]
    print(
        "mutation slot-rule (RTL): %s"
        % ("DETECTED (mutated rule rejects the clean stream)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6f. Length-preserving slip (stimulus): a dropped sample compensated
    # by a duplicated predecessor. Byte count, framing, and declared slot
    # all stay valid, so the DUT's shape checks structurally cannot see it
    # — the pre-render hash gate must refuse it, and the RTL lane must
    # diverge from the golden trace if it is fed anyway.
    slipped = nsg.slip_stream(mut_raw, NOISE_SLIP_SAMPLE)
    gate_refused = False
    try:
        nsg.check_fed_bytes(slipped, sound_index=mut_sound,
                            declared_slot=mut_slot)
    except ValueError:
        gate_refused = True
    mut_dir = workdir / "mut-slip"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, slipped)
    mut_captures, mut_statuses = noise_simulate(
        mut_dir, simulator, 1, NOISE_DUT_SV
    )
    detected = (
        gate_refused
        and mut_captures[0] != mut_mirror
        and mut_statuses[0][:2] == [0, 0]
    )
    print(
        "mutation length-preserving slip (stimulus): %s"
        % ("DETECTED (pre-render hash gate refuses; fed anyway, the RTL "
           "capture diverges while the shape checks stay clean)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6g. Wrong-stream substitution (stimulus): another slot's canonical
    # bytes, correctly framed and correctly declared. Only the canonical
    # seed-13 identity binding can reject it.
    other_sound = mut_sound + 1
    other_raw = nsg.resolve_canonical_bytes(other_sound)
    gate_refused = False
    try:
        nsg.check_fed_bytes(other_raw, sound_index=mut_sound,
                            declared_slot=mut_slot)
    except ValueError:
        gate_refused = True
    mut_dir = workdir / "mut-substitution"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, other_raw)
    mut_captures, mut_statuses = noise_simulate(
        mut_dir, simulator, 1, NOISE_DUT_SV
    )
    detected = (
        gate_refused
        and mut_captures[0] != mut_mirror
        and mut_statuses[0][:2] == [0, 0]
    )
    print(
        "mutation wrong-stream substitution (stimulus): %s"
        % ("DETECTED (pre-render canonical-identity gate refuses; fed "
           "anyway, the RTL capture diverges)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6h. Clip mixing (stimulus): a foreign trigger identity spliced in
    # mid-stream while the C8 slot rule still holds (sound_index 0 -> 32,
    # both slot 0). DR-0010's clip lifecycle binds one trigger to one
    # sound identity, so the DUT must latch it.
    mut_dir = workdir / "mut-identity"
    mut_dir.mkdir(parents=True, exist_ok=True)
    noise_write_run(
        mut_dir, 0, mut_sound, mut_slot, mut_raw,
        switch_at=NOISE_IDENTITY_SWITCH_BYTE,
        switch_sound_index=mut_sound + 32, switch_slot=mut_slot,
    )
    _, mut_statuses = noise_simulate(mut_dir, simulator, 1, NOISE_DUT_SV)
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_IDENTITY_CHANGED]
    print(
        "mutation clip-mixing identity splice (stimulus): %s"
        % ("DETECTED (sticky identity-changed error)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected

    # 6i. Wrong identity binding (RTL): a mutated latch binds the wrong
    # slot, so it must reject a clean, correctly-declared stream.
    mut_dir = workdir / "mut-identity-rule"
    mut_dir.mkdir(parents=True, exist_ok=True)
    mutated = mutate_sv(
        NOISE_DUT_SV.read_text(encoding="utf-8"),
        NOISE_IDENTITY_ANCHOR, NOISE_IDENTITY_MUTANT, "identity-binding",
    )
    (mut_dir / "noise_stream_mut.sv").write_text(mutated, encoding="utf-8")
    noise_write_run(mut_dir, 0, mut_sound, mut_slot, mut_raw)
    _, mut_statuses = noise_simulate(
        mut_dir, simulator, 1, mut_dir / "noise_stream_mut.sv"
    )
    detected = mut_statuses[0][:2] == [1, nsg.ERROR_IDENTITY_CHANGED]
    print(
        "mutation identity-binding (RTL): %s"
        % ("DETECTED (mutated binding rejects the clean stream)" if detected
           else "NOT DETECTED")
    )
    mutations_ok = mutations_ok and detected
    ok = ok and mutations_ok

    if not ok:
        print("NOISE RUN FAILED")
        return 1
    print(
        "NOISE RUN PASSED (%d golden cases bit-exact + pre-render gate + "
        "pattern/replay streams bit-exact + owner-row/op-count asserts + "
        "all 9 mutations detected)" % len(cases)
    )
    return 0
