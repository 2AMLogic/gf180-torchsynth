# Work plan

This snapshot records workflow state. Issue closure and Loom labels do not establish technical qualification; consult the committed evidence and capability reports for claim status.

<!-- guide:plan-body:start -->
_Generated: 2026-12-28T21:20:11Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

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

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#263**: [Epic #2] Give the whole-voice vco-pitch-wire-swap control a trace-level kill — open PR #275 (held)
- **#382**: Consolidate duplicated FamilySession and fixture harness in mutations_identity/mutations_timing — open PR #385 (held)
- **#394**: Requalify PyTorch 2.14.1 patch evidence without changing the historical reference (#393) — open PR #395 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#298**: [Part of #9] Add explicit contract-wrong-but-perceptually-similar rows (small gain, one-sample delay) asserting identity/property failure
- **#454**: Measure Spot shards and regenerate the three whole-voice evidence records for PR #275

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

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
- **#394**: Requalify PyTorch 2.14.1 patch evidence without changing the historical reference (#393) *(curated)*
- **#411**: fix: isolate historical pip from release-era downloads *(curated)* *(held)*
- **#431**: Record release-image byte-identity run for the #430 mutation worker family refactor *(curated)* *(held)*
- **#454**: Measure Spot shards and regenerate the three whole-voice evidence records for PR #275 *(curated)*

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
- **#622**: Remove the testbench lane bind_core indirection *(hermit)* *(held)*
- **#627**: Share the local test runner lane inventory with RTL qualification *(hermit)*

## Epics

- **#1**: Epic: Qualify TorchSynth Voice and freeze a numeric contract
- **#2**: Epic: Implement and demonstrate the TorchSynth Voice sound explorer

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 14 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 15 |
| Architect / Hermit proposals | 12 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
