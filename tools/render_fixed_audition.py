#!/usr/bin/env python3
"""Render audition WAVs of development sounds from the frozen FIXED-POINT model.

``resolve`` (needs the locked ``env/release-era`` Torch stack) writes the 78
parameters of the chosen sounds; ``render`` (standard library only) renders them
with ``FixedVoiceModel`` and writes one WAV and one JSON sidecar per sound::

    python tools/render_fixed_audition.py resolve --sounds 41,52,63,85 --out params.json
    python3 tools/render_fixed_audition.py render --parameters params.json --outdir out/audition

Only sounds recorded in ``sim/reference/fixed-voice-golden-v1.json`` can be
rendered, and nothing is written unless the parameters and all 32 traces hash to
that receipt. Global indices 96 and above, which include the sealed holdout
(96-127), are refused before anything is sampled: ``resolve`` seeds only the
32-sound batches the request names.

The WAV is 24-bit PCM of the model's Q2.21 output words, so it is lossless
except that a full-scale +1.0 clips by one step. It is the model's output: not
RTL, not hardware playback, and no claim about fidelity to TorchSynth.
Parameters stay out of git (digest-custody policy of the golden receipt).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "sim" / "reference" / "fixed-voice-golden-v1.json"
DEVELOPMENT_STOP = 96  # spec/reference/corpus-v0.json: 96-127 is the holdout
BATCH = 32


def parse_sounds(text: str) -> list:
    sounds = [int(item) for item in text.split(",")]
    for sound in sounds:
        if not 0 <= sound < DEVELOPMENT_STOP:
            raise SystemExit("refused: sound %d is outside the development range 0-95" % sound)
    return sounds


def receipt_case(sound: int) -> dict:
    for case in json.loads(RECEIPT.read_text(encoding="utf-8"))["cases"]:
        if case["id"] == "global-%d" % sound:
            return case
    raise SystemExit("refused: sound %d has no case in %s" % (sound, RECEIPT.name))


def sha256_json(value) -> str:
    sys.path.insert(0, str(ROOT / "tools"))
    sys.path.insert(0, str(ROOT / "src"))
    from generate_fixed_voice_golden import sha256_json as digest
    return digest(value)


def pcm24(words: list) -> tuple:
    """Q2.21 words to little-endian 24-bit PCM, and how many were clipped."""
    top = (1 << 23) - 1
    scaled = [int(w) << 2 for w in words]
    clipped = sum(not -top - 1 <= s <= top for s in scaled)
    return b"".join(max(-top - 1, min(top, s)).to_bytes(3, "little", signed=True)
                    for s in scaled), clipped


def resolve(sounds: list, out: Path) -> None:
    from torchsynth.config import SynthConfig
    from torchsynth.synth import Voice
    resolved = {}
    for batch in sorted({sound // BATCH for sound in sounds}):
        voice = Voice(synthconfig=SynthConfig(
            batch_size=BATCH, sample_rate=44100, buffer_size_seconds=4.0, control_rate=441,
            reproducible=True, no_grad=True), nebula="default").cpu().eval()
        voice.randomize(seed=batch)
        for sound in (s for s in sounds if s // BATCH == batch):
            maps = {"normalized": {}, "physical": {}}
            for (module, name), parameter in voice.get_parameters(include_frozen=True).items():
                key = "%s.%s" % (module, name)
                maps["normalized"][key] = float(parameter.detach()[sound % BATCH].item())
                maps["physical"][key] = float(parameter.from_0to1().detach()[sound % BATCH].item())
            resolved[str(sound)] = maps
    out.write_text(json.dumps(resolved, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def render(sounds: list, parameters: dict, outdir: Path) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from torchsynth_voice.fixed_voice import AcceptedFormats
    from torchsynth_voice.identity import SoundIdentity
    from torchsynth_voice.mix_golden import render_model
    outdir.mkdir(parents=True, exist_ok=True)
    for sound in sounds:
        case, maps = receipt_case(sound), parameters[str(sound)]
        if sha256_json(maps["physical"]) != case["parameters_sha256"]:
            raise SystemExit("refused: parameters of sound %d do not match the golden receipt "
                             "(resolve them in the locked release-era stack)" % sound)
        traces, _ = render_model(AcceptedFormats(), maps["physical"], sound, maps["normalized"])
        wrong = [n for n, words in traces.items() if sha256_json(words) != case["traces"][n]]
        if wrong:
            raise SystemExit("refused: sound %d differs from the golden receipt in %s" % (sound, wrong))
        words = traces["mixer.output"]
        data, clipped = pcm24(words)
        path = outdir / ("torchsynth-fixed-global-%03d.wav" % sound)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(3)
            handle.setframerate(44100)
            handle.writeframes(data)
        sidecar = {
            "identity": SoundIdentity(sound).to_dict(), "split": "development",
            "rendered_by": "FixedVoiceModel (%s), software" % case["fixed_model_identity"],
            "not_rendered_by": ["TorchSynth", "RTL", "hardware"],
            "golden_case": case["id"], "traces_matching_golden": len(traces),
            "mixer_output_sha256": case["traces"]["mixer.output"],
            "wav_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "samples": len(words), "sample_rate_hz": 44100, "clipped_samples": clipped,
            "peak": round(max(map(abs, words)) / (1 << 21), 6)}
        path.with_suffix(".json").write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
        print(path, "traces matching golden:", len(traces), "peak", sidecar["peak"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("resolve", "render"):
        command = sub.add_parser(name)
        command.add_argument("--sounds", type=parse_sounds, default="41,52,63,85")
        if name == "resolve":
            command.add_argument("--out", type=Path, required=True)
        else:
            command.add_argument("--parameters", type=Path, required=True)
            command.add_argument("--outdir", type=Path, default=ROOT / "out" / "audition")
    args = parser.parse_args(argv)
    if args.cmd == "resolve":
        resolve(args.sounds, args.out)
    else:
        render(args.sounds, json.loads(args.parameters.read_text(encoding="utf-8")), args.outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
