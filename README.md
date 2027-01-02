# gf180-torchsynth

A hardware canary for the default
[TorchSynth Voice](https://github.com/torchsynth/torchsynth), targeting the
GlobalFoundries **gf180mcu** open PDK. The first product profile is a sound
explorer: generate a deterministic four-second sound, audition it, repeat it,
save its identity, and explore variations while locking selected parameters.

The target is pinned to TorchSynth commit
`2b0964d4c6c3d472a2a0d54d91b408caaeffca6d`. `Voice` is two audio
oscillators plus noise, six ADSRs, two LFOs, a 4-by-5 modulation matrix, VCAs,
and a mixer. There is no ladder filter in the target graph.

<!-- CAPABILITIES:BEGIN -->
## Evidence-derived capability status

Generated from [canonical node declarations](spec/capabilities-v1.json) and validated evidence. [Full claims, reasons and exclusions](docs/CAPABILITIES.md) · [machine-readable status](docs/capabilities.json) · [case/property scorecard](docs/SCORECARD.md).

| READY | BLOCKED | NOT RUN | PASS | FAIL | NO VERDICT | STALE |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 16 | 1 | 0 | 0 | 0 | 0 |

These are claim counts, not a completion percentage or a quality score. READY is unrun, not PASS. BLOCKED retains its local evidence state in the full report. An unattached planned node is allowed by the health check, but establishes no capability. Existing implementations, bounded measurements, closed issues and Loom labels do not stamp PASS; an accepted, current qualification record must cover the exact claim.

```mermaid
graph TD
  n0["apparatus: NOT RUN"]
  n1["contract: READY"]
  n2["parameters: BLOCKED"]
  n3["runtime: BLOCKED"]
  n4["reference: BLOCKED"]
  n5["traces: BLOCKED"]
  n6["float-modules: BLOCKED"]
  n7["rubric: BLOCKED"]
  n8["scalar: BLOCKED"]
  n9["fixed-model: BLOCKED"]
  n10["auditory: BLOCKED"]
  n11["distribution: BLOCKED"]
  n12["rtl-modules: BLOCKED"]
  n13["rtl-clip: BLOCKED"]
  n14["fpga: BLOCKED"]
  n15["synthesized: BLOCKED"]
  n16["routed: BLOCKED"]
  n17["silicon: BLOCKED"]
  n1 --> n2
  n1 --> n3
  n2 --> n4
  n3 --> n4
  n2 --> n5
  n4 --> n5
  n0 --> n6
  n5 --> n6
  n0 --> n7
  n6 --> n7
  n4 --> n8
  n6 --> n9
  n7 --> n9
  n8 --> n9
  n0 --> n10
  n9 --> n10
  n0 --> n11
  n9 --> n11
  n9 --> n12
  n12 --> n13
  n13 --> n14
  n13 --> n15
  n15 --> n16
  n16 --> n17
  n13 --> n17
```

Only a node's stated scope is covered by its PASS: implementation identity, auditory/distribution evidence, FPGA, synthesis, routing and silicon are separate claims. The compiler does not run measurements, unseal holdout data, or infer hardware playback.

Regenerate all three views with `python3 tools/compile_capabilities.py`; `--check` checks agreement without writing, and `--strict` additionally rejects unhealthy declared evidence. See [refresh and evidence policy](docs/CAPABILITY-WORKFLOW.md).
<!-- CAPABILITIES:END -->

## Why the first profile is a clip renderer

Stock Voice is whole-clip DSP. Its envelopes know note duration in advance,
its 441 Hz control signals are interpolated across the complete 44.1 kHz
buffer with aligned endpoints, and its mixer may normalize every earlier
sample using a peak found later in the clip. A causal keyboard instrument
would therefore be a new behavior profile, not a transparent API change.

The planned exact-profile hardware boundary keeps nebula sampling and patch
management on the host initially. The core accepts one resolved 78-parameter
patch and a reproducible noise stream, renders the fixed 176,400-sample clip,
and uses deterministic replay for a second normalization/output pass. This
avoids pretending that a four-second future peak is available in real time.

## Repository layout

```text
spec/       target contract, decision records, upstream and corpus manifests
src/        sound identity and pinned TorchSynth reference adapter
tests/      PDK-free contract and identity tests
tools/      contract checker and reference-render entry point
rtl/        pointer README only; per-stage RTL lives in tb/sv/ (no top-level RTL tree yet)
tb/         model-to-RTL verification: RTL and testbenches in tb/sv/, runners tb/run_*.py
manifests/  T1 signoff manifest graded by `klt signoff --manifest`
evidence/   klt-attested T1 item 9 and 10 inventories and envelopes
asic/       gf180mcu synthesis-feasibility record and klt friction (issue #82; no layout/signoff)
fpga/       reserved for an optional demonstration target
sim/        append-only evidence records once evidence exists
```

## Quick start

The metadata and contract tests require only Python:

```bash
python3 -m unittest discover -s tests -v
python3 tools/check_contract.py
```

Rendering additionally needs the pinned TorchSynth checkout and its optional
dependencies:

```bash
uv sync --extra reference
uv run gf180-torchsynth inspect 39942
uv run gf180-torchsynth render 39942 \
  --torchsynth-root /path/to/torchsynth \
  --out out/sound-39942
```

Index `39942` is the batch-size-independent identity of the quickstart example
`Voice(...)(312)[0][6]`: `312 * 128 + 6`. The adapter renders with the minimum
reproducible batch size of 32 but produces the same indexed sound.

That batch of 32 is only the canonical Python parameter/noise-selection path.
The hardware core is a one-sound engine: it receives one resolved named patch
and one selected noise stream, then renders one clip. The scalar execution
boundary and small PyTorch batch-shape numeric drift are tracked in
[issue #88](https://github.com/2AMLogic/gf180-torchsynth/issues/88).

The dependency uses a commit-addressed source archive rather than a Git clone.
This is intentional: a normal checkout currently fails when Git LFS requests a
missing documentation image. Runtime Voice files are still verified against
the independent SHA-256 manifest before a render begins.

## T1 spec table

**Ratified 2026-11-04.** The normative block spec is
[`spec/T1-SPEC.md`](spec/T1-SPEC.md); this is a summary, and the spec wins on
any difference. The operator approved and merged
[PR #419](https://github.com/2AMLogic/gf180-torchsynth/pull/419) — the
ratification carried by
[DR-0016](spec/decision-records/0016-ratify-t1-spec.md), with the re-run
EE-key and market-key reviews recorded at `c0998d4f2493` — on 2026-11-04, so
verdicts graded against the table are no longer provisional. The rows are
claims the block will make, not results: none is a synthesis, layout, signoff,
playback or sound-fidelity claim. The spec is bound by content hash into the
T1 item 6 `not_applicable` record: any later edit to `spec/T1-SPEC.md`
requires refreshing its content hash in
[`manifests/gf180-torchsynth.signoff.json`](manifests/gf180-torchsynth.signoff.json)
and regenerating the committed signoff report.

| id | metric | bound | status |
| --- | --- | --- | --- |
| F1 | Sample-exact RTL output vs the frozen fixed-point model | 0 differing samples over the declared vector set | recorded for the `full` profile; `klt functional-verification` mapping pending |
| F2 | Mutation sensitivity of the F1 harness | 13 of 13 all-RTL mutations detected | recorded in the whole-voice `full` record |
| C1 | Clip-render bound: cycles per sample | pending (clock not selected; DR-0010 P1) | pending #82/#83 |
| T1 | Whole-voice setup and hold slack | pending (no whole-voice netlist) | pending #82; verdict is `unverifiable` |
| A1 | Mapped standard-cell area of the whole voice | pending (no whole-voice netlist) | pending #82 |
| PW1 | Power of the whole voice | pending (no power number) | pending #83 |

## Reproducing the results

Each command below is a runner that exists in this tree. Listing a command
here does not mean it was run or passed; the record named beside it, not this
README, is the evidence. Detail lives in [`tb/README.md`](tb/README.md) and
[`asic/README.md`](asic/README.md).

| Result | Command | Record |
| --- | --- | --- |
| Contract and identity | `python3 -m unittest discover -s tests -v`; `python3 tools/check_contract.py` | none (checks only) |
| Capability views | `python3 tools/compile_capabilities.py --check` | `docs/capabilities.json` |
| Generated RTL constants | `python3 tools/generate_rtl_constants.py --check` | none (checks only) |
| Harness self-check, anchor (F1 apparatus) | `python3 tb/run_tb.py selftest`; `python3 tb/run_tb.py anchor` | none (checks only) |
| Per-stage RTL vs model | `python3 tb/run_tb.py <lane>` (lanes listed in `tb/run_tb.py`) | `tb/README.md` |
| Tail chain, F1 | `python3 tb/run_oneshot.py --profile regression\|full` | `sim/evidence/oneshot-tail-chain-full-v1.json` |
| Whole voice, F1 and F2 | `python3 tb/run_voice.py --profile regression\|directed\|full` | `sim/evidence/oneshot-whole-voice-full-v1.json` |
| Recorded evidence integrity | `python3 tools/verify_oneshot_evidence.py` | the two `sim/evidence` records above |
| Synthesis feasibility (partial, no whole-voice netlist) | `python3 tools/synthesize_oneshot.py run`, then `record` | `asic/evidence/oneshot-synth-feasibility-v1.json` |
| Whole-voice map: area, pre-layout STA (41.2 mm², fits no slot) | `python3 tools/synth_voice_map.py run` | `asic/evidence/oneshot-whole-voice-map-v1.json` |
| C1, T1, A1, PW1 | not yet run; no qualified whole-voice netlist or power report exists | pending #82/#83 |
| T1 item 10 attestation | `uvx --from "klayout-tools==0.9.2" klt signoff --attest 10 --inventory evidence/item10-inventory.json --check evidence/item10-attestation.json` | `evidence/item10-attestation.json` |

Simulation needs Icarus Verilog; the synthesis flow needs the worker's pinned
PDK tools. Without them the corresponding command cannot run, and its result
is unverified rather than passed.

## Project sequencing

The next gates are deliberately sound-first:

1. Render and audit the preregistered corpus; prove repeat and recall.
2. Build a transparent float decomposition with intermediate traces.
3. Measure fixed-point approximations and ratify widths/error limits.
4. Implement one-shot RTL and compare it exactly with the fixed model.
5. Measure FPGA/gf180 fit before selecting performance controls or shrinking.

See [the roadmap](docs/ROADMAP.md),
[piecewise bring-up and evidence architecture](docs/BRINGUP-AND-EVIDENCE.md),
and [the contract](spec/VOICE-CONTRACT.md).

## Executable backlog

The work is decomposed in Loom as two linked epics with blocked phase trackers
and small leaf issues. Each leaf names its deliverable, acceptance tests,
evidence, non-goals, and machine-readable dependencies:

- [Reference, measurement, and fixed numeric contract](https://github.com/2AMLogic/gf180-torchsynth/issues/1)
- [RTL, feasibility, and sound-explorer instrument](https://github.com/2AMLogic/gf180-torchsynth/issues/2)

The Loom issue DAG schedules work. The [capability DAG](docs/CAPABILITIES.md)
derives claim states from validated evidence, and the generated
[scorecard](docs/SCORECARD.md) reports case/trace/property coverage. The views
are not measurements: explicit unrun claims and sealed holdout remain so.

The immediate parallel frontier is recorded in the first epic. Leaf issues use
`loom:architect` until reviewed/approved; broad phase trackers remain
`loom:blocked` so they cannot be mistaken for builder-sized work.

## License

Apache License 2.0. TorchSynth remains under its own Apache-2.0 license; the
upstream source is referenced and validated, not copied into this repository.
