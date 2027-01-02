# Whole-voice synthesis feasibility: bottleneck attribution and check plan (issue #82)

**Label: synthesis feasibility, plan only.** This document changes no RTL,
spec, decision record, clock, schedule, evidence record or capability-graph
node. Nothing here is layout, signoff, silicon, hardware playback or sound
fidelity. It is built from four inputs only: the committed records
`asic/evidence/oneshot-synth-feasibility-v1.json` and
`asic/evidence/oneshot-synth-ltp-v1.json` (C4's unmapped per-engine depth
run, below), `asic/README.md` and a reading of `tb/sv/*.sv`. Figures quoted
from a record are pinned to it by `tests/test_synth_feasibility_evidence.py`
(see "Pinned figures" and "C4: unmapped per-engine path depth"). Anything
not measured is marked **inferred, not measured**.

**Update 2027-01-02.** The whole voice has since been mapped and timed with a
different script and no RTL change: see the update in [`README.md`](README.md)
and `asic/evidence/oneshot-whole-voice-map-v1.json`. The text below describes
the earlier records and is left as written. C5 and C6 are still not run.

## Status of every #82 acceptance criterion

The 2026-10-17 hold resolution keeps #82 open with its criteria unchanged.
This plan does not change any status below.

| #82 criterion | Status | Reason |
|---|---|---|
| Hashes and commands recorded | met by #376 (per-target and tool hashes in the record) | not touched here |
| Reports: hierarchy, memory, multiplier, unconstrained paths, slack, warnings, **achieved sample schedule** | **unmet** for the whole voice | no whole-voice netlist; `sample_schedule.achieved` is `null`; 4 of 10 engine modules have numbers |
| Latch / loop / width / X / unsupported-construct audit | met by #376 (pre-mapping front-end audit) | the derived view is not simulated (below) |
| Constraint completeness; no "timing met" with unconstrained logic | met for the 4 completed modules; **unmet** for the whole voice | whole-voice verdict is `unverifiable`, never `met` |
| Called synthesis feasibility, not layout/signoff/silicon | met | unchanged |
| Generic `klt` friction separated | met by #376 (`asic/klt-friction.md`) | appended to, not fixed here; the open F4/F5 halves are filed upstream as 2AMLogic/klayout-tools#6907 and #6908 |
| P5 (DR-0010 area/fit/PPA) | **unmet** | needs a mapped whole voice and #83 |

The 25 MHz (40 ns) point is a declared **evaluation point** taken from the
DR-0010 schedule register. DR-0010 selects no clock, and neither does this
plan.

## Bottleneck table

"File:lines" refer to `tb/sv` as committed. (`README.md` and the record quote
`sine_vco_engine.sv:168-169`; those are line numbers in the derived synthesis
view, where the package import is expanded. In `tb/sv` the same `/` and `%`
are at lines 175-176.) "Evidence" cites a record field, or says inferred.
"Owner" is the DR-0010 row (`spec/decision-records/0010-one-shot-rtl-microarchitecture.md`)
that would own a remedy; P1 (budget and clock) is included where the remedy is
a clock rather than a structure.

| # | Construct | File:lines | Evidence | Owner |
|---|---|---|---|---|
| B1 | 64-stage unrolled restoring divider (once per clip) | `normalization_replay_engine.sv:172-194` | measured: `normalization_replay_engine` TT setup -170.29 ns, ABC critical path 208,476 ps, 290 flops, 11,050 cells | P3 (schedule), P5 |
| B2 | 49-stage unrolled restoring divider, one per upsample column (x5) | `upsample_engine.sv:142-170`, instanced `one_shot_voice_top.sv:400` | measured on one instance with B3: TT -69.36 ns; the divider's share of that path is **inferred, not measured** | P3, P5 |
| B3 | 5 x (1,764 x 24-bit) control-column memories lowered to flip-flops plus a read mux | `upsample_engine.sv:97` | measured: one column is 42,679 flops / 165,732 cells / 5,510,646 um^2; five columns 27.55 mm^2 is arithmetic on that instance, not a measurement | P2 |
| B4 | Two 96-bit `/` and `%` with a variable divisor (K site) | `sine_vco_engine.sv:169-183` (operators 175-176) | front-end audit: 2 `$div`/`$mod` cells, matched by the C4 record (`$div` and `$mod`, each 96x31->96); `sine_vco_engine` did not finish at 300 s, so **no timing number exists** (cost inferred); C4 unmapped longest path 43 cell levels (see C4); ABC-bound friction F4 filed as 2AMLogic/klayout-tools#6907 | P3, P1 |
| B5 | 107-stage (ADSR) and 92-stage (LFO) unrolled restoring dividers, three per ADSR (x6 instances) and per LFO (x2 instances) | `adsr_engine.sv:126-159` (loop 145); `lfo_vca_engine.sv:156-189` (loop 175); instanced `one_shot_voice_top.sv:261,310` | both engines timed out at 300 s in `abc`; no timing number exists; C4 unmapped longest paths 32 (`adsr_engine`) and 396 (`lfo_vca_engine`) cell levels; that a divider dominates either path remains **inferred, not measured**; ABC-bound friction F4 filed as 2AMLogic/klayout-tools#6907 | P3, P5 |
| B6 | 64-stage restoring divider in the square/saw VCO | `square_saw_vco_engine.sv:143-166` | timed out at 300 s in `abc`; no timing number exists; C4 unmapped longest path 501 cell levels, the deepest of the five; any nanosecond figure stays **inferred, not measured**; ABC-bound friction F4 filed as 2AMLogic/klayout-tools#6907 | P3, P5 |
| B7 | 76 of 93 `$mul` are 96x96->96 | sites include `sine_vco_engine.sv:189`, `253-254`; per-site list not in the record | measured count in the front-end audit; per-site delay **inferred, not measured**; mapped as `alumacc`/`maccmap` adder trees with no Booth; `sine_vco_engine`'s C4 unmapped longest path is 43 cell levels, an upper bound that attributes no share to any multiplier; ABC-bound friction F4 filed as 2AMLogic/klayout-tools#6907 | P3, P5 |
| B8 | Five copies of the 4097 x 24 sine ROM mapped as logic | `quarter_wave_lut.sv:24`; copies in `square_saw_vco_engine.sv:221-222`, `sine_vco_engine.sv:119`, `lfo_vca_engine.sv:222` | measured: `quarter_wave_lut` 223,693 um^2, TT -11.67 ns on a purely combinational in-to-out path with a 24 ns budget (the 40 ns period less the 8 ns input and 8 ns output delays); `memory_mapping: lowered_to_logic` | P2 |
| B9 | Mod-matrix 5 x 4 history registers and 4-lane blend | `mod_matrix_engine.sv:85-110` | did not finish even at 2,700 s; C4 unmapped longest path 20 cell levels, the shallowest of the five; why only its `abc` run blew the bound stays **inferred, not measured**; ABC-bound friction F4 filed as 2AMLogic/klayout-tools#6907 | P3 |
| B10 | Single-cycle timing of every path (no multicycle exception in `klt sta`) | `one_shot_voice_top.sv` 4-cycle group | by construction pessimistic (friction F5, filed upstream as 2AMLogic/klayout-tools#6908); size of the pessimism **not measured** | P1, P3 |

Reading of the table: the measured failures (B1, B3, B8) are all structural,
not a tool glitch, and each is sized in nanoseconds or square millimetres. The
rows the 300 s bound hid (B4-B7, B9) now each carry an unmapped cell-level
depth from C4 (below), while their nanosecond attribution stays open. The
plan below treats them as hypotheses to test cheaply, not as findings.

What changes when the filed friction lands (state of 2026-11-20; both
upstream issues open): with request-level ABC control (friction F4,
2AMLogic/klayout-tools#6907), a bounded per-engine mapped netlist becomes
obtainable, so rows B4-B7 and B9 gain real attribution numbers — an
attribution, never a timing-met claim. With multicycle constraints (friction
F5's remaining half, 2AMLogic/klayout-tools#6908), B10's single-cycle
pessimism becomes measurable instead of declared. Both re-runs remain subject
to #82's authorization and are not part of this plan.

## Sample-identity gap

The #79 evidence is sample-exact on `tb/sv`. The synthesis view is a derived
source (`tools/synth_view.py`) and is **not** covered by that evidence, so a
mapped netlist could not be tied to the sample-exact result today. The four
rewrite classes, and whether each could change a sample:

| Rewrite class | Could it change a sample? | Argument | Cheapest falsifiable check |
|---|---|---|---|
| 1. Constants package -> `` `define `` macros | Not by value; **by width or sign it could** | Same integer values by construction, but a macro is untyped text where a `localparam` is not. `synth_view.py` also leaves constants outside the 32-bit range undefined (`C2_UNITS_PER_TURN`), so a future use fails loudly rather than silently truncating | Diff the expanded view against the package: assert every macro value equals the `localparam` value, and that the constants the view leaves undefined are named by none of the 12 derived sources (static, no simulator) -- `tests/test_synth_view_identity.py` `TestClass1MacroValuesMatchThePackage` |
| 2. `$value$plusargs`/`$readmemh` ROM load -> fixed `$readmemh` | Not if the file is the same bytes | The record hashes the payload (`rom_payload_sha256`); identity needs the simulation lane to have loaded the same hash | Assert the payload hash equals the one the #79 lane writes (`write_lut_memh` in `tb/run_voice.py:829-830`): static hash comparison, a regression lock against drift between the two call sites rather than two independent producers -- `tests/test_synth_view_identity.py` `TestClass2RomPayloadMatchesTheLaneProducer` |
| 3. `+max_j` plusarg -> constant 0 | No for the committed top | `max_j == 0` means the full walk (`upsample_engine.sv:178-179`); the cap term `max_j != 0 && ...` at line 256 is then constant false. The caveat: this is only identity with a #79 run that did not pass `+max_j` | Grep the #79 lane's invocations for `max_j`; none should set it (measured stronger: the lane names it nowhere, and the only producer under `tb/` is `tb/lane_modmatrix.py`'s mutation path) -- `tests/test_synth_view_identity.py` `TestClass3LaneNeverPassesMaxJ` |
| 4. Division loop start `den_msb + 60` -> constant start with an `if (i <= den_msb + 60)` guard | No, provided the constant start is at least `den_msb_max + 60` | Iterations above `den_msb + 60` are skipped by the guard, so the executed iteration set is identical. The constants are 91 (LFO, 32-bit denominator, `den_msb <= 31`) and 106 (ADSR, 47-bit denominator, `den_msb <= 46`) in `tools/synth_view.py:144,151`, matching the loop bound arithmetic | An exhaustive or randomized comparison of the two loop forms over the denominator range in a software model, plus the static bound `start >= den_msb_max + 60` and the replace-exactly-once guard already tested -- `tests/test_synth_view_identity.py` `TestClass4DivisionLoopGuardIsIdentity` |

Not one of the four classes, and **unchecked**: Yosys' native `read_verilog`
(without `-sv`) and `iverilog -g2012` can differ on signedness, `integer`
loop bounds and constant-expression widths. The rewrites above do not rule
that out, so the only complete tie is dynamic: run the #79 whole-voice lane
against the derived view. That lane hard-codes its sources
(`tb/run_voice.py:76-77`, `tb/sv`), so pointing it at `asic/build/src` needs a
source-directory override that does not exist. Adding one is a harness change
and is out of scope here.

## Cheaper falsifiable checks, ordered by cost

| # | Claim it would falsify | Command | Expected pass / fail signal | Resource |
|---|---|---|---|---|
| C0 | "A longer Yosys bound would change the whole-voice verdict" | none (reasoning from the record, below) | falsified if a completed top-level component met 25 MHz; none did | the committed record |
| C1 | Rewrite classes 1-2 are value-preserving | Python comparing the view's macro values to the package, and the payload hash to the lane's | pass: zero differences; fail: any differing value or hash | local CPU, seconds |
| C2 | Rewrite class 4 is identity | software model of both loop forms over `den_msb` in 0..46 | pass: equal quotients and remainders for all tested denominators | local CPU, seconds |
| C3 | The B-row ordering (which construct dominates the path) | `python3 tools/check_divider_depth.py` — arithmetic on the committed record; no run (default `--check` re-verifies the recorded block in "C3: divider-depth proportionality" below) | pass: B1 (64 stages) and B2 (49 stages) per-stage gate-delay rates agree within the tool's declared tolerance; fail: they do not — proportionality falsified, monotonic ordering still reported, dominance attribution left to C4 | the committed record; no run |
| C4 | The unmeasured rows B4-B7 cost what B1 suggests | `python3 tools/synth_feasibility_ltp.py --run` — per-engine Yosys `synth -run :fine -flatten` + `ltp -noff` + `stat` on the unmapped design (one process per engine, 600 s bound; `--check` re-verifies) | pass: a path-depth number appeared inside minutes for every engine that timed out — depths 20-501 cell levels in 0.6-204.2 s each (2026-11-18, section below); fail would have been a recorded timeout or empty `ltp`, not retried | one `yosys` process at a time, local, minutes; recorded in `asic/evidence/oneshot-synth-ltp-v1.json`; no PDK, no liberty, no abc, no timing claim |
| C5 | The derived view computes the same samples | the #79 lane against the view, after a source-directory override exists | pass: sample-exact on every case; fail: first mismatch localized by the lane | simulator CPU; **not run**; harness change plus a campaign, so needs its own issue |
| C6 | A restructured divider (iterative or serialized) would close 25 MHz | a DR-governed experiment on one engine (`normalization_replay_engine`, once per clip) | pass: TT setup slack >= 0 with `complete` constraints; fail: still negative | `klt synthesize` plus `klt sta` on one engine; needs a decision record first |

### C0: the longer-bound claim, reasoned from the record

* The 4 completed modules took 1.8 s to 1,802 s (`yosys_timeout_s` 300 or
  2,700). Completion changed what is *known*, not what is *true*: three of the
  four still fail setup timing at TT, and the fourth fails at the slow corner.
* `normalization_replay_engine` is a component of the top
  (`one_shot_voice_top.sv:555`). Its engine-level STA constrains ports with an 8 ns
  input and output delay, but the failing path is register to register inside
  the divider, so the same path exists in the top. A mapped top cannot be
  faster than that path unless flattening restructures the divider by roughly
  a factor of five, which is **inferred, not measured** and not what ABC
  usually does for a restoring-divider chain.
* Therefore, for the whole voice: the timing verdict at 25 MHz would remain
  `not_met` even if the top mapped. A longer bound could produce numbers for
  the unmeasured rows, which is C4's job at lower cost, but it cannot turn the
  completed-module verdicts around.
* `mod_matrix_engine` not finishing at 2,700 s shows time is not a monotone
  fix: more minutes did not produce a result for it.

### C3: divider-depth proportionality, arithmetic on the record

Recorded 2026-11-14 by `python3 tools/check_divider_depth.py` (stdlib-only).
This is **arithmetic on the committed record, not a new measurement**: no
`klt`, Yosys or OpenSTA run, and
`asic/evidence/oneshot-synth-feasibility-v1.json` is unchanged. The tool's
default `--check` mode re-derives every figure below from the record and
refuses drift against the fenced block at the end of this section. Stage
counts are the committed RTL loop bounds
(`normalization_replay_engine.sv:181` → 64,
`upsample_engine.sv:155` → 49); the two zero-stage modules have no restoring
divider and serve as controls, not missing data. All four timings share one
provenance (`source: abc_stime`, no wire-load model), so the per-stage figure
is a **gate-delay rate, not a post-route one**.

| module | stages | ABC critical path (ps) | TT setup slack (ns) | per-stage (ps/stage) |
|---|---|---|---|---|
| normalization_replay_engine (B1) | 64 | 208,475.97 | -170.29 | 3,257.44 |
| upsample_engine (B2) | 49 | 107,886.14 | -69.36 | 2,201.76 |
| quarter_wave_lut | 0 | 36,856.59 | -11.67 | n/a |
| noise_stream_dut | 0 | 19,789.36 | +12.60 | n/a |

Outcome, in three parts:

1. **Proportionality is falsified.** The two per-stage rates differ by 38.7%
   of their mean (ratio 1.4795), far outside the ±10% agreement band the tool
   declares; a two-point affine fit of path against stage count gives slope
   6,705.99 ps/stage with a non-physical −220,707.30 ps intercept, directly
   contradicted by the two zero-stage controls, whose paths are strictly
   positive (36,856.59 and 19,789.36 ps).
2. **Monotonic ordering is preserved.** The deeper divider carries the longer
   path (208,476 ps > 107,886 ps), and both divider modules sit far above
   both zero-stage controls.
3. **Dominance is neither confirmed nor refuted by the record.** The B2 row
   above states that the divider's share of the upsample path is **inferred,
   not measured** — the record does not establish that that path traverses
   the 49-stage divider at all (it may run through the B3 column-memory read
   mux), so a per-stage rate computed from it is conditional. C4 (scoped
   per-engine runs) is the check that could settle attribution.

The B1-over-B2 ordering therefore stands on the measured 208,476 ps vs
107,886 ps paths, not on a depth model.

```c3-divider-depth
# Recorded outcome of tools/check_divider_depth.py (check C3). The tool's
# default --check mode re-derives every figure below from
# asic/evidence/oneshot-synth-feasibility-v1.json and refuses drift.
# Derived-arithmetic figures, not record pins: the record numbers quoted
# above are pinned in "Pinned figures".
tolerance_relative = 0.10
normalization_replay_engine.stages = 64
normalization_replay_engine.critical_path_ps = 208475.97
normalization_replay_engine.tt_slack_ns = -170.29
normalization_replay_engine.ps_per_stage = 3257.44
upsample_engine.stages = 49
upsample_engine.critical_path_ps = 107886.14
upsample_engine.tt_slack_ns = -69.36
upsample_engine.ps_per_stage = 2201.76
quarter_wave_lut.stages = 0
quarter_wave_lut.critical_path_ps = 36856.59
quarter_wave_lut.tt_slack_ns = -11.67
noise_stream_dut.stages = 0
noise_stream_dut.critical_path_ps = 19789.36
noise_stream_dut.tt_slack_ns = 12.60
ratio_b1_over_b2 = 1.4795
relative_difference = 0.387
slope_ps_per_stage = 6705.99
intercept_ps = -220707.30
verdict = disagree
```

### C4: unmapped per-engine path depth

Recorded 2026-11-18 by `python3 tools/synth_feasibility_ltp.py --run`
(stdlib-only driver; one local `yosys` process per engine, sequential). This
is the check C4 asked for: a **cell-level count of the unmapped netlist**
(`synth -run :fine -flatten`, then `ltp -noff` and `stat`) over the derived
synthesis view — no PDK, no liberty, no `abc -D` or mapping, no
`klt synthesize`/`klt sta`, and **no timing, slack or area figure of any
kind**: a cell level is not a nanosecond. Each engine run was bounded by a
declared 600 s wall-clock timeout recorded with the result; a timeout would
have been recorded, not retried. The flow reads the view with plain
`read_verilog` — the same non-SV frontend whose `abc` stage timed out in the
committed record; the view exists precisely for that frontend. The tool's
default `--check` mode re-verifies the record against the tree (rebuilding
the view and comparing hashes) and against the fenced block below.

| engine (plan row) | status | wall (s) | unmapped longest path (cell levels) | ltp endpoints |
|---|---|---|---|---|
| sine_vco_engine (B4, B7) | ok | 0.6 | 43 | `fq_word [31]` → ff `op_sats [31]` |
| adsr_engine (B5) | ok | 5.5 | 32 | `sustain_entry [31]` → ff `env_word [23]` |
| lfo_vca_engine (B5) | ok | 156.3 | 396 | `rate_env [23]` → ff `post_word [23]` |
| square_saw_vco_engine (B6) | ok | 204.2 | 501 | `fq_word [31]` → ff `op_sats [31]` |
| mod_matrix_engine (B9) | ok | 1.1 | 20 | `col_adsr_1 [23]` → ff `op_sats [31]` |

Outcome, in four parts:

1. **C4 passes: the depth numbers exist, inside minutes.** All five engines
   that `abc` could not finish completed the unmapped flow in 0.6-204.2 s
   each, inside the declared 600 s bound; none timed out, so no negative
   result had to be recorded.
2. **`abc`'s difficulty ordering does not track unmapped depth.** Deepest is
   `square_saw_vco_engine` (501), then `lfo_vca_engine` (396),
   `sine_vco_engine` (43), `adsr_engine` (32), and shallowest
   `mod_matrix_engine` (20) — the one engine whose `abc` run alone blew even
   2,700 s. On this netlist, depth does not explain which engines `abc`
   choked on; the attribution the B-rows hid stays open at the nanosecond
   level.
3. **Depth vs. the ROM copies: suggestive, not established.** The deepest
   two are ROM-bearing, but so is `sine_vco_engine` (43, third of five):
   the record's `stat` counts show `$mem_v2` cells in
   `square_saw_vco_engine` (2), `lfo_vca_engine` (1) and
   `sine_vco_engine` (1). In this `-run :fine` flow the quarter-wave
   copies stay `$mem_v2` — not lowered to logic as B8's `abc` flow did —
   and `ltp` would count a traversed memory as a single level. The record
   pins endpoints and totals only, so which construct dominates each path
   stays **inferred, not measured**.
4. **No timing claim follows.** These are cell levels on a technology-blind
   netlist; they are not comparable with the committed record's ABC
   critical-path picoseconds (the new record's own comparability note says
   so), and no row above gains or loses a nanosecond number. DR-0010 P3/P5
   attribution still requires a mapped run (C6's territory, out of scope
   here).

```pinned-ltp-figures
# Recorded outcome of tools/synth_feasibility_ltp.py (check C4), pinned to
# asic/evidence/oneshot-synth-ltp-v1.json. The tool's --check mode and
# tests/test_synth_feasibility_evidence.py re-derive every line from the
# record and refuse drift. Depths are cell levels of the unmapped netlist,
# never a time; ltp endpoint strings are pinned exactly as recorded.
timeout_s_per_engine = 600
engines.sine_vco_engine.status = ok
engines.sine_vco_engine.wall_time_s = 0.6
engines.sine_vco_engine.ltp.depth_cells = 43
engines.sine_vco_engine.ltp.path_start = \fq_word [31]
engines.sine_vco_engine.ltp.path_end = ff \op_sats [31] (via $auto$ff.cc:337:slice$358)
engines.adsr_engine.status = ok
engines.adsr_engine.wall_time_s = 5.5
engines.adsr_engine.ltp.depth_cells = 32
engines.adsr_engine.ltp.path_start = \sustain_entry [31]
engines.adsr_engine.ltp.path_end = ff \env_word [23] (via $auto$ff.cc:337:slice$20130)
engines.lfo_vca_engine.status = ok
engines.lfo_vca_engine.wall_time_s = 156.3
engines.lfo_vca_engine.ltp.depth_cells = 396
engines.lfo_vca_engine.ltp.path_start = \rate_env [23]
engines.lfo_vca_engine.ltp.path_end = ff \post_word [23] (via $auto$ff.cc:337:slice$3608)
engines.square_saw_vco_engine.status = ok
engines.square_saw_vco_engine.wall_time_s = 204.2
engines.square_saw_vco_engine.ltp.depth_cells = 501
engines.square_saw_vco_engine.ltp.path_start = \fq_word [31]
engines.square_saw_vco_engine.ltp.path_end = ff \op_sats [31] (via $auto$ff.cc:337:slice$1363)
engines.mod_matrix_engine.status = ok
engines.mod_matrix_engine.wall_time_s = 1.1
engines.mod_matrix_engine.ltp.depth_cells = 20
engines.mod_matrix_engine.ltp.path_start = \col_adsr_1 [23]
engines.mod_matrix_engine.ltp.path_end = ff \op_sats [31] (via $auto$ff.cc:337:slice$2629)
```

## Decision records that must change before any structural edit

No such change is made here. Before any of these edits, a decision record (or
an amendment to DR-0010) has to exist and be accepted:

* **P3 (time-multiplexing schedule)**: any serialized or iterative divider
  (B1, B2, B4-B6) or any change to the 4-cycle group in
  `one_shot_voice_top.sv`. The DR-0010 serialized candidate (145 counted
  cycles per sample) is declared as a candidate and is not implemented by this
  RTL.
* **P2 (memory architecture)**: any change to the control-column memories
  (B3) or the ROM copies (B8), including a macro-versus-distributed choice or a
  shared ROM.
* **P1 (budget and clock)**: any selection of a clock other than the 25 MHz
  evaluation point.
* **P5 (area/fit/PPA)** stays *pending measurement*. It closes only on a
  committed mapped whole-voice record plus the #83 flow, not on an estimate.
* Arithmetic, normalization or parameter-order changes need the existing
  DR-0008 and DR-0003 change paths (`CLAUDE.md`: `spec/` owns behavior).

## Out of scope for this plan

No new `klt synthesize` or `klt sta` run, no larger timeout, no lower or new
clock, no simulation campaign, Monte Carlo, spending or AWS box use, no
change to the `synthesized` capability node or to the committed feasibility
record (`asic/evidence/oneshot-synth-feasibility-v1.json`), and no closure
or split of #82. Floorplan, place and route stay with #83. C4's plain-yosys
unmapped depth run (below) is none of those.

## Pinned figures

Each line below is `record.path = value`. The test resolves the dotted path in
the committed record and refuses any drift. Add a line here when the prose
above quotes a new record number.

```pinned-figures
targets.normalization_replay_engine.sta.corners.tt_025C_5v00.worst_slack_ns = -170.29
targets.upsample_engine.sta.corners.tt_025C_5v00.worst_slack_ns = -69.36
targets.quarter_wave_lut.sta.corners.tt_025C_5v00.worst_slack_ns = -11.67
targets.noise_stream_dut.sta.corners.tt_025C_5v00.worst_slack_ns = 12.60
targets.noise_stream_dut.sta.corners.ss_125C_4v50.worst_slack_ns = -5.38
targets.normalization_replay_engine.synthesize.summary.timing.critical_path_ps = 208475.97
targets.upsample_engine.synthesize.summary.timing.critical_path_ps = 107886.14
targets.quarter_wave_lut.synthesize.summary.timing.critical_path_ps = 36856.59
targets.noise_stream_dut.synthesize.summary.timing.critical_path_ps = 19789.36
targets.normalization_replay_engine.synthesize.hierarchy.0.cells = 11050
targets.upsample_engine.synthesize.hierarchy.0.cells = 165732
targets.upsample_engine.synthesize.hierarchy.0.area_um2 = 5510646
targets.quarter_wave_lut.synthesize.hierarchy.0.area_um2 = 223693
targets.mod_matrix_engine.synthesize.yosys_timeout_s = 2700
targets.sine_vco_engine.synthesize.yosys_timeout_s = 300
overall.whole_voice_synthesis = timeout
overall.whole_voice_timing_verdict = unverifiable
sample_schedule.achieved = None
sample_schedule.cycles_per_clip = 1418256
sample_schedule.dr0010_serialized_candidate.counted_cycles_per_sample = 145
audit.yosys_frontend_whole_voice.multiplier_operator_cells = 93
audit.yosys_frontend_whole_voice.multiplier_widths_a_x_b_to_y.96x96->96 = 76
audit.yosys_frontend_whole_voice.div_mod_operator_cells = 2
audit.yosys_frontend_whole_voice.ff_bits_pre_mapping = 218002
derived_arithmetic_not_measured.five_upsample_column_instances.flip_flop_cells = 213395
```

Not pinned (they are plan-side readings, not record numbers): line ranges
into `tb/sv`, stage counts (49, 64, 92, 107), instance counts, and the
cycle-budget remark in B8. The C3 block above repeats the two divider stage
counts as tool constants, not record pins. The test pins the files they cite
by hash through the record's `rtl_sha256` check, so an RTL edit already
forces a refresh of the record and this plan.
