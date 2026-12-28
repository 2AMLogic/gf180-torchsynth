# Testbench

This directory compares RTL bit-for-bit with the frozen fixed-point model.
Floating TorchSynth comparisons and estimator qualification belong in the
model/measurement layers first. `tb/run_tb.py` is the PDK-free runner
convenience named in AGENTS.md; no step in this directory requires a PDK,
vendor tooling, or synthesis.

## Golden-vector harness (issue #68)

Landed today, per the issue's declared Startable Subset:

- **Schema + loader + first-mismatch reporter** —
  `src/torchsynth_voice/golden_vectors.py`. The JSON vector format follows
  #54's AC shape: name-keyed parameter inputs, expected trace/output
  values, cycle/sample mapping, and a content hash. Trace names are
  validated against `spec/reference/trace-registry-v1.json`, parameter
  names against the 78-name `spec/reference/parameter-inventory-v1.json`,
  and clip timing against the canonical 4 s / 44.1 kHz profile
  (176,400 @ 44,100 Hz audio; 1,764 @ 441 Hz control). Vector files carry
  the registry semantic version and inventory commit they were generated
  against; the loader refuses version mismatches. Comparison is exact
  (no tolerance): model-to-RTL is sample-exact per AGENTS.md.
- **Synthetic self-test** — `tb/run_tb.py selftest` proves both the pass
  path and the intentional-fail path of the reporter through a tiny
  synthetic DUT (`tb/sv/synth_dut.sv`) driven by a file-based testbench
  (`tb/sv/tb_synth_dut.sv`) under Icarus Verilog. The DUT's 8-bit width is
  harness-local and deliberately unrelated to the DR-0008 choice register.
- **Real golden-vector anchor run** — `tb/run_tb.py anchor` graduates the
  harness to the #54-frozen sentinel
  (`sim/reference/golden-vector-fixed-anchor.json`). The flow:
  1. loads the anchor through the landed schema/loader (schema, registry,
     inventory, timing, content-hash checks);
  2. verifies the accepted-contract hash binding
     (`golden_vectors.verify_accepted_contract`): the vector's provenance
     digests must match the live constants package
     (`tb/sv/gf180_rtl_constants_pkg.sv`), the live choice register
     (`spec/reference/fixedpoint-choices-v1.json`), and the accepted
     DR-0008 record (bound through the frozen receipt's `bindings`, since
     the anchor provenance carries the package/register digests and the
     receipt carries the record digest). Any mismatch **refuses the run**
     with a "regenerate, don't recompile" error — interface changes fail
     the contract check instead of silently recompiling;
  3. builds the accepted quarter-wave table through the DR-0008 refusal
     gate and matches its digest against the vector's `lut_sha256`;
  4. derives the DUT control words from the vector's own declared data —
     the phase-increment word via the declared binary64 shadow-site policy
     (an open DR-0008 approximation item, replayed host-side, **not** an
     RTL claim) and the S1-entry mixer-level word via the model's entry
     quantization;
  5. simulates the format-true DUT `tb/sv/lut_sine_dut.sv` — the C5 LUT
     sine path (u32 wrapping phase per C2, 4096x24 quarter-wave table +
     linear interpolation per C5, half-even per C6, saturation per C7)
     plus one Q2.21 mixer-level multiply — every constant imported from
     the generated package, over the full 176,400-sample clip;
  6. replays the integer dataflow host-side with the model's own
     primitives and requires the mirror to reproduce the frozen
     `vco_1.raw` trace exactly (vector truth);
  7. requires the RTL capture to match sample-exactly, on the vector
     trace and on the derived mixer-level product stream;
  8. plants a fault and requires the reporter to name the exact
      cycle/sample/trace/expected/actual row on the real vector; and
   9. asserts the ratified clip budget (DR-0010 Accepted schedule): the
      budget constants' internal consistency, the landed constants package
      against its live emission, and a measured-vs-budget headroom report
      over the testbench-counted cycles — printed as a PARTIAL-DUT
      MEASUREMENT (the LUT DUT retires one sample per cycle and is not the
      serialized schedule; no schedule-conformance, PPA, or fit claim).
- **Generated-constants tooling** —
  `src/torchsynth_voice/fixedpoint/codegen.py` +
  `tools/generate_rtl_constants.py`. Consumes
  `spec/reference/fixedpoint-choices-v1.json` strictly through
  `torchsynth_voice.fixedpoint.choices.require_accepted`, and the DR-0010
  schedule register `spec/reference/rtl-schedule-v1.json` through
  `torchsynth_voice.fixedpoint.schedule.require_accepted_schedule`. Since
  the issue #53/#63 ratifications (DR-0008 and DR-0010 Accepted by
  reviewed merges, 2026-09-21) the tool emits the C1-C10 numeric formats
  plus the ratified cycle-budget constants
  (`SCHED_*`: C_counted 145, C = 145 + T parameterization, 2 passes,
  352,800 clip sample-slots, pass-2 fold ≤ 4 cycles, the refutable
  T ≤ 138 @ 25 MHz ≤ 1x-real-time bound, candidate clocks "25,50,100" with
  none selected) into `tb/sv/gf180_rtl_constants_pkg.sv`; `--check` fails
  CI if that package goes stale against either register. Every emitted
  constant cites its record's Accepted section; widths and cycle numbers
  are only ever taken from an accepted register payload, never hardcoded.
  Emitting the schedule makes no implementability, PPA, fit, or hardware
  claim (schedule-candidate; T is an elaboration-time lane parameter, not
  a constant; #82/#83 own the measurements).
- **CI** — `.github/workflows/tb-sim.yml` installs Icarus Verilog and runs
  the self-test, the anchor run, and the test suites. PDK-free.

## ADSR envelope engine (issue #70)

`tb/run_tb.py adsr` runs the bit-exact RTL ADSR envelope engine against the
frozen fixed model's committed golden vectors
(`sim/reference/adsr-golden-v1/`, generated by
`tools/generate_adsr_golden.py`):

- **Engine core** — `tb/sv/adsr_engine.sv`: one envelope instance per
  module; the testbench instantiates the registry's six (adsr_1, adsr_2,
  the four LFO rate/amp ADSRs) concurrently
  (`tb/sv/tb_adsr_engine.sv`). Everything except the declared binary64
  `**alpha` shadow power is exact integer RTL: Q2.60 ramp domain with the
  host-replayed 1e-6 shadow epsilon, C6 half-even at the canonical
  division and the declared narrowings, C7 saturation, Q16.30 length
  words formed host-side (S1/S2) and received in advance with the
  exact-zero flags, exact Q4.60/Q6.90 combine products narrowed once into
  the C1 Q2.21 control word.
- **Vectors** — six committed cases x six envelope instances x 1,764
  control samples, every expected word produced by the frozen
  composition's own control path (`FixedControlPath._adsr`), with
  accepted-contract digests in provenance. The frozen-envelope-receipt
  case re-derives the #54 frozen receipt's six ADSR trace digests and
  refuses on drift.
- **Flow** — contract binding + per-case sample-exact RTL runs,
  back-to-back trigger replay (no reset between runs; the second run must
  reproduce its solo golden capture byte-for-byte), exported op counters
  asserted against the DR-0010 #70 owner row (24 multiply-class ops, 12
  declared narrowings, 18 `**alpha` shadow words per control tick across
  all six instances; 18 ramp divisions reported as a declared extra), the
  emitted schedule constants checked against their live emission, and
  three planted mutations (wrong sustain level, linear-vs-exponential
  curve confusion, off-by-one timing) each required to be DETECTED.
- **Host mirror** — `src/torchsynth_voice/adsr_golden.py` replays the
  shadow power host-side and asserts its rows equal the model's own
  `_ramp` rows, so the equivalence chain is model -> mirror -> RTL with no
  harness-parallel implementation anywhere.
- **Tests** — `tests/test_adsr_engine.py`: committed-vector/live-model
  equality, frozen-receipt digest binding, mirror-vs-model equality,
  generator determinism (`--check`), and the full tb flow (skipped where
  Icarus Verilog is absent).

## LFO + control-rate VCA engine (issue #71)

`tb/run_tb.py lfo` runs the bit-exact RTL LFO + control-rate VCA engine
against the frozen fixed model's committed golden vectors
(`sim/reference/lfo-vca-golden-v1/`, generated by
`tools/generate_lfo_vca_golden.py`):

- **Engine core** — `tb/sv/lfo_vca_engine.sv`: one logical LFO plus its
  control-rate VCA per module; the testbench instantiates the registry's
  two (`lfo_1`, `lfo_2`) concurrently
  (`tb/sv/tb_lfo_vca_engine.sv`). Everything except the declared binary64
  shape-weight shadow (`w ** 2.718281828` with `math.fsum` normalization,
  replayed host-side as five Q2.30 words) and the declared S3-style
  initial-turn word (formed host-side over the pinned binary64 `2*pi`,
  like #70's S1/S2 length words) is exact integer RTL: the rate
  formation narrowing into Q16.30 with the pre-accumulation zero clamp
  (`s4.lfo.rate_clamp`), the increment site `K = round((rate/441)*2^32)`,
  the C2 u32 wrapping phase that accumulates the first increment before
  the initial phase is added, the five-shape blend from the frozen
  control path's own C5-shape quarter-wave table (Q1.23 entries — the
  sweep table the model instantiates, distinct from the accepted C5
  audio-path table), exact Q4.60 accumulate with one declared narrowing,
  and the Q2.21 x Q2.21 control VCA with a single declared narrowing.
  The rate/amplitude envelope streams arrive as Q2.21 words — the #70
  engines' declared outputs.
- **Vectors** — thirteen committed cases x two instances x 1,764 control
  samples x two traces (`lfo_<n>.raw`, `lfo_<n>.post_control_vca`),
  every expected word produced by the frozen composition's own control
  path (`FixedControlPath._lfo`/`._control_vca`), with accepted-contract
  digests in provenance. Case families cover single shapes and
  continuous blends (never selectors), weight boundaries (tiny-weight
  normalization, equal-weight ties), mod-depth extremes including the
  negative-rate zero clamp, frequency/phase extremes with multi-turn
  wrapping, rate/amplitude modulation drives, and min/max/degenerate
  states. The frozen-lfo-receipt case re-derives the #54 frozen
  receipt's four LFO/VCA trace digests and refuses on drift. All-zero
  shape weights are the model's declared undefined state: generation
  and the host mirror refuse, never repair.
- **Flow** — contract binding + per-case sample-exact RTL runs,
  back-to-back trigger replay (no reset between runs; the second run
  must reproduce its solo golden capture byte-for-byte — no cross-run
  or cross-instance phase/weight state survives a trigger), exported op
  counters asserted against the model mirror's measured clamp count and
  the DR-0010 #71 owner row (12 multiply-class ops <= ~14, 2 C5-class
  LUT interps, 2 phase steps per control tick across both instances; 20
  declared narrowings reported as a declared extra), the emitted
  schedule constants checked against their live emission, and five
  planted mutations (selector-instead-of-blend, wrong shape table,
  depth modulation dropped, phase first-increment skipped, rate-clamp
  removal — all RTL) each required to be DETECTED.
- **Host mirror** — `src/torchsynth_voice/lfo_golden.py` replays the
  shadow weights and initial-turn word host-side and asserts the integer
  mirror equals the model's own `_lfo`/`_control_vca` rows (including
  the sticky rate-clamp count the RTL counter must reproduce), so the
  equivalence chain is model -> mirror -> RTL with no harness-parallel
  implementation anywhere.
- **Tests** — `tests/test_lfo_vca_engine.py`: committed-vector/live-model
  equality, frozen-receipt digest binding, mirror-vs-model equality, the
  undefined-weights refusal, generator determinism (`--check`), and the
  full tb flow (skipped where Icarus Verilog is absent).

## Modulation matrix + endpoint-aligned upsample engines (issue #72)

`tb/run_tb.py modmatrix` runs the bit-exact RTL 4x5 modulation matrix and
the five endpoint-aligned control upsamplers against the frozen fixed
model's committed golden vectors (`sim/reference/mod-matrix-golden-v1/`,
generated by `tools/generate_mod_matrix_golden.py`):

- **Engine cores** — `tb/sv/mod_matrix_engine.sv` (the single upstream
  `mod_matrix` occurrence: five routes, each the exact integer weighted
  sum of the four Q2.21 source columns over twenty C4 Q10.21 depth words,
  ONE declared half-even narrowing through the canonical scalar per
  output sample, C7 saturation, **no clamp**) and
  `tb/sv/upsample_engine.sv` (five concurrent instances; the exact
  rational endpoint-aligned coordinate walk `j*1763/176399`, uQ.31
  half-even fraction words, the exact blend numerator with one declared
  half-even narrowing, exact endpoint copies of control indices 0 and
  1763) under `tb/sv/tb_mod_matrix_upsample.sv`.
- **Vectors** — six committed cases x five routes x 1,764 control words
  inline plus per-route audio evidence for all 176,400 samples: sha256
  over the exact integer word list, word-exact endpoint/jitter samples
  inline, and (for the receipt case) the #54-convention f32le sidecars
  under `sim/reference/mod-matrix-golden-v1-traces/`. Every expected
  word is produced by the frozen composition's own control path
  (`FixedControlPath._mod_matrix`/`._upsample`), with accepted-contract
  digests in provenance. Case families cover the frozen receipt
  (`boundary:lfo_1.mod_depth:center`, re-deriving #54's ten
  mod-matrix/upsample trace digests, refusing on drift), route extremes
  in both signs (beyond +-1.0: the no-clamp territory), zero depth,
  mixed signs with a distinct per-route depth signature, and an LFO
  shape-sweep column case.
- **Flow** — contract binding + per-case sample-exact RTL runs (matrix
  AND full-length audio per route), back-to-back trigger replay (no
  reset between runs; the second run must reproduce its solo golden
  capture byte-for-byte — depth words, column memories, and walk
  counters are per-trigger), exported op counters asserted against the
  model mirror's saturation counts and the DR-0010 #72 owner row
  (matrix: 20 MACs + 5 narrowings per control tick; upsample: blend
  mult/add/narrow at 1/1/1 within the 2/1/1 owner-row cap per column per
  interior audio sample, the exact incremental coordinate walk reported
  as a declared extra; the two exact-boundary endpoints are declared
  exact copies), the emitted
  schedule constants checked against their live emission, and eight
  planted mutations each required to be DETECTED — five RTL (the
  upstream +-1.0 matrix clamp, ZOH instead of endpoint-aligned
  interpolation, the align_corners=False off-endpoint scale, a selector
  instead of the weighted blend, a dropped route) and three vector-side
  with exact localization (route swap, depth sign flip, one-ULP depth —
  each must move exactly the expected route's traces).
- **Host mirror** — `src/torchsynth_voice/mod_matrix_golden.py`
  re-walks the matrix and upsample integer dataflows through the model's
  own primitives and asserts row-equality against `FixedControlPath`'s
  own rows, so the equivalence chain is model -> mirror -> RTL with no
  harness-parallel implementation anywhere. #72 has no declared binary64
  shadow: both stages are declared-exact integer arithmetic.
- **Tests** — `tests/test_mod_matrix_engine.py`: committed-vector/
  live-model equality, frozen-receipt digest binding, sidecar byte
  custody and lossless word round-trip, mirror-vs-model row equality,
  endpoint/jitter binding, generator determinism (`--check`), and the
  full tb flow (skipped where Icarus Verilog is absent).

## Sine VCO engine (issue #73)

`tb/run_tb.py vco` runs the bit-exact RTL sine VCO engine against the
frozen whole-voice receipt's `vco_1.raw` traces
(`sim/reference/fixed-voice-golden-v1.json`, the #54 receipt; the four
directed vco_1 cases additionally carry committed f32le sidecar bytes
under `sim/reference/fixed-voice-golden-v1-traces/`):

- **Engine core** — `tb/sv/sine_vco_engine.sv`: the frozen model's sine
  source lane as exact integer RTL — the C4 depth-mod product with one
  declared half-even narrowing, C7 saturation, the model's own MIDI
  clamp band [0, 127] (a formatting clamp; Nyquist clamps stay
  forbidden per C7), the half-even K division
  `K = round((f/fs)*2^32)` with `f` the Q16.15 shadow word, the C2 u32
  wrapping phase that takes the first increment BEFORE the LUT read
  (post-step phase; first-increment-first), the initial phase injected
  ONCE per trigger as a half-even turn word, the accepted hash-linked
  4096x24 quarter-wave C5 table with linear interpolation (12 index +
  18 interp bits), and the S4 narrowing into Q2.21. The declared
  binary64 `midi->Hz exp2` shadow site is replayed host-side exactly as
  DR-0008 declares it an open approximation item: the host mirror forms
  the per-sample Q16.15 word and the tb drives it in — the #158
  anchor-flow pattern. No exp2 is implemented in RTL and no RTL claim
  is made for the shadow site. The pitch-modulation input is the #72
  endpoint-aligned upsample engine's declared output, consumed
  unchanged (the blend lives upstream).
- **Vectors** — the #54 whole-voice receipt's 26 param-committed cases
  (the 8 development-corpus cases stay digest-custody only, per the
  receipt's custody policy). Every case's stimulus (keyboard word, S1
  entry words, initial-phase turn word, upsampled pitch column, mod
  matrix column) is regenerated through the frozen composition's own
  control path (`FixedControlPath.render_words`) and pinned to the
  receipt's per-trace digests; the expected output is the host mirror's
  sine-lane re-walk, pinned to the receipt's frozen `vco_1.raw` digest;
  the directed sidecar bytes must unpack word-exactly to the mirror.
  Receipt coverage spans unmodulated 440 Hz, upper tuning, upper mod
  depth with 67,370 measured MIDI clamps, upper initial phase, and the
  whole directed/calibration case set — but every receipt case sits at
  keyboard MIDI 69 and only at the *upper* end of each vco_1 parameter,
  so the band extrema come from the directed vector set below.
- **Directed min/mid/max matrix** —
  `sim/reference/sine-vco-golden-v1/`, emitted by
  `tools/generate_sine_vco_golden.py`. Twenty-six committed vectors in
  two classes, following the #74 square/saw generator's convention:
  - *frozen-binding* (`frozen:*`, 4): the receipt cases whose
    `vco_1.raw` f32le sidecars are retained. The vector binds the frozen
    trace digest and the sidecar bytes, so the RTL is validated directly
    against the frozen word stream with no harness mirror in the loop.
  - *directed regime* (22): the full `keyboard.midi_f0` {0, 63.5, 127} x
    `vco_1.initial_phase` {-pi, 0, +pi} matrix, each cell both
    unmodulated (`mod_depth = 0`, no pitch route) and modulated (full
    depth through the ADSR-2 pitch route, the receipt's own route). The
    composition's vco_1 pitch column is unipolar, so the modulated cell
    is directed *into* the band: `+96` semitones from the bottom and
    middle of the keyboard band, `-96` from the top — at `+96` the top
    cell would saturate the MIDI clamp on every sample and render a
    trace identical to its unmodulated sibling. Both the generator and
    the tb **assert** that non-vacuity (every modulated cell's
    `vco_1.raw` must differ from its unmodulated sibling's), so a
    degenerate fixture fails rather than counting as coverage. Four
    corners the matrix cannot reach follow: `mod_depth = -96` against an
    LFO-driven pitch column at the top of the band and against the ADSR
    column at the bottom (the lower MIDI clamp arm, 75,043 measured
    clamps), and `tuning` at both band ends held outside the MIDI band
    for all 176,400 samples (`0 - 24` below, `127 + 24` above). The
    committed truth for these is
    `FixedVoiceModel.render()`'s own `vco_1.raw` words (digest + jitter
    pins); the host mirror is required to reproduce every digest
    exactly at generation time, so the vectors carry the model's bits,
    not the mirror's. `tools/generate_sine_vco_golden.py --check`
    regenerates them in memory and refuses any drift.

  The tb *asserts* matrix completeness: a missing (frequency, phase,
  modulation) cell, or a missing signed-minimum corner, fails the run
  rather than quietly narrowing the acceptance criterion.
- **Flow** — contract binding (receipt DR-0008 status, hash-linked LUT
  digest, constants-package digest; every directed vector additionally
  passes `verify_accepted_contract`, which refuses a stale constants
  package or choice register with "regenerate, don't recompile") +
  per-case sample-exact RTL runs over the full 176,400-sample clip
  (every `vco_1.raw` word AND post-step phase word) for both the 26
  receipt cases and the 26 directed vectors, back-to-back trigger
  replay (no reset between runs; the second run must reproduce its solo
  golden capture byte-for-byte — the initial phase word and counters
  are per-trigger), exported op counters asserted against the DR-0010
  #73 owner rows (pitch path 3 mults / 6 adds / 3 narrows / 1 exp2 +
  phase+LUT 1/2/1: the engine declares 3/7/4 RTL ops per sample and the
  host shadow supplies the fourth mult; the complete clip schedule is
  asserted twice — on the receipt replay case and on the heaviest
  directed cell `freq:max-phase:max-mod` — walked samples == emitted
  samples_per_pass == the canonical clip), the emitted schedule
  constants checked against their live emission, and eight planted
  mutations each required to be DETECTED against the pristine frozen
  truth:
  - **RTL, caught on trace rows** — wrong LUT address, dropped phase
    increment, phase-wrap saturation, and the **zeroed initial phase**
    (the one-time turn-word injection dropped, demonstrated on a
    `phase = +pi` cell; non-vacuity is asserted — the case's
    initial-phase word must be nonzero).
  - **RTL, caught on property rows** — the **dropped tuning term** (the
    pitch sum loses `tuning`). Because the `midi->Hz exp2` is
    host-replayed, the in-RTL pitch path's observable surface today is
    the exported counters, not the trace: the mutation is planted on
    the statically clamped `127 + 24` corner, where dropping tuning
    takes the measured clamp count from 176,400 to 0. Non-vacuity is
    asserted — the case must carry a nonzero tuning word *and* clamps
    on every sample.
  - **Stimulus side through the declared shadow** — the un-clamped
    pitch (the model's MIDI clamp band dropped from the pitch
    formation), the selector-vs-blend mod input (the blended pitch
    column replaced by the control-rate selector pick), and the
    **dropped tuning term again on the trace surface** (the mirror
    re-derives the Q16.15 words with `tuning = 0`, exactly what an
    implementer who forgot tuning would feed the lane, on the unclamped
    `69 + 24` case). The mirror re-derives the words as the integrated
    lane would consume them, so these faults reach the trace the AC
    names. This split is the honest consequence of the declared shadow
    boundary, not a weaker check: the tuning fault is required to be
    detected on *both* surfaces.
- **Host mirror** — `src/torchsynth_voice/vco_golden.py` re-walks the
  sine lane through the model's own primitives (the exp2 shadow
  replayed host-side like the anchor flow); the frozen receipt's
  per-case digests are the row-equality target the tb asserts, so the
  equivalence chain is frozen model -> mirror -> RTL with no
  harness-parallel implementation anywhere.
- **Tests** — `tests/test_vco_engine.py`: receipt structure + bindings,
  sidecar byte custody, full/prefix mirror-vs-frozen-digest equality,
  the half-even initial-phase turn word (including the negative-phase
  modular wrap: `-pi` injects the exact modular negation of the `+pi`
  word — `2^31 - 60` against `2^31 + 60`, the band ends being the
  *binary32* pi, one rounding step off half a turn),
  first-increment-first phase dataflow, the directed matrix's
  completeness and its agreement with the *inventory's own* declared
  parameter bands, per-vector DR-0008
  hash-linking, both static clamp corners, mirror-vs-committed-model
  equality on the (min frequency, min phase) cell, and the full tb flow
  (skipped where Icarus Verilog is absent). The generator's `--check`
  determinism gate is a slow test, skipped unless `GF180_SLOW_TESTS=1`
  (it re-renders every directed case through the fixed model).

## Square/saw VCO engine (issue #74)

`tb/run_tb.py vco2` runs the bit-exact square/saw VCO engine against the
frozen fixed model's committed golden vectors
(`sim/reference/square-saw-vco-golden-v1/`, generated by
`tools/generate_square_saw_vco_golden.py`):

- **Engine core** — `tb/sv/square_saw_vco_engine.sv` (+ the factored C5
  evaluator `tb/sv/quarter_wave_lut.sv`, the #68 format-true path
  instantiated twice: cos at the post-step phase, sin a quarter turn
  behind) under `tb/sv/tb_square_saw_vco.sv`. The **declared shadow
  boundary** (DR-0008/DR-0010 open approximation items, the #74
  declaration class) is replayed host-side as deterministic words and
  stated in the module header: the per-sample midi->Hz `exp2` word
  (Q16.15), the per-clip `partials_constant` word (s14.17), and the
  per-sample `tanh` fanout words (`square_q`/`left_q`, Q2.21 — the
  model's declared dead-fanout site is replayed for boundary
  completeness and intentionally unread). **No RTL transcendental is
  implemented or claimed.** Everything else is exact integer RTL owned
  by the engine: the C4 depth-mod multiply and saturated pitch sum, the
  [0, 127<<21] MIDI clamp, the exact half-even phase-increment division
  by the constant `2^15 * 44100` denominator (restoring long division;
  no floats), the C2 u32 wrapping phase seeded by the S3-replayed
  initial-turn word, both C5 interpolations (C6 half-even), the `driven`
  multiply into s14.17, the right-branch narrowing
  `half_even(2^43 + shape*cos2, / 2^22)` (the exact rational form of the
  model's binary64 expression), the final `left_q * right_q` combine
  into C1, and the C7 saturations with sticky counters. The engine
  exports its own computed pitch word (`m2`) so the harness proves the
  replayed shadow words were derived from exactly the RTL's pitch state.
- **Vectors** — fifteen committed cases: five **frozen-binding** cases
  re-declare the fixed-voice-golden-v1 cases whose `vco_2.raw` words are
  retained as exact f32le sidecars (`waveform:vco_2:saw`,
  `boundary:vco_2.mod_depth:upper`, `boundary:vco_1.tuning:upper`,
  `boundary:vco_1.mod_depth:upper`, `boundary:vco_1.initial_phase:upper`)
  and bind the frozen trace digest + sidecar bytes, so the RTL is
  validated directly against the frozen word stream; ten **dedicated
  regime** cases are full-clip renders of `FixedVoiceModel` itself at
  the selector/extrema points the frozen selection does not carry
  (intermediate shape mixes 0.25/0.5/0.75, the half-even selector-word
  ties at 2^-22 and 3*2^-22, the least-significant shape step 2^-21,
  1-2^-21 just below the saw boundary, depth-max with an intermediate
  shape, and the phase corners (quarter turn, just-below-full-turn, and
  the binary32-2*pi wrap-past-the-top)). Every case's
  `vco_2.raw` digest — the model's own bits — must be reproduced by the
  host mirror at generation, load, and run time. Rubric honesty: a
  bit-exact engine trivially sits inside the calibrated M1 vco_2 bands
  (2^-5 / open / 2^-11); the open band and the SNR floors stay
  NO VERDICT, and nothing here forces a verdict on them.
- **Flow** — contract binding + per-case sample-exact RTL runs (pitch
  word, driven word, right word, and `vco_2.raw` vs the mirror; and vs
  the frozen sidecar words on frozen-binding cases), back-to-back
  trigger replay (static words, phase, and counters are per-trigger),
  exported op counters asserted against the DR-0010 #74 owner row (8
  multiply-class ops, 8 add/sub-class ops, 7 declared narrowings per
  sample; sats = the model mirror's sticky saturation total), the
  emitted schedule constants checked against their live emission with
  the PARTIAL-DUT headroom report, and three planted mutations each
  required to be DETECTED — the wrong (1-shape) square/saw mix (RTL), a
  one-ULP partials-constant error (stimulus; must localize to the
  driven stream alone), and a shadow-word corruption in the replayed
  tanh fanout (stimulus; must localize to `vco_2.raw` alone).
- **Host mirror** — `src/torchsynth_voice/vco2_golden.py` re-walks the
  model's vco_2 lane with the model's own primitives
  (`entry_quantize`, `mul`, `apply_policy`, `div_round`,
  `PhaseAccumulator`, the accepted C5 table) and computes the declared
  shadow sites host-side exactly as the model does; its proof obligation
  is digest equality against the frozen `fixed-voice-golden-v1` cases
  (verified for every public frozen case at generation time), so the
  equivalence chain is model -> mirror -> RTL with no harness-parallel
  implementation anywhere.
- **Tests** — `tests/test_square_saw_vco_engine.py`: committed-vector
  set, shadow-boundary declaration on every vector, frozen sidecar
  custody, model-digest binding per case, selector-regime/tie coverage,
  the shape-0 `left_q == square_q` identity, phase-wrap reach, generator
  determinism (`--check`), and the full tb flow (skipped where Icarus
  Verilog is absent).

## Noise stream — the exact canonical noise lane (issue #75)

`tb/run_tb.py noise` runs the host-fed exact noise-stream convert lane
(`tb/sv/noise_stream_dut.sv` under `tb/sv/tb_noise_stream_dut.sv`) against
the landed fixed-voice golden receipt
(`sim/reference/fixed-voice-golden-v1.json`) under the ACCEPTED noise
policy — DR-0003 (Accepted) + DR-0008 C8 (Accepted, 2026-09-21): the
canonical stream is host/testbench-fed **bit-exactly**; slot
`sound_index % 32`, seed 13; **no error metric — exactness**; and **no
on-chip generator** (reproducing the CPU `torch.rand` bitstream would be a
new noise policy requiring its own DR per DR-0008 §7/§13).

- **DUT** — byte-serial host feed (little-endian binary32 reassembly),
  one declared narrowing per sample (site `noise.source_q`): exponent
  shift + half-even round + C7 saturation to the C1 Q2.21 word — the
  DR-0010 #75 owner row's convert, with no multiplier and no floats. A
  sticky error register validates the C8 slot identity
  (`declared_slot != sound_index % 32`), the clip byte length
  (overrun/truncation vs `SCHED_SAMPLES_PER_PASS * 4`), and the bound
  trigger identity (code 4 `IDENTITY_CHANGED`: the sound identity is
  latched on the first enabled cycle of a stream and every later cycle
  must present it — DR-0010's "Clip lifecycle" binds one trigger to one
  sound identity, so splicing sound_index 0 → 32 mid-stream, which still
  satisfies the C8 slot rule, is caught here and nowhere else). A sticky
  narrowing counter exports one count per sample, and the bound slot is
  exported per run. Between streams the
  host drops `en` for a cycle and every per-stream counter and the
  identity binding clear
  (replay/reset carries no off-by-one state); a raised error survives
  every trigger and only reset clears it.
- **Pre-render gate** — `noise_stream_golden.check_fed_bytes` is the
  validation the host owes before a render begins (AC-4), and the flow
  runs it on every stream before a byte is fed: clip length, the
  receipt's declared digest, the slot framing, **and** the canonical
  seed-13 identity of the fed bytes. The identity binding is what makes
  C8's declared exactness checkable — length and framing alone accept a
  length-preserving drop/duplicate slip and a wrong-stream substitution,
  both of which silently render a different clip. The RTL lane holds no
  generator and cannot re-derive the stream, so this binding is
  host-side by construction.
- **Flow** — every committed golden case's bytes resolve through the
  host-feed path (`noise_stream_golden.resolve_canonical_bytes`: seed 13,
  slot rule) and bind against the receipt's per-case noise SHA-256; the
  bit-level convert mirror's `noise.raw` digest must equal every case's
  committed digest; the full 705,600-byte stream is then fed through the
  DUT and the capture must equal the mirror word-for-word (sample-exact
  against the golden receipt). A synthetic pattern stream exercises
  structural edge classes (deep zeros, both tie directions, both
  saturation rails) beyond the canonical bits. Replay/reset: sound_index
  0 then 32 (same slot) play back-to-back through one simulation and must
  reproduce the golden capture byte-for-byte — 32-stream repetition with
  no off-by-one state. The DR-0010 #75 owner row (one declared narrowing
  per sample; multiply-class ops = 0, declared-structural) and the
  emitted schedule constants are asserted.
- **Mutations** — nine planted faults, each required to be DETECTED:
  dropped final byte (sticky truncation error), duplicated trailing byte
  (sticky overrun error), wrong declared slot (sticky slot-identity
  error), LSB truncation instead of half-even rounding (RTL capture
  diverges from the golden lane), a wrong slot-selection rule (RTL
  rejects a clean, correctly-declared stream), a length-preserving
  drop/duplicate slip (the pre-render hash gate refuses it; fed anyway,
  the RTL capture diverges while every shape check stays clean — the
  fault only the identity binding can see), a wrong-stream substitution
  (another slot's canonical bytes, correctly framed and correctly
  declared), a mid-stream trigger-identity splice (sticky
  identity-changed error), and a mutated identity binding (RTL rejects a
  clean, correctly-declared stream).
- **Host mirror** — `src/torchsynth_voice/noise_stream_golden.py` is the
  bit-level convert mirror plus the host-feed resolve path, the
  pre-render validation gate, and the golden-receipt trace-digest
  binding, so the equivalence chain is model
  → mirror → RTL with no harness-parallel implementation anywhere.
- **Tests** — `tests/test_noise_stream.py`: mirror-vs-model-lane equality
  over structured edge patterns and a 20k-word finite random sweep, all
  34 golden cases' byte/slot/lane digest bindings, 32-stream repetition,
  framing-validation refusals (dropped/duplicated/wrong-slot), the
  pre-render gate (declared-digest binding, canonical seed-13 identity,
  length-preserving slip and wrong-stream substitution refusals), the
  truncation mutant's divergence, and the trace-digest serialization
  binding against the receipt generator.
- **Scope honesty** — the convert lane is the C8-accepted noise policy in
  RTL; streaming-transport integration (how the bytes arrive over a real
  link) belongs to the #66/#77 transport lanes, and so does the
  DR-0010 pass/digest binding a render trigger must carry — the DUT
  latches the sound identity it is presented, it does not hash the fed
  bytes on chip (a receiver-side digest over the noise stream is not
  implemented and not claimed). The DR-0003 re-feed
  obligation (2 × 705,600 B per clip, digest-bound per pass) is cited,
  not re-derived. Nothing here claims synthesis, layout, signoff, or
  hardware playback.

## Audio VCAs + pre-normalization mixer (issue #76)

`tb/run_tb.py mix` runs the bit-exact audio VCA + pre-normalization mixer
engine (`tb/sv/audio_mix_engine.sv` under
`tb/sv/tb_audio_mix_engine.sv`) against the frozen whole-voice receipt
(`sim/reference/fixed-voice-golden-v1.json`) and the declared directed
fixture manifest (`spec/reference/directed-voice-v1.json`):

- **Engine core** — the frozen model's VCA/mixer tail as exact integer
  RTL: three C1 Q2.21 products (`raw x amp`) with ONE declared half-even
  narrowing each (sites `vca_1.S4`/`vca_2.S4`/`vca_3.S4`) and C7
  saturation; three level products accumulated exactly in the model's own
  Q6.42 48-bit-class accumulator with **no intermediate rounding**
  (DR-0008 §2 / DR-0010 A8); one declared half-even narrowing to the C1
  `mixer.pre_normalization` word (site `mixer.S4`) with C7 saturation;
  and the pre-normalization peak feed (`|mix|` plus the running magnitude
  maximum under a strict `>`, so the earliest maximal sample wins —
  exactly `fixed_voice.normalize_words`' reduction). **This lane has no
  declared shadow site**: no transcendental and no binary64 value
  participates anywhere, so it is trace-load-bearing in full. Every width
  is imported from the emitted constants package (`ACC_FRAC_BITS =
  2 * C1_FRAC_BITS`); nothing is register-invented.
- **Mixer gains and the noise curve** — the three level words are the S1
  entry quantizations (site `mixer.level_q`) of the **observed physical**
  `mixer.vco_1`/`mixer.vco_2`/`mixer.noise` levels. The recorded upstream
  input curves (`[1.0, 1.0, 0.025]`, i.e. `physical = normalized **
  (1/curve)` — linear for both oscillators, power-40 for noise) live at
  the measured-observation seam and are **never** reimplemented in RTL:
  the noise lane's gain enters through exactly the same entry site as the
  oscillator gains. The flow reads each lane's curve exponent
  independently out of that lane's own recorded (normalized, physical)
  pair and binds the manifest pair to the receipt case's committed
  parameter, and the gain mutations below prove a wrong curve is caught.
- **Scope boundary** — the C9 normalization replay (the strict `peak > 1`
  branch, the U1.22 reciprocal, the S5 gain multiply) is **#77's** owner
  row and is absent here; the engine only produces what #77 consumes. The
  peak-feed compare is exported but charged to #77's row, never folded
  into this lane's adds.
- **Cases** — all 26 param-committed receipt cases (the 8
  development-corpus cases stay digest-custody only) plus the declared
  `special:silence` / `special:near-silence` / `special:stress` directed
  fixtures, each walked over the full 176,400-sample clip. The declared
  fixture classes the AC names are asserted against the cases that carry
  them: **silence** (`special:silence` — every mixer level zero, an
  identically zero mix, peak 0, and the VCAs still running: a zero level
  gates the SUM, never the VCA), **single-source** (`source:vco_1` /
  `source:vco_2` / `source:noise`, exactly one nonzero level each),
  **all-source** (`special:stress`, all three levels at 1.0),
  **high-depth** (`boundary:vco_1.mod_depth:upper`,
  `boundary:vco_2.mod_depth:upper`, plus `special:stress`'s twenty routes
  and every modulation/rate depth at 1.0), and **stress**
  (`normalization-stress:anchor-3.9478583336` and `special:stress`, whose
  accumulator drives 4,334 measured C7 saturations at both rails).
- **Flow** — contract binding (receipt DR-0008 status, hash-linked LUT
  digest, constants-package digest; the directed manifest through its own
  identity/upstream-pin validator) + per-case sample-exact RTL runs of
  all six captured streams (three post-VCA words, the mix word, its
  magnitude, the running peak), back-to-back trigger replay (no reset
  between runs; the second run must reproduce its solo golden capture
  byte-for-byte — the level words, the peak register, and the counters are
  per-trigger), exported op counters asserted against the DR-0010 #76
  owner row (6 mults + 2 adds + 4 narrowings per sample, the measured C7
  saturation and C6 rounding totals at the four declared sites, one
  peak-feed compare reported against #77's row, and zero Q6.42
  accumulator-band faults — the band is a model *contract*, not a
  saturation site, and the model refuses if a sum leaves it), the complete
  clip schedule (walked samples == emitted `samples_per_pass`), and the
  emitted schedule constants checked against their live emission.
- **Mutations** — nine planted faults, each required to be DETECTED **and
  localized to exactly the traces its fault can reach**: mixer level route
  swap, vco_2 VCA polarity flip, a mix-word DC offset (caught on the
  silence fixture), truncation instead of half-even at the mixer
  narrowing, dropped C7 saturation (caught on the stress fixture), and a
  dropped noise source term (all RTL); plus the noise input curve dropped
  (the case's own normalized level fed as though the lane were linear), a
  one-ULP noise gain error, and an amplitude-column route swap
  (stimulus). The polarity flip is deliberately asserted to be invisible
  to the magnitude feed — `|mix|` and the running peak are sign-blind — so
  it must be caught on the signed lane and mix words; a lane that only
  checked the peak would miss it.
- **Host mirror** — `src/torchsynth_voice/mix_golden.py` re-walks the lane
  with the model's own primitives and `derive_case` **refuses** unless the
  mirror reproduces the composed model's own `*.post_vca` /
  `mixer.pre_normalization` / `mixer.peak` rows and its per-site sticky
  counter records; the receipt's frozen per-trace digests then pin the
  model's rows. The equivalence chain is frozen receipt -> model -> mirror
  -> RTL with no harness-parallel implementation anywhere.
- **Tests** — `tests/test_audio_mix_engine.py`: the declared accumulator
  format/sites, the RTL's imported-constants and no-normalization-here
  properties, fixture-class availability, per-lane curve-exponent
  independence, peak-feed semantics (earliest maximal index, silence has
  none), structural mirror edges (unity gain, both saturation rails,
  half-even ties, signs, a negative level word, the accumulator band),
  mirror-vs-model row equality pinned to the frozen digests, the silence
  fixture's properties, and the full tb flow (skipped where Icarus Verilog
  is absent).

## Normalization replay controller + one-shot top (issue #77)

`tb/run_tb.py normreplay` runs the bit-exact RTL normalization replay
controller + the one-shot top's own two-pass sequencer
(`tb/sv/normalization_replay_engine.sv` under
`tb/sv/tb_normalization_replay_engine.sv`) against the frozen fixed
model's own `normalize_words()` (`src/torchsynth_voice/fixed_voice.py:
195-235`) — DR-0010's P4-decided architecture: two-pass re-render, no clip
buffer (`spec/decision-records/0010-one-shot-rtl-microarchitecture.md:
259-322`).

- **DUT** — a synchronous FSM (idle → pass 1 → pass 2 → done, `rst`/`abort`
  return to idle and discard render state) that owns exactly the module's
  DR-0010 row: pass 1 peak tracking (an unconditional sign+magnitude
  abs-select plus a compare every sample, folded into the mixer output per
  the owner row's own wording), the branch decision at the declared clip
  boundary (strict `peak_int > 2^21`), a once-per-clip U1.22 reciprocal
  gain word (a combinational restoring long division, half-even at the
  remainder — generalizing `tb/sv/adsr_engine.sv`'s `div_half_even` to an
  unsigned numerator/denominator), and pass 2 replay: the gain multiply +
  S5 half-even narrow with C7 saturation (normalized branch) or exact
  identity passthrough (bypass branch), with `audio_out_valid` only ever
  asserted in pass 2 (output release begins only after the branch
  decision — AC3). Framing mirrors the #75 noise engine's sticky-error
  register exactly: the host feeds `mix_valid` for the declared per-pass
  sample count then pulses `mix_done`; an extra sample raises
  `ERR_SAMPLE_OVERRUN`, a short pass raises `ERR_PASS_TRUNCATED`, and a
  raised error survives every later trigger (only `rst` clears it, mirroring
  the noise engine's `en`-drop-vs-`rst` distinction with `abort`/`rst`
  here). Every op counter is exported sticky since `rst`. A `bind_reject`
  pulse during pass 1 or pass 2 (the protocol receiver's DR-0010
  pass/digest binding failure, issue #188,
  `spec/protocol/RENDER-TRIGGER.md`) raises the sticky
  `ERR_BINDING_REJECTED` (3), returns to idle, releases no further sample
  and never asserts `done`: the clip is discarded entire. It is ignored
  with no render open.
- **Fixtures** — two sources, per the issue's own fixture mapping: (1) the
  isolated directed Q2.21 case grid from issue #52
  (`torchsynth_voice.normalization_replay.directed_cases`/
  `anchored_cases`) — below/at/above-one, peak tie, silence, the Q2.21
  extremum, a late unique peak (index 176,399), tied maxima, and the two
  DR-0006 release anchors; this is the grid that actually names "silence"
  and "extrema" at this module's own boundary. (2) the frozen
  `fixed-voice-golden-v1` receipt's four normalization-family full-voice
  cases (`normalization:above/below/tie`,
  `normalization-stress:anchor-3.9478583336`), regenerated through
  `FixedVoiceModel.render()` exactly as
  `tools/generate_fixed_voice_golden.py` constructs them and bound against
  the receipt's own `mixer.pre_normalization`/`mixer.peak`/`mixer.gain`/
  `mixer.output` trace digests before use — this module's own declared
  RTL input interface (DR-0010's mixer-output interface), with no
  dependency on issue #76's RTL landing. (Verified finding, not the
  curated body's paraphrase: at the FIXED-model level all four full-voice
  cases bypass — `branch.fixed` is `false` in the frozen receipt for every
  one of them, including the anchor case; the isolated grid supplies every
  divide-branch/extremum/silence case this issue's AC1 requires.)
- **Flow** — every fixture case feeds its pre-normalization mix stream
  through the DUT twice (pass 1, then pass 2 re-fed identically — the
  two-pass re-render's own bit-identical-replay contract) and the captured
  pass-2 output plus every status register (peak word, gain word, branch)
  must equal the host mirror sample-exactly; one case (`fixed:above-one-min`)
  is additionally rendered twice back-to-back with no reset between
  triggers and must reproduce its own capture byte-for-byte (AC2: no
  per-sample intermediate survives across passes or triggers); the DR-0010
  #77 owner row's declared per-sample op counts (1 compare + 1 abs-select
  per pass-1 sample; 1 gain multiply + 1 declared narrowing per pass-2
  sample on the normalized branch, measured on the `fixed:extremum` case)
  are hard-asserted, the schedule profile fields
  (`SCHED_PASSES_PER_CLIP=2`, `SCHED_SAMPLES_PER_PASS=176400`,
  `SCHED_CLIP_SAMPLE_SLOTS=352800`) are cross-checked for internal
  consistency, and the emitted schedule constants are checked against the
  landed package — the once-per-clip reciprocal division and the pass-1/
  pass-2 transition are combinational (one clock edge), reported as a
  PARTIAL-DUT headroom measurement against `SCHED_PASS2_FOLDED_CYCLES_MAX`
  (no schedule-conformance or PPA/fit claim).
- **Binding rejection (issue #188)** — three dedicated simulations on
  `fixed:above-one-min` pulse `bind_reject` at the pass-1/pass-2 boundary
  (where the receiver's declared-digest comparison happens: zero samples
  released, and a following clean trigger renders nothing while the error
  is sticky), after five pass-2 samples (exactly those five released, the
  rest withheld), and mid pass 1 (zero released); each must end with
  `error=1`, `error_code=3`, `done=0`, idle.
- **Mutations** — six planted RTL faults, each required to be DETECTED:
  always-on (the divide/multiply path applies even when `peak <= 1`,
  demonstrated on `fixed:below-one-max`), always-off (the path never
  applies even when `peak > 1`, on `fixed:above-one-min`), wrong-peak (the
  tracker keeps the *last* sample fed instead of the max, on
  `fixed:above-one-min`), wrong-reciprocal (the U1.22 gain word off by one
  ULP at site S5, on a dedicated near-full-scale synthetic clip — the
  committed directed grid's bodies stay three decades below unity by
  design, so a 1-ULP gain error is invisible on them), and off-by-one (the
  pass-1 sample-count boundary decided one sample early, dropping the true
  peak from tracking — demonstrated on `fixed:late-peak`, whose unique
  peak sits at the very last sample, index 176,399), and
  ignore-bind-reject (the `bind_reject` branch never taken; the three
  binding-rejection scenarios must then fail).
- **Host mirror** — `src/torchsynth_voice/normalization_replay_golden.py`
  adds no reimplemented normalization algorithm: `mirror_normalize` is
  `fixed_voice.normalize_words()` itself, and `resolve_full_voice_case`
  rebuilds one of the frozen receipt's normalization-family cases through
  the composed model, so the equivalence chain is frozen model → RTL
  directly, with no harness-parallel implementation anywhere.
- **Tests** — `tests/test_normalization_replay_engine.py`: the mirror
  wrapper's equality with `normalize_words` on every directed case, the
  digest convention, every full-voice case's trace-digest binding against
  the frozen receipt (plus its recorded branch decision), the unknown-case
  refusal, and the full tb flow (skipped where Icarus Verilog is absent).
- **Scope honesty** — this module owns the internal two-pass state machine
  (idle → pass 1 → pass 2 → done) and the pass/digest *binding obligation*
  the DR-0010 clip lifecycle contract states, through `bind_reject`; it
  implements none of the render-trigger/noise-stream wire transport
  commands themselves (specified in `spec/protocol/RENDER-TRIGGER.md` and
  implemented only in the software mock; the RTL receiver that would drive
  `bind_reject` is not implemented), holds no digest and computes none
  (declared-digest binding only; receiver-side digest rejected by the
  2026-09-26 DR-0010 amendment, issue #207), and makes no claim about
  issue #76's eventual mixer RTL interface beyond the single Q2.21 word
  per sample DR-0010 already declares.
  Nothing here claims synthesis, layout, signoff, hardware playback, or
  sound fidelity.

## Functional verification through `klt` (issue #388)

`tb/klt/` re-runs ten of the lanes above (anchor, vco, vco2, adsr, patch,
lfo, modmatrix, noise, mix, normreplay) under cocotb through
`klt functional-verification`, so the sample-exact RTL-vs-golden verdict is
readable by `klt` tooling (T1 item 5, functional half). It adds a second
harness around the *same* benches and the *same* comparison code; it does not
replace `tb/run_tb.py`, whose verdicts are unchanged.

How a lane works: `tb/klt/<lane>.request.json` compiles the bench with
`KLT_COCOTB=1`; `tb/klt/test_<lane>.py` writes the stimulus files into the
simulator's working directory at import time, waits for the bench's
`klt_done` flag (raised only after every capture file is closed), then
compares the captures with `tb/run_tb.py`'s own helpers. Without the define,
every bench still ends in `$finish` exactly as before. Every `TB-ERROR` path
still calls `$finish`, which leaves the cocotb test unfinished and is reported
as a failure.

The four lanes whose DUT reads a ROM (`anchor`, `vco`, `vco2`, `lfo`) pass
`testbench.plusargs` (`+lut=<name>`, a bare file name the test module stages
in the simulator's working directory, exactly as `tb/run_tb.py` does; the
DUT's plusarg buffer is 128 characters, so never an absolute path). That
field reached the cocotb path in `klayout-tools` 0.10.0 (klayout-tools#6906),
which is why these lanes need that release or later: the DUT modules under
`tb/sv/` are byte-identical to `main`, so the RTL hashed by the whole-voice
and synthesis-feasibility records is untouched; only the `tb_*.sv` benches
carry the opt-in `klt_done` flag. `lfo_vca_engine.sv` prefers `+ctl_lut=`
and falls back to `+lut=`; the lane keeps the `+lut=` the Icarus lane passes.

Cold start (no host tool is modified; klt and cocotb live in a throwaway venv):

```bash
uv venv .venv-klt -p 3.12 && uv pip install --python .venv-klt/bin/python "klayout-tools[functional-verification]==0.10.13"
source .venv-klt/bin/activate
klt functional-verification tb/klt/adsr.request.json -o out/klt-adsr --format json
python3 tb/klt/run_lanes.py run --out out/klt-fv --write sim/evidence/functional-verification-modules-v1.json
python3 tb/klt/run_lanes.py negative-controls --out out/klt-fv --merge sim/evidence/functional-verification-modules-v1.json
python3 tb/klt/run_lanes.py check --grade   # Check hashes and klt citations without simulating
```

`klt` needs `iverilog` on `PATH`; missing cocotb, `klt` or `iverilog` refuses
(non-zero) and never reads as a pass. The driver also refuses a report with zero
tests, any skipped test, a missing/empty `results.xml`, or one whose
`results.xml` digest differs from the report's own (the 0.10 report envelope).

Use the same `--lanes` selection and lane inputs for a positive report and
its controls. Each control records the positive inputs' digest and the
expected test's RTL mismatch diagnostic from the digest-verified klt
result. An incomplete capture or harness error fails the control run.
The full-record check requires one detected registered mutation per lane.
Use distinct files for `--write` and `--compare` so the reference stays intact.

The committed record is `sim/evidence/functional-verification-modules-v1.json`.
Each lane retains its native klt envelope at `/lanes/<index>/klt_report` for
JSON Pointer citations in `klt signoff`. The normalization replay lane binds its
ordered generated cases, including the directed stimulus and expected
output and the frozen full-voice trace digests. The record also carries per-lane RTL
source and include, vector, request and test-module hashes, the
harness hashes (`tb/run_tb.py`, `tb/tb_harness.py`, the `tb/klt/` helpers,
and only the `tb/lane_*.py` modules that lane reaches, traced from its test
module by `run_lanes.harness_files`), the plusargs, the
tool versions (klt, cocotb, Icarus), the git identity of the run, the negative
controls (one deliberate RTL fault per lane that must make its cocotb test
fail), and the declared gaps: the whole-voice one-shot top, the one-shot tail
chain and the render-binding bench are not covered here, nor are the mutation,
replay and budget stages of `tb/run_tb.py`. It makes **no** synthesis, SDF,
post-route, hardware or sound-fidelity claim; that is #82/#83's evidence.

## Gated, not in this increment

Both audio-rate lanes DR-0010's module-ownership table splits
(`spec/decision-records/0010-one-shot-rtl-microarchitecture.md: 154-155`: #76
owns "Audio VCAs (3) + pre-normalization mixer", #77 owns "Normalization
replay controller + one-shot top") have now landed, and #77's section above
still stands on its own: it drives its declared mixer-output interface
directly rather than #76's RTL, so neither lane's evidence depends on the
other's. Still gated: any whole-source composition of the
VCO/VCA audio-rate source lanes into a single top-level module (the actual
integration of #70/#71/#72/#73/#74/#75/#76's RTL outputs — the #78/#79
conformance lanes consume that composition), the shadow exp2/tanh sites (a
resident RTL approximation for either is the open DR-0008/DR-0010 item;
#74 owns the declaration class and replays them host-side until a
declared approximation is ratified), the serialized single-MAC schedule
pipeline itself (the RTL consumer of the `SCHED_*` constants at
`SCHED_COUNTED_CYCLES_PER_SAMPLE` granularity — every landed engine above,
including #77, runs its own sub-block at one sample per cycle and reports
a PARTIAL-DUT headroom measurement against it, never a conformance claim),
a resident RTL implementation of the `**alpha` binary64 shadow (open
DR-0008/DR-0010 item; replayed host-side until a declared approximation is
ratified), the concrete clock selection (#82/#83 timing evidence amends
DR-0010), the #82/#83 area/fit/PPA validations, and any synthesis/PDK
step. Nothing landed here claims synthesis, layout, signoff, or hardware
conformance of any kind.

## Vector file shape (v1)

```json
{
  "schema": "gf180-torchsynth/golden-vector-v1",
  "schema_version": 1,
  "trace_registry_version": "voice-traces-v1",
  "parameter_inventory_commit": "<40-hex pinned commit>",
  "clip": {
    "profile": "canonical-default-nebula-4s | synthetic-bringup",
    "sample_rate_hz": 44100,
    "sample_count": 176400,
    "control_rate_hz": 441,
    "control_count": 1764
  },
  "parameters": {"adsr_1.alpha": 0.5},
  "traces": [
    {
      "name": "mixer.output",
      "kind": "audio",
      "encoding": "f32le | synthetic-int",
      "cycle_start": 0,
      "values": ["..."]
    }
  ],
  "content_hash": "<sha256 of the canonical JSON of everything above>"
}
```

The reporter's first-mismatch line always carries the five mandated
columns: `cycle | sample | trace | expected | actual`.
