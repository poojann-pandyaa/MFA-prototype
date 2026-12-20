"""Train the replay detector (amfa/factors/voice/replay.py) and write its weights to amfa/factors/voice/replay_head.json.

The detector reads W2V2-AASIST's XLS-R layer 4, so first give every clip one pass of the model (numbers only are kept):

    python scripts/voice_pad_layer4.py                        # once: the graph with the layer-4 output
    python scripts/voice_replay_train.py embed clips.csv emb.npz
    python scripts/voice_replay_train.py train emb.npz [more.npz ...] [--C 0.1] [--budget 0.05] [--own-weight 20] \
        [--own-aug-weight 5 --svarah-aug-weight 1]

clips.csv has the columns set,file,live,device,path (one row per recording; live 1 or 0; device the playback device of a
replay, else "-"). Sets that train the head:
  asv17_train, asv17_dev   ASVspoof 2017 v2 (Edinburgh DataShare, doi 10.7488/ds/2332, CC BY-NC 4.0): genuine RedDots
                           phone recordings and the same played back through loudspeakers and re-recorded
  svarah                   real Indian-English voices (Svarah, CC BY 4.0); judged in five folds, each by a head that
                           never heard it
  own_live, own_replay     only with --own-weight > 0: the team's own phone recordings, live and replayed through a laptop,
                           each clip counting --own-weight times. Name each clip speakerN_<line> (no names); every speaker's
                           clips are judged by a head that never heard that speaker
  own_live_aug, own_replay_sim, svarah_aug, svarah_replay_sim
                           only with --own-aug-weight / --svarah-aug-weight > 0: simulated live and replayed versions of those
                           voices in simulated rooms (scripts/voice_replay_augment.py), judged with the clip they came from
Every other set is only judged, never trained on: asv17_eval (per playback device, marking loudspeakers never heard),
nisp (real Indian-English voices, NISP, CC BY 4.0), own_tts (text-to-speech played on the phone), and the simulated sets in
rooms and backgrounds never trained on: own_live_echo_test, own_replay_sim_test, libri_echo_test, libri_replay_sim_test.
Keep own recordings out of git and delete them when done; emb.npz holds numbers, not audio.

Why own recordings: on 2026-12-19 a real voice the head had never heard (speaker4, recorded on her own phone held close) had
13 of 15 clips refused as replays. Heads trained on the four other speakers still refused 14 of 15; with half of her lines in
training, the other half was refused 2 of 15 times (--own-weight 20). Making other voices bass-light, bright or noisy like her
recording did not get them refused, so it is not only the sound of her phone. Room echo did: a third of a second of it got
other real voices refused, and her recording had the slowest decay of the five. Simulated rooms (--own-aug-weight 5
--svarah-aug-weight 1), judged in rooms never trained on: fewer ASVspoof replays from unheard loudspeakers accepted (183 of
1042, was 199), simulated replays 0 of 73 (was 9), the other four speakers in test rooms 6 of 58 refused (was 11); her, never
heard, 11 of 15 (was 14); but 69 of 600 real ASVspoof voices refused (was 47).

The line: the largest replay-score line at which W2V2-AASIST (at models.PAD_THRESHOLD) and the detector together refuse
at most --budget of the Svarah + NISP real voices.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_curve
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AMFA_ENV", "development")
from amfa.factors.voice.replay import HEAD  # noqa: E402

TRAIN_SETS = ("asv17_train", "asv17_dev")
OWN_SETS = ("own_live", "own_replay")
OWN_AUG_SETS = ("own_live_aug", "own_replay_sim")              # scripts/voice_replay_augment.py, train rooms
SVARAH_AUG_SETS = ("svarah_aug", "svarah_replay_sim")
BONA_REF = ("svarah", "nisp")


def embed(clips: Path, out: Path) -> None:
    import soundfile as sf
    from scipy.signal import resample_poly

    from amfa.factors.voice import models as vm
    pad = vm.W2V2AasistPAD()
    if not pad.layer4:
        sys.exit("the layer-4 graph is missing: run scripts/voice_pad_layer4.py")
    rows = list(csv.DictReader(clips.open()))
    aasist, emb = [], []
    for i, r in enumerate(rows):
        w, sr = sf.read(r["path"], dtype="float32", always_2d=True)
        w = w.mean(axis=1)
        if sr != 16_000:
            w = resample_poly(w, 16_000, sr).astype(np.float32)
        s, e = pad.analyse(w)
        aasist.append(s)
        emb.append(e)
        if (i + 1) % 100 == 0:
            print(f"{i + 1}/{len(rows)}", flush=True)
    np.savez_compressed(out, set=np.array([r["set"] for r in rows]), clip=np.array([r["file"] for r in rows]),
                        live=np.array([int(r["live"]) for r in rows]), device=np.array([r["device"] for r in rows]),
                        aasist=np.array(aasist, np.float32), ssl4=np.array(emb, np.float16))
    print(f"wrote {len(rows)} clips to {out}")


def load(paths: list[Path]) -> dict:
    parts = [np.load(p, allow_pickle=False) for p in paths]
    return {k: np.concatenate([p[k] for p in parts]) for k in ("set", "clip", "live", "device", "aasist", "ssl4")}


def fit(X, y, C, w=None):
    sc = StandardScaler().fit(X)
    return sc, LogisticRegression(C=C, class_weight="balanced", max_iter=5000).fit(sc.transform(X), y, sample_weight=w)


def eer(y, s):
    fpr, tpr, _ = roc_curve(y, s)
    i = int(np.nanargmin(np.abs(fpr - (1 - tpr))))
    return round(float(100 * (fpr[i] + 1 - tpr[i]) / 2), 1)


def train(paths: list[Path], C: float, budget: float, aasist_line: float, own_weight: float = 0.0,
          own_aug_weight: float = 0.0, svarah_aug_weight: float = 0.0) -> None:
    d = load(paths)
    X, y, st = d["ssl4"].astype(np.float32), d["live"].astype(int), d["set"]
    grp = np.array([c.split("|")[0].removesuffix(".wav") for c in d["clip"]])     # a clip and its simulated versions
    spk = np.array([g.split("_")[0] if g.startswith("speaker") else "" for g in grp])
    trn, sv = np.isin(st, TRAIN_SETS), st == "svarah"
    wt = np.zeros(len(y))
    wt[trn | sv] = 1.0
    wt[np.isin(st, OWN_SETS)] = own_weight
    wt[np.isin(st, OWN_AUG_SETS)] = own_aug_weight
    wt[np.isin(st, SVARAH_AUG_SETS)] = svarah_aug_weight
    base = wt > 0
    own = np.isin(st, OWN_SETS) & base
    s = np.full(len(y), np.nan)
    # every Svarah clip, with its simulated versions, is judged by a head that never heard it; every own clip, simulated or
    # not, by a head that never heard that speaker
    sv_folds = np.array_split(np.random.default_rng(0).permutation(np.flatnonzero(sv)), 5)
    held = [np.isin(grp, grp[f]) & (spk == "") for f in sv_folds]
    held += [spk == k for k in sorted(set(spk[base]) - {""})]
    for fold in held:
        mask = base & ~fold
        sc, m = fit(X[mask], y[mask], C, wt[mask])
        s[fold] = m.decision_function(sc.transform(X[fold]))
    sc, m = fit(X[base], y[base], C, wt[base])
    rest = np.isnan(s)
    s[rest] = m.decision_function(sc.transform(X[rest]))

    synthetic = d["aasist"] <= aasist_line
    bona = np.isin(st, BONA_REF)
    if not bona.any():
        sys.exit("need Svarah and/or NISP clips to set the line")
    line = float(np.sort(s[bona])[0]) - 1.0
    for t in np.sort(s[bona]):
        if np.mean(synthetic[bona] | (s[bona] <= t)) <= budget:
            line = float(t)
        else:
            break
    refused = synthetic | (s <= line)

    def rate(sel):
        if not sel.any():
            return None
        live = y[sel] == 1
        return [round(float(100 * np.where(live, refused[sel], ~refused[sel]).mean()), 1), int(sel.sum())]

    seen = set(d["device"][trn & (y == 0)])
    measured = {"how": "refused % of live clips or accepted % of spoof clips, with W2V2-AASIST at its line: [percent, clips]",
                "sets": {f"{k} ({'live' if lv else 'spoof'})": rate((st == k) & (y == lv))
                         for k in sorted(set(st)) for lv in (1, 0) if ((st == k) & (y == lv)).any()}}
    if own.any():
        measured["ownBySpeakerNeverHeard"] = {
            k: {"liveRefused": rate((spk == k) & (st == "own_live")), "replayAccepted": rate((spk == k) & (st == "own_replay")),
                "liveInTestRoomsRefused": rate((spk == k) & (st == "own_live_echo_test")),
                "simulatedReplayInTestRoomsAccepted": rate((spk == k) & (st == "own_replay_sim_test"))}
            for k in sorted(set(spk[own]) - {""})}
    ev = st == "asv17_eval"
    if ev.any():
        unseen = ev & ((y == 1) | ~np.isin(d["device"], list(seen)))
        measured["asvspoof2017Eval"] = {
            "replayAcceptedUnheardLoudspeakers": rate(unseen & (y == 0)),
            "eerAll": eer(y[ev], s[ev]), "eerUnheardLoudspeakers": eer(y[unseen], s[unseen]),
            "byPlaybackDevice": {dv: {"accepted": rate(ev & (d["device"] == dv) & (y == 0)), "heardInTraining": dv in seen}
                                 for dv in sorted(set(d["device"][ev & (y == 0)]))}}
    print(json.dumps(measured, indent=1))
    HEAD.write_text(json.dumps({
        "version": f"replay-xlsr4-lr-{date.today().isoformat()}", "input": "xlsr-layer4-mean",
        "threshold": round(line, 6), "C": C, "budget": budget, "aasistLine": aasist_line, "ownWeight": own_weight,
        "ownAugWeight": own_aug_weight, "svarahAugWeight": svarah_aug_weight,
        "mean": sc.mean_.round(6).tolist(), "scale": sc.scale_.round(6).tolist(),
        "coef": m.coef_[0].round(6).tolist(), "intercept": round(float(m.intercept_[0]), 6),
        "trainedOn": {"asvspoof2017Clips": int(trn.sum()), "asvspoof2017Loudspeakers": len(seen),
                      "svarahVoices": int(sv.sum()), "ownRecordings": int(own.sum()), "ownSpeakers": len(set(spk[own]) - {""}),
                      "simulatedClips": int((base & np.isin(st, OWN_AUG_SETS + SVARAH_AUG_SETS)).sum()),
                      "ownReplayLoudspeakers": len(set(d["device"][own & (y == 0)]))},
        "licences": {"ASVspoof 2017 v2": "CC BY-NC 4.0 (non-commercial)", "Svarah": "CC BY 4.0",
                     "NISP (judged only)": "CC BY 4.0"},
        "measured": measured}, indent=1))
    print(f"wrote {HEAD} (threshold {line:.3f})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("embed")
    e.add_argument("clips", type=Path)
    e.add_argument("out", type=Path)
    t = sub.add_parser("train")
    t.add_argument("emb", type=Path, nargs="+")
    t.add_argument("--C", type=float, default=0.1)
    t.add_argument("--budget", type=float, default=0.05)
    t.add_argument("--own-weight", type=float, default=0.0, help="train on own_live/own_replay too, each clip counting this much")
    t.add_argument("--own-aug-weight", type=float, default=0.0, help="train on own_live_aug/own_replay_sim too (simulated rooms)")
    t.add_argument("--svarah-aug-weight", type=float, default=0.0, help="train on svarah_aug/svarah_replay_sim too")
    args = ap.parse_args()
    if args.cmd == "embed":
        embed(args.clips, args.out)
    else:
        from amfa.factors.voice import models as vm
        train(args.emb, args.C, args.budget, vm.PAD_THRESHOLD, args.own_weight, args.own_aug_weight, args.svarah_aug_weight)


if __name__ == "__main__":
    main()
