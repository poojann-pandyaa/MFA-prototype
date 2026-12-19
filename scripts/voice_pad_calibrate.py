"""Set the voice anti-spoof threshold from real recordings, and report how well it separates live voices from spoofs.

    python scripts/voice_pad_calibrate.py <folder>

<folder>/bona/   live recordings: people reading prompts into the phone, as they would at a payment
<folder>/spoof/  spoofs: those recordings (or text-to-speech) played from a laptop or another phone into the phone

Any format ffmpeg reads (WAV, M4A, MP3, AAC, OGG). A file's speaker is the part of its name before the first "_"
(speaker1_03.m4a), so the report can show each person. Scores use the configured model (AMFA_VOICE_PAD_MODEL) on the same
audio path as the service: decoded to 16 kHz mono, trimmed and levelled by models.pad_input.

The threshold is the highest score that still lets at least (1 - target BPCER) of live recordings through; the report says
how many spoofs get through at it (APCER). Put it in AMFA_VOICE_PAD_THRESHOLD, or in models._PAD_DEFAULT_THRESHOLD with the
date and the numbers. Recordings are biometric data: keep the folder out of git and delete it when done.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from amfa.factors.voice import models as vm  # noqa: E402

AUDIO = {".wav", ".flac", ".m4a", ".mp3", ".aac", ".ogg", ".opus", ".3gp", ".amr", ".webm"}


def read(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def scores(folder: Path) -> dict[str, float]:
    files = sorted(f for f in folder.rglob("*") if f.suffix.lower() in AUDIO)
    out = {}
    for i, f in enumerate(files, 1):
        out[str(f.relative_to(folder))] = vm.pad().score(read(f))
        print(f"\r  {folder.name}: {i}/{len(files)}", end="", file=sys.stderr)
    print(file=sys.stderr)
    return out


def rates(bona: np.ndarray, spoof: np.ndarray, t: float) -> tuple[float, float]:
    """BPCER (live voices refused) and APCER (spoofs accepted) at threshold t; a score above t is live."""
    return float((bona <= t).mean()), float((spoof > t).mean())


def eer(bona: np.ndarray, spoof: np.ndarray) -> tuple[float, float]:
    best = (2.0, 0.0)
    for t in np.unique(np.r_[bona, spoof]):
        b, a = rates(bona, spoof, t)
        if abs(b - a) < best[0]:
            best = (abs(b - a), t, (b + a) / 2)
    return best[2], best[1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--target-bpcer", type=float, default=0.05, help="share of live voices it may refuse (default 0.05)")
    args = ap.parse_args()

    print(f"model {vm.PAD_MODEL} ({vm.pad().version}), current threshold {vm.PAD_THRESHOLD}")
    s_bona, s_spoof = scores(args.folder / "bona"), scores(args.folder / "spoof")
    if not s_bona or not s_spoof:
        sys.exit("need recordings in both bona/ and spoof/")
    bona, spoof = np.array(list(s_bona.values())), np.array(list(s_spoof.values()))

    t = float(np.quantile(bona, args.target_bpcer, method="lower")) - 1e-6
    b, a = rates(bona, spoof, t)
    e, te = eer(bona, spoof)
    b0, a0 = rates(bona, spoof, vm.PAD_THRESHOLD)
    print(f"\nlive   n={len(bona):3d} median {np.median(bona):7.2f}  min {bona.min():7.2f}  max {bona.max():7.2f}")
    print(f"spoof  n={len(spoof):3d} median {np.median(spoof):7.2f}  min {spoof.min():7.2f}  max {spoof.max():7.2f}")
    print(f"EER {e:.1%} at {te:.2f}")
    print(f"at the current threshold {vm.PAD_THRESHOLD:.2f}: live refused {b0:.1%}, spoofs accepted {a0:.1%}")
    print(f"suggested threshold {t:.2f} (live refused <= {args.target_bpcer:.0%}): live refused {b:.1%}, "
          f"spoofs accepted {a:.1%} ({int(round(a * len(spoof)))} of {len(spoof)})")

    by = {}
    for name, v in s_bona.items():
        by.setdefault(Path(name).name.split("_")[0], []).append(v)
    print("\nlive voices by speaker (refused at the suggested threshold):")
    for who, v in sorted(by.items()):
        v = np.array(v)
        print(f"  {who:14s} n={len(v):3d} median {np.median(v):7.2f}  refused {(v <= t).sum()}")
    print("\nspoofs that get through at the suggested threshold:")
    for name, v in sorted(s_spoof.items(), key=lambda x: -x[1]):
        if v > t:
            print(f"  {v:7.2f}  {name}")

    out = args.folder / "pad_scores.json"
    out.write_text(json.dumps({"model": vm.PAD_MODEL, "bona": s_bona, "spoof": s_spoof, "suggested": t,
                               "eer": e, "bpcer": b, "apcer": a}, indent=1))
    print(f"\nscores saved to {out}")


if __name__ == "__main__":
    main()
