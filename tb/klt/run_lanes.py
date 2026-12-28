#!/usr/bin/env python3
"""Run the ``klt functional-verification`` RTL lanes and write the evidence record.

One request per lane lives next to this file (``<lane>.request.json``) with a
cocotb module (``test_<lane>.py``); this driver runs each through
``klt functional-verification``, refuses anything that is not a clean pass
(zero tests, skipped tests, a missing ``results.xml`` and a build failure all
read as failure, never as a pass), and assembles
``sim/evidence/functional-verification-modules-v1.json`` with provenance.

  run_lanes.py run --out DIR [--lanes a,b] [--write REPORT] [--compare REPORT]
  run_lanes.py negative-controls --out DIR [--lanes a,b] [--merge REPORT]
  run_lanes.py check [REPORT] [--grade]  # no simulation: hashes and optional klt citations

Exit status: 0 every requested lane passed; 1 a lane failed or an expected
failure did not happen; 3 a required tool (klt, cocotb, iverilog) is missing,
so nothing ran. An unrun check is never a pass.

Needs a ``klt`` release that forwards ``testbench.plusargs`` on the cocotb
path (``klayout-tools`` 0.10.0+, klayout-tools#6906): the ROM-reading DUTs
take their table from ``+lut=`` exactly as under ``tb/run_tb.py``, so no
hashed RTL carries a cocotb-only fallback.

Scope: sample-exact functional agreement of the listed RTL modules with the
frozen fixed-point model's golden vectors, simulated by Icarus Verilog. It
claims no synthesis, SDF, post-route, hardware or sound-fidelity result.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KLT_DIR = Path(__file__).resolve().parent
TB_ROOT = KLT_DIR.parent
ROOT = TB_ROOT.parent
DEFAULT_REPORT = ROOT / "sim/evidence/functional-verification-modules-v1.json"
SCHEMA = "gf180-torchsynth/functional-verification-modules-v1"

#: Files whose uncommitted state invalidates the record (same scope as
#: ``run_tb.EVIDENCE_TREE_SCOPE``; ``sim/reference`` holds the frozen vectors).
TREE_SCOPE = ("tb", "src", "spec/reference", "sim/reference")

#: lane -> repo-relative vector inputs (files, or directories hashed recursively).
_RECEIPT = ["sim/reference/fixed-voice-golden-v1.json",
            "sim/reference/fixed-voice-golden-v1-traces"]
_ANCHOR = "sim/reference/golden-vector-fixed-anchor.json"
_PATCH_VECTORS = [_ANCHOR, "spec/reference/parameter-inventory-v1.json"]
VECTOR_INPUTS = {
    "anchor": [_ANCHOR],
    "adsr": ["sim/reference/adsr-golden-v1"],
    "lfo": ["sim/reference/lfo-vca-golden-v1"],
    "modmatrix": ["sim/reference/mod-matrix-golden-v1",
                  "sim/reference/mod-matrix-golden-v1-traces"],
    "vco": ["sim/reference/sine-vco-golden-v1", *_RECEIPT],
    "vco2": ["sim/reference/square-saw-vco-golden-v1", *_RECEIPT],
    "noise": _RECEIPT,
    "mix": [*_RECEIPT, "spec/reference/directed-voice-v1.json",
            "spec/reference/parameter-inventory-v1.json", "spec/reference/upstream.json",
            "spec/schemas/parameter-inventory-v1.schema.json"],
    "normreplay": _RECEIPT,
    "patch": _PATCH_VECTORS,
    "patch_small": _PATCH_VECTORS,
}

#: lane -> (repo-relative RTL source, exact old text, replacement). Each is a
#: single-site functional fault the lane's vectors must catch.
NEGATIVE_CONTROLS = {
    "anchor": (
        "tb/sv/lut_sine_dut.sv",
        "wire [C2_WIDTH-1:0]      phase_next = phase + phase_step;",
        "wire [C2_WIDTH-1:0]      phase_next = phase + phase_step + 1;",
    ),
    "adsr": (
        "tb/sv/adsr_engine.sv",
        "wire signed [C4_WIDTH-1:0] sustain_eff = sustain_entry;",
        "wire signed [C4_WIDTH-1:0] sustain_eff = -sustain_entry;",
    ),
    "lfo": (
        "tb/sv/lfo_vca_engine.sv",
        "wire signed [24:0] entry_word = negate ? -lut_word : lut_word;",
        "wire signed [24:0] entry_word = lut_word;",
    ),
    "modmatrix": (
        "tb/sv/mod_matrix_engine.sv",
        "C1_SAT_HI = 96'sd8388607;",
        "C1_SAT_HI = 96'sd2097151;",
    ),
    "vco": (
        "tb/sv/sine_vco_engine.sv",
        "wire [C5_INDEX_BITS-1:0] a_index = i[C5_INDEX_BITS-1:0];",
        "wire [C5_INDEX_BITS-1:0] a_index = i[C5_INDEX_BITS-1:0] + 1'b1;",
    ),
    "vco2": (
        "tb/sv/square_saw_vco_engine.sv",
        "wire signed [95:0] right_prod = $signed(s_shape) * $signed(cos2);",
        "wire signed [95:0] right_prod = (96'sd2097152 - $signed(s_shape)) * $signed(cos2);",
    ),
    "noise": (
        "tb/sv/noise_stream_dut.sv",
        "sample_word      <= narrow_value[C1_WIDTH-1:0];",
        "sample_word      <= narrow_value[C1_WIDTH-1:0] + 1'b1;",
    ),
    "mix": (
        "tb/sv/audio_mix_engine.sv",
        "wire signed [95:0] mix_out = mix_eff;",
        "wire signed [95:0] mix_out = mix_eff + 96'sd1;",
    ),
    "patch": (
        "tb/sv/patch_control.sv",
        "b = PATCH_DOMAIN_TAG[(DOMAIN_TAG_LEN*8-1) - c_fed*8 -: 8];",
        "b = 8'h00;",
    ),
    "patch_small": (
        "tb/sv/patch_control.sv",
        "(cap_c != rnd_digest)",
        "(1'b0)",
    ),
    "normreplay": (
        "tb/sv/normalization_replay_engine.sv",
        "if (peak_word > UNITY_INT) begin",
        "if (1'b1) begin",
    ),
}

#: Surfaces this record deliberately does not cover.
DECLARED_GAPS = [
    {
        "item": "whole-voice one-shot top (tb_one_shot_voice)",
        "status": "not covered",
        "owner": "tb/run_voice.py; whole-voice evidence under sim/evidence/",
    },
    {
        "item": "one-shot tail chain (tb_one_shot_tail)",
        "status": "not covered",
        "owner": "tb/run_oneshot.py; sim/evidence/oneshot-tail-chain-*.json",
    },
    {
        "item": "render binding (tb_render_binding)",
        "status": "not covered",
        "owner": "tb/run_tb.py patch / normreplay bind_reject paths",
    },
    {
        "item": "run_tb.py mutation, replay and budget stages",
        "status": "not covered by the cocotb lanes; still gated by tb/run_tb.py",
        "owner": "tb/run_tb.py <lane>",
    },
    {
        "item": "synthesis, SDF back-annotation, post-route simulation",
        "status": "not performed; no such claim is made",
        "owner": "#82, #83",
    },
]


class LaneRefused(Exception):
    """A lane did not produce a trustworthy clean pass."""


def lanes_available() -> list:
    return sorted(
        p.name[: -len(".request.json")] for p in KLT_DIR.glob("*.request.json")
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def request_sources(lane: str) -> list:
    request = json.loads((KLT_DIR / ("%s.request.json" % lane)).read_text("utf-8"))
    return [(KLT_DIR / s).resolve() for s in request["sources"]]


def rtl_files(lane: str) -> list:
    sources = request_sources(lane)
    # Icarus reads the generated table through patch_control's `include.
    patch_source = ROOT / "tb/sv/patch_control.sv"
    if patch_source in sources:
        sources.append(patch_source.with_name("gf180_patch_table.svh"))
    return sources


def vector_files(lane: str) -> list:
    files = []
    for entry in VECTOR_INPUTS.get(lane, []):
        path = ROOT / entry
        files.extend(
            sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        )
    return files


def _references(tree: ast.AST) -> tuple:
    """``(shared-core names, lane modules)`` that ``tree`` reaches into.

    An attribute of ``rt`` or ``run_tb`` (in the lanes) or of ``_core``
    (``tb/lane_*.py`` calling back into ``run_tb``) names a shared-core
    symbol; an attribute of, or ``from`` import of, a ``lane_*`` module names
    that module directly.
    """
    names, modules = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in ("rt", "run_tb", "_core"):
                names.add(node.attr)
            elif node.value.id.startswith("lane_"):
                modules.add(node.value.id)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("lane_"):
            modules.add(node.module)
    return names, modules


def harness_files(lane: str) -> list:
    """The harness files whose content can decide ``lane``'s verdict.

    Always the cocotb helpers, ``run_tb.py`` and ``tb_harness.py``; of the
    ``tb/lane_*.py`` modules only those the lane reaches, so that an edit to
    an unrelated one does not stale this lane's record. Reach is read from the
    source: the lane's test module (and local helpers it imports), then
    through ``run_tb``'s re-exports and definitions, then each reached
    module's own references. A name ``run_tb`` does not bind at top level
    cannot be traced, so every lane module is then hashed.
    """

    def parse(path: Path) -> ast.Module:
        return ast.parse(path.read_text("utf-8"), filename=str(path))

    core = {}  # run_tb top-level name -> lane module name, or defining node
    for node in parse(TB_ROOT / "run_tb.py").body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                core[alias.asname or alias.name] = getattr(node, "module", None) or alias.name
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            core[node.name] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in getattr(node, "targets", None) or [node.target]:
                if isinstance(target, ast.Name):
                    core[target.id] = node

    helpers = {KLT_DIR / "klt_lane.py"}
    roots = [KLT_DIR / ("test_%s.py" % lane)]
    names, modules = set(), set()
    while roots:
        tree = parse(roots.pop())
        found_names, found_modules = _references(tree)
        names |= found_names
        modules |= found_modules
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    path = KLT_DIR / ("%s.py" % alias.name)
                    if path.is_file() and path not in helpers:
                        helpers.add(path)
                        roots.append(path)

    seen_names, seen_modules = set(), set()
    while names - seen_names or modules - seen_modules:
        for name in names - seen_names:
            seen_names.add(name)
            bound = core.get(name)
            if bound is None:
                modules |= {p.stem for p in TB_ROOT.glob("lane_*.py")}
            elif isinstance(bound, str):
                if bound.startswith("lane_"):
                    modules.add(bound)
            else:
                # Locals sharing a core name (``mix``, ``vco``) count too:
                # over-including is the safe direction for a freshness hash.
                used = {n.id for n in ast.walk(bound) if isinstance(n, ast.Name)}
                found_names, found_modules = _references(bound)
                names |= (used & set(core)) | found_names
                modules |= found_modules | {u for u in used if u.startswith("lane_")}
        for module in modules - seen_modules:
            seen_modules.add(module)
            found_names, found_modules = _references(parse(TB_ROOT / ("%s.py" % module)))
            names |= found_names
            modules |= found_modules

    return [
        *sorted(helpers),
        *(TB_ROOT / ("%s.py" % m) for m in sorted(modules)),
        TB_ROOT / "run_tb.py",
        TB_ROOT / "tb_harness.py",
    ]


def lane_identity(lane: str) -> dict:
    """Hashes of everything that determines the lane's verdict."""
    return {
        "request_sha256": sha256_file(KLT_DIR / ("%s.request.json" % lane)),
        "test_module_sha256": sha256_file(KLT_DIR / ("test_%s.py" % lane)),
        "harness_sha256": {rel(p): sha256_file(p) for p in harness_files(lane)},
        "rtl_sha256": {rel(p): sha256_file(p) for p in rtl_files(lane)},
        "vector_sha256": {rel(p): sha256_file(p) for p in vector_files(lane)},
    }


def check_pass(report: dict) -> None:
    """Refuse a report without a clean, non-vacuous test verdict."""
    if report.get("error"):
        raise LaneRefused("klt error: %s" % report["error"].get("message"))
    tests = report.get("tests") or []
    count = report.get("test_count")
    if report.get("status") != "pass":
        names = [t["name"] for t in tests if t.get("status") != "passed"]
        raise LaneRefused("status %r (non-passing tests: %s)" % (report.get("status"), names))
    if not count or count != len(tests):
        raise LaneRefused("test_count %r does not match %d reported tests" % (count, len(tests)))
    if report.get("passed_count") != count or report.get("failed_count") or report.get(
        "skipped_count"
    ) or any(t.get("status") != "passed" for t in tests):
        raise LaneRefused("not every test passed: %s" % {
            k: report.get(k) for k in ("passed_count", "failed_count", "skipped_count")
        })


def verdict(report: dict, results_xml: Path | None) -> None:
    """Require a clean pass backed by a nonempty results file."""
    check_pass(report)
    if results_xml is None or not results_xml.is_file() or results_xml.stat().st_size == 0:
        raise LaneRefused("results.xml is missing or empty")


def results_xml_file(report: dict, outdir: Path) -> tuple:
    """Locate ``results.xml``; return ``(path, sha256 hex)`` or refuse.

    ``klt`` 0.10 (report schema 4) names the file as a ``{path, scope,
    sha256}`` envelope whose ``path`` is ``null`` for an output directory
    outside the repo, so the file is found by klt's own layout
    (``results_<engine>.xml``) and its digest must equal the envelope's.
    """
    env = report.get("environment") or {}
    envelope = env.get("results_xml")
    engine = env.get("engine") or report.get("engine")
    if not isinstance(envelope, dict) or not engine:
        raise LaneRefused("report carries no results.xml envelope (klt < 0.10?)")
    path = outdir / ("results_%s.xml" % engine)
    digest = sha256_file(path) if path.is_file() else None
    want = (envelope.get("sha256") or "").removeprefix("sha256:")
    if want and digest != want:
        raise LaneRefused(
            "results.xml digest %s differs from the report's %s" % (digest, want)
        )
    return path, digest


def tool_versions() -> dict:
    out = {}
    iverilog = shutil.which("iverilog")
    out["iverilog"] = (
        subprocess.run([iverilog, "-V"], capture_output=True, text=True).stdout.splitlines()[0]
        if iverilog
        else None
    )
    klt = shutil.which("klt")
    out["klt"] = (
        subprocess.run([klt, "--version"], capture_output=True, text=True).stdout.strip()
        if klt
        else None
    )
    out["python"] = sys.version.split()[0]
    return out


def git_identity() -> dict:
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    head = git("rev-parse", "HEAD")
    dirty = bool(git("status", "--porcelain", "--", *TREE_SCOPE))
    return {"git_head": head, "git_tree_dirty": dirty}


def run_klt(request: Path, outdir: Path) -> dict:
    # The resolved binary, so the log names the klt that produced the verdict.
    command = [
        shutil.which("klt") or "klt", "functional-verification", str(request),
        "-o", str(outdir), "--format", "json",
    ]
    print("+ " + " ".join(command), flush=True)
    done = subprocess.run(command, capture_output=True, text=True)
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError:
        raise LaneRefused(
            "klt produced no JSON (exit %d): %s" % (done.returncode, done.stderr[-2000:])
        )


def require_tools() -> None:
    missing = [t for t in ("klt", "iverilog") if shutil.which(t) is None]
    if missing:
        print("ERROR: %s not on PATH; nothing ran. An unrun check is never a pass." % missing)
        raise SystemExit(3)


def fresh_lane_dir(out: Path, lane: str, prefix: str = "") -> Path:
    if lane not in lanes_available():
        raise LaneRefused("unregistered lane %r" % lane)
    outdir = out / (prefix + lane)
    try:
        shutil.rmtree(outdir)
    except FileNotFoundError:
        pass
    except OSError as error:
        raise LaneRefused("cannot clean %s: %s" % (outdir, error)) from error
    outdir.mkdir(parents=True)
    return outdir


def run_lane(lane: str, out: Path) -> dict:
    outdir = fresh_lane_dir(out, lane)
    report = run_klt(KLT_DIR / ("%s.request.json" % lane), outdir)
    env = report.get("environment") or {}
    results_xml, digest = results_xml_file(report, outdir)
    verdict(report, results_xml)
    record = {
        "lane": lane,
        "status": "pass",
        "test_count": report["test_count"],
        "tests": [
            {"name": t["name"], "status": t["status"], "sim_time_ns": t.get("sim_time_ns")}
            for t in report["tests"]
        ],
        "engine": env.get("engine"),
        "engine_version": env.get("engine_version"),
        "cocotb_version": env.get("cocotb_version"),
        "plusargs": env.get("plusargs"),
        "results_xml_sha256": digest,
        "klt_report": report,
    }
    record.update(lane_identity(lane))
    return record


def assemble(lane_records: list, negative_controls: list) -> dict:
    tools = tool_versions()
    cocotb = {r["cocotb_version"] for r in lane_records}
    tools["cocotb"] = sorted(cocotb)[0] if len(cocotb) == 1 else sorted(cocotb)
    return {
        "schema": SCHEMA,
        "scope": (
            "Sample-exact functional agreement of the listed RTL modules with the "
            "frozen fixed-point model's golden vectors under Icarus Verilog, driven "
            "by cocotb through `klt functional-verification`. No synthesis, SDF, "
            "post-route, hardware or sound-fidelity claim is made."
        ),
        "result": "pass" if lane_records else "empty",
        "identity": {**git_identity(), "tools": tools},
        "lanes": lane_records,
        "negative_controls": negative_controls,
        "declared_gaps": DECLARED_GAPS,
    }


def stable_view(record: dict) -> dict:
    """The deterministic part of a record (what ``--compare`` and ``check`` pin)."""
    return {
        lane["lane"]: {
            k: lane[k]
            for k in ("status", "test_count", "request_sha256", "test_module_sha256",
                      "harness_sha256", "rtl_sha256", "vector_sha256")
        } | {"tests": [(t["name"], t["status"]) for t in lane["tests"]]}
        for lane in record["lanes"]
    }


def control_definition(lane: str) -> dict:
    source, old, new = NEGATIVE_CONTROLS[lane]
    return {"lane": lane, "mutated_source": source, "mutation": {"old": old, "new": new},
            "expected": "fail"}


def check_controls(controls, lanes: list) -> list:
    if not isinstance(controls, list) or not all(isinstance(c, dict) for c in controls):
        return ["negative_controls must be a list of control results"]
    by_lane = {c["lane"]: c for c in controls if isinstance(c.get("lane"), str)}
    if len(by_lane) != len(controls) or sorted(by_lane) != lanes:
        return ["expected one negative control per registered lane"]
    problems = []
    for name in lanes:
        control = by_lane[name]
        if (name not in NEGATIVE_CONTROLS or control.get("detected") is not True
                or control.get("observed") != "fail"
                or any(control.get(k) != v for k, v in control_definition(name).items())):
            problems.append("%s: missing detection of the registered mutation" % name)
    return problems


def check_record(path: Path) -> list:
    """Static freshness: committed hashes must equal the current tree. No sim."""
    record = json.loads(path.read_text("utf-8"))
    problems = []
    if record.get("schema") != SCHEMA:
        problems.append("schema is %r" % record.get("schema"))
    lanes = record.get("lanes", [])
    names = sorted(lane["lane"] for lane in lanes)
    available = lanes_available()
    problems.extend(check_controls(record.get("negative_controls"), available))
    if names != available:
        problems.append("record lanes %s != requests on disk %s" % (names, available))
    for lane in lanes:
        name = lane["lane"]
        native = lane.get("klt_report")
        if not isinstance(native, dict):
            problems.append("%s: missing native klt report" % name)
        else:
            try:
                check_pass(native)
                reported_tests = [(test["name"], test["status"]) for test in native["tests"]]
                recorded_tests = [(test["name"], test["status"]) for test in lane["tests"]]
                if (native.get("testbench") != "test_" + name
                        or native["status"] != lane.get("status")
                        or native["test_count"] != lane.get("test_count")
                        or reported_tests != recorded_tests):
                    raise LaneRefused("native report disagrees with the lane summary")
                xml = (native.get("environment") or {}).get("results_xml")
                digest = lane.get("results_xml_sha256") or ""
                if (not isinstance(xml, dict) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or xml.get("sha256") != "sha256:" + digest):
                    raise LaneRefused("native report disagrees with the results.xml digest")
            except (LaneRefused, KeyError, AttributeError, TypeError) as error:
                problems.append("%s: %s" % (name, error))
        if name in available:
            now = lane_identity(name)
            for key, value in now.items():
                if lane.get(key) != value:
                    problems.append("%s: %s is stale against the tree" % (name, key))
    if record.get("identity", {}).get("git_tree_dirty"):
        problems.append("record was produced from a dirty tree")
    return problems


def grade_record(path: Path) -> None:
    """Exercise the actual digital item 5 grader against each native envelope."""
    klt = shutil.which("klt")
    if klt is None:
        raise LaneRefused("klt is required for --grade")
    lanes = json.loads(path.read_text("utf-8"))["lanes"]
    manifest = {
        "block": "gf180-torchsynth-module-verification",
        "kind": "digital",
        "evidence": {"5": [
            {
                "file": str(path.resolve()),
                "pointer": "/lanes/%d/klt_report" % index,
                "request": rel(KLT_DIR / ("%s.request.json" % lane["lane"])),
            }
            for index, lane in enumerate(lanes)
        ]},
    }
    done = subprocess.run(
        [klt, "signoff", "--manifest", "-", "--repo-root", str(ROOT), "--format", "json"],
        cwd=ROOT, input=json.dumps(manifest), capture_output=True, text=True,
    )
    if done.returncode != 3:
        raise LaneRefused("klt signoff exited %d: %s" % (done.returncode, done.stderr.strip()))
    try:
        item = next(item for item in json.loads(done.stdout)["items"] if item["id"] == 5)
    except (ValueError, KeyError, TypeError, StopIteration) as error:
        raise LaneRefused("klt signoff returned no item 5 verdict") from error
    citations = item.get("citations_graded", [])
    if (len(citations) != len(lanes) or any(c.get("status") != "met" for c in citations)
            or item.get("status") != "unmet" or item.get("reason") != "partial_coverage"
            or item.get("detail", {}).get("missing_kinds") != ["sta"]):
        raise LaneRefused("unexpected item 5 grade: %s" % {
            key: item.get(key) for key in ("status", "reason", "detail", "citations_graded")
        })
    print("klt accepted all %d functional citations. Item 5 still requires STA." % len(lanes))


def cmd_run(args) -> int:
    require_tools()
    out = Path(args.out).resolve()
    records, failed = [], []
    for lane in args.lanes:
        try:
            records.append(run_lane(lane, out))
            print("LANE %s: PASS" % lane, flush=True)
        except LaneRefused as error:
            print("LANE %s: FAILED -- %s" % (lane, error), flush=True)
            failed.append(lane)
    record = assemble(records, [])
    if failed:
        record["result"] = "fail"
        record["failed_lanes"] = failed
    if args.write and not failed:
        Path(args.write).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if args.compare and not failed:
        want = stable_view(json.loads(Path(args.compare).read_text("utf-8")))
        got = stable_view(record)
        if want != got:
            for lane in sorted(set(want) | set(got)):
                if want.get(lane) != got.get(lane):
                    print("COMPARE: lane %s differs from %s" % (lane, args.compare))
            return 1
        print("COMPARE: fresh run matches %s" % args.compare)
    return 1 if failed else 0


def cmd_negative(args) -> int:
    require_tools()
    out = Path(args.out).resolve()
    if args.merge:
        path = Path(args.merge)
        record = json.loads(path.read_text("utf-8"))
        if sorted(args.lanes) != sorted(entry["lane"] for entry in record["lanes"]):
            print("--merge requires controls for exactly the lanes in the target report")
            return 1
    results, bad = [], []
    for lane in args.lanes:
        source, old, new = NEGATIVE_CONTROLS[lane]
        text = (ROOT / source).read_text("utf-8")
        if text.count(old) != 1:
            print("NEGATIVE %s: mutation site not found exactly once in %s" % (lane, source))
            bad.append(lane)
            continue
        try:
            work = fresh_lane_dir(out, lane, prefix="negative-")
        except LaneRefused as error:
            print("NEGATIVE %s: %s" % (lane, error))
            bad.append(lane)
            continue
        (work / "rtl").mkdir()
        mutated = work / "rtl" / Path(source).name
        mutated.write_text(text.replace(old, new), encoding="utf-8")
        request = json.loads((KLT_DIR / ("%s.request.json" % lane)).read_text("utf-8"))
        request["sources"] = [
            str(mutated) if (KLT_DIR / s).resolve() == (ROOT / source).resolve()
            else str((KLT_DIR / s).resolve())
            for s in request["sources"]
        ]
        request["testbench"]["search_path"] = str(KLT_DIR)
        if request.get("options", {}).get("includes"):
            request["options"]["includes"] = [
                str((KLT_DIR / i).resolve()) for i in request["options"]["includes"]
            ]
        request_path = work / "mutant.request.json"
        request_path.write_text(json.dumps(request), encoding="utf-8")
        try:
            report = run_klt(request_path, work / "out")
        except LaneRefused as error:
            report = {"status": "error", "error": str(error)}
        detected = report.get("status") == "fail" and report.get("failed_count", 0) >= 1
        print("NEGATIVE %s: %s" % (lane, "DETECTED (test failed)" if detected else "NOT DETECTED"))
        results.append({
            **control_definition(lane), "observed": report.get("status"), "detected": detected,
        })
        if not detected:
            bad.append(lane)
    if args.merge and not bad:
        record["negative_controls"] = results
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 1 if bad else 0


def cmd_check(args) -> int:
    path = Path(args.report)
    problems = check_record(path)
    for problem in problems:
        print("STALE/INVALID: " + problem)
    if not problems:
        print("record is fresh against the tree")
        if args.grade:
            try:
                grade_record(path)
            except LaneRefused as error:
                print("GRADE FAILED: %s" % error)
                return 1
    return 1 if problems else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--out", required=True)
    run.add_argument("--lanes")
    run.add_argument("--write")
    run.add_argument("--compare")
    run.set_defaults(func=cmd_run)
    neg = sub.add_parser("negative-controls")
    neg.add_argument("--out", required=True)
    neg.add_argument("--lanes")
    neg.add_argument("--merge")
    neg.set_defaults(func=cmd_negative)
    chk = sub.add_parser("check")
    chk.add_argument("report", nargs="?", default=str(DEFAULT_REPORT))
    chk.add_argument("--grade", action="store_true", help="verify item 5 citations with klt signoff")
    chk.set_defaults(func=cmd_check)
    args = parser.parse_args(argv)
    if args.cmd in ("run", "negative-controls"):
        available = lanes_available()
        if args.cmd == "negative-controls":
            available = [lane for lane in available if lane in NEGATIVE_CONTROLS]
        selected = available if args.lanes is None else args.lanes.split(",")
        if not selected or any(lane not in available for lane in selected):
            parser.error("--lanes must name registered lanes: %s" % ",".join(available))
        if len(set(selected)) != len(selected):
            parser.error("--lanes must list each lane at most once")
        args.lanes = selected
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
