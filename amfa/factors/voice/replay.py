"""Replay detection: was this voice played from a loudspeaker into the phone?

W2V2-AASIST (models.W2V2AasistPAD) was trained on synthetic speech. It catches text-to-speech but lets real replays through:
on 2026-12-19 it accepted 90.9% of 1,342 ASVspoof 2017 replays (real recordings played back through 23 loudspeakers in
many rooms). A recording of the customer played from a speaker is real speech that has only travelled further.

The detector reads the same model's XLS-R encoder at layer 4 (models.W2V2AasistPAD.analyse, from the graph that
scripts/voice_pad_layer4.py writes), averaged over frames: 1,024 numbers per recording, at no extra model cost. A
logistic regression on them, trained by scripts/voice_replay_train.py on ASVspoof 2017 v2 train + dev (genuine phone
recordings and their replays through 8 loudspeakers; CC BY-NC 4.0) and 300 Svarah voices (Indian-accented English, many
phones and rooms; CC BY 4.0), separates the two. Our own team recordings were not used to train it, only to judge it.

Measured 2026-12-19 (replay_head.json has all the numbers): with W2V2-AASIST at its line, the two together refuse at most
5% of Svarah + NISP real voices (Svarah 10.0%, NISP 0%) and accept 17.4% of ASVspoof eval replays (19.3% from
loudspeakers it never heard), where the pair before accepted 56.2% of the same clips; on our phone, 0 of 44 replays and
0 of 15 text-to-speech playbacks accepted and 0 of 44 live recordings refused. An earlier detector on hand-made sound-path
features could not get below 28.8% equal error on unheard loudspeakers.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

HEAD = Path(__file__).parent / "replay_head.json"


def layer4_mean(ssl4: np.ndarray) -> np.ndarray:
    """The detector's input from the graph's `ssl4` output (frames x batch x 1024): the mean over frames of the first item."""
    a = np.asarray(ssl4, np.float32)
    return a[:, 0, :].mean(axis=0) if a.ndim == 3 else a


class ReplayHead:
    def __init__(self, path: Path = HEAD) -> None:
        d = json.loads(path.read_text())
        if d.get("input") != "xlsr-layer4-mean":
            raise ValueError(f"{path.name}: unknown input {d.get('input')!r}")
        self.mean, self.scale = np.array(d["mean"], np.float32), np.array(d["scale"], np.float32)
        self.coef, self.intercept = np.array(d["coef"], np.float32), float(d["intercept"])
        self.threshold = float(d["threshold"])
        self.version = d["version"]
        self.card = {k: d[k] for k in ("trainedOn", "measured", "licences") if k in d}

    def score(self, emb: np.ndarray) -> float:
        """Higher is more like a voice spoken into the phone; at or below [threshold] it sounds played back.
        [emb] is layer4_mean() of the anti-spoof model's layer-4 output for the same recording."""
        x = (np.asarray(emb, np.float32) - self.mean) / self.scale
        return float(x @ self.coef + self.intercept)


@lru_cache(maxsize=1)
def head() -> ReplayHead | None:
    return ReplayHead() if HEAD.exists() else None
