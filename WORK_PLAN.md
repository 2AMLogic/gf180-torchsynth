# Work plan

This snapshot records workflow state. Issue closure and Loom labels do not establish technical qualification; consult the committed evidence and capability reports for claim status.

<!-- guide:plan-body:start -->
_Generated: 2026-12-27T22:53:35Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#542**: feat(fpga): post-synthesis sentinel attempt, refusal record and clean-checkout rebuild *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#454**: Measure Spot shards and regenerate the three whole-voice evidence records for PR #275

## Important

`loom:important`; taken before unlabelled work.

- **#55**: [Epic #1] Unseal and run the 32-case blind holdout once *(held)*
- **#82**: [Epic #2] Run reproducible gf180mcu synthesis and timing feasibility
- **#263**: [Epic #2] Give the whole-voice vco-pitch-wire-swap control a trace-level kill
- **#264**: [Epic #2] Fold both one-shot lanes into the #78 aggregate RTL-qualification gate *(held)*
- **#274**: Provision access to the pinned AWS box (repo-remote, i-018841ef4169207ba) from the agent fleet *(held)*
- **#388**: Emit a klt functional-verification report for the bit-exact RTL suite (T1 item 5, functional half)
- **#525**: Run the klt functional-verification lanes without editing hashed RTL: pass +lut= through klt and drop the KLT_COCOTB ifdefs from PR #392
- **#598**: Decide the fate of the 15 lane_patch re-exports left consumerless on tb/run_tb.py by the normreplay split
- **#601**: Sweep the unused imports the lane-split series leaves behind in tb/run_tb.py

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#263**: [Epic #2] Give the whole-voice vco-pitch-wire-swap control a trace-level kill — open PR #275 (held)
- **#382**: Consolidate duplicated FamilySession and fixture harness in mutations_identity/mutations_timing — open PR #385 (held)
- **#388**: Emit a klt functional-verification report for the bit-exact RTL suite (T1 item 5, functional half) — open PR #392 (changes requested)
- **#394**: Requalify PyTorch 2.14.1 patch evidence without changing the historical reference (#393) — open PR #395 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#298**: [Part of #9] Add explicit contract-wrong-but-perceptually-similar rows (small gain, one-sample delay) asserting identity/property failure
- **#374**: [Epic #2] FPGA post-route sentinel simulation and clean-checkout rebuild
- **#454**: Measure Spot shards and regenerate the three whole-voice evidence records for PR #275
- **#525**: Run the klt functional-verification lanes without editing hashed RTL: pass +lut= through klt and drop the KLT_COCOTB ifdefs from PR #392
- **#614**: Remove 16 unused imports across 12 files in src/, tests/ and tools/
- **#616**: Use the dispatch response to identify scheduled CI runs

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#618**: refactor: remove 16 unused imports across src/, tests/ and tools/

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#542**: feat(fpga): post-synthesis sentinel attempt, refusal record and clean-checkout rebuild — closes #374 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#7**: [Epic #1] Phase plan: observable named Voice traces *(curated)* *(held)*
- **#55**: [Epic #1] Unseal and run the 32-case blind holdout once *(curated)* *(held)*
- **#81**: [Epic #2] Integrate FPGA control and audio I/O and capture playback *(curated)*
- **#82**: [Epic #2] Run reproducible gf180mcu synthesis and timing feasibility *(curated)*
- **#263**: [Epic #2] Give the whole-voice vco-pitch-wire-swap control a trace-level kill *(curated)*
- **#264**: [Epic #2] Fold both one-shot lanes into the #78 aggregate RTL-qualification gate *(curated)* *(held)*
- **#284**: CI: run TB sim and CI on the newest main on a schedule, not on every merge (~1,700 job-min/day on main) *(curated)* *(held)*
- **#286**: [Epic #1] Execute per-path directed trace captures for each registry trace *(curated)* *(held)*
- **#287**: [Epic #1] Measure traced development-corpus storage and memory cost *(curated)* *(held)*
- **#298**: [Part of #9] Add explicit contract-wrong-but-perceptually-similar rows (small gain, one-sample delay) asserting identity/property failure *(curated)*
- **#325**: Requalify DR-0006 canonical-runtime host scope for the current Apple host (macOS 27.0.1, Docker 29.8.2) *(curated)* *(held)*
- **#374**: [Epic #2] FPGA post-route sentinel simulation and clean-checkout rebuild *(curated)*
- **#388**: Emit a klt functional-verification report for the bit-exact RTL suite (T1 item 5, functional half) *(curated)*
- **#394**: Requalify PyTorch 2.14.1 patch evidence without changing the historical reference (#393) *(curated)*
- **#411**: fix: isolate historical pip from release-era downloads *(curated)* *(held)*
- **#431**: Record release-image byte-identity run for the #430 mutation worker family refactor *(curated)* *(held)*
- **#454**: Measure Spot shards and regenerate the three whole-voice evidence records for PR #275 *(curated)*
- **#525**: Run the klt functional-verification lanes without editing hashed RTL: pass +lut= through klt and drop the KLT_COCOTB ifdefs from PR #392 *(curated)*

## Proposed (Architect / Hermit)

- **#35**: [Epic #1] Phase plan: independent traceable float Voice model *(architect)* *(held)*
- **#36**: [Epic #1] Phase plan: calibrate perceptual and distribution diagnostics *(architect)*
- **#37**: [Epic #1] Phase plan: freeze rubric and run blind holdout *(architect)* *(held)*
- **#38**: [Epic #1] Phase plan: explore and freeze the fixed numeric model *(architect)* *(held)*
- **#57**: [Epic #2] Phase plan: one-shot Voice RTL and bit-exact verification *(architect)* *(held)*
- **#58**: [Epic #2] Phase plan: FPGA and gf180mcu feasibility evidence *(architect)* *(held)*
- **#59**: [Epic #2] Phase plan: generate-audition-repeat-save-vary instrument *(architect)* *(held)*
- **#67**: [Epic #2] Demonstrate and archive the end-to-end hardware sound explorer *(architect)* *(held)*
- **#81**: [Epic #2] Integrate FPGA control and audio I/O and capture playback *(architect)*
- **#83**: [Epic #2] Measure gf180mcu floorplan, place, route, and timing feasibility *(architect)* *(held)*

## Epics

- **#1**: Epic: Qualify TorchSynth Voice and freeze a numeric contract
- **#2**: Epic: Implement and demonstrate the TorchSynth Voice sound explorer

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 9 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 15 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 18 |
| Architect / Hermit proposals | 10 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
