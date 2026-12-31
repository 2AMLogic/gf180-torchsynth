# Work log

Merged PRs and closed issues from the initial 30-day maintenance window. These entries record repository activity, not new test runs or qualification verdicts.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-30

- **PR #634**: refactor(tb): replace the lane bind_core indirection with direct imports
- **PR #632**: Share the module lane inventory with RTL qualification
- **Issue #622** (closed): Remove the testbench lane bind_core indirection
- **Issue #627** (closed): Share the local test runner lane inventory with RTL qualification

### 2026-12-29

- **PR #629**: fix(fpga): name the #80 comparison without implying a clean checkout
- **Issue #320** (closed): Auditor Capability Request: Python interpreter unavailable in Codex worker
- **Issue #329** (closed): Auditor Capability Request: Python interpreter on local auditor host
- **Issue #565** (closed): Decide the CI main-schedule interval from the measured suite cost
- **Issue #544** (closed): FPGA report comparison field implies unverified checkout cleanliness

### 2026-12-28

- **Issue #374** (closed): [Epic #2] FPGA post-route sentinel simulation and clean-checkout rebuild
- **PR #542**: feat(fpga): post-synthesis sentinel attempt, refusal record and clean-checkout rebuild
- **PR #624**: build(deps): bump the uv-minor-patch group across 1 directory with 4 updates
- **Issue #626** (closed): test flake: actions/checkout times out on sim-selftest (3.13), failing the job before any test runs
- **Issue #388** (closed): Emit a klt functional-verification report for the bit-exact RTL suite (T1 item 5, functional half)
- **Issue #525** (closed): Run the klt functional-verification lanes without editing hashed RTL: pass +lut= through klt and drop the KLT_COCOTB ifdefs from PR #392
- **PR #392**: test(tb): run eleven RTL lanes under cocotb via klt functional-verification
- **Issue #598** (closed): Decide the fate of the 15 lane_patch re-exports left consumerless on tb/run_tb.py by the normreplay split
- **PR #623**: refactor: drop the 15 consumerless lane_patch re-exports from the testbench runner
- **Issue #616** (closed): Use the dispatch response to identify scheduled CI runs
- **PR #620**: fix(ci): identify dispatched runs by the ID GitHub returns (#616)

### 2026-12-27

- **Issue #601** (closed): Sweep the unused imports the lane-split series leaves behind in tb/run_tb.py
- **PR #621**: refactor: drop the dead imports the lane splits left in tb/run_tb.py
- **Issue #614** (closed): Remove 16 unused imports across 12 files in src/, tests/ and tools/
- **PR #618**: refactor: remove 16 unused imports across src/, tests/ and tools/
- **Issue #604** (closed): Split the self-contained noise-stream (noise) lane out of tb/run_tb.py into a sibling module
- **PR #617**: refactor: move the noise-stream lane out of run_tb.py into lane_noise.py
- **PR #613**: docs(ci): record the substitute-window evidence for #284 (2026-12-14 to 12-20)
- **PR #607**: build(deps): bump the uv-minor-patch group across 1 directory with 4 updates
- **Issue #612** (closed): Refresh aiohttp, filelock, multidict and setuptools in one lock change
- **PR #615**: chore(deps): refresh aiohttp, filelock, multidict and setuptools; recapture the scalar receipt
- **PR #611**: docs: refresh the roadmap to 2026-12-21
- **Issue #602** (closed): Loom fork migration left rjwalters/loom pointers in install-time guides and .loom/config.json
- **PR #603**: chore: repoint Loom config and issue-template links to 2AMLogic/loom
- **Issue #243** (closed): Renovate PR #232 (setuptools 83→84) fails scalar sentinel: uv.lock provenance requires re-baselined reference bytes
- **Issue #583** (closed): Split the self-contained audio-mix lane out of tb/run_tb.py into a sibling module
- **PR #584**: refactor: extract the audio mixer testbench lane and preserve its runner exports
- **PR #608**: build(deps): bump astral-sh/setup-uv from 10.3.3 to 10.4.2 in the github-actions group across 1 directory
- **Issue #6** (closed): [Epic #1] Phase plan: render and audit the development corpus

### 2026-12-12

- **Issue #4** (closed): [Epic #1] Phase plan: reproducible corpus artifacts

### 2026-12-07

- **PR #609**: ci: parallelize contract tests, engine sim lanes, and whole-voice runner

### 2026-11-29

- **Issue #597** (closed): Split the self-contained normalization-replay (normreplay) lane out of tb/run_tb.py into a sibling module
- **PR #599**: refactor: move normreplay out of run_tb.py into lane_normreplay.py
- **PR #600**: chore: resync installed Loom surfaces

### 2026-11-28

- **Issue #575** (closed): Compute each channel mean once in the mixer variance check
- **PR #577**: perf(spectral): compute each mixer channel mean once
- **Issue #585** (closed): Split the self-contained square/saw VCO (vco2) lane out of tb/run_tb.py into a sibling module
- **PR #588**: refactor: move the square/saw VCO testbench lane out of run_tb.py into lane_vco2.py
- **Issue #595** (closed): Trim 79 unused lane re-exports from tb/run_tb.py
- **PR #596**: refactor: trim unused lane imports from the testbench runner
- **Issue #593** (closed): Split the self-contained patch-control (patch) lane out of tb/run_tb.py into a sibling module
- **PR #594**: refactor: move the patch-control lane out of run_tb.py into lane_patch.py
- **Issue #591** (closed): Derive the noise reference stream once per sound index in the receipt loop
- **PR #592**: perf: reuse noise receipt streams by full sound index

### 2026-11-27

- **Issue #589** (closed): Split the self-contained sine VCO (vco) lane out of tb/run_tb.py into a sibling module
- **PR #590**: refactor: move the sine VCO lane out of run_tb.py into lane_vco.py
- **Issue #580** (closed): Return a failing exit status when noise constants emission raises
- **PR #582**: fix: return exit status 1 when noise constants emission fails
- **Issue #586** (closed): Consolidate duplicated safety gates, atomic JSON writer, and CLI dispatch across the Explorer modules
- **PR #587**: refactor: share the Explorer safety gates, atomic JSON writer and CLI dispatch

### 2026-11-26

- **PR #574**: refactor: extract the modmatrix testbench lane into lane_modmatrix.py
- **Issue #573** (closed): Extract the modmatrix testbench lane and preserve its mutation-only walk cap
- **PR #572**: refactor: replace the private Yosys timeout patch with klt's public yosys_timeout_s field
- **Issue #563** (closed): Remove the private Yosys timeout patch from extended synthesis runs
- **PR #567**: docs: record CI-scheduling live evidence and measured seven-day windows
- **PR #562**: refactor: move the LFO testbench lane out of run_tb.py into lane_lfo.py
- **PR #560**: fix: fail golden mirrors on truncated model rows and route drift
- **PR #557**: docs: correct upstream issue attribution for the Yosys timeout fix
- **Issue #284** (closed): CI: run TB sim and CI on the newest main on a schedule, not on every merge (~1,700 job-min/day on main)
- **Issue #561** (closed): Split the self-contained LFO lane out of tb/run_tb.py into a sibling module
- **Issue #559** (closed): Share the golden mirrors’ row check so a truncated fixed-model result fails
- **Issue #530** (closed): asic/klt-friction.md F3: the paste-ready title is attributed to klayout-tools#5871, but #5798 is the issue that carries it

### 2026-11-23

- **PR #555**: refactor: move ADSR testbench lane into tb/lane_adsr.py
- **PR #545**: chore: remove unratified example listening receipt
- **PR #550**: refactor: delegate capabilities schema checks to artifacts and digest helpers
- **PR #548**: Remove orphaned tools/render_reference.py render wrapper
- **PR #547**: refactor: share benchmark spearman_rank with the listening protocol
- **PR #543**: refactor: hoist duplicated signal/timing validation gates into mutation_family_runtime
- **PR #534**: spec: record T1 item 6 not_applicable against the ratified T1 spec table
- **Issue #476** (closed): Split the self-contained ADSR lane out of tb/run_tb.py (the named-lane follow-on #383 invited)
- **Issue #456** (closed): Remove orphaned unratified example listening receipt (examples/listening): unreferenced, stale, superseded by session-01 manifest
- **Issue #551** (closed): Sibling schema-evaluator and sha256 duplicates remain in case_registry.py and trace_registry.py
- **Issue #549** (closed): Deduplicate capabilities._structure and _digest into artifacts._structure and digest.sha256_bytes
- **Issue #546** (closed): Reuse the benchmark Spearman calculation in listening analysis
- **Issue #541** (closed): Hoist duplicated process/cell/event validation and plan helpers from signal and timing runtime adapters into mutation_family_runtime
- **Issue #524** (closed): T1 item 6: record not_applicable against the ratified T1 spec table and cite it in the manifest
- **Issue #478** (closed): Remove tools/render_reference.py: orphaned wrapper duplicating the documented render CLI

### 2026-11-22

- **PR #540**: refactor: deduplicate DR-0006 admission and Docker launch into DockerBackend
- **PR #538**: docs(fpga): fix distributed-RAM units and unify cycle-count convention in README
- **PR #536**: refactor: share the VCO vector builder and --check/write driver
- **PR #375**: FPGA feasibility measurement: ECP5 LFE5U-85F does not fit (DR-0017, #80)
- **Issue #539** (closed): Deduplicate host_admission and DockerBackend launch logic between artifact_renderer.py and qualify_trace_artifacts.py
- **Issue #537** (closed): Correct two figures in fpga/README.md from the DR-0017 EE review
- **Issue #535** (closed): Dedupe the VCO golden-vector builder and --check/write driver into golden_vectors.py
- **Issue #80** (closed): [Epic #2] Build and measure a resource-generous FPGA core

### 2026-11-21

- **PR #532**: refactor: share write-and-report across the mutation qualifier CLIs
- **Issue #527** (closed): Reuse each mutation qualifier’s PASS summary when writing its publication

### 2026-11-20

- **PR #529**: docs(asic): record upstream klt-friction filings and the F3 orphan-fix re-check
- **Issue #526** (closed): Record the filed upstream issues for klt friction F4 (ABC control) and F5 (multicycle) in asic/klt-friction.md and the #82 feasibility plan

### 2026-11-19

- **PR #521**: feat: shard (unit) and merge modes for fleet-reachable whole-voice evidence regeneration

### 2026-11-18

- **PR #518**: feat: add per-engine unmapped ltp/stat depth evidence (plan check C4)
- **Issue #516** (closed): Whole-voice feasibility check C4: per-engine Yosys ltp/stat depth for timed-out engines

### 2026-11-17

- **PR #512**: ci: pin setup-uv installer version to 0.13.8 across evidence workflows
- **Issue #514** (closed): Consider a single source of truth for the CI uv version instead of 8 duplicated with: version: pins
- **Issue #510** (closed): CI installs an unpinned uv binary: setup-uv steps declare no version, so the installer floats across all 8 evidence-generating workflows

### 2026-11-16

- **PR #509**: build(deps): Bump astral-sh/setup-uv from 10.3.2 to 10.3.3 in the github-actions group across 1 directory

### 2026-11-15

- **PR #504**: fix(artifacts): anchor estimator sha256 patterns; drive pattern guard and cache from the full allowlist
- **Issue #502** (closed): Two remaining two-schema-era leftovers in artifacts.py: pattern guard hardcodes 2 of 4 schemas, _schema_document cache sized 2
- **PR #505**: refactor: extract require_publication primitive for the ABSENT publication line
- **PR #503**: fix: rebind T1 item 9 evidence klt pin 0.8.0 -> 0.9.2 (inventory, attestation, manifest, report)
- **PR #499**: fix(artifacts): implement schema minLength and police the full _SCHEMA_FILES allowlist
- **PR #498**: spec: land the estimator-qualification schema link via the DR-0013 archive mechanism
- **Issue #500** (closed): Shared check_publication flow sits outside publication inputs digest coverage after the #484 hoist
- **Issue #497** (closed): Residual ABSENT-block copy in select_ci_subset() after the #484 hoist
- **Issue #496** (closed): artifacts._structure silently ignores minLength: 10 declared constraints in estimator-qualification-v1.schema.json never run
- **Issue #493** (closed): T1 item 9 inventory still declares klt 0.8.0 after the CI pin moved to 0.9.2
- **Issue #492** (closed): Land the estimator-qualification schema link in spec/ESTIMATOR-QUALIFICATION.md together with an explicit holdout re-seal decision
- **PR #494**: fix: derive plan-figure comparison precision from the tool, not the plan string
- **PR #491**: chore: bump klt CI pin 0.8.0 -> 0.9.2 and regenerate T1 attestations
- **PR #490**: test: restore run_voice._LUT_TABLES after synth view identity class 2
- **PR #486**: refactor: hoist duplicated check_publication skeleton into one shared helper
- **PR #474**: refactor: make the estimator ledger schema the sole structural authority
- **PR #464**: docs: roadmap as of 2026-11-13
- **Issue #487** (closed): Plan-figure drift guards accept a truncated-precision figure, so 'relative_difference = 0' passes --check
- **Issue #484** (closed): Simplify: hoist duplicated check_publication skeleton across five mutation qualifiers
- **Issue #482** (closed): tests/test_synth_view_identity.py leaves run_voice._LUT_TABLES populated for the rest of the process
- **Issue #470** (closed): Make spec/schemas/estimator-qualification-v1.schema.json live or non-normative: it has a dangling $ref and nothing loads it
- **Issue #467** (closed): Bump the klayout-tools pin from 0.8.0 to the current PyPI release and regenerate the T1 attestations and signoff report
- **PR #489**: refactor: hoist the pinned-Voice DATAFLOW table into one shared source
- **Issue #481** (closed): Hoist the duplicated DATAFLOW table and route list out of the two runtime adapters
- **PR #485**: docs: correct F1 caveat in klt-friction.md — the synthesis view has four rewrite jobs, not two
- **Issue #473** (closed): asic/klt-friction.md: Removable workarounds says synth_view.py has two jobs; it has four
- **PR #483**: feat: record C3 divider-depth proportionality outcome from the committed record
- **PR #479**: test: prove the four synthesis-view rewrites are value-preserving
- **Issue #468** (closed): Check from the committed record whether divider depth explains the measured critical paths (feasibility plan C3)
- **Issue #465** (closed): Add static sample-identity checks for the synthesis-view rewrites (feasibility plan C1, C2; part of #82)

### 2026-11-14

- **PR #477**: refactor: hoist seven near-duplicate signal/timing runtime helpers
- **PR #475**: refactor(tb): fold per-lane loader/ops/simulate/budget scaffold into tb_harness
- **Issue #472** (closed): Deduplicate per-lane scaffold in tb/run_tb.py into the landed tb_harness.py (#383 follow-on)
- **Issue #463** (closed): Finish the signal/timing runtime dedupe #405 started: 7 near-duplicate helper pairs an exact-match diff missed
- **PR #471**: docs: record a 2026-11-14 klt 0.9.2.dev re-check status for friction F1-F12
- **Issue #466** (closed): Re-check klt friction items F1-F12 against a current klt release and record each item's status
- **PR #462**: refactor: give the f32le sidecar codec and trace digest one definition each
- **Issue #461** (closed): Fold vco2_golden.py's duplicate voice_digest and f32le word-packing helpers into the shared modules

### 2026-11-13

- **PR #460**: refactor: share the vector envelope and generate/check driver in golden_vectors
- **Issue #459** (closed): Dedupe the vector-document envelope and generate/check driver across golden generators
- **PR #457**: refactor: share the trace digest and fed-bytes guard in noise_stream_golden
- **Issue #455** (closed): Simplify noise_stream_golden.py: fold missed trace_digest copy into digest.py, drop dead names, dedupe guards

### 2026-11-10

- **Issue #450** (closed): WORK_PLAN regeneration duplicates curated entries (#394/#411/#431)
- **PR #446**: ci: retry apt toolchain install with bounded attempts
- **Issue #445** (closed): ci flake: 'Install Icarus Verilog (PDK-free)' step times out in oneshot-whole-voice
- **PR #442**: chore(deps): bump the github-actions group across 1 directory with 2 updates

### 2026-11-06

- **PR #439**: refactor(tb): parameterize simulate and move it into tb_harness
- **PR #438**: refactor(tb): extract shared harness helpers into tb/tb_harness.py
- **Issue #383** (closed): Split 7,462-line tb/run_tb.py into per-lane modules

### 2026-11-04

- **PR #419**: docs(spec): install ratification keys and propose T1 spec ratification (DR-0016)
- **Issue #418** (closed): Install the two-key ratification path and ratify spec/T1-SPEC.md

### 2026-11-01

- **PR #430**: refactor: share signal/timing mutation worker glue in one family module
- **Issue #429** (closed): Consolidate duplicated Attempt/Harness/run_case_process in signal and timing mutation workers

### 2026-10-31

- **Issue #324** (closed): Turn off Renovate's Dependency Dashboard so the bot issue stays out of the Loom queue

