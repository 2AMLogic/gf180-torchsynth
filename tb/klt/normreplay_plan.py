"""Ordered normalization stimuli shared by the cocotb lane and its identity."""
from __future__ import annotations

import json
from pathlib import Path

import run_tb as rt
from torchsynth_voice.digest import sha256_json

FULL_VOICE_TRACES = ("mixer.pre_normalization", "mixer.peak", "mixer.gain", "mixer.output")


def case_plan():
    """Yield (label, stimulus, receipt traces) in bench execution order."""
    directed = rt.nr.directed_cases()
    anchored = rt.nr.anchored_cases()
    for label in sorted(directed):
        yield label, directed[label], None
    for label in sorted(anchored):
        yield label, anchored[label][0], None

    receipt = json.loads(Path(rt.NOISE_RECEIPT_PATH).read_bytes())
    cases = {case["id"]: case["traces"] for case in receipt["cases"]}
    for label in rt.nrg.FULL_VOICE_CASES:
        yield label, None, {trace: cases[label][trace] for trace in FULL_VOICE_TRACES}

    replay = rt.NORMREPLAY_REPLAY_CASE
    yield replay + "[replay-a]", directed[replay], None
    yield replay + "[replay-b]", directed[replay], None


def plan_sha256():
    """Bind ordered stimulus and expectations, using the frozen full-voice digests."""
    formats = rt.AcceptedFormats()
    cases = []
    for label, stimulus, traces in case_plan():
        if traces is not None:
            # The simulator-side setup verifies each regenerated trace against these.
            cases.append((label, traces))
        else:
            output, diag = rt.nrg.mirror_normalize(stimulus, formats)
            cases.append((label, rt.nrg.digest_words(stimulus), rt.nrg.digest_words(output),
                          rt.normreplay_expected_status(diag)))
    return sha256_json(cases)
