#!/usr/bin/env python3
"""Issue #82: map the WHOLE one-shot voice to gf180mcu cells, engine by engine.

``python3 tools/synth_voice_map.py run [--workdir DIR] [--jobs 4]``

``tools/synthesize_oneshot.py`` records that ``klt synthesize`` could not map
the whole voice (or 6 of its 10 engines) inside a 300 s Yosys bound. This tool
keeps that bound per Yosys process and changes only how the same derived RTL
view (``tools/synth_view.py``) is mapped:

* each engine is mapped ONCE and instantiated as often as the top asks;
* each inferred memory / ROM is moved into its own module before mapping, so
  its size is measured apart from arithmetic and ABC never sees both at once;
* Yosys' technology-blind ABC pass is skipped (one ABC run, against the
  liberty, with the script in ``ABC_LOGIC``) and multipliers use ``booth``;
* the top's own glue is mapped with the engines as opaque instances, and the
  result is written out as one hierarchical whole-voice netlist.

Every engine is then compared with its RTL view under the same random stimulus
(RTL in Icarus, netlist in Verilator from the liberty cell functions), and
``klt sta`` times each engine and the whole voice at three corners with the
constraints of the first record. A step that did not run is recorded as such, never as a pass.

This is *synthesis feasibility*: cell area before placement, no wires, no
clock tree, no layout, no signoff. The random comparison checks mapping, not
the sample-exact evidence of #79, which still covers ``tb/sv`` only.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import synth_view  # noqa: E402
import synthesize_oneshot as so  # noqa: E402

SCHEMA = "gf180-torchsynth/whole-voice-map-v1"
DEFAULT_WORKDIR = ROOT / "asic" / "build" / "map"
DEFAULT_RECORD = ROOT / "asic" / "evidence" / "oneshot-whole-voice-map-v1.json"
YOSYS_TIMEOUT_S = 300
SIM_TIMEOUT_S = 300
TOP = so.TOP
SIM_CYCLES = 3000
MIN_DISTINCT_ROWS = 20
WALK_START = 120  # cycle at which the upsample walk starts
LIB = so.CELL_LIBRARY

#: engine -> (sources, instances in the top)
ENGINES = {
    "adsr_engine": (["adsr_engine.sv"], 6),
    "lfo_vca_engine": (["lfo_vca_engine.sv"], 2),
    "mod_matrix_engine": (["mod_matrix_engine.sv"], 1),
    "upsample_engine": (["upsample_engine.sv"], 5),
    "sine_vco_engine": (["sine_vco_engine.sv"], 1),
    "square_saw_vco_engine": (["quarter_wave_lut.sv", "square_saw_vco_engine.sv"], 1),
    "noise_stream_dut": (["noise_stream_dut.sv"], 1),
    "audio_mix_engine": (["audio_mix_engine.sv"], 1),
    "normalization_replay_engine": (["normalization_replay_engine.sv"], 1),
}
#: Engines whose ROM / column memory is split into its own ``<engine>_mem`` module.
MEMORY_ENGINES = ("lfo_vca_engine", "upsample_engine", "sine_vco_engine",
                  "square_saw_vco_engine")
#: Parameters that only label an instance (no synthesized logic reads them);
#: dropped so that one mapped module serves every instance.
LABEL_PARAMETERS = (" #(.INST_ID(ga))", " #(.INST_ID(gl))", " #(.ROUTE_ID(gu))")
#: Conformance-only operation counters, deleted in the ``no_counters`` variant.
COUNTER_PORTS = ("op_*", "out_count", "out_index")

ABC_LOGIC = ("strash;ifraig;dc2;strash;&get,-n;&dch,-f;&nf,-R,10,-a,10;&put;"
             "buffer,-N,16;upsize;dnsize;stime,-p")
ABC_MEMORY = "strash;&get,-n;&dch,-f;&nf,-p,-R,10,-a,10;&put;buffer,-N,16;upsize;dnsize;stime,-p"
#: ABC's ``buffer`` leaves register outputs and module inputs unbuffered, and the
#: column read mux puts 10,584 loads on one; ``limit_fanout`` adds those trees.
MAX_FANOUT = 16
FANOUT_BUFFER = LIB + "__buf_4"
#: Delay cells are not logic; keep ABC from picking one.
DONT_USE = LIB + "__dly*"

# wafer-space/gf180mcu-project-template, librelane/slots/slot_*.yaml (um).
SLOT_SOURCE = ("wafer-space/gf180mcu-project-template@"
               "64d27127cdd64d12468e866a831aa6714f2be50a librelane/slots/")
SLOTS = {
    "0p5x0p5 (quarter)": ((1936, 2531), (442, 442, 1494, 2089)),
    "0p5x1 (half, tall)": ((1936, 5122), (442, 442, 1494, 4680)),
    "1x0p5 (half, wide)": ((3932, 2531), (442, 442, 3490, 2089)),
    "1x1 (full)": ((3932, 5122), (442, 442, 3490, 4680)),
}


class MapError(RuntimeError):
    pass


def liberty(corner: str = so.SYNTH_CORNER) -> Path:
    return (so.PDK_ROOT / so.PDK_VARIANT / "libs.ref" / LIB / "lib"
            / ("%s__%s.lib" % (LIB, corner))).resolve()


def engine_script(engine: str, src: str, out: str, lib: str, variant: str) -> str:
    files = " ".join("%s/%s" % (src, n) for n in [so.PKG] + ENGINES[engine][0])
    drop = ""
    if variant == "no_counters":
        drop = "delete -output %s\n" % " ".join("%s/w:%s" % (engine, p) for p in COUNTER_PORTS)
    split = light = ""
    if engine in MEMORY_ENGINES:
        split = "submod -name %s_mem t:$mem_v2\n" % engine
        light = "abc -liberty %s -dont_use %s -script +%s %s_mem\n" % (
            lib, DONT_USE, ABC_MEMORY, engine)
    abc = "abc -liberty %s -dont_use %s -script +%s %s\n" % (lib, DONT_USE, ABC_LOGIC, engine)
    return f"""\
read_verilog -nomem2reg {files}
hierarchy -check -top {engine}
proc; flatten; opt_clean
{drop}opt_expr; opt_clean; check -assert; opt -nodffe -nosdff; fsm; opt; wreduce; peepopt; opt_clean
alumacc; share -fast; opt; memory -nomap; opt_clean
tee -q -o {out}_memories.txt select -list t:$mem_v2
tee -q -o {out}_coarse.json stat -json
{split}opt -fast -full; memory_map; opt -undriven -fine; booth; techmap; opt -fast; opt_clean
dfflibmap -liberty {lib}
opt_clean
{abc}{light}setundef -zero
hilomap -hicell {LIB}__tieh Z -locell {LIB}__tiel ZN
opt_clean -purge
read_liberty -lib -ignore_miss_func {lib}
check -mapped -assert
write_verilog -noattr {out}.v
"""


def stat_script(top: str, out: str, lib: str) -> str:
    return f"""\
read_liberty -lib -ignore_miss_func {lib}
read_verilog {out}.v
hierarchy -check -top {top}
check -mapped -assert
tee -q -o {out}_stat.json stat -liberty {lib} -hierarchy -json -top {top}
"""


def limit_fanout(text: str) -> tuple:
    """Buffer trees on every net (but the clock) with more than MAX_FANOUT cell loads.

    Returns the new netlist text and the number of buffers added.
    """
    added = 0
    modules = re.split(r"(?m)(?<=^endmodule)$", text)
    instance = re.compile(r"(?ms)^  (%s__\w+) (\S+) \((.*?)\);$" % re.escape(LIB))
    outputs = ("Z", "ZN", "Q", "QN", "CO", "S")
    for index, module in enumerate(modules):
        loads = {}
        for cell in instance.finditer(module):
            if "__mux" in cell[1]:
                is_output = ("Z",)  # S is the select input of a mux
            else:
                is_output = outputs
            for pin in re.finditer(r"\.(\w+)\(([^()]+)\)", cell[3]):
                net = pin[2].strip()
                if pin[1] not in is_output and net != "clk":
                    loads.setdefault(net, []).append(
                        (cell.start(3) + pin.start(2), cell.start(3) + pin.end(2)))
        edits, cells = [], []
        for net, pins in loads.items():
            if len(pins) <= MAX_FANOUT:
                continue
            # Leaves first: each level drives the one before it.
            level = []
            for start in range(0, len(pins), MAX_FANOUT):
                level.append("_fo%d_" % (added + len(level)))
                edits += [(a, b, level[-1]) for a, b in pins[start:start + MAX_FANOUT]]
            added += len(level)
            while len(level) > MAX_FANOUT:
                upper = []
                for start in range(0, len(level), MAX_FANOUT):
                    upper.append("_fo%d_" % (added + len(upper)))
                    cells += [(name, upper[-1]) for name in level[start:start + MAX_FANOUT]]
                added += len(upper)
                level = upper
            cells += [(name, net) for name in level]
        for a, b, name in sorted(edits, reverse=True):
            module = module[:a] + name + module[b:]
        block = "".join("  wire %s;\n" % out for out, _in in cells) + "".join(
            "  %s buf%s (\n    .I(%s),\n    .Z(%s)\n  );\n" % (FANOUT_BUFFER, out, net, out)
            for out, net in cells)
        if cells:
            module = module[:module.rindex("endmodule")] + block + "endmodule"
        modules[index] = module
    return "".join(modules), added


def top_script(src_top: str, pkg: str, netlists: list, out: str, lib: str) -> str:
    return f"""\
read_liberty -lib -ignore_miss_func {lib}
read_verilog {' '.join(netlists)}
read_verilog {pkg} {src_top}
hierarchy -check -top {TOP}
select -module {TOP}
proc; opt_expr; techmap
abc -liberty {lib} -dont_use {DONT_USE} -script +{ABC_MEMORY}
select -clear
hilomap -hicell {LIB}__tieh Z -locell {LIB}__tiel ZN {TOP}
opt_clean {TOP}
check -mapped -assert
tee -q -o {out}_stat.json stat -liberty {lib} -hierarchy -json -top {TOP}
write_verilog -noattr {out}.v
"""


def strip_labels(text: str) -> str:
    for label in LABEL_PARAMETERS:
        if text.count(label) != 1:
            raise MapError("expected exactly one %r in the top" % label)
        text = text.replace(label, "")
    return text


def run_yosys(script: str, name: str, work: Path) -> dict:
    path, log = work / (name + ".ys"), work / (name + ".log")
    path.write_text(script, encoding="utf-8")
    started = time.monotonic()
    proc = subprocess.Popen(["yosys", "-q", "-l", str(log), "-s", str(path)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=YOSYS_TIMEOUT_S)
        status = "ok" if proc.returncode == 0 else "error"
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)  # yosys-abc is in the same group
        output, _ = proc.communicate()
        status = "timeout"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    # Yosys can exit 0 after ABC refused a command, leaving an unoptimised or
    # empty result; treat any ABC error as a failed run.
    abc_errors = re.findall(r"^ABC: (?:\*\* cmd error.*|Error:.*)$", text, re.M)
    if status == "ok" and abc_errors:
        status = "error"
    result = {"status": status, "elapsed_s": round(time.monotonic() - started, 1)}
    if status != "ok":
        result["message"] = (abc_errors or [(output or "").strip()[-400:]])[0]
    return result


def read_stat(path: Path) -> dict:
    """Local (not rolled-up) cells and area of every module in a Yosys stat."""
    modules = {}
    for name, mod in json.loads(path.read_text(encoding="utf-8"))["modules"].items():
        cells = {t: (int(c["local_count"]), float(c["local_area"]))
                 for t, c in (mod.get("num_cells_by_type") or {}).items()
                 if t.startswith(LIB) and int(c["local_count"])}
        flops = [c for t, c in cells.items() if "__dff" in t or "__sdff" in t]
        latches = [c for t, c in cells.items() if "__lat" in t]
        modules[name.lstrip("\\")] = {
            "cells": sum(n for n, _a in cells.values()),
            "flip_flops": sum(n for n, _a in flops), "latches": sum(n for n, _a in latches),
            "area_um2": round(sum(a for _n, a in cells.values()), 1),
            "sequential_area_um2": round(sum(a for _n, a in flops + latches), 1),
        }
    return modules


def map_engine(engine: str, variant: str, work: Path, src: Path, lib: Path) -> dict:
    name = engine if variant == "full" else "%s__%s" % (engine, variant)
    result = run_yosys(engine_script(engine, so.rel(src), so.rel(work / name), str(lib), variant),
                       name, work)
    if result["status"] == "ok":
        netlist = work / (name + ".v")
        text, result["fanout_buffers_added"] = limit_fanout(netlist.read_text(encoding="utf-8"))
        netlist.write_text(text, encoding="utf-8")
        check = run_yosys(stat_script(engine, so.rel(work / name), str(lib)), name + "_stat", work)
        if check["status"] != "ok":
            return check
        result["modules"] = read_stat(work / (name + "_stat.json"))
        result["area_um2"] = round(sum(m["area_um2"] for m in result["modules"].values()), 1)
        result["cells"] = sum(m["cells"] for m in result["modules"].values())
        result["memories"] = (work / (name + "_memories.txt")).read_text().split()
        result["netlist_sha256"] = so.sha256_file(work / (name + ".v"))
    return result


# --- random lockstep comparison -------------------------------------------------
def module_ports(engine: str, work: Path, src: Path) -> list:
    out = work / (engine + "_ports.json")
    files = " ".join(so.rel(src / n) for n in [so.PKG] + ENGINES[engine][0])
    done = so.sh(["yosys", "-q", "-p", "read_verilog -nomem2reg %s; hierarchy -top %s; proc; write_json %s"
                  % (files, engine, so.rel(out))], cwd=ROOT, timeout=YOSYS_TIMEOUT_S)
    if done.returncode:
        raise MapError(done.stderr[-400:])
    ports = json.loads(out.read_text())["modules"][engine]["ports"]
    return [(n, p["direction"], len(p["bits"])) for n, p in ports.items()]


def stimulus(ports: list, cycles: int, seed: int = 82) -> list:
    """One hex word per cycle. Controls are biased so that engines really run."""
    rng = random.Random(seed)
    rows = []
    held = {}
    for c in range(cycles):
        word = ""
        for name, _d, width in ports:
            if name == "rst":
                value = int(c < 4)
            elif name in ("trigger", "start", "mix_done", "abort", "bind_reject", "noise_in_done"):
                value = int(c == 6 and name in ("trigger", "start")
                            or c > 6 and rng.random() < 0.01)
            elif name == "go":
                value = int(c >= WALK_START and (c - WALK_START) % 200 == 0)
            elif name == "load":
                value = int(8 <= c < WALK_START)
            elif name == "load_index":
                value = (c - 8) % 1764 if c >= 8 else 0
            elif name in ("en", "mix_valid", "byte_valid"):
                # Enabled throughout the column load, so that no stored word
                # is left unknown when the walk starts.
                value = int(c <= WALK_START or rng.random() < 0.9)
            else:
                # A new word with a random magnitude, held for a few cycles on
                # the wide operands so a trigger and its run see varied scales.
                if c % 8 == 0 or width <= 32:
                    held[name] = rng.getrandbits(width) >> rng.randrange(width)
                    if width > 1 and rng.random() < 0.25:
                        held[name] = (-held[name]) & ((1 << width) - 1)
                value = held[name]
            word += format(value, "0%db" % width)
        rows.append(format(int(word, 2), "x"))
    return rows


def bench(engine: str, ports: list, cycles: int, stim: str) -> str:
    inputs = [p for p in ports if p[1] == "input" and p[0] != "clk"]
    outputs = [p for p in ports if p[1] == "output"]
    total = sum(w for _n, _d, w in inputs)
    lines = ["`timescale 1ns/1ps", "module tb;", "reg clk = 0;",
             "reg [%d:0] stim [0:%d]; reg [%d:0] s;" % (total - 1, cycles - 1, total - 1)]
    hi, conns = total - 1, [".clk(clk)"]
    for name, _d, width in inputs:
        conns.append(".%s(s[%d:%d])" % (name, hi, hi - width + 1))
        hi -= width
    for name, _d, width in outputs:
        lines.append("wire [%d:0] o_%s;" % (width - 1, name))
        conns.append(".%s(o_%s)" % (name, name))
    lines += ["%s dut (%s);" % (engine, ", ".join(conns)), "integer c;", "initial begin",
              '  $readmemh("%s", stim); s = stim[0];' % stim,
              "  for (c = 0; c < %d; c = c + 1) begin" % cycles,
              "    s = stim[c]; #500; clk = 1; #500;",
              '    $display("%s", %s);' % (" ".join(["%b"] * len(outputs)),
                                           ", ".join("o_" + n for n, _d, _w in outputs)),
              "    clk = 0;", "  end", "  $finish;", "end", "endmodule"]
    return "\n".join(lines) + "\n"


def compare_rows(rtl: list, gate: list) -> dict:
    """Bit comparison; only bits the RTL itself leaves unknown are skipped."""
    compared = unknown = mismatched = 0
    first = None
    distinct = set()
    if len(rtl) != len(gate):
        return {"status": "error", "message": "row counts %d / %d" % (len(rtl), len(gate))}
    for index, (a, b) in enumerate(zip(rtl, gate)):
        distinct.add(a)
        if len(a) != len(b):
            return {"status": "error", "message": "row width at cycle %d" % index}
        for x, y in zip(a, b):
            if x == " ":
                continue
            if x in "xz":
                unknown += 1
            else:
                compared += 1
                if x != y:
                    mismatched += 1
                    first = index if first is None else first
    # Outputs that hardly move prove nothing, so they are not a pass.
    good = compared and not mismatched and len(distinct) >= MIN_DISTINCT_ROWS
    return {"status": "pass" if good else "fail", "cycles": len(rtl),
            "bits_compared": compared, "bits_unknown_in_rtl": unknown,
            "bits_mismatched": mismatched, "first_mismatch_cycle": first,
            "distinct_output_rows": len(distinct)}


def lockstep(engine: str, work: Path, src: Path) -> dict:
    started = time.monotonic()
    ports = module_ports(engine, work, src)
    inputs = [p for p in ports if p[1] == "input" and p[0] != "clk"]
    stim = work / (engine + "_stim.hex")
    stim.write_text("\n".join(stimulus(inputs, SIM_CYCLES)) + "\n")
    tb = work / (engine + "_tb.v")
    tb.write_text(bench(engine, ports, SIM_CYCLES, so.rel(stim)))
    rows = {}
    rtl = [so.rel(src / n) for n in [so.PKG] + ENGINES[engine][0]]
    flat = work / (engine + "_flat.v")
    script = ("read_liberty -ignore_miss_func %s; read_verilog %s; hierarchy -check -top %s; "
              "proc; flatten; opt_clean; write_verilog -noattr %s"
              % (liberty(), so.rel(work / (engine + ".v")), engine, so.rel(flat)))
    obj = work / (engine + "_obj")
    steps = {
        "rtl": [["iverilog", "-g2012", "-o", str(work / (engine + "_rtl.vvp")), "-s", "tb"]
                + rtl + [so.rel(tb)], ["vvp", "-n", str(work / (engine + "_rtl.vvp"))]],
        "gate": [["yosys", "-q", "-p", script],
                 ["verilator", "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-O3", "-j", "1",
                  "--top-module", "tb", "--Mdir", str(obj), "-o", "sim", so.rel(flat), so.rel(tb)],
                 [str(obj / "sim")]]}
    for side, commands in steps.items():
        for command in commands:
            try:
                done = so.sh(command, cwd=ROOT, timeout=SIM_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                return {"status": "timeout", "message": "%s: %s" % (side, command[0].split("/")[-1])}
            if done.returncode:
                return {"status": "error", "message": "%s: %s" % (side, (done.stderr or done.stdout)[-400:])}
        rows[side] = [l for l in done.stdout.splitlines() if re.fullmatch(r"[01xz ]+", l)]
    result = compare_rows(rows["rtl"], rows["gate"])
    result["elapsed_s"] = round(time.monotonic() - started, 1)
    return result


# --- timing -----------------------------------------------------------------------
def time_netlist(target: str, netlist: Path, work: Path) -> dict:
    (work / "req").mkdir(exist_ok=True)
    request = so.write_sta_request(work, target, netlist)
    # A containerised openroad mounts only $PDK_ROOT besides the working directory.
    os.environ.setdefault("PDK_ROOT", str(so.PDK_ROOT))
    outcome = so.run_klt_sta(request)
    result = {k: v for k, v in outcome.items() if k != "response"}
    if outcome["status"] == "ok":
        corners = so.summarize_sta(outcome["response"])
        result["verdict"] = so.timing_verdict(corners)["verdict"]
        result["corners"] = {}
        for corner, c in corners.items():
            path = c.get("worst_setup_path") or {}
            result["corners"][corner] = {
                "worst_slack_ns": c["worst_slack_ns"],
                "worst_hold_slack_ns": c["worst_hold_slack_ns"], "fmax_mhz": c["fmax_mhz"],
                "constraint_completeness": (c.get("constraint_completeness") or {}).get("status"),
                "timing_status": c["timing_status"],
                "startpoint": path.get("startpoint"), "endpoint": path.get("endpoint")}
    else:
        result["verdict"] = "unverifiable"
    return result


# --- arithmetic on the measurements ---------------------------------------------
def slot_table(area_um2: float) -> dict:
    out = {}
    for slot, (die, core) in SLOTS.items():
        core_area = (core[2] - core[0]) * (core[3] - core[1])
        out[slot] = {"die_mm2": round(die[0] * die[1] / 1e6, 3),
                     "core_mm2": round(core_area / 1e6, 3),
                     "cell_area_over_core": round(area_um2 / core_area, 3)}
    return out


def schedule(fmax_by_corner: dict) -> dict:
    sched = so.clip_cycle_schedule()
    cycles = sched["cycles_per_clip"]
    return {"cycles_per_clip": cycles, "cycles_per_output_sample_per_pass": 4,
            "passes": 2, "cycles_per_output_sample_total": round(cycles / 176400, 3),
            "basis": sched["source"],
            "clock_mhz_for_4s_clip_rendered_in": {
                "4 s (1x real time)": round(cycles / 4 / 1e6, 3),
                "1 s": round(cycles / 1e6, 3), "0.4 s (10x)": round(cycles / 0.4 / 1e6, 3)},
            "render_seconds_at_slowest_engine_fmax": {
                c: round(cycles / (f * 1e6), 3) for c, f in fmax_by_corner.items() if f}}


def savings(engines: dict) -> list:
    """Area a structural change could remove. ESTIMATES from measured parts.

    Upper bounds: the multiplexers, context registers and control a shared
    engine needs are not designed, so their cost is not subtracted.
    """
    def local(engine, module):
        return engines[engine]["modules"][module]

    def logic(engine):
        mod = local(engine, engine)
        return mod["area_um2"] - mod["sequential_area_um2"]

    rows = [
        ("Keep a two-word window per control column instead of 1,764 words, re-running the "
         "control walk in step with each audio pass",
         5 * (local("upsample_engine", "upsample_engine_mem")["area_um2"] - 48 * 89.0),
         "5 x measured column-memory module, less 48 enabled flip-flops (about 89 um2 each) per column"),
        ("Time-share one ADSR and one LFO/VCA engine over their 6 and 2 instances",
         5 * logic("adsr_engine") + logic("lfo_vca_engine")
         + local("lfo_vca_engine", "lfo_vca_engine_mem")["area_um2"],
         "5 x ADSR and 1 x LFO measured combinational area (incl. one ROM); registers kept"),
        ("Serialize the 20 modulation-matrix products through one multiplier",
         0.95 * logic("mod_matrix_engine"),
         "19/20 of the measured matrix combinational area, assuming it scales with products"),
        ("Share one quarter-wave ROM between the audio oscillators",
         local("sine_vco_engine", "sine_vco_engine_mem")["area_um2"]
         + 0.5 * local("square_saw_vco_engine", "square_saw_vco_engine_mem")["area_um2"],
         "three measured audio ROM copies reduced to one"),
    ]
    out = [{"change": c, "estimated_saving_um2": round(s, 1), "basis": b}
           for c, s, b in rows]
    return sorted(out, key=lambda r: -r["estimated_saving_um2"])


def build_record(results: dict, top: dict, ledger: dict, lib: Path) -> dict:
    full = {e: results[e, "full"] for e in ENGINES}
    bare = {e: results[e, "no_counters"] for e in ENGINES}
    record = {
        "schema": SCHEMA, "label": "synthesis feasibility",
        "claims": {"synthesis_feasibility": True, "sample_exact_netlist": False, "layout": False,
                   "signoff": False, "silicon": False, "hardware_playback": False,
                   "sound_fidelity": False},
        "identity": {"git_head": so.git_identity()["git_head"],
                     "rtl_sha256": ledger["original_sha256"],
                     "synthesis_view_sha256": ledger["synthesis_view_sha256"],
                     "rom_payload_sha256": ledger["memh_sha256"],
                     "tool_sha256": so.sha256_file(Path(__file__))},
        "tools": {"yosys": so.tool_version(["yosys", "-V"]), "klt": so.tool_version(["klt", "--version"]),
                  "openroad": so.tool_version(["openroad", "-version"]),
                  "iverilog": so.tool_version(["iverilog", "-V"]),
                  "verilator": so.tool_version(["verilator", "--version"])},
        "library": {"cell_library": LIB, "synthesis_corner": so.SYNTH_CORNER,
                    "open_pdks_version": lib.parts[lib.parts.index("versions") + 1],
                    "liberty_sha256": so.sha256_file(lib), "sta_corners": list(so.STA_CORNERS)},
        "method": {"yosys_timeout_s_per_process": YOSYS_TIMEOUT_S, "abc_logic": ABC_LOGIC,
                   "abc_memory": ABC_MEMORY, "dont_use": DONT_USE,
                   "max_fanout": MAX_FANOUT, "fanout_buffer": FANOUT_BUFFER,
                   "clock_period_ns": so.CLOCK_PERIOD_NS, "input_delay_ns": so.INPUT_DELAY_NS,
                   "output_delay_ns": so.OUTPUT_DELAY_NS,
                   "clock_note": "25 MHz evaluation point of the first record; not a selected clock",
                   "counter_ports_removed_in_no_counters": list(COUNTER_PORTS)},
        "engines": {e: dict(full[e], instances=ENGINES[e][1],
                            no_counters_area_um2=bare[e].get("area_um2"),
                            no_counters_status=bare[e]["status"]) for e in ENGINES},
        "whole_voice": top,
    }
    if top["status"] == "ok":
        # Engine inputs come from registers or the top's pins, so the slowest
        # engine bounds the voice; the whole-voice STA is reported separately.
        slowest = {}
        for corner in so.STA_CORNERS:
            timed = {e: (full[e]["sta"].get("corners") or {}).get(corner, {}).get("fmax_mhz")
                     for e in ENGINES}
            if all(timed.values()):
                engine = min(timed, key=timed.get)
                slowest[corner] = {"engine": engine, "fmax_mhz": timed[engine]}
        glue = top["glue_area_um2"]
        bare_area = None
        if all(b["status"] == "ok" for b in bare.values()):
            bare_area = round(glue + sum(bare[e]["area_um2"] * ENGINES[e][1] for e in ENGINES), 1)
        rows = savings(full)
        saved = sum(r["estimated_saving_um2"] for r in rows[:3])
        record["slots"] = {"source": SLOT_SOURCE, "fit": slot_table(top["area_um2"]),
                           "note": "ratio of unplaced cell area to slot core area; above about "
                                   "0.6-0.7 a design is unlikely to route, above 1.0 it cannot fit"}
        record["schedule"] = schedule({c: v["fmax_mhz"] for c, v in slowest.items()})
        record["slowest_engine"] = slowest
        record["estimates_not_measured"] = {
            "area_reductions": rows,
            "whole_voice_without_counters_um2": bare_area,
            "whole_voice_after_top_three_um2": round(top["area_um2"] - saved, 1),
            "after_top_three_fit": slot_table(top["area_um2"] - saved)}
    return so.sanitize(record)


def cmd_run(args) -> int:
    work = Path(args.workdir).resolve()
    src = work / "src"
    src.mkdir(parents=True, exist_ok=True)
    lib = liberty()
    ledger = synth_view.build(src, so.rel(src))
    jobs = [(e, v) for v in ("full", "no_counters") for e in
            sorted(ENGINES, key=lambda n: n not in ("lfo_vca_engine", "square_saw_vco_engine",
                                                    "mod_matrix_engine"))]
    results = {}
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        futures = {pool.submit(map_engine, e, v, work, src, lib): (e, v) for e, v in jobs}
        for future in cf.as_completed(futures):
            key = futures[future]
            results[key] = future.result()
            print(key, results[key]["status"], results[key]["elapsed_s"], "s",
                  results[key].get("area_um2"), results[key].get("message", ""), flush=True)
        ready = [e for e in ENGINES if results[e, "full"]["status"] == "ok"]
        top = {"status": "not_run", "reason": "an engine was not mapped"}
        if len(ready) == len(ENGINES):
            text = strip_labels((src / (TOP + ".sv")).read_text())
            (work / "top.sv").write_text(text)
            top = run_yosys(top_script(so.rel(work / "top.sv"), so.rel(src / so.PKG),
                                       [so.rel(work / (e + ".v")) for e in ENGINES],
                                       so.rel(work / TOP), str(lib)), TOP, work)
            if top["status"] == "ok":
                modules = read_stat(work / (TOP + "_stat.json"))
                count = {TOP: 1}
                for e, (_s, n) in ENGINES.items():
                    count[e] = count[e + "_mem"] = n
                for key in ("area_um2", "cells", "flip_flops", "latches", "sequential_area_um2"):
                    top[key] = round(sum(m[key] * count[name] for name, m in modules.items()), 1)
                top["glue_area_um2"] = modules[TOP]["area_um2"]
                top["netlist_sha256"] = so.sha256_file(work / (TOP + ".v"))
            print(TOP, top, flush=True)
        sims = {e: pool.submit(lockstep, e, work, src) for e in ready}
        stas = {e: pool.submit(time_netlist, e, work / (e + ".v"), work) for e in ready}
        for e in ready:
            results[e, "full"]["lockstep"] = sims[e].result()
            results[e, "full"]["sta"] = stas[e].result()
            print(e, results[e, "full"]["lockstep"], results[e, "full"]["sta"].get("verdict"), flush=True)
    if top["status"] == "ok":
        # Alone and last: it needs several GB of the container's memory.
        top["sta"] = time_netlist(TOP, work / (TOP + ".v"), work)
    record = build_record(results, top, ledger, lib)
    Path(args.out).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print("wrote", args.out)
    good = top["status"] == "ok" and all(
        results[e, "full"]["lockstep"]["status"] == "pass" for e in ready)
    return 0 if good else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--workdir", default=str(DEFAULT_WORKDIR))
    run.add_argument("--out", default=str(DEFAULT_RECORD))
    run.add_argument("--jobs", type=int, default=4)
    return cmd_run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
