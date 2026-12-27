#!/usr/bin/env python3
"""PDK-free RTL testbench runner (issue #68; the AGENTS.md tb convenience).

Commands (default: selftest). Each drives an open-source simulator (Icarus
Verilog; no PDK, no vendor tooling) and compares the capture against a
frozen reference:

  selftest    golden-vector harness against a synthetic DUT
  anchor      real golden-vector anchor through the format-true LUT DUT
  adsr        ADSR envelope engine (issue #70)
  patch       patch-control core vs its Python mirror (issue #69)
  lfo         LFO + control-rate VCA engine (issue #71)
  modmatrix   modulation matrix + upsample engines (issue #72)
  vco         sine VCO engine (issue #73)
  vco2        square/saw VCO engine (issue #74)
  noise       host-fed exact noise-stream lane (issue #75)
  mix         audio VCAs + pre-normalization mixer (issue #76)
  normreplay  normalization replay controller + one-shot top (issue #77)

Exit status: 0 every check passed; 1 a check failed (a real mismatch or an
undetected mutation); 3 the simulator is not installed, so nothing ran (an
unrun check is never a pass); 4 INCONCLUSIVE, the vco capture was
untrustworthy so nothing was proven or disproven.

Per-lane behavior, guarantees and mutation counts live in tb/README.md; the
owning specs are under spec/ (e.g. spec/reference/rtl-schedule-v1.json,
spec/protocol/RENDER-TRIGGER.md). No synthesis, layout, signoff, or hardware
claim is made by this runner.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import math
import shutil
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

TB_ROOT = Path(__file__).resolve().parent
ROOT = TB_ROOT.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TB_ROOT))

from tb_harness import (  # noqa: E402,F401  (re-exported for consumers)
    _compile_iverilog,
    _run,
    check_owner_row_budget,
    load_golden_vectors,
    mutate_sv,
    read_ops_rows,
    run_rtl_mutation,
    simulate,
    simulate_runs,
    write_lut_memh,
)

from torchsynth_voice import golden_vectors as gv  # noqa: E402
from torchsynth_voice.fixed_voice import (  # noqa: E402
    AcceptedFormats,
    entry_quantize,
    shadow_half_even,
)
from torchsynth_voice.fixedpoint import codegen  # noqa: E402
from torchsynth_voice.fixedpoint import schedule as sched  # noqa: E402
from torchsynth_voice.fixedpoint.choices import ChoiceNotAccepted  # noqa: E402
from torchsynth_voice.fixedpoint.counters import StickyCounters  # noqa: E402
from torchsynth_voice.fixedpoint.ops import OverflowPolicy, mul, rescale  # noqa: E402
from torchsynth_voice.fixedpoint.rounding import (  # noqa: E402
    RoundingMode,
    div_round,
    div_round_reported,
)
from torchsynth_voice.fixedpoint.schedule import ScheduleNotAccepted  # noqa: E402
from torchsynth_voice.format_sweep import (  # noqa: E402
    FixedControlPath,  # noqa: F401  (re-exported for the tb/klt lanes)
    quantize_params,  # noqa: F401  (re-exported for tb/run_voice.py)
)

DUT_SV = TB_ROOT / "sv/synth_dut.sv"
TB_SV = TB_ROOT / "sv/tb_synth_dut.sv"
ANCHOR_DUT_SV = TB_ROOT / "sv/lut_sine_dut.sv"
ANCHOR_TB_SV = TB_ROOT / "sv/tb_lut_sine_dut.sv"
CONSTANTS_PKG_SV = TB_ROOT / "sv/gf180_rtl_constants_pkg.sv"

#: Repository paths whose uncommitted state invalidates an issue-#79 evidence
#: record (``spec/ONESHOT-E2E.md`` -> "Evidence identity"). Such a record pairs
#: ``git_head`` with ``git_tree_dirty``; that pair only means "this record
#: describes the tree at that commit" if every input the comparison consumes is
#: inside the dirtiness scope. ``sim/reference`` is in the list because the
#: frozen whole-voice receipt (``VCO_RECEIPT_PATH``) -- which every one-shot
#: lane pins its expected digests against -- lives there; it was omitted when
#: these flows were first written, so an uncommitted receipt edit could have
#: produced a record still reporting ``git_tree_dirty: false``.
#: ``tests/test_committed_oneshot_evidence.py`` asserts that every source a
#: committed record digests lies under one of these prefixes, so adding a
#: digested input outside the scope fails CI rather than silently widening the
#: gap again.
EVIDENCE_TREE_SCOPE = ("tb", "src", "spec/reference", "sim/reference")


#: Trace name from the canonical registry used for the synthetic stream.
SYNTH_TRACE = "mixer.output"
SYNTH_PARAMETER = "adsr_1.alpha"
CYCLE_START = 0

STIMULUS = [0, 1, 2, 165, 255, 128, 7, 42]
XOR_MASK = 0xA5

#: Real-vector fail-path plant: flip the LSB of this captured sample.
ANCHOR_FAIL_INDEX = 4096

#: DUT-checked trace of the anchor vector (the LUT sine path's output).
ANCHOR_TRACE = "vco_1.raw"


def synth_model(value: int) -> int:
    """Software mirror of the synthetic DUT's registered XOR."""
    return (value & 0xFF) ^ XOR_MASK


def build_vector(values, registry, inventory) -> dict:
    vector = {
        "schema": gv.VECTOR_SCHEMA,
        "schema_version": gv.SCHEMA_VERSION,
        "provenance": {
            "generator": "tb/run_tb.py selftest",
            "note": (
                "synthetic-bringup vectors for the harness self-test; not "
                "default-nebula clip content and not DR-0008-conformant"
            ),
        },
        "trace_registry_version": registry["semantic_version"],
        "parameter_inventory_commit": inventory["source"]["commit"],
        "clip": {
            "profile": gv.SYNTHETIC_PROFILE,
            "sample_rate_hz": gv.CANONICAL_SAMPLE_RATE_HZ,
            "sample_count": len(values),
            "control_rate_hz": gv.CANONICAL_CONTROL_RATE_HZ,
            "control_count": len(values),
        },
        "parameters": {SYNTH_PARAMETER: 0.5},
        "traces": [
            {
                "name": SYNTH_TRACE,
                "kind": "audio",
                "encoding": "synthetic-int",
                "cycle_start": CYCLE_START,
                "values": list(values),
            }
        ],
    }
    vector["content_hash"] = gv.compute_content_hash(vector)
    return vector


def selftest(workdir: Path, simulator: str) -> int:
    registry = gv.load_registry_document()
    inventory = gv.load_inventory_document()
    expected = [synth_model(v) for v in STIMULUS]

    captured = simulate(
        workdir, simulator, STIMULUS, [DUT_SV, TB_SV]
    )

    ok = True
    if captured != expected:
        print("SELFTEST BROKEN: captured stream does not match the model")
        ok = False

    golden = build_vector(expected, registry, inventory)
    gv.load_vector(golden, registry=registry, inventory=inventory)

    mismatch = gv.first_mismatch(
        golden, {SYNTH_TRACE: captured}
    )
    if mismatch is not None:
        print("FAIL path: unexpected mismatch on the clean golden vector:")
        print(gv.format_mismatch(mismatch))
        ok = False
    else:
        print(
            "PASS path verified: clean golden vector vs captured stream -> "
            "no mismatch (reporter silent)."
        )

    corrupted = build_vector(expected, registry, inventory)
    corrupted["traces"][0]["values"][3] = (expected[3] + 1) & 0xFF
    corrupted["content_hash"] = gv.compute_content_hash(corrupted)
    # The corrupted vector is the EXPECTED side of the comparison and the
    # captured sim stream is the ACTUAL side: the vector claims one value,
    # the DUT delivered another, and the reporter must name that row.
    planted = gv.Mismatch(
        cycle=CYCLE_START + 3,
        sample=3,
        trace=SYNTH_TRACE,
        expected=corrupted["traces"][0]["values"][3],
        actual=expected[3],
    )
    observed = gv.first_mismatch(corrupted, {SYNTH_TRACE: captured})
    if observed != planted:
        print(
            "FAIL path: reporter did not name the planted fault; observed %r"
            % (observed,)
        )
        ok = False
    else:
        print("Intentional-fail path verified; reporter reports:")
        print(gv.format_mismatch(observed))

    if not ok:
        print("SELFTEST FAILED")
        return 1
    print("SELFTEST PASSED (pass path + intentional-fail path)")
    return 0


def focus_vector(vector: dict, trace_name: str) -> dict:
    """A single-trace view of a loaded vector, revalidated by the loader.

    Lets the first-mismatch reporter run against one DUT-covered trace of
    the real vector while keeping every schema, registry, and hash check.
    """
    traces = [t for t in vector["traces"] if t["name"] == trace_name]
    if len(traces) != 1:
        raise SystemExit("vector has no unique trace %r" % trace_name)
    focused = {k: v for k, v in vector.items() if k != "traces"}
    focused["traces"] = traces
    focused["content_hash"] = gv.compute_content_hash(focused)
    return gv.load_vector(focused)


def derive_anchor_control_words(vector: dict, formats: AcceptedFormats):
    """Derive the DUT control words from the vector's own declared data.

    The declared binary64 shadow sites are replayed host-side here (the
    midi->Hz exp2 is DR-0008's declared open approximation item — this is
    a harness input derivation, not an RTL claim). Everything consumed is
    the vector's own declared scalar trace and parameters:

    - the phase-increment word: m1 = the vector's ``keyboard.midi_f0``
      scalar word (the anchor case's tuning/mod_depth entry-quantize to
      zero, asserted below), then the declared shadow policy
      ``hz = 440 * 2^((m/2^21 - 69)/12)`` -> Q16.15 word -> half-even
      increment over the C2 unit circle;
    - the mixer-level word: the C6/S1 entry quantization of the vector's
      ``mixer.vco_1`` parameter into the accepted C1 audio format.
    """
    counters = StickyCounters()
    for name in ("vco_1.tuning", "vco_1.mod_depth"):
        word = entry_quantize(
            float(vector["parameters"][name]), formats.midi, counters,
            "tb.anchor.entry:" + name,
        )
        if word != 0:
            raise SystemExit(
                "anchor derivation requires %s to entry-quantize to zero; "
                "got %d (not the zero-modulation case)" % (name, word)
            )
    midi_word = None
    for trace in vector["traces"]:
        if trace["name"] == "keyboard.midi_f0":
            midi_word = trace["values"][0]
    if midi_word is None:
        raise SystemExit("anchor vector carries no keyboard.midi_f0 scalar")

    midi_scale = float(formats.midi.scale)
    sample_rate_hz = int(vector["clip"]["sample_rate_hz"])
    frequency_scale = int(formats.frequency.scale)
    # Declared shadow site (binary64 on the quantized control word).
    hz = 440.0 * math.exp2((midi_word / midi_scale - 69.0) / 12.0)
    freq_word = shadow_half_even(hz * float(frequency_scale))
    phase_step = div_round(
        freq_word * formats.phase_units_per_turn,
        frequency_scale * sample_rate_hz,
        RoundingMode.HALF_EVEN,
    )
    level_word = entry_quantize(
        float(vector["parameters"]["mixer.vco_1"]), formats.audio, counters,
        "tb.anchor.entry:mixer.vco_1",
    )
    return phase_step, level_word


def anchor_mirror(formats: AcceptedFormats, phase_step: int, level_word: int,
                  sample_count: int):
    """Replay the DUT's integer dataflow with the model's own primitives.

    Uses the landed fixedpoint ops (half-even, saturate) and the accepted
    hash-linked table, so a match against the frozen vector trace is a
    model-primitive match, not a harness-parallel implementation.
    """
    counters = StickyCounters()
    audio = formats.audio
    entry_fmt = formats.table.spec.entry_format
    modulus = 1 << formats.phase_width
    phase = 0
    vco_words = []
    mix_words = []
    for _ in range(sample_count):
        phase = (phase + phase_step) % modulus
        entry = formats.table.evaluate(phase, formats.mode)
        vco = rescale(entry, entry_fmt, audio, formats.mode,
                      OverflowPolicy.SATURATE, counters, "tb.anchor.vco")
        mix = mul(vco, audio, level_word, audio, audio, formats.mode,
                  OverflowPolicy.SATURATE, counters, "tb.anchor.mix")
        vco_words.append(vco)
        mix_words.append(mix)
    return vco_words, mix_words


def simulate_anchor(workdir: Path, simulator: str, phase_step: int,
                    level_word: int, sample_count: int, lut_memh: Path):
    """Compile the constants package + format-true DUT and capture streams."""
    if lut_memh.resolve().parent != workdir.resolve():
        raise SystemExit(
            "anchor lut %s must be staged in the simulator workdir %s"
            % (lut_memh, workdir)
        )
    stim = workdir / "stimulus.txt"
    captured = workdir / "captured.txt"
    stim.write_text(
        "%d\n%d\n%d\n" % (phase_step, level_word, sample_count),
        encoding="utf-8",
    )
    vvp = _compile_iverilog(
        workdir, simulator, "lut_sine.vvp",
        [CONSTANTS_PKG_SV, ANCHOR_DUT_SV, ANCHOR_TB_SV],
    )
    _run(
        # Bare name + cwd=workdir: the DUT's lut_file buffer holds
        # 128 characters, so an absolute path can truncate (#278).
        ["vvp", "-n", str(vvp), "+lut=%s" % lut_memh.name],
        cwd=workdir,
    )
    vco_words = []
    mix_words = []
    for line in captured.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        v_word, m_word = line.split()
        vco_words.append(int(v_word))
        mix_words.append(int(m_word))
    cycles_file = workdir / "cycles.txt"
    measured_cycles = int(cycles_file.read_text(encoding="utf-8").strip())
    return vco_words, mix_words, measured_cycles


def _emitted_constants_match(
    schedule: dict, prefix: str = "budget constants"
) -> bool:
    """Emit the accepted registers and compare against the landed package.

    Requires the complete package text to equal the landed constants package
    and the schedule ID to be among the emitted IDs. Prints the diagnostic and
    returns the predicate; exceptions propagate to the caller's handler.
    """
    emitted = codegen.emit(schedule_payload=schedule)
    landed = CONSTANTS_PKG_SV.read_text(encoding="utf-8")
    matches = emitted.package_text == landed and (
        sched.SCHEDULE_ID in emitted.emitted_ids
    )
    print(
        "  %s: landed %s matches the live emission of both accepted "
        "registers -> %s"
        % (prefix, CONSTANTS_PKG_SV.name, "OK" if matches else "FAIL")
    )
    return matches


# Bind each lane after defining its shared core and import its entry point
# for the command table in main. run_voice needs the ADSR DUT path, and
# harness tests reference the vector and budget helpers. The tb/klt cocotb
# lanes (issue #388) read the case writer and deriver off this module.
import lane_adsr  # noqa: E402

lane_adsr.bind_core(sys.modules[__name__])
from lane_adsr import (  # noqa: E402
    ADSR_DUT_SV,  # noqa: F401
    ADSR_VECTOR_DIR,  # noqa: F401
    adsr,
    adsr_derive_case,  # noqa: F401
    adsr_load_vectors,  # noqa: F401
    adsr_write_case,  # noqa: F401
    check_adsr_budget,  # noqa: F401
)


# run_voice imports the LFO DUT path, ag and lgo.
# Harness and LUT-path tests reference the vector, budget and simulation helpers.
import lane_lfo  # noqa: E402

lane_lfo.bind_core(sys.modules[__name__])
from lane_lfo import (  # noqa: E402
    LFO_DUT_SV,  # noqa: F401
    LFO_VECTOR_DIR,  # noqa: F401
    ag,  # noqa: F401
    check_lfo_budget,  # noqa: F401
    lfo,
    lfo_derive_case,  # noqa: F401
    lfo_load_vectors,  # noqa: F401
    lfo_simulate,  # noqa: F401
    lfo_write_case,  # noqa: F401
    lgo,  # noqa: F401
)


# run_voice imports both modulation-matrix DUT paths. Tests reference the
# vector loader and mutation cap. ReExportTest pins the route order. The
# tb/klt cocotb lanes (issue #388) read the case helpers off this module.
import lane_modmatrix  # noqa: E402

lane_modmatrix.bind_core(sys.modules[__name__])
from lane_modmatrix import (  # noqa: E402
    MM_DUT_SV,  # noqa: F401
    MM_MUTATION_WALK_CAP,  # noqa: F401
    MM_UP_DUT_SV,  # noqa: F401
    MM_VECTOR_DIR,  # noqa: F401
    MOD_MATRIX_INPUTS,  # noqa: F401
    MOD_MATRIX_OUTPUTS,  # noqa: F401
    mm_check_case,  # noqa: F401
    mm_derive_case,  # noqa: F401
    mm_load_vectors,  # noqa: F401
    mm_simulate,  # noqa: F401
    mm_write_case,  # noqa: F401
    modmatrix,
)


# main handles VCO capture errors, and the mix lane loads the VCO receipt.
# The integrated runners and VCO tests use the paths, model aliases and
# simulation helpers through run_tb. The tb/klt cocotb lanes (issue #388)
# read the directed-vector deriver and the case checker off it.
import lane_vco  # noqa: E402

lane_vco.bind_core(sys.modules[__name__])
from lane_vco import (  # noqa: E402
    SINE_VECTOR_DIR,  # noqa: F401
    VCO_DUT_SV,  # noqa: F401
    VCO_LUT_PLUSARG_CHARS,  # noqa: F401
    VCO_RECEIPT_PATH,  # noqa: F401
    VcoCaptureIntegrityError,
    mm,  # noqa: F401
    sine_derive_vector,  # noqa: F401
    sine_load_vectors,  # noqa: F401
    vco,
    vco_check_case,  # noqa: F401
    vco_check_sim_log,  # noqa: F401
    vco_derive_case,  # noqa: F401
    vco_expected_ops,  # noqa: F401
    vco_load_receipt,
    vco_read_captures,  # noqa: F401
    vco_simulate,  # noqa: F401
    vco_verdict_text,  # noqa: F401
    vco_write_case,  # noqa: F401
    vg,  # noqa: F401
)


# The normreplay lane uses the patch frame builders, model and scheduler.
# Retain the protocol helpers referenced elsewhere in the repository. The
# tb/klt cocotb lanes (issue #388) read the shared scenario plan, the
# output parser and the simulate seam they replace off this module.
import lane_patch  # noqa: E402

lane_patch.bind_core(sys.modules[__name__])
from lane_patch import (  # noqa: E402
    CAPS_WITH_RENDER,
    CORE_IDENTITY,
    NOISE_CLIP_BYTES,  # noqa: F401
    PATCH_DUT_SV,
    RENDER_DIGEST_A,
    RENDER_DIGEST_B,
    RENDER_SMALL_CLIP_BYTES,  # noqa: F401
    SeqCounter,
    compare_run,  # noqa: F401
    crc16_ccitt_false,  # noqa: F401
    frame,  # noqa: F401
    noise_pass_frames,
    paced,  # noqa: F401
    paced_render,
    patch,
    patch_anchor_words,
    patch_build_model,
    patch_plan,  # noqa: F401
    patch_read_outputs,  # noqa: F401
    patch_simulate,  # noqa: F401
    render_full_tx,
    render_hello,
    render_trigger_frame,
    schedule_of,
    write_schedule,
)


# The noise-stream lane reads the constants package and the emission check
# off the shared core. run_voice imports the DUT path, and tests reference
# the receipt path, the stream resolver and nsg through run_tb. It is bound
# before lane_normreplay, which resolves NOISE_RECEIPT_PATH off run_tb.
import lane_noise  # noqa: E402

lane_noise.bind_core(sys.modules[__name__])
from lane_noise import (  # noqa: E402
    NOISE_DUT_SV,  # noqa: F401
    NOISE_PATTERN_BITS,  # noqa: F401
    NOISE_RECEIPT_PATH,  # noqa: F401
    NOISE_REPLAY_INDICES,  # noqa: F401
    _noise_receipt_streams,  # noqa: F401
    noise,
    noise_write_run,  # noqa: F401
    nsg,  # noqa: F401
)


# The normreplay lane reads the constants package, the noise receipt and
# the emission check off the shared core. run_oneshot and run_voice
# import the mutation seams, the DUT path and nrg through run_tb. The
# tb/klt cocotb lane (issue #388) reads the replay case, the status
# expectation, the run writer and nr off it.
import lane_normreplay  # noqa: E402

lane_normreplay.bind_core(sys.modules[__name__])
from lane_normreplay import (  # noqa: E402
    NORMREPLAY_ALWAYS_OFF_MUTANT,  # noqa: F401
    NORMREPLAY_ALWAYS_ON_ANCHOR,  # noqa: F401
    NORMREPLAY_ALWAYS_ON_MUTANT,  # noqa: F401
    NORMREPLAY_DUT_SV,  # noqa: F401
    NORMREPLAY_REPLAY_CASE,  # noqa: F401
    NORMREPLAY_WRONG_PEAK_ANCHOR,  # noqa: F401
    NORMREPLAY_WRONG_PEAK_MUTANT,  # noqa: F401
    NORMREPLAY_WRONG_RECIPROCAL_ANCHOR,  # noqa: F401
    NORMREPLAY_WRONG_RECIPROCAL_MUTANT,  # noqa: F401
    normreplay,
    normreplay_expected_status,  # noqa: F401
    normreplay_write_run,  # noqa: F401
    nr,  # noqa: F401
    nrg,  # noqa: F401
)

# Audio VCA and pre-normalization mixer lane. The one-shot runners also
# import the directed-fixture and mix-model modules (dr and mx) from here.
import lane_mix  # noqa: E402

lane_mix.bind_core(sys.modules[__name__])
from lane_mix import (  # noqa: E402,F401  (re-exported for consumers)
    MIX_CURVE_EVIDENCE,
    MIX_DUT_SV,
    MIX_FIXTURE_CASES,
    MIX_HIGH_DEPTH_CASES,
    MIX_MUTATION_WALK_CAP,
    MIX_REPLAY_PAIR,
    MIX_RTL_MUTATIONS,
    MIX_SINGLE_SOURCE_CASES,
    MIX_STREAM_TRACES,
    MIX_STRESS_CASE,
    MIX_TB_SV,
    check_mix_budget,
    dr,
    mix,
    mix_check_case,
    mix_derive_case,
    mix_expected_ops,
    mix_expected_streams,
    mix_load_fixtures,
    mix_load_receipt,
    mix_mismatch_rows,
    mix_prefix_truth,
    mix_report_mutation,
    mix_run_rtl_mutation,
    mix_run_stimulus_mutation,
    mix_simulate,
    mix_write_case,
    mx,
)


def check_clip_budget(measured_cycles: int, sample_count: int) -> bool:
    """Assert the ratified clip budget against the anchor run (issue #68).

    The DR-0010 schedule register is consumed through its refusal gate; the
    budget constants are (a) checked for internal consistency, (b) checked
    against the live emission of the constants package (the anchor's cycle
    count is measured against the emitted budget, so a stale package fails
    here exactly as ``tools/generate_rtl_constants.py --check`` would), and
    (c) reported as measured-vs-budget headroom over the DUT's counted
    cycles.

    Honesty: the format-true LUT DUT retires one sample per cycle and is
    NOT the DR-0010 serialized single-MAC schedule, so the measured-vs-
    budget comparison is a PARTIAL-DUT headroom report, not a schedule-
    conformance assertion — only the consistency and emission checks are
    hard asserts.
    """
    try:
        schedule = sched.require_accepted_schedule()
    except ScheduleNotAccepted as error:
        print("BUDGET REFUSED: DR-0010 schedule register refused: %s" % error)
        return False

    slots = sched.constant(schedule, "clip_sample_slots")
    passes = sched.constant(schedule, "passes_per_clip")
    samples = sched.constant(schedule, "samples_per_pass")
    rate = int(schedule["profile"]["sample_rate_hz"])
    counted = sched.constant(schedule, "counted_cycles_per_sample")
    t_max = sched.constant(schedule, "t_max_at_25mhz")
    bound_mhz = sched.constant(schedule, "bound_clock_mhz")
    slots_per_second = int(schedule["refutable_bound"]["slots_per_realtime_second"])
    example = schedule["budget_equation"]["worked_example"]

    checks = [
        (
            "clip sample-slots: %d == %d passes x %d samples/pass"
            % (slots, passes, samples),
            slots == passes * samples,
        ),
        (
            "real-time slot rate: %d == %d x %d / %d"
            % (slots_per_second, slots, rate, samples),
            slots_per_second == slots * rate // samples,
        ),
        (
            "refutable bound: T_max %d == floor(%d MHz / %d) - C_counted %d"
            % (t_max, bound_mhz, slots_per_second, counted),
            t_max == bound_mhz * 1000000 // slots_per_second - counted,
        ),
        (
            "DR-0010 worked example: %d slots x (%d + T=%d) = %d cycles"
            % (slots, counted, example["t"], example["n_clip"]),
            example["n_clip"] == slots * (counted + example["t"]),
        ),
    ]
    ok = True
    for line, holds in checks:
        print("  budget consistency: %s -> %s" % (line, "OK" if holds else "FAIL"))
        ok = ok and holds

    try:
        matches = _emitted_constants_match(
            schedule, prefix="emitted budget constants"
        )
        ok = ok and matches
    except Exception as error:  # noqa: BLE001 - reported, never a silent pass
        print("  emitted budget constants: emission failed -> %s" % error)
        return False

    if sample_count <= 0 or measured_cycles <= 0:
        print("  measured cycles: invalid measurement (%d cycles)" % measured_cycles)
        return False

    per_sample = measured_cycles / sample_count
    budget_t0 = sample_count * counted
    budget_tmax = sample_count * sched.cycles_per_sample(schedule, t_max)
    n_clip_t0 = sched.clip_cycles(schedule, 0)
    n_clip_tmax = sched.clip_cycles(schedule, t_max)
    print(
        "  measured (PARTIAL DUT): %d enabled cycles for %d samples "
        "(%.3f cycles/sample)" % (measured_cycles, sample_count, per_sample)
    )
    print(
        "  headroom vs budget (same sample count, single pass): "
        "T=0 C=%d -> %d cycles (%.1f%% free); T=T_max=%d C=%d -> %d cycles "
        "(%.1f%% free)"
        % (
            counted,
            budget_t0,
            100.0 * (budget_t0 - measured_cycles) / budget_t0,
            t_max,
            counted + t_max,
            budget_tmax,
            100.0 * (budget_tmax - measured_cycles) / budget_tmax,
        )
    )
    print(
        "  clip budget N_clip = %d x C: %d cycles at T=0, %d cycles at "
        "T=T_max=%d" % (slots, n_clip_t0, n_clip_tmax, t_max)
    )
    print(
        "  NOTE: PARTIAL-DUT MEASUREMENT - the format-true LUT DUT is one "
        "sample per cycle, not the DR-0010 serialized single-MAC schedule; "
        "this is a headroom report, not a schedule-conformance, PPA, or "
        "fit claim (#82/#83 own those measurements)."
    )
    return ok


# Square/saw VCO lane (issue #74) lives in ``tb/lane_vco2.py`` (#585);
# re-exported the same way, with ``vc`` (``vco2_golden``) along for the ride
# because ``tb/run_voice.py`` imports it off ``run_tb``. Placed after
# ``check_clip_budget``, the shared-core function the lane reads through
# ``bind_core`` at run time.
import lane_vco2  # noqa: E402

lane_vco2.bind_core(sys.modules[__name__])
from lane_vco2 import (  # noqa: E402,F401  (re-exported for consumers)
    VCO2_DUT_SV,
    VCO2_MUTATION_WALK_CAP,
    VCO2_REPLAY_PAIR,
    VCO2_TB_SV,
    VCO_FROZEN_PREFIX,
    VCO_LUT_SV,
    VCO_SHAPE_MUTATION_CASE,
    VCO_SHADOW_MUTATION_INDEX,
    VCO_STREAM_NAMES,
    VCO_VECTOR_DIR,
    VCO_VECTOR_MUTATION_CASE,
    vc,
    vco2,
    vco2_check_case,
    vco2_derive_case,
    vco2_expected_ops,
    vco2_run_mutation,
    vco2_simulate,
    vco2_write_case,
    vco_load_vectors,
    vco_mismatch_trace_set,
    vco_report_first_mismatch,
    vco_run_vector_mutation,
)


def anchor(workdir: Path, simulator: str) -> int:
    try:
        formats = AcceptedFormats()
    except ChoiceNotAccepted as error:
        print("ANCHOR REFUSED: accepted register refused: %s" % error)
        return 1

    vector = gv.load_vector(gv.SENTINEL_VECTOR_PATH)
    print(
        "Loaded real golden vector %s (%d traces, content_hash verified)"
        % (gv.SENTINEL_VECTOR_PATH.name, len(vector["traces"]))
    )

    verified = gv.verify_accepted_contract(vector)
    print(
        "Accepted-contract binding verified (dr_0008=%(dr_0008_record_sha256)s\n"
        "  register=%(choices_register_sha256)s\n"
        "  package=%(constants_package_sha256)s\n"
        "  record digest source: %(dr_0008_record_source)s)" % verified
    )

    table = formats.table
    declared_lut = vector["provenance"].get("lut_sha256")
    live_lut = table.sha256()
    if declared_lut != live_lut:
        print(
            "ANCHOR REFUSED: accepted quarter-wave table hashes to %s but "
            "the vector binds %s" % (live_lut, declared_lut)
        )
        return 1
    print("Accepted LUT table digest verified: %s" % live_lut)

    sample_count = int(vector["clip"]["sample_count"])
    phase_step, level_word = derive_anchor_control_words(vector, formats)
    print(
        "Derived control words: phase_step=%d level=%d over %d samples "
        "(shadow-site replay, host-side)" % (phase_step, level_word, sample_count)
    )

    lut_memh = workdir / "lut_quarter_cos.memh"
    write_lut_memh(table, lut_memh)
    captured_vco, captured_mix, measured_cycles = simulate_anchor(
        workdir, simulator, phase_step, level_word, sample_count, lut_memh
    )
    if len(captured_vco) != sample_count or len(captured_mix) != sample_count:
        print(
            "ANCHOR FAILED: captured %d/%d streams, expected %d samples"
            % (len(captured_vco), len(captured_mix), sample_count)
        )
        return 1

    ok = True
    budget_ok = check_clip_budget(measured_cycles, sample_count)
    if not budget_ok:
        ok = False

    focus = focus_vector(vector, ANCHOR_TRACE)
    expected_vco = focus["traces"][0]["values"]

    mirror_vco, mirror_mix = anchor_mirror(
        formats, phase_step, level_word, sample_count
    )
    mirror_mismatch = gv.first_mismatch(focus, {ANCHOR_TRACE: mirror_vco})
    if mirror_mismatch is not None:
        print("ANCHOR FAILED: harness mirror disagrees with the frozen vector:")
        print(gv.format_mismatch(mirror_mismatch))
        ok = False
    else:
        print(
            "Vector-truth path verified: model-primitive mirror reproduces "
            "the frozen %s trace over all %d samples."
            % (ANCHOR_TRACE, sample_count)
        )

    rtl_mismatch = gv.first_mismatch(focus, {ANCHOR_TRACE: captured_vco})
    if rtl_mismatch is not None:
        print("ANCHOR FAILED: RTL capture disagrees with the frozen vector:")
        print(gv.format_mismatch(rtl_mismatch))
        ok = False
    else:
        print(
            "RTL path verified: format-true DUT reproduces the frozen %s "
            "trace over all %d samples." % (ANCHOR_TRACE, sample_count)
        )

    # The mixer-level product stream is a derived DUT stream (the vector's
    # mixer.output additionally carries the control-path VCA column), so it
    # is checked against the model-primitive mirror, not the vector.
    derived_trace = "derived.vco_1.raw*mixer.vco_1.level"
    for index, (expected, actual) in enumerate(zip(mirror_mix, captured_mix)):
        if expected != actual:
            print("ANCHOR FAILED: derived mixer-level product stream diverges:")
            print(
                gv.format_mismatch(
                    gv.Mismatch(
                        cycle=index, sample=index, trace=derived_trace,
                        expected=expected, actual=actual,
                    )
                )
            )
            ok = False
            break
    else:
        print(
            "Derived path verified: mixer-level product matches the "
            "model-primitive mirror over all %d samples." % sample_count
        )

    planted_value = (expected_vco[ANCHOR_FAIL_INDEX] ^ 1) & 0xFFFFFF
    faulted = list(captured_vco)
    faulted[ANCHOR_FAIL_INDEX] = planted_value
    planted = gv.Mismatch(
        cycle=ANCHOR_FAIL_INDEX,
        sample=ANCHOR_FAIL_INDEX,
        trace=ANCHOR_TRACE,
        expected=expected_vco[ANCHOR_FAIL_INDEX],
        actual=planted_value,
    )
    observed = gv.first_mismatch(focus, {ANCHOR_TRACE: faulted})
    if observed != planted:
        print(
            "ANCHOR FAILED: reporter did not name the planted fault on the "
            "real vector; observed %r" % (observed,)
        )
        ok = False
    else:
        print("Intentional-fail path verified on the real vector; reporter reports:")
        print(gv.format_mismatch(observed))

    if not ok:
        print("ANCHOR RUN FAILED")
        return 1
    print(
        "ANCHOR RUN PASSED (contract binding + vector truth + RTL "
        "sample-exact + clip budget + fail path)"
    )
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="selftest",
        choices=["selftest", "anchor", "adsr", "patch", "lfo", "modmatrix",
                 "vco",
                 "vco2", "noise", "mix", "normreplay"],
        help="'selftest' proves the harness; 'anchor' runs the real "
        "golden-vector flow through the format-true DUT; 'adsr' runs the "
        "issue #70 ADSR engine against the frozen fixed model's golden "
        "vectors; 'patch' runs the issue #69 patch-control core against "
        "its cycle-exact Python mirror; 'lfo' runs the issue #71 LFO + "
        "control-VCA engine against the frozen fixed model's golden "
        "vectors; 'modmatrix' runs the issue #72 modulation-matrix + "
        "endpoint-aligned upsample engines against the frozen fixed "
        "model's golden vectors; 'vco' runs the issue #73 sine VCO "
        "engine against the frozen whole-voice receipt's vco_1.raw "
        "traces; 'vco2' runs the issue #74 square/saw "
        "VCO engine against the frozen fixed model's golden vectors; "
        "'noise' runs the issue #75 host-fed "
        "exact noise-stream lane against the landed fixed-voice golden "
        "receipt; 'mix' runs the issue #76 audio VCA + pre-normalization "
        "mixer engine against the frozen whole-voice receipt and the "
        "declared directed fixtures; 'normreplay' runs the issue #77 "
        "normalization replay controller + one-shot top's two-pass "
        "sequencer against the frozen fixed model's own "
        "normalize_words()",
    )
    parser.add_argument(
        "--simulator",
        default="iverilog",
        choices=["iverilog"],
        help="open-source simulator (PDK-free)",
    )
    parser.add_argument(
        "--workdir",
        type=Path,
        default=None,
        help="keep artifacts here instead of a temp dir",
    )
    args = parser.parse_args(argv)

    if shutil.which(args.simulator) is None:
        print(
            "ERROR: %s is not installed; the %s run cannot execute here. "
            "CI (.github/workflows/tb-sim.yml) arbitrates on a host that "
            "installs it. An unrun check is never a pass."
            % (args.simulator, args.command)
        )
        return 3

    commands = {
        "selftest": selftest,
        "anchor": anchor,
        "adsr": adsr,
        "patch": patch,
        "lfo": lfo,
        "modmatrix": modmatrix,
        "vco": vco,
        "vco2": vco2,
        "noise": noise,
        "mix": mix,
        "normreplay": normreplay,
    }
    command = commands[args.command]

    try:
        if args.workdir is not None:
            args.workdir.mkdir(parents=True, exist_ok=True)
            # Absolute from here on (the #253 fix, as in run_voice.py /
            # run_oneshot.py): every simulator runs with cwd=<case dir>, so
            # a relative --workdir would otherwise be resolved twice.
            return command(args.workdir.resolve(), args.simulator)

        with tempfile.TemporaryDirectory(
            prefix="tb-%s-" % args.command
        ) as tmp:
            return command(Path(tmp), args.simulator)
    except VcoCaptureIntegrityError as error:
        # Its own exit status, distinct from 0 (pass), 1 (a real bit-
        # identity verdict against the RTL) and 3 (nothing ran): a run
        # whose captures cannot be trusted proved nothing either way.
        print("SINE-VCO RUN INCONCLUSIVE -- a capture is untrustworthy, so "
              "nothing was proven and nothing was disproven:")
        print("  %s" % error)
        return 4


if __name__ == "__main__":
    sys.exit(main())
