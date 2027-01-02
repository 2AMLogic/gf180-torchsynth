# ASIC flow: gf180mcu synthesis feasibility (issue #82)

**Label: synthesis feasibility. Nothing here is layout, signoff, silicon,
hardware playback or sound fidelity.** Use `klt` for ASIC flow work (repository
rule); `tb/run_tb.py` and `tb/run_voice.py` remain PDK-free conveniences.

## Update 2027-01-02: the whole voice maps, at 41.2 mm^2

**The whole voice now maps to gf180mcu cells. It does not fit any wafer.space
slot, and it misses the 25 MHz evaluation clock.** The record is
`asic/evidence/oneshot-whole-voice-map-v1.json`, written by
`tools/synth_voice_map.py`. The sections after this one describe the first
record (`klt synthesize`, November) and are unchanged.

The RTL view is the same. What changed is how it is mapped, still within 300 s
per Yosys process: each engine is mapped once and instantiated as often as the
top asks, each memory is split from the arithmetic around it, and Yosys'
technology-blind ABC pass is skipped. Nets with more than 16 loads get buffer
trees.

| Module | Instances | Area each (um^2) | Total (mm^2) | Flip-flops each | TT / SS fmax (MHz) |
|---|---|---|---|---|---|
| `upsample_engine` | 5 | 6,367,213 | 31.836 | 42,679 | 9.3 / 4.9 |
| of which column memory | 5 | 6,173,434 | 30.867 | 42,336 | |
| `adsr_engine` | 6 | 470,963 | 2.826 | 163 | 11.3 / 6.3 |
| `lfo_vca_engine` | 2 | 1,076,873 | 2.154 | 476 | 4.9 / 2.7 |
| `mod_matrix_engine` | 1 | 2,098,662 | 2.099 | 900 | 19.6 / 11.2 |
| `square_saw_vco_engine` | 1 | 1,041,434 | 1.041 | 429 | 5.4 / 2.9 |
| `sine_vco_engine` | 1 | 490,116 | 0.490 | 395 | 7.2 / 3.9 |
| `audio_mix_engine` | 1 | 486,347 | 0.486 | 456 | 14.8 / 8.3 |
| `normalization_replay_engine` | 1 | 243,099 | 0.243 | 290 | 4.1 / 2.2 |
| `noise_stream_dut` | 1 | 30,533 | 0.031 | 168 | 47.0 / 30.0 |
| **Whole voice** | | | **41.206** | **217,963** | **4.1 / 2.2** |

* **Memories.** No SRAM macro is used. Each 1,764 x 24 control column is
  flip-flops plus a read multiplexer, and the five columns are 75 % of the area.
  The five quarter-wave ROM copies are logic, 1.18 mm^2 in total.
* **Fit.** Cell area over slot core area (core = die less the 442 um pad ring):
  quarter slot 23.8, half slot 9.2 (tall) or 8.2 (wide), full slot 3.2. A ratio
  above 1.0 cannot fit, and a routable design needs about 0.6 to 0.7 or less.
* **Timing.** `klt sta` on the whole netlist, all endpoints constrained: TT
  -203.9 ns, SS -420.6 ns, FF -110.1 ns setup slack at 40 ns; no hold
  violations. The worst path is the unrolled divider in
  `normalization_replay_engine`. There are no wires in this estimate, so a
  routed result would be slower.
* **Schedule.** 4 cycles per sample per pass, two passes and a 7,056-cycle
  control walk: 1,418,256 cycles per 4 s clip, or 8.04 per output sample. That
  is derived from the top's phase contract. Real time needs 0.355 MHz and a 1 s
  render needs 1.418 MHz; both are below the 2.2 MHz SS estimate. **This design
  does not need 25 MHz**; no clock is selected here.
* **Mapping check.** No output bit differed between any of the nine engine
  netlists and its RTL view over 3,000 cycles of random stimulus. **The
  stimulus is weak for three engines.** `noise_stream_dut` and
  `normalization_replay_engine` enter their sticky error state early: neither
  emits a sample, and the divider that sets the clock above never fires.
  `upsample_engine` loads 112 of its 1,764 column words. For those paths this
  record shows no equivalence. Neither the view nor any netlist has been run
  against the #79 sample-exact cases.
* **No chip-level top exists.** `one_shot_voice_top` has thousands of port bits,
  and a host supplies its coefficient words, noise and sequencing. A host
  interface is not in the area above.

### The three largest area reductions (estimates, not measured)

Each is arithmetic on the measured parts. Each is an upper bound, because the
control and multiplexers that sharing needs are not designed.

| Change | Estimated saving (mm^2) |
|---|---|
| Keep a two-word window per control column and re-run the control walk in step with each audio pass | 30.8 |
| Time-share one ADSR and one LFO/VCA engine over their 6 and 2 instances | 3.3 |
| Serialize the 20 modulation-matrix products through one multiplier | 1.9 |

Together they would leave about 5.1 mm^2: 0.39 of a full slot's core, but still
1.0 to 1.1 of a half slot and 2.9 of a quarter slot. A half slot needs further
serialization of the audio path. All three change the schedule or memory
structure, so each needs a decision record amending DR-0010 first.

```sh
python3 tools/synth_voice_map.py run      # about 30 min; 22 of them are the whole-voice STA
python3 -m unittest tests.test_synth_voice_map -v
```

A containerised `openroad` needs about 5 GB for the whole-voice STA.

## Audition sounds

`tools/render_fixed_audition.py` renders development sounds from the
**fixed-point model** (`fixed-voice-v1`, software) to 24-bit WAV. It refuses to
write a sound unless its parameters and all 32 traces hash to
`sim/reference/fixed-voice-golden-v1.json`, and it refuses indices 96 and above,
so the sealed holdout stays unrendered. The WAVs are not committed. They are not
RTL output or hardware playback, and make no claim about fidelity to TorchSynth.

| Sound (`render_batch_index`, slot) | Upstream name | Character | WAV SHA-256 |
|---|---|---|---|
| 41 (1, 9) | `synth1B1-0-41` | dark, about 54 Hz, long decay | `599622d4886d7ca52d71f8f6ac9d1e6d6c0ea5ad27c1f953daa8ca3e7d9f3c20` |
| 52 (1, 20) | `synth1B1-0-52` | broadband swell, about 2.8 s | `5fd2fb6cda0ff84f5380f0434410508de37de3a7dc675c8073ed94a0092f8454` |
| 63 (1, 31) | `synth1B1-0-63` | short low thud, about 0.7 s | `6bb2477da7b53a762991825d9f5182bbb5301d46d32faeff140c570d43590838` |
| 85 (2, 21) | `synth1B1-0-85` | bright, sustained, about 1.1 kHz | `41241a0c361825f66c4e6be8f3483322096f0e793b543291f4aa1855bce840ac` |

## First record in one paragraph (November 2026)

The whole-voice RTL that issue #79 proved bit-exact in simulation
(`tb/sv/one_shot_voice_top.sv`) **did not synthesize to gf180mcu cells**
through `klt synthesize` (Yosys 0.67 + ABC): the whole top was still in Yosys'
`opt` of the per-instance modules when `klt` killed Yosys at its fixed 300 s
bound. Of the 10 engine modules, 4 completed (`noise_stream_dut` and
`quarter_wave_lut` inside 300 s; `upsample_engine` in 1,802 s and
`normalization_replay_engine` in 1,052 s only after the harness raised the
Yosys bound to 2,700 s) and 6 did not (5 at 300 s; `mod_matrix_engine` also not
at 2,700 s). **All four completed modules miss timing at the 25 MHz evaluation
clock** (worst: `normalization_replay_engine`, -170 ns TT setup, i.e. a
~4.8 MHz clock; `upsample_engine`, -69 ns, ~9.1 MHz). So the honest answer to
"does this RTL, as written, synthesize and close timing on gf180mcu" is
**no: not for the whole voice, and no module that did complete closes at 25 MHz
(only `noise_stream_dut` passes at TT; it fails at the slow corner)**. The
first-order causes are structural (combinational restoring dividers, 96-bit
`/` `%` operators, and 5 x 1,764 x 24 bits of control-column storage that
becomes ~213 k flip-flops and a read mux) and are architecture facts for the
DR-0010 schedule work, not tool glitches. The record is
`asic/evidence/oneshot-synth-feasibility-v1.json`.

The capability graph is deliberately unchanged: the `synthesized` node
(`gf180-synthesis-qualification-v1`, "gf180mcu synthesis with committed
mapped-flow evidence") stays planned / BLOCKED / NOT RUN, because this record
establishes a *failure to synthesize the whole voice*, not mapped-flow
evidence for it, and no runnable qualification check is registered for it.

## What was run (and what was not)

| Step | Status |
|---|---|
| Derive the Yosys-readable synthesis view of the #79 RTL (`tools/synth_view.py`) | run; 4 rewrite classes, all hashed |
| `klt synthesize` per engine + whole voice, `gf180mcu_fd_sc_mcu7t5v0` / `tt_025C_5v00`, `gf180mcuD` (open_pdks `f6eeac7d`) | run on 11 targets: **4 completed, 7 did not** (the whole voice and 6 engines; see record). Two completed only with the Yosys bound raised to 2,700 s; `audio_mix_engine`, `adsr_engine`, `lfo_vca_engine`, `sine_vco_engine`, `square_saw_vco_engine` and the top were **not** retried above 300 s |
| `klt sta` (OpenSTA, `verilog` mode) at 3 corners with explicit clock/I-O delays | run for the 4 completed targets; **not run** for the 7 with no netlist (recorded `unverifiable`, never a pass) |
| Yosys front-end audit of the whole voice (`proc`, `check` hier + flat, coarse inventory) | run, completes in ~2 min |
| `verilator --lint-only -Wall` of the original RTL | run |
| `klt equiv` / `--verify-equivalence` | **not run**: sequential designs are out of `klt equiv`'s combinational scope |
| `klt synthesize --restructure-timing`, `--check --rerun` | **not run** |
| Gate-level simulation of the mapped netlist | **not run**; synthesis view is not itself simulated (see Limitations) |
| Floorplan / place / route / CTS / parasitics | **not run** (issue #83, not this one) |

## Named library, corner, constraints

* PDK `gf180mcuD`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (ciel
  store), library `gf180mcu_fd_sc_mcu7t5v0` (7-track, 5 V-class cells),
  synthesis corner `tt_025C_5v00`; liberty SHA-256 in the record. STA corners:
  `tt_025C_5v00`, `ss_125C_4v50` (setup-critical), `ff_n40C_5v50`
  (hold-critical).
* Clock `clk`, 40.0 ns (25 MHz, the DR-0010 schedule register's bound clock;
  DR-0010 selects no clock, so this is a declared evaluation point, not a
  selection). Input and output delays 8.0 ns (20 %) on every non-clock port.
* Reset: `rst` is an asynchronous active-high input constrained like any other
  input; recovery/removal are therefore timed; no reset synchronizer exists or
  is assumed.
* Generated clocks / enables: none exist. Phase enables are host-sequenced
  synchronous inputs; with no multicycle exception expressible in `klt sta`
  every path is timed single-cycle (pessimistic by construction; friction F5).
* Memory: no SRAM macro, no blackbox; ROMs and column memories are left to Yosys
  memory inference (flip-flops / logic). The record's `memory_mapping` and
  `ff_bits_pre_mapping` say what happened.
* Wire load: none (netlist-only STA, no placement or parasitics); every slack
  here is optimistic with respect to any routed result.

## Findings

Numbers are from the committed record; re-derive them with the commands below.

* **Completed modules** (TT synthesis, then STA at the 25 MHz / 40 ns clock;
  slack in ns, `klt sta` verdict from `timing_verdict`):

  | Module | Cells | Area (um^2) | Flops | ABC crit. path (ps) | Setup WNS TT / SS / FF | Min hold WNS | Verdict |
  |---|---|---|---|---|---|---|---|
  | `noise_stream_dut` | 1,489 | 31,565 | 168 | 19,789 | +12.60 / -5.38 / +20.40 | +0.48 | not_met (SS) |
  | `quarter_wave_lut` (one 4097 x 24 ROM + interpolator, purely combinational: in-to-out budget 24 ns) | 13,245 | 223,693 | 0 | 36,857 | -11.67 / -43.55 / +2.19 | +16.20 | not_met |
  | `normalization_replay_engine` (64-stage unrolled divider) | 11,050 | 258,393 | 290 | 208,476 | -170.29 / -358.32 / -88.99 | +0.48 | not_met |
  | `upsample_engine` (one of five columns; 1,764 x 24 memory) | 165,732 | 5,510,646 | 42,679 | 107,886 | -69.36 / -167.06 / -27.06 | +0.47 | not_met |

  The ROM is **not** mapped to a macro: Yosys lowered the 98,328-bit array to
  logic (`memory_mapping: lowered_to_logic`). The voice instantiates five such
  ROM copies (two `quarter_wave_lut` in `square_saw_vco_engine`, one inline in
  `sine_vco_engine`, one in each of the two `lfo_vca_engine`): arithmetic only,
  ~1.12 mm^2 as logic. One `upsample_engine` column memory became 42,336
  `dffq_1` plus 42,382 `mux2_1` (2.72 mm^2 of flip-flop area alone); five columns
  are ~27.6 mm^2 by multiplication of the measured instance (not a whole-design
  measurement, `derived_arithmetic_not_measured` in the record). Note klt's
  `memory_mapping` reports `none_detected` for that array because Yosys'
  front end had already replaced it with registers (friction F10).
  Multipliers in the completed modules were mapped by Yosys' default
  `alumacc` -> `$macc` -> `maccmap` adder trees (no Booth), per the retained
  Yosys log counts in the record.
* **Did not complete**: `adsr_engine`, `lfo_vca_engine`, `mod_matrix_engine`,
  `sine_vco_engine`, `square_saw_vco_engine`, `audio_mix_engine` and the whole
  top. All but the top were inside Yosys' generic `abc` step (pass 4.22;
  5.22 for `square_saw_vco_engine`; before the liberty mapping) when stopped
  (`mod_matrix_engine` after 2,700 s); the top
  had not left `opt` of the derived per-instance modules. No area, count or
  timing number exists for any of them, and none is estimated here.
* **Why (front-end audit, whole voice, pre-mapping)**: 93 `$mul` operators, 76
  of them 96 x 96 -> 96; two **96-bit `/` and `%` operators with a variable
  divisor** in `sine_vco_engine` (lines 168-169); 218,002 flip-flop bits of
  which 211,680 are the five `upsample_engine` control-column memories
  (5 x 1,764 x 24), replaced by registers by the front end; and
  restoring-division functions unrolled to 60-107 stages inside `adsr_engine`
  x6 (three dividers each), `lfo_vca_engine` x2, `normalization_replay_engine`
  and `square_saw_vco_engine`. The two completed divider modules show what that costs: ABC's own
  critical-path estimate for `normalization_replay_engine` is 208 ns and
  `klt sta` puts its TT fmax at 4.76 MHz. The 4-cycle audio group in
  `one_shot_voice_top.sv` clocks each engine once per cycle and so asks that
  path to fit one clock period. The schedule the RTL actually has is
  4 cycles/sample x 2 passes (1,418,256 cycles per clip, >= 0.355 MHz for 1x
  real time) -- but it has no achieved clock, so **the achieved sample
  schedule is "none": unmeasured, not met**.
* **Audits** (all in the record's `audit` block): no inferred latches
  (`proc`), no combinational loops, multiple drivers or undriven nets
  (`check`, hierarchical and flattened, 0 problems); Verilator `-Wall` reports
  51 `WIDTHEXPAND` and 15 `WIDTHTRUNC` (the same classes the repo's lint ratchet
  `tb/rtl-lint-baseline.json` already waives by count; none was fixed or newly
  judged here) and no latch/loop/`COMBDLY` class; the RTL has
  no `x` literals or `casex`; its simulation-only constructs (plusarg + 
  `$readmemh` ROM loads in three modules, the `+max_j` cap in
  `upsample_engine`, `$display`/`$finish`) cannot be synthesized as written
  and are handled by the synthesis view (below). One `SYNCASYNCNET` warning
  in the top is recorded, not resolved.
* **Constraint completeness**: `klt sta`'s `constraint_completeness` was
  `complete` (no unconstrained endpoints, no unclocked registers) for the four
  completed modules at all three corners. `tools/synthesize_oneshot.py`
  `timing_verdict` returns `met` only if every corner is `constrained` and
  `complete` with non-negative setup and hold slack; the whole voice has no
  netlist, so its verdict is `unverifiable`, never `met`.
  `tests/test_synth_feasibility_evidence.py` pins this, including mutation
  checks that a forged `met` or an unconstrained report is refused.

## The synthesis view (a derived source -- read this)

`klt synthesize` runs Yosys' native `read_verilog` without `-sv`, so the
packaged SystemVerilog RTL cannot be read as-is, and four constructs are
simulation-only or unelaboratable (details in `tools/synth_view.py`):

1. the constants package -> `` `define `` macros (same integer values);
2. `$value$plusargs` + `$readmemh` ROM loads -> a fixed `$readmemh` of the
   same hash-linked `.memh` payload the simulation loaded;
3. the `upsample_engine` `+max_j` cap -> the constant `0` (the full walk the
   committed top always uses);
4. the data-dependent division loop start `den_msb + 60` ->
   a constant start with an `if (i <= den_msb + 60)` guard, arithmetically
   identical but a **structural source edit**.

`tb/sv/*.sv` is untouched. The record hashes the original sources, the derived
view and the ROM payloads. **The derived view is not itself simulated**: the
bit-exact evidence of #79 covers `tb/sv`, not this view, so this record does
not claim the mapped design computes the same samples. Closing that gap
(re-running the #79 lane on the view, or a gate-level run) is follow-up work.

## Reproduce

```sh
python3 tools/synthesize_oneshot.py run                 # klt synthesize + klt sta, per target
python3 tools/synthesize_oneshot.py run --targets upsample_engine --timeouts upsample_engine=2700 --force
python3 tools/synthesize_oneshot.py record              # rewrites the evidence record
python3 -m unittest tests.test_synth_feasibility_evidence -v
```

`run` writes the derived view and per-target results under the ignored
`asic/build/`, plus the commit-safe generated Yosys scripts under
`asic/evidence/scripts/`. Each target's Yosys budget (`--timeout`, or its
`--timeouts` entry; 300 s by default) is written into that target's request as
klt's public top-level `yosys_timeout_s` field (friction F2) and is recorded per
target as `yosys_timeout_s`; a budget outside `0 < N <= 3600` is refused before
anything runs. This needs a `klt` that accepts the field (`0.9.2`, the CI pin).
The historical #82 record predates this change. Its three 2,700 s targets
(`mod_matrix_engine`, `upsample_engine`, `normalization_replay_engine`) were
run through the retired private-patch invocation their `command` fields name.
A later `noise_stream_dut` probe used the request field at 2,700 s. It produced
no new committed evidence and left the #82 record unchanged. Install nothing
on the host: the PDK, `klt`, `yosys`, `openroad` and `verilator` are the
worker's pinned tools.

## Files

* `asic/evidence/oneshot-synth-feasibility-v1.json` -- the record (hashes,
  tool versions, constraints, exact commands, per-target results, audits).
* `asic/evidence/scripts/` -- `klt`-generated Yosys scripts (commit-safe).
* `asic/klt-friction.md` -- generic `klt` friction, separated for upstream
  filing in `2AMLogic/klayout-tools` (F1-F14).
* `tools/synth_view.py`, `tools/synthesize_oneshot.py`,
  `tests/test_synth_feasibility_evidence.py`.
* `asic/evidence/oneshot-whole-voice-map-v1.json`, `tools/synth_voice_map.py`,
  `tests/test_synth_voice_map.py` -- the whole-voice map of 2027-01-02.
* `tools/render_fixed_audition.py` -- audition WAVs from the fixed-point model.

## Open follow-ups this record does not close

* A synthesizable (iterative or serialized) divider/arithmetic structure is a
  DR-0010 schedule decision, not something this issue may change.
* A larger or differently-scripted ABC budget (friction F2, F4) might yield
  mapped numbers for the remaining divider-bearing engines and the top (the
  two completed divider modules took 17-30 minutes each). Closed on
  2027-01-02 by the differently scripted map at the top of this file.
* Re-running the #79 simulation lane on the synthesis view, or a gate-level
  simulation, to tie the mapped logic to the sample-exact evidence.
* The ranked bottleneck table, the sample-identity gap analysis and the
  ordered cheaper-check list for these follow-ups are in
  [`whole-voice-feasibility-plan.md`](whole-voice-feasibility-plan.md)
  (plan only; it changes no RTL, record or clock).
* Sine-VCO `/` `%` and the control-column memories (flip-flops) are the first
  things a macro-vs-distributed memory decision (DR-0010 P2) must address.
