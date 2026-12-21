# Roadmap and dependency map

A hardware canary for the default TorchSynth Voice on gf180mcu, whose first product profile is a one-shot sound explorer: generate a deterministic four-second clip, audition it, repeat it, save its identity and vary it ([README](../README.md)). The work is to qualify the pinned reference, freeze a fixed-point contract, prove one-shot RTL sample-exact against that contract, then measure FPGA and gf180mcu feasibility and climb the T1 evidence checklist ([#386](https://github.com/2AMLogic/gf180-torchsynth/issues/386)). Verification is the product: a claim exists only where a committed evidence record establishes it.

Status as of 2026-12-21, `main` @ `18c471c`.

This document explains the gates and says what can move. It is not a claim source and not a second graph: claim status comes only from [`spec/capabilities-v1.json`](../spec/capabilities-v1.json) through the [generated capability DAG](CAPABILITIES.md) and the [scorecard](SCORECARD.md) (see [refresh policy](CAPABILITY-WORKFLOW.md) and [bring-up and evidence architecture](BRINGUP-AND-EVIDENCE.md)). Scheduling lives in [Epic #1](https://github.com/2AMLogic/gf180-torchsynth/issues/1), [Epic #2](https://github.com/2AMLogic/gf180-torchsynth/issues/2) and the T1 tracker [#386](https://github.com/2AMLogic/gf180-torchsynth/issues/386). Issue closure and labels establish no qualification.

*Changed 2026-12-21:* refreshed from the tree and tracker after 38 days. The 2026-11-13 Now list has all landed (#465, #466, #467, #468, #461, the FPGA record #80) and is removed; the FPGA, T1 and blocked sections are rewritten; the design order and milestone exits are unchanged.

## Where it stands

- **Capability graph:** 1 READY (`contract`), 1 NOT RUN (`apparatus`), 16 BLOCKED, 0 PASS ([`docs/capabilities.json`](capabilities.json)). Unchanged since November: most nodes have only a planned, unregistered check, so the work recorded below has not been turned into graph evidence.
- **Milestones 0 to 3 (contract, corpus, float model, fixed model):** DR-0001 to DR-0006, DR-0008, DR-0010, DR-0011, DR-0013, DR-0014 and DR-0016 are Accepted; DR-0007 is a scoped diagnostic decision; DR-0009, DR-0012, DR-0015 and DR-0017 still read Proposed ([`spec/decision-records/`](../spec/decision-records/)). The development-corpus audit phase closed (#4), with two host-gated gaps split to #610. The 32-case holdout is sealed and unread (#55).
- **Milestone 4, RTL:** the whole-voice one-shot RTL in `tb/sv/` is recorded sample-exact against the fixed model for all 31 `full`-profile cases, with 13 of 13 all-RTL mutations detected (`sim/evidence/oneshot-whole-voice-full-v1.json`, T1 spec rows F1 and F2). Since November the per-stage lanes have been split out of `tb/run_tb.py` into sibling modules, and CI runs the lanes in parallel (PR #609).
- **Milestone 4, gf180mcu synthesis:** negative result. The whole voice did not synthesize through `klt synthesize`; 4 of 10 engine modules completed and none closes the 25 MHz evaluation clock at every corner (`asic/evidence/oneshot-synth-feasibility-v1.json`, [`asic/README.md`](../asic/README.md)). Plan checks C1 to C4 are now recorded in [`asic/whole-voice-feasibility-plan.md`](../asic/whole-voice-feasibility-plan.md): C3's verdict is `disagree` (divider stage count alone does not explain the two measured critical paths), and C4 gives unmapped path depths of 20 to 501 cell levels for the five engines that timed out (`asic/evidence/oneshot-synth-ltp-v1.json`). C5 and C6 are not run.
- **Milestone 4, FPGA:** negative result, on `main` since PR #375 (#80). The unmodified-arithmetic core does not fit an ECP5 LFE5U-85F (393% of LUT4, 207% of `MULT18X18D`); place and route did not complete and no timing figure exists ([`fpga/README.md`](../fpga/README.md)).
- **T1 spec:** ratified 2026-11-04 (DR-0016, [`spec/T1-SPEC.md`](../spec/T1-SPEC.md)); verdicts against the table are no longer provisional.
- **T1 checklist (#386), as graded by `klt signoff` 0.9.2** in `manifests/gf180-torchsynth.signoff-report.json`: 2 of 11 met, 1 not applicable.

| T1 item | State | Owner |
| --- | --- | --- |
| 1 Design sources | unmet: no whole-voice gate-level netlist | #82 |
| 2 Layout | unmet: no routed stream | #83 |
| 3 DRC, 4 LVS, 11 Power delivery | unmet, need item 2 | #413, #414, #415 |
| 5 Corner verification vs spec | unmet: functional half not in `klt functional-verification` form; no whole-voice STA | #388 (PR #392), #82 |
| 6 Monte Carlo | not applicable, recorded against the ratified spec | done, #524 |
| 7 Post-layout, 8 Characterization | unmet: need items 2 and 5 | none yet |
| 9 Testbenches shipped | met (`evidence/item9-attestation.json`) | done, #389 |
| 10 Repo hygiene | met (`evidence/item10-attestation.json`) | done, #422 |

## Now

1. **Measure the sharded whole-voice regeneration and regenerate the three whole-voice evidence records** (#454, `loom:very-important`). The operator ruled the execution route on 2026-11-18, the shard and merge modes landed in PR #521, and the launch prerequisites cleared on 2026-12-07. Done when the shard timings are recorded and the three records are regenerated from one clean source commit and verified. This is the gate for everything in the RTL-qualification chain below.
2. **Trace-level kill for `vco-pitch-wire-swap`** (#263, PR #275, `loom:important`). PR #275 needs its base conflict resolved, then the records from item 1.
3. **`klt functional-verification` report for the bit-exact RTL suite** (#388, PR #392; T1 item 5, functional half). PR #392 edits hashed RTL; #525 removes that need by passing `+lut=` through `klt`. Parked behind item 1.
4. **Requalify PyTorch 2.14.1 patch evidence without changing the historical reference** (#394, PR #395).
5. **Finish the testbench-runner split:** the audio-mix lane (#583, PR #584), the noise lane (#604), then the import sweep (#601) and the decision on the 15 consumerless `lane_patch` re-exports (#598).
6. **FPGA post-synthesis sentinel and clean-checkout rebuild** (#374, PR #542, changes requested; record-fidelity follow-up #544).

## Next

- **The one-shot lanes in the aggregate RTL gate** (#264, PR #283): follows #263; the PR is parked with changes requested.
- **Run the whole-voice lane against the derived synthesis view** (plan check C5). Needs a source-directory override in `tb/run_voice.py` and its own issue; not authorized by the #82 hold resolution, which asked for it to be brought back with C4's result.
- **Divider and memory decision record** amending DR-0010 P2 and P3 (iterative or serialized dividers, macro or shared ROM, column memories). Done when the record is Accepted; only then may RTL change, starting with plan check C6 on `normalization_replay_engine`. C3 and C4 are its inputs and are now on `main`.
- **Whole-voice mapped netlist with timing and achieved schedule** (#82 remaining criteria, T1 item 1, `loom:important`). Follows the decision record and the RTL restructure.
- **Contract-wrong but perceptually similar mutation rows** (#298, PR #338) and the shared mutation-family harness (#382, PR #385).
- **FPGA control and audio I/O in simulation** (#81). Curated; waits for a maintainer to adopt it.

## Later

- **gf180mcu floorplan, place, route and timing** (#83), then DRC, LVS and power delivery (#413, #414, #415). Question first: does a restructured voice map at all, and is storage a macro or distributed (DR-0010 P2)?
- **T1 items 7 and 8.** Question first: which clock does DR-0010 P1 select, so that spec rows C1, T1, A1 and PW1 get bounds?
- **Blind holdout, once** (#55). Authorized by DR-0011; waits on one exclusive qualified execution lane.
- **Runtime-family evidence campaign** (#300, #337) and the traced-corpus captures and cost measurement (#286, #287).
- **Sound-explorer instrument** (#59, #67): generate, audition, repeat, save, vary. The exact-profile boundary keeps nebula sampling and patch management on the host initially ([README](../README.md)).

## Blocked and waiting

- **FPGA board bring-up and analog capture** (#579): parked by operator ruling on 2026-12-21 until the operator decides on a board or device. The measured device does not fit and no board is on hand (DR-0017).
- **Pinned remote host access** (#274): waits on operator provisioning; kept blocked by the Champion on 2026-11-13.
- **DR-0006 measured host** (#325): `mutation-runtime-v1.json` can be regenerated only on the recorded host scope. Holds PR #385 (#382). The release-image byte-identity run #431 is also blocked.
- **Corpus audit gaps G1 and G2** (#610): need an admitted host and recovery of one run's raw store bytes ([`CORPUS-ARTIFACT-AUDIT.md`](CORPUS-ARTIFACT-AUDIT.md)). #6 stays open and needs its acceptance criteria revised, since its three children have closed.
- **Dependency updates:** setuptools 84 (#368, #243, #411) waits on re-baselined reference evidence; torch waits on #394.
- **CI main-schedule interval** (#565): parked on the existing `17 */3 * * *` schedule until the cost table is recorded on `main` ([`CI-SCHEDULING.md`](CI-SCHEDULING.md), #284); lost run records are #566.
- **Auditor capability requests** (#320, #329) and the Champion merge-risk digest (#199).

## Not planned

- A causal, live-keyboard profile. It would be a new, separately verified behaviour profile (DR-0002).
- A ladder filter, or any module outside the pinned Voice graph.
- Raising the Yosys bound to obtain a whole-voice netlist: plan check C0 shows it cannot change the timing verdict.
- Performance tuning or shrinking before fit is measured.

## Open direction questions

1. **FPGA target.** The first measured device does not fit and #579 is parked on a board or device decision. Which board or device should the FPGA lane target next, or does the FPGA lane stop at the published negative result (the README calls `fpga/` an optional demonstration target)?
2. **DR-0017 status.** PR #375 merged on 2026-11-22, but `spec/decision-records/0017-fpga-measurement-target.md` still reads Proposed and `fpga/README.md` says "Proposed until a reviewed merge ratifies it". Is DR-0017 ratified, and should the record say so?
3. **After C4.** The #82 hold resolution authorized only C4 and asked for C5 and C6 to be brought back with its result. With C3 (`disagree`) and C4 (depths 20 to 501) recorded, does the operator authorize C5, the DR-0010 P2/P3 amendment, or both, and in which order?
4. **Clock selection.** Which clock does DR-0010 P1 select? T1 spec rows C1, T1, A1 and PW1 have no bounds until it is chosen.
5. **Holdout execution lane.** #55 waits on one exclusive qualified execution lane and #274 is still unprovisioned. Is the one-time holdout run to wait for #274, or to use the route ruled for #454?

## Design order (kept from the original roadmap)

```text
version/profile contract
        v
reference environment + reproducible corpus
        v
traceable float model  +  qualified estimators and mutations
        v
fixed-point feasibility + numeric DR  ->  fixed model (golden vectors)
        v
one-shot RTL  ->  FPGA feasibility
        v
gf180 synthesis / physical feasibility  ->  sound-explorer integration
```

- **Milestone 0, contract and method.** Pin source, profile, identity and hashes; define claim layers, corpus split, provenance and mutation expectations. Exit: repository checks prove the manifests are internally consistent (not yet an audio render).
- **Milestone 1, qualified reference corpus.** Lock the CPU environment, render the 96-case development corpus twice and prove repeat, qualify one-sound execution against the batched reference, keep 32 holdout cases sealed. Exit: replayable corpus with immutable hashes and an honest portability report.
- **Milestone 2, transparent model and measurement rig.** Traceable float model matched to named traces; estimators qualified on analytic fixtures; negative-control mutation matrix; signal preparation qualified separately from the estimators it feeds. Exit: every estimator has known validity bounds and every named fault is detected by a required row.
- **Milestone 3, fixed-point feasibility.** Sweep widths, rounding, saturation and approximations; auditory experiments only after signal-level correctness; ratify arithmetic and thresholds in decision records. Exit: frozen fixed model and rubric, then one blind holdout run.
- **Milestone 4, implementation.** One-shot RTL against exact vectors; measure cycles, storage and replay cost; an FPGA build if it adds evidence; only then the gf180mcu flow. Exit: claims limited to the completed flow stage.
- **Milestone 5, instrument.** Generate / audition / repeat / save / vary around the verified core, parameter locking and favourite recall; live keyboard semantics stay a separately named profile.
