"""Simulated live and replayed versions of real voices, for training and testing the replay detector (amfa/factors/voice/replay.py).

A replay is a voice played into a room through a loudspeaker and recorded again, so the detector learns that room echo means a
loudspeaker. A real voice in an echoey room then looks played back (2026-12-19: 13 of 15 of one teammate's live clips). This
gives it both sides of every room:

    live    voice -> room (mouth 8-40 cm from the phone) -> phone microphone -> background -> level
    replay  voice -> small loudspeaker -> room (loudspeaker 20-100 cm away) -> phone microphone -> background -> level

so that what tells them apart is the loudspeaker, not the echo. Rooms are simulated with pyroomacoustics (image-source method;
pip install pyroomacoustics==0.11.0, only needed here): two banks with different rooms and seeds, one to train on and one only
to judge with. Backgrounds: recordings you pass with --bg (each split in halves: the first half for training rows, the second
for test rows), babble of three other voices (--babble-train / --babble-test folders), and pink (train) or brown (test) noise.
Level: peak -30 to 0 dB, one clip in ten clipped. Only numbers are written (W2V2-AASIST's score and its XLS-R layer-4 mean),
never audio.

    python scripts/voice_replay_augment.py rooms rooms_train.npz --seed 11 --n 60
    python scripts/voice_replay_augment.py rooms rooms_test.npz --seed 97 --n 30
    python scripts/voice_replay_augment.py embed rows.csv aug.npz --rooms-train rooms_train.npz --rooms-test rooms_test.npz \\
        --bg fan.wav talking.wav --babble-train svarah/ --babble-test librispeech/ [--start 0 --count 100]

rows.csv has the columns set,file,clip,live,split: one row per simulated clip (live 1 for a live version, 0 for a replay;
split train or test; clip is the source clip's name, with |a, |b ... for several versions of it, and speakerN_<line> for the
team's own recordings, never names). Each row's randomness comes from its position in rows.csv, so the same rows give the same
numbers. Then: python scripts/voice_replay_train.py train emb.npz own.npz aug*.npz --own-weight 20 --own-aug-weight 5 \\
--svarah-aug-weight 1. Keep recordings out of git and delete them when done.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, lfilter, resample_poly, sosfilt

SR = 16_000


def rooms(out: Path, seed: int, n: int) -> None:
    import pyroomacoustics as pra
    rng = np.random.default_rng(seed)
    got = {"near": [], "far": [], "near_rt60": [], "far_rt60": [], "near_d": [], "far_d": []}
    for _ in range(n):
        for kind, (dlo, dhi) in (("near", (0.08, 0.40)), ("far", (0.20, 1.00))):
            dims = np.array([rng.uniform(2.5, 7.0), rng.uniform(2.5, 6.0), rng.uniform(2.4, 3.2)])
            rt60 = float(np.exp(rng.uniform(np.log(0.15), np.log(1.1))))
            try:
                absorb, order = pra.inverse_sabine(rt60, dims)
            except ValueError:
                continue
            room = pra.ShoeBox(dims, fs=SR, materials=pra.Material(absorb), max_order=min(order, 17))
            mic = np.array([rng.uniform(0.6, dims[0] - 0.6), rng.uniform(0.6, dims[1] - 0.6), rng.uniform(0.8, 1.5)])
            d = rng.uniform(dlo, dhi)
            v = rng.standard_normal(3)
            v /= np.linalg.norm(v)
            src = np.clip(mic + d * v, 0.2, dims - 0.2)
            room.add_source(src)
            room.add_microphone(mic)
            room.compute_rir()
            h = np.asarray(room.rir[0][0], np.float32)[: int(1.3 * SR)]
            got[kind].append(h / np.abs(h).max())
            got[kind + "_rt60"].append(rt60)
            got[kind + "_d"].append(float(np.linalg.norm(src - mic)))
    length = int(1.3 * SR)
    stack = lambda hs: np.stack([np.pad(h, (0, length - len(h))) for h in hs])
    np.savez_compressed(out, near=stack(got["near"]), far=stack(got["far"]),
                        **{k: np.array(v) for k, v in got.items() if k not in ("near", "far")})
    print(f"wrote {out}: {len(got['near'])} near and {len(got['far'])} far rooms")


def load(path: str, max_s: float = 6.0) -> np.ndarray:
    import soundfile as sf
    w, sr = sf.read(path, dtype="float32", always_2d=True)
    w = w.mean(axis=1)
    if sr != SR:
        w = resample_poly(w, SR, sr).astype(np.float32)
    return w[: int(max_s * SR)]


def peaking(x, f0, gain_db, q):
    a_ = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / SR
    al = np.sin(w0) / (2 * q)
    b = [1 + al * a_, -2 * np.cos(w0), 1 - al * a_]
    a = [1 + al / a_, -2 * np.cos(w0), 1 - al / a_]
    return lfilter(np.array(b) / a[0], np.array(a) / a[0], x)


def loudspeaker(x, r):
    """A small loudspeaker: little bass, no top, one or two resonances, a little distortion."""
    x = sosfilt(butter(2, r.uniform(150, 500), "highpass", fs=SR, output="sos"), x)
    x = sosfilt(butter(4, r.uniform(4000, 7500), "lowpass", fs=SR, output="sos"), x)
    for _ in range(r.integers(1, 3)):
        x = peaking(x, r.uniform(700, 4000), r.uniform(3, 9), r.uniform(1, 4))
    drive = r.uniform(1, 3)
    return np.tanh(drive * x / (np.abs(x).max() + 1e-9)) / np.tanh(drive)


def microphone(x, r):
    x = sosfilt(butter(2, r.uniform(70, 150), "highpass", fs=SR, output="sos"), x)
    hi = sosfilt(butter(2, 2000, "highpass", fs=SR, output="sos"), x)
    return x + (10 ** (r.uniform(-3, 3) / 20) - 1) * hi


class Backgrounds:
    def __init__(self, bg: list[str], babble_train: str, babble_test: str):
        self.rec = []
        for p in bg:
            w = load(p, max_s=1e9)
            self.rec.append({"train": w[: len(w) // 2], "test": w[len(w) // 2:]})
        self.babble = {"train": sorted(glob.glob(os.path.join(babble_train, "*.wav"))),
                       "test": sorted(glob.glob(os.path.join(babble_test, "*.wav")))}

    def __call__(self, n, split, r):
        kind = r.choice(["fan", "talk", "babble", "noise", "none"], p=[.25, .25, .2, .15, .15])
        if kind == "none":
            return None, kind
        if kind in ("fan", "talk"):
            src = self.rec[0 if kind == "fan" else min(1, len(self.rec) - 1)][split]
            if len(src) < n:
                src = np.tile(src, n // len(src) + 1)
            s = r.integers(0, len(src) - n + 1)
            return src[s:s + n].astype(np.float64), kind
        if kind == "babble":
            b = np.zeros(n)
            for p in r.choice(self.babble[split], 3, replace=False):
                w = load(p)
                w = np.tile(w, n // max(1, len(w)) + 1)[:n]
                b += w / (np.sqrt(np.mean(w ** 2)) + 1e-9)
            return b, kind
        spec = np.fft.rfft(r.standard_normal(n))
        f = np.fft.rfftfreq(n, 1 / SR)
        f[0] = f[1]
        return np.fft.irfft(spec / f ** (0.5 if split == "train" else 1.0), n), kind


def simulate(w, live, split, r, rooms_, backgrounds):
    x = w.astype(np.float64)
    if not live:
        x = loudspeaker(x, r)
    kind = "near" if live else "far"
    bank = rooms_[split][kind]
    i = r.integers(len(bank))
    x = fftconvolve(x, bank[i])[: len(x)]
    x = microphone(x, r)
    b, bg = backgrounds(len(x), split, r)
    snr = None
    if b is not None:
        snr = r.uniform(5, 30)
        x = x + b * np.sqrt(np.mean(x ** 2) / (np.mean(b ** 2) + 1e-12) / 10 ** (snr / 10))
    level = r.uniform(-30, 0)
    x = x / (np.abs(x).max() + 1e-9) * 10 ** (level / 20)
    if r.random() < 0.1:
        x = np.clip(x * 2.0, -1, 1)
        level = 6.0
    meta = {"rt60": round(float(rooms_[split][kind + "_rt60"][i]), 3), "bg": bg,
            "snr": None if snr is None else round(snr, 1), "level": round(level, 1)}
    return x.astype(np.float32), meta


def embed(rows_csv: Path, out: Path, rooms_train: Path, rooms_test: Path, bg: list[str], babble_train: str, babble_test: str,
          start: int, count: int | None) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.setdefault("AMFA_ENV", "development")
    from amfa.factors.voice import models as vm
    pad = vm.W2V2AasistPAD()
    if not pad.layer4:
        sys.exit("the layer-4 graph is missing: run scripts/voice_pad_layer4.py")
    rows = list(csv.DictReader(rows_csv.open()))
    stop = len(rows) if count is None else min(len(rows), start + count)
    rooms_ = {"train": np.load(rooms_train), "test": np.load(rooms_test)}
    backgrounds = Backgrounds(bg, babble_train, babble_test)
    aasist, emb, meta = [], [], []
    for i in range(start, stop):
        row = rows[i]
        r = np.random.default_rng(i * 7919 + 13)
        x, m = simulate(load(row["file"]), int(row["live"]) == 1, row["split"], r, rooms_, backgrounds)
        s, e = pad.analyse(x)
        aasist.append(s)
        emb.append(e)
        meta.append({**m, "set": row["set"], "clip": row["clip"], "live": int(row["live"])})
    np.savez_compressed(out, set=np.array([m["set"] for m in meta]), clip=np.array([m["clip"] for m in meta]),
                        live=np.array([m["live"] for m in meta]),
                        device=np.array(["sim" if m["live"] == 0 else "-" for m in meta]),
                        aasist=np.array(aasist, np.float32), ssl4=np.array(emb, np.float16),
                        meta=np.array([json.dumps(m) for m in meta]))
    print(f"wrote {len(meta)} simulated clips (rows {start}-{stop - 1}) to {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rooms")
    r.add_argument("out", type=Path)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--n", type=int, default=60)
    e = sub.add_parser("embed")
    e.add_argument("rows", type=Path)
    e.add_argument("out", type=Path)
    e.add_argument("--rooms-train", type=Path, required=True)
    e.add_argument("--rooms-test", type=Path, required=True)
    e.add_argument("--bg", nargs="+", default=[], help="background recordings: fan noise first, then people talking")
    e.add_argument("--babble-train", required=True)
    e.add_argument("--babble-test", required=True)
    e.add_argument("--start", type=int, default=0)
    e.add_argument("--count", type=int)
    a = ap.parse_args()
    if a.cmd == "rooms":
        rooms(a.out, a.seed, a.n)
    else:
        embed(a.rows, a.out, a.rooms_train, a.rooms_test, a.bg, a.babble_train, a.babble_test, a.start, a.count)


if __name__ == "__main__":
    main()
