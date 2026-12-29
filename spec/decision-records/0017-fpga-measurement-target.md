# DR-0017: FPGA feasibility-measurement target, toolchain and wrapper boundary

- Status: Proposed
- Date: 2026-10-14
- Decision owners: 2AM Logic
- Issue: #80 (Epic #2, parent plan #58). Consumed by #81 (board control/audio
  path) and #374 (post-synthesis/post-route sentinel simulation, clean-checkout
  rebuild).
- Scope: which device, board, toolchain and wrapper boundary the Phase-3 FPGA
  measurement uses. This record changes **no** target semantics, arithmetic
  profile, noise policy, normalization, parameter order or clip timing
  (DR-0001, DR-0002, DR-0003, DR-0008 and DR-0010 are unchanged). It makes no
  gf180mcu, hardware-playback or sound-fidelity claim.

Ratification follows the project convention (DR-0006): reviewed merge
ratifies this record. Until then it is Proposed.

## Context

`docs/REUSE-AUDIT.md` (rows P09/Y06) and DR-0005 require the board to be
selected, with traced pin provenance, before any wrapper is written. No
record names one, and `tb/sv/one_shot_voice_top.sv` (the verified whole-voice
top, #79) is a verification top with thousands of port bits that cannot be
pinned out. #80 asks for resource, timing and cycle evidence on one supported
device without optimizing and without weakening the profile.

## Decisions

### D1. Device, board and toolchain

| Item | Choice |
| --- | --- |
| Device | Lattice ECP5 `LFE5U-85F`, package `CABGA381`, speed grade 6 (nextpnr `--85k --package CABGA381 --speed 6`) |
| Board | **Board not required for this stage.** ULX3S (85F, CABGA381) is the reference board for the device choice, because both sibling repos already target ECP5 boards (REUSE-AUDIT P09/Y06). No board is claimed to be on hand and none is programmed. |
| Flow | Yosys `synth_ecp5`, nextpnr-ecp5, Project Trellis `ecppack` (open flow, no vendor licence) |
| Front end | `read_slang` (yosys-slang, built into the YoWASP Yosys build). Yosys' native `read_verilog -sv` rejects the package (`localparam int`) and `sv2v` is not available on dispatch workers. |
| Pinned versions | `yowasp-yosys==0.70.0.0.post1259` (Yosys 0.70), `yowasp-nextpnr-ecp5==0.11.1.0.post826`, plus their pinned dependencies in `fpga/requirements.txt` |
| Provisioning | A throwaway venv at `fpga/build/venv` created by `fpga/build.sh` from `fpga/requirements.txt` (git-ignored). Nothing is installed on the host. The host's `yosys` 0.67 is not used for results. |
| Clock | One 25 MHz constraint (`--freq 25`, the lowest DR-0010 candidate and the ULX3S oscillator rate), plus an achieved-Fmax figure from nextpnr **if placement completes**. No Fmax is claimed when nextpnr does not finish (D4). 50 and 100 MHz are reported as achieved/not achieved, not re-run. |
| Pins | **None assigned.** I/O is left to nextpnr' automatic placement; no `.lpf` file is committed. Reusing sibling constraints is rejected by REUSE-AUDIT (P09/Y06). Pin assignment, with traced board-schematic provenance, is #81's first deliverable. |

### D2. Wrapper boundary (#80 vs #81)

`fpga/rtl/fpga_oneshot_top.sv` is a **measurement shim**, not a product
control path:

- it instantiates the unmodified `one_shot_voice_top` and drives its exact
  phase contract (control walk, two audio passes, noise priming, `in_done`,
  `mix_done`) from an internal sequencer;
- the static words (2,956 bits) arrive over a serial `cfg_in` chain and the
  per-tick/per-sample host streams (declared shadow words, noise bytes) come
  from a free-running pseudo-random register, because constant inputs would
  let synthesis fold away the arithmetic being measured;
- audio output is folded into a CRC and one parity pin so the sample path is
  not pruned;
- the declared host-replayed shadow tables (DR-0010 amendment 2026-09-22),
  the 4 B/sample noise stream and the host protocol receiver are **not**
  included, so their storage and transport cost is outside every number this
  stage reports;
- the stimulus is **not** the golden vector. The shim carries no numeric
  correctness claim; the exact-sentinel simulation of the synthesized netlist
  is #374.

The physical control path, audio capture and board pins remain #81. If #81
builds a different top, it must instantiate the same `one_shot_voice_top`
unmodified and may not edit the staged sources.

### D3. Source staging (synthesis-only transforms)

`tb/sv` is read-only. `fpga/scripts/prepare_sources.py` copies the reachable
sources into `fpga/build/src` and applies exactly five asserted edits:

1. `sine_vco_engine.sv`, `quarter_wave_lut.sv`: the `+lut=` plusarg `initial`
   block becomes `$readmemh("quarter_wave_audio.memh", rom)`.
2. `lfo_vca_engine.sv`: the `+ctl_lut=`/`+lut=` block becomes
   `$readmemh("quarter_wave_control.memh", rom)`.
3. `upsample_engine.sv`: the `+max_j=` block becomes `max_j = 0`, the
   plusarg's own default (full walk).
4. `adsr_engine.sv`: the restoring-divide loop header
   `for (i = den_msb + 60; i >= 0; ...)` becomes a constant-bound loop
   `for (i = 106; i >= 0; ...) if (i <= den_msb + 60)`. By construction it
   is intended to execute the same iterations in the same order (the guard
   reproduces the old start index; 106 is the maximum of `den_msb + 60`), so
   the arithmetic should be unchanged. What is actually verified is a
   bounded simulation check, not a formal proof:
   `fpga/scripts/check_adsr_div_equiv.py` extracts `div_half_even` from
   `tb/sv/adsr_engine.sv`, applies the same replacement, and compares the
   original and rewritten functions under Icarus on directed edges plus
   fixed-seed random vectors (100,290 vectors, 0 mismatches at the default
   size; a deliberately wrong bound of 105 is caught). **Equivalence of the
   synthesized netlist is still not established: #374 attempted the
   exact-sentinel simulation of the `one_shot_voice_top` synth netlist and
   was refused — the pinned open flow ships no behavioral simulation model
   for `MULT18X18D` (see `fpga/reports/post-synth-sim.json`), so the
   bounded check above is so far the only evidence for this rewrite.** Not
   attempted, so not ruled out: `-nodsp` resynthesis, a `MULT18X18D` model
   scoped to the emitted configuration, and a post-synthesis equivalence
   check confined to the `div_half_even` cone. The
   rewrite was needed because the data-dependent start index could not
   be unrolled by the front end (it exhausted the 4 GiB WebAssembly memory
   before elaboration finished).

Both ROM images are regenerated by `fpga/scripts/gen_luts.py` with the same
accepted-register gate and table construction as `tb/run_voice.py`. Any
change to these rules is a change to this record.

### D4. What the results may claim

Resource, timing and cycle numbers are for **this device, this front end,
this tool version and this stimulus-driven shim**. A number is reported only if
the command that produced it ran. If the design does not fit or does not meet
timing, the bottleneck hierarchy is published and the profile is not
weakened. No pass/fail resource ceiling is imposed ("resource-generous" means
report utilisation without optimizing).

## Consequences

- #81 inherits the device and must still pick and trace a board and pins.
- **#374 outcome (2026-11-23).** The exact-sentinel simulation of the
  `one_shot_voice_top` post-synthesis netlist was attempted and **refused
  with a measured reason**: the pinned yowasp-yosys 0.70 simulation
  library has behavioral models for every primitive the netlist uses
  except `MULT18X18D` (378 instances), which exists only as a blackbox
  declaration; Icarus parsed all 556 MB of gate-level Verilog in 14.8 s /
  3.0 GB and failed elaboration naming exactly that module, and Verilator
  failed independently (82.5 s / 9.2 GB). No post-route netlist exists
  (#80 did not fit), so no post-route claim is made either. The committed
  record is `fpga/reports/post-synth-sim.json`; the sentinel stimulus
  (`normalization:below`) was prepared and hashed. The design was not
  modified to make simulation fit. At collection time the reporter observed
  detached HEAD `6a2825c403c97abe98011b35b429b02fc29d4519` and one
  untracked entry, `fpga/reports/post-synth-sim.json`, outside the excluded
  `fpga/build/`. The historical run has no pre-build record establishing
  checkout cleanliness or fresh build outputs. The rebuild matched the #80 report committed at `db787c6` on
  synthesis counts, packed utilization, place-and-route outcome, cycle
  schedule, RTL cycle-check output and shim netlist SHA-256. The regenerated
  report binds the inputs across the DR-0013 to DR-0017 rebind. Its
  `issue_80_comparison` section names the baseline and lists the fields
  checked by `fpga/scripts/rebuild_compare.py --check`; it does not assert a
  clean start.
- **Clean-start repeat (2026-12-27).** `fpga/reports/clean-start-rebuild.json`
  records detached HEAD `a7a53d1bb92e95696612460f6a4000752a7ba721`, empty
  Git status and the absence of `fpga/build/` before the first command.
  All 18 compared #80 fields matched on this repeat, including the nine
  standalone engine measurements, shim netlist SHA-256, packed utilization,
  nextpnr exit 1 and RTL cycle check. This establishes the clean-start
  criterion for the shim. D3.4 remains open.
- A different device or toolchain pin requires amending this record.
- **Renumbering note.** This record was written as DR-0013 while #375 was open;
  `0013-versioned-historical-source-binding.md` landed on `main` first, so it
  was renumbered to DR-0017 on rebase. #80's committed evidence kept the
  `DR-0013` spelling so its hash bindings stayed valid; #374 completed the
  rebind (`fpga/build.sh`, `fpga/requirements.txt` and
  `fpga/rtl/fpga_oneshot_top.sv` now read `DR-0017`), and the
  rebuild regenerated `fpga/reports/fpga-build-report.json`'s
  bindings in the same change — exactly the rebind path this note reserved
  for #374. The synthesized netlist is byte-identical across the rebind.
