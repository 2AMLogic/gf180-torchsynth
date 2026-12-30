# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-29

- **PR #426**: fix(evidence): re-pin T1 item 10 manifest hash and re-render signoff report
- **Issue #425** (closed): main CI red: sim-selftest (3.11/3.12/3.13) failing

### 2026-10-28

- **PR #424**: docs: add T1 spec table and reproduction sections to README
- **PR #423**: ci: commit rendered klt T1 signoff report and fail on drift
- **Issue #422** (closed): T1 item 10 (repo hygiene): add the spec table and a reproduce-every-result section to README, then re-attest
- **Issue #421** (closed): T1 grading: commit a rendered klt signoff report (klt v0.8.0) for manifests/gf180-torchsynth.signoff.json and re-render it in CI

### 2026-10-27

- **PR #417**: chore(deps): pin klayout-tools to PyPI 0.8.0 and regenerate item 9/10 evidence
- **Issue #420** (closed): Probe: can klt sim --backend batch run whole-voice sims? (from 2am#6306)
- **Issue #416** (closed): Bump klayout-tools pin 7ee09483b748 → 0.8.0

### 2026-10-26

- **PR #412**: chore(deps): bump the github-actions group across 1 directory with 3 updates

### 2026-10-25

- **PR #328**: [#297] Add missing family mutations: -1 dB gain, truncation, decay/sustain/release, second magnitudes
- **Issue #379** (closed): Declare runtime-family campaign manifest revision for #297 mutation additions (blocks PR #328)
- **Issue #297** (closed): [Part of #9] Add missing family mutations: -1 dB gain, truncation, ADSR decay/sustain/release breakpoints, second magnitude probes

### 2026-10-23

- **PR #410**: feat: add manifest-forward stored-evidence writer and manifest checker
- **PR #408**: refactor: share has_iverilog probe across RTL test modules
- **PR #406**: refactor: share signal/timing runtime helpers in mutation_family_runtime
- **PR #404**: refactor: share golden-generator check, render and evidence helpers
- **PR #401**: feat: evaluate timing gated detectors through estimator admissibility gates
- **Issue #409** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **Issue #407** (closed): Consolidate duplicated write_json/json_bytes/has_iverilog helpers (and check capture_float_sources newline)
- **Issue #405** (closed): Dedupe signal/timing runtime helpers and repeated _require/sha256 in mutation modules
- **Issue #403** (closed): Dedupe check_committed/render_fixed_vco/evidence_row across golden generators
- **Issue #335** (closed): [Part of #300] Implement timing family actual-Voice runtime adapter

### 2026-10-22

- **PR #402**: test: share fake tensor backend between mutation runtime tests
- **PR #372**: feat(mutations): add timing-family voice-runtime adapter bound to the DR-0012 manifest
- **PR #371**: feat(mutations): identity-family runtime adapter for the family campaign (#334)
- **PR #370**: docs(ci): record first live scheduled-dispatch evidence (#284)
- **Issue #400** (closed): Consolidate duplicated FakeTorch test scaffolding in mutation runtime tests
- **Issue #334** (closed): [Part of #300] Implement identity family actual-Voice runtime adapter

### 2026-10-21

- **PR #399**: fix: take the golden generator's corpus store from --store, default out/corpus-store
- **PR #397**: refactor: share frozen-receipt helpers across golden generators
- **Issue #398** (closed): Remove hard-coded /Users/joseph paths: build or resolve the corpus store in-repo
- **Issue #396** (closed): Dedupe identical frozen-receipt helpers across tools/ golden generators

### 2026-10-20

- **PR #391**: feat(evidence): add T1 signoff manifest with klt-attested item 9 and 10 inventories
- **PR #381**: ci: pin actions/checkout in ci-main-schedule to commit SHA
- **PR #367**: chore(deps): bump actions/checkout from 4 to 7 in the github-actions group across 1 directory
- **Issue #389** (closed): Add a T1 signoff manifest with klt-attested item 9 and 10 inventories, and fix the stale README layout
- **Issue #380** (closed): Pin actions/checkout in ci-main-schedule.yml to a commit SHA like the other workflows

### 2026-10-17

- **PR #390**: docs(spec): add proposed T1 block spec table
- **PR #384**: docs(asic): add whole-voice synthesis-feasibility plan pinned to the evidence record
- **PR #378**: fix: regenerate mutation-matrix publication to bind current spec/MUTATIONS.md
- **PR #376**: [Epic #2] gf180mcu synthesis-feasibility record: whole voice does not synthesize in bound (#82)
- **PR #373**: feat(mutations): signal-family voice-runtime adapter bound to the DR-0012 manifest (#336)
- **Issue #387** (closed): Draft the T1 spec table for the one-shot Voice core, with each row's statistical class
- **Issue #336** (closed): [Part of #300] Implement signal family actual-Voice runtime adapter
- **Issue #314** (closed): [Part of #9] Rebind drifted mutation-matrix publication (spec/MUTATIONS.md digest) and regenerate under check-first CI

### 2026-10-13

- **PR #366**: Remove Renovate config: Dependabot takes over
- **PR #365**: Dependabot: render dependabot.yml from the org policy
- **PR #364**: chore(deps): update github-actions
- **PR #363**: chore(deps): update dependency numpy to v2.5.3
- **PR #340**: [Part of #300] Preregister actual-Voice family campaign contract (DR-0012)
- **PR #293**: ci: schedule CI and TB sim on newest main (#284)
- **PR #258**: fix: check the committed mutation publications before regenerating them
- **Issue #333** (closed): [Part of #300] Freeze family campaign contract and unresolved seam decisions
- **Issue #257** (closed): matrix-numerical CI job regenerates the mutation matrix publication before checking it, so committed-artifact drift can never fail CI

### 2026-10-11

- **PR #360**: docs: re-verify corpus artifact audit at edaa94d (Part of #4)
- **PR #359**: docs: re-verify corpus artifact audit at 841470b
- **PR #357**: docs: re-verify corpus artifact audit at d64a80d (Part of #4)
- **Issue #356** (closed): Trim tb/run_tb.py module docstring: remove duplicated lane narratives
- **PR #358**: docs(tb): trim run_tb.py module docstring (#356)
- **Issue #354** (closed): Consolidate eight emitted-constants checks in the RTL testbench runner
- **PR #355**: Consolidate eight emitted-constants checks in tb/run_tb.py

### 2026-10-10

- **PR #351**: docs: re-verify corpus artifact audit at 5f977ca (Part of #4)
- **PR #350**: renovate: move onto the 2AMLogic org preset
- **PR #348**: docs: re-verify corpus artifact audit at ad0f524 (Part of #4)
- **PR #346**: docs: re-verify corpus artifact audit at 74a74e7 (Part of #4)

### 2026-10-09

- **PR #344**: ci: cite 2am docs/ci.md Blacksmith section instead of retired (D5)
- **PR #339**: chore(renovate): turn off Dependency Dashboard
- **Issue #343** (closed): ci: replace retired "(D5)" Blacksmith citations in workflow comments (needs workflow scope; 2am#3914)
- **Issue #171** (closed): Dependency Dashboard

### 2026-10-08

- **PR #327**: ci: identity tests/--check and 20-row ci_subset sentinel (Part of #9)
- **PR #323**: Holdout seal manifest, refusal gate and unseal policy (Part of #55)
- **PR #321**: docs: re-verify mutation-coverage audit at ddadee1 (Part of #9)
- **PR #318**: Portable command descriptions for non-corpus evidence producers (#309)
- **PR #317**: docs: re-verify mutation-coverage audit at a4ede9f (Part of #9)
- **PR #319**: Harden traced-cost provenance verification and partial-resume publication
- **Issue #309** (closed): Extend portable command representation to non-corpus evidence producers
- **Issue #311** (closed): Harden traced-cost provenance verification and partial-resume publication
- **Issue #299** (closed): [Part of #9] CI: run identity tests and runner --check, and a 20-row ci_subset sentinel step in mutations.yml

### 2026-10-07

- **Issue #79** (closed): [Epic #2] Prove end-to-end one-shot RTL bit identity and mutation sensitivity
- **Issue #289** (closed): [Epic #1] Make corpus-run-v1 attempt receipts free of absolute host paths
- **Issue #295** (closed): Simplify repeated Icarus compile setup in the RTL testbench runner
- **PR #285**: docs: corpus artifact integrated evidence audit (Part of #4)
- **PR #288**: docs(spec): integrated evidence audit for #7 named Voice traces
- **PR #290**: docs: re-verify corpus artifact audit and narrow gaps (Part of #4)
- **PR #291**: docs: integrated mutation-coverage audit (Part of #9)
- **PR #292**: docs(spec): re-verify #7 trace evidence audit at a38ab0a
- **PR #294**: Directed per-path trace capture plan, verifier and UNRUN receipt (#286)
- **PR #296**: docs: re-verify corpus artifact audit (Part of #4)
- **PR #301**: docs: re-verify mutation-coverage audit; record matrix drift (Part of #9)
- **PR #302**: docs(spec): re-verify #7 trace evidence audit at 5400ec2 (Part of #7)
- **PR #303**: [Epic #2] Close #79: re-verify committed one-shot RTL evidence
- **PR #304**: docs: re-verify corpus artifact audit at a4d7a3f (Part of #4)
- **PR #305**: docs(spec): re-verify #7 trace evidence audit at a4d7a3f
- **PR #306**: docs: re-verify mutation-coverage audit at 6492f05 (Part of #9)
- **PR #307**: Add #287 traced development-corpus cost runner, verifier and UNRUN receipt
- **PR #308**: fix: make corpus attempt receipts free of absolute host paths
- **PR #310**: docs: re-verify mutation-coverage audit at d38cfb2 (Part of #9)
- **PR #312**: Share Icarus compile setup in the RTL testbench runner
- **PR #313**: docs(spec): re-verify #7 trace evidence audit at 4356def
- **PR #315**: docs: re-verify mutation-coverage audit at e5aa4c5 (Part of #9)

### 2026-10-05

- **Issue #265** (closed): tb-sim.yml: sim-lanes declares a 400-minute budget above GitHub's 360-minute job limit
- **Issue #278** (closed): tb/run_tb.py anchor and lfo lanes pass an absolute +lut path that can overflow the DUT's 128-char plusarg buffer (same defect as #277)
- **PR #280**: feat(qualify): fold one-shot lanes into the #78 aggregate gate (part of #264)
- **PR #281**: tb: pass bare +lut name in anchor and lfo lanes (#278)
- **PR #282**: ci(tb-sim): split sim-lanes under the 360-minute hosted job limit

### 2026-10-04

- **Issue #277** (closed): tb/run_tb.py vco fails with missing capture rows when --workdir is a macOS /var/folders temp dir (test_full_vco_tb_flow)
- **PR #279**: fix(tb): vco lane +lut plusarg overflow on long workdirs; INCONCLUSIVE capture guard (#277)

### 2026-10-03

- **Issue #261** (closed): [Epic #2] Run the full-profile (31-case) one-shot RTL conformance on both lanes and commit release-era evidence
- **PR #276**: Commit the whole-voice lane's full-profile evidence record (#79)

### 2026-10-02

- **Issue #254** (closed): Whole-voice lane leaves the upsample saturation counter (ops.U[5]) unchecked at every walk length
- **Issue #260** (closed): tb/run_oneshot.py's relative-workdir fix has no simulator-free regression test (unlike run_voice.py)
- **Issue #268** (closed): verify_oneshot_evidence.py does not check that a record's git_head is reachable on main
- **PR #262**: Commit tail-chain regression evidence; guard committed records with a test
- **PR #266**: Re-hash a committed one-shot evidence record against the tree on every CI run (part of #79)
- **PR #267**: test: pin run_oneshot.py's relative-workdir resolution (#260)
- **PR #269**: Add a directed-vector whole-voice profile, run it, and record the result (part of #79)
- **PR #270**: Commit the directed-profile whole-voice evidence record and gate git_head reachability (part of #79)
- **PR #271**: Commit the tail-chain lane's full-profile one-shot RTL evidence record (#79)
- **PR #272**: test: compare the whole-voice lane's upsample saturation counter
- **PR #273**: fix: distinguish undecidable shallow-clone reachability from an established failure

### 2026-10-01

- **Issue #248** (closed): Consolidate the 8 evidence-pinned sha256/digest duplicates left out of #247
- **Issue #255** (closed): Remove three orphaned helper functions: per_instance, per_side, property_row
- **PR #252**: [Epic #2] One-shot tail-chain RTL bit identity and mutation sensitivity (partial #79)
- **PR #253**: [Epic #2] Integrated whole-voice one-shot RTL bit identity + all-RTL mutation lane (partial #79)
- **PR #256**: Remove three orphaned helper functions: per_instance, per_side, property_row
- **PR #259**: [Epic #2] Commit real whole-voice evidence record; fix tail-chain workdir bug (part of #79)

