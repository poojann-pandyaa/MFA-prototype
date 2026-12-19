from __future__ import annotations

import os
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

from amfa.common import artifacts

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

# The anti-spoof model. "w2v2-aasist" (default): wav2vec 2.0 XLS-R 300M + AASIST (Tak et al., Odyssey 2022, MIT), trained on
# ASVspoof 2019 LA with RawBoost; EER 11.2% on the In-the-Wild deepfake set where RawNet2-style models do far worse.
# "rawnet2": the ASVspoof 2021 DF baseline it replaces. Measured 2026-12-16 on the same audio (73 real recordings through a
# simulated phone microphone against 236 text-to-speech and loudspeaker replays): EER 8.4% for w2v2-aasist, 31.7% for
# rawnet2. Before that, rawnet2 scored 9 of 9 real phone recordings as fake (2026-11-18), which is why it was in shadow.
PAD_MODEL = (os.getenv("AMFA_VOICE_PAD_MODEL", "w2v2-aasist") or "w2v2-aasist").strip().lower()
# Scores are the bona fide logit minus the spoof logit for w2v2-aasist, the bona fide log-probability for rawnet2; above the
# threshold is a live voice. The w2v2-aasist line, measured 2026-12-18 on real phone recordings (3 speakers, 44 clips) and 300
# Svarah voices: at -11.5 it refused none of the 44 and 2.3% of Svarah; at -9.5 (the first guess) it refused 14% of the 44. At
# -11.5 it alone lets most replays through (90.9% of 1,342 ASVspoof 2017 replays), which is what the replay detector (replay.py) is for.
_PAD_DEFAULT_THRESHOLD = {"w2v2-aasist": "-11.5", "rawnet2": "-0.6931471805599453"}
PAD_THRESHOLD = float(os.getenv("AMFA_VOICE_PAD_THRESHOLD", _PAD_DEFAULT_THRESHOLD.get(PAD_MODEL, "-9.5")))
# AMFA_VOICE_PAD: "on" (default) lets the anti-spoof verdict decide (advisory or terminal, per bank). "shadow" scores and
# reports every recording but never warns or rejects on it: for measuring a new model before trusting it.
PAD_MODE = "shadow" if os.getenv("AMFA_VOICE_PAD", "on").strip().lower() == "shadow" else "on"
# The voiceprint match (ECAPA cosine). At 0.25 one teammate's voice passed as another's (2026-12-18, 3 speakers on real
# phone recordings). Measured 2026-12-19 on many voices, each enrolled from 3 clips as setup does: on NISP (345 Indian
# speakers, one studio microphone, so impostors sound alike) 1.76% of 830,760 impostor trials pass 0.50 and 0.11% pass
# 0.62, while 0.58% of 2,415 genuine checks are refused at 0.62; on LibriSpeech (40 speakers, varied recordings) no
# impostor passes 0.62 and 6.4% of 280 genuine checks are refused; on our phone, 1 of 35 genuine checks (0.599) is refused
# at 0.62 and no impostor scored above 0.44. 0.62 holds false accepts near 1 in 1,000 at the cost of more retries.
MATCH_THRESHOLD = max(float(os.getenv("AMFA_VOICE_MATCH_THRESHOLD", "0.62")), 0.20)
IDENT_THRESHOLD = max(float(os.getenv("AMFA_VOICE_IDENT_THRESHOLD", "0.30")), MATCH_THRESHOLD)
IDENT_MARGIN = max(float(os.getenv("AMFA_VOICE_IDENT_MARGIN", "0.05")), 0.0)
NB_SAMP = 64_600


def _torch():
    import torch
    torch.set_num_threads(int(os.getenv("AMFA_TORCH_THREADS", "2")))
    return torch


PAD_PEAK = 0.9          # the level the anti-spoof model is given; ASVspoof's training audio is loud and clean
PAD_TRIM_DB = 30.0      # frames this far below the loudest are silence at the ends of a recording


def pad_input(wav: np.ndarray, sr: int = 16_000) -> np.ndarray:
    """What the anti-spoof model is given: the recording without silence at its ends, at a fixed peak level.
    Measured 2026-11-18 on real recorded speech: the model scores it about 0 (real) as recorded, but -12 at a tenth of the
    volume, the same as silence (-12.1) and the same as every phone recording it had heard (-11.5 to -11.98). Leading
    silence also pulled some real samples down to -8.5 or -11.1. The speaker match is not affected: it gets the raw audio."""
    w = np.asarray(wav, dtype=np.float32)
    frame = sr // 40                                                    # 25 ms
    n = len(w) // frame
    if n:
        rms = np.sqrt((w[: n * frame].reshape(n, frame) ** 2).mean(axis=1) + 1e-12)
        loud = np.flatnonzero(rms >= rms.max() * 10 ** (-PAD_TRIM_DB / 20))
        if len(loud):
            margin = sr // 10                                           # keep 100 ms either side
            w = w[max(0, loud[0] * frame - margin): min(len(w), (loud[-1] + 1) * frame + margin)]
    peak = float(np.abs(w).max()) if len(w) else 0.0
    return w if peak < 1e-4 else (w * (PAD_PEAK / peak)).astype(np.float32)


def pad_waveform(x: np.ndarray, max_len: int = NB_SAMP) -> np.ndarray:
    if len(x) >= max_len:
        return x[:max_len]
    return np.tile(x, int(max_len / len(x)) + 1)[:max_len]


class RawNet2PAD:
    def __init__(self) -> None:
        torch = _torch()
        from amfa.factors.voice.rawnet2_model import RawNet

        cfg = yaml.safe_load((Path(__file__).parent / "model_config_RawNet.yaml").read_text())
        ckpt = artifacts.verified("voice/pre_trained_DF_RawNet2.pth")
        self.model = RawNet(cfg["model"], "cpu")
        state = torch.load(str(ckpt), map_location="cpu", weights_only=True)
        self.model.load_state_dict(state, strict=True)
        self.model.eval()
        self._torch = torch
        self._lock = threading.Lock()
        self.version = "rawnet2-asvspoof2021-DF"

    def score(self, wav: np.ndarray) -> float:
        x = self._torch.from_numpy(pad_waveform(pad_input(wav))).unsqueeze(0)
        with self._lock, self._torch.inference_mode():
            out = self.model(x)
        return float(out[0, 1].item())


class W2V2AasistPAD:
    """wav2vec 2.0 XLS-R + AASIST as an ONNX graph (no fairseq needed): 64,600 samples in, [spoof, bona fide] logits out.
    Where scripts/voice_pad_layer4.py has written the graph with the XLS-R layer-4 output (same weights, same logits), the
    same pass also gives the replay detector its input (analyse); without it there is no replay check."""

    LAYER4 = "voice/w2v2_aasist/w2v2-aasist-l4.onnx"

    def __init__(self) -> None:
        import onnxruntime as ort
        self.layer4 = artifacts.resolve(self.LAYER4).exists()
        path = artifacts.verified(self.LAYER4 if self.layer4 else "voice/w2v2_aasist/w2v2-aasist.onnx")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(os.getenv("AMFA_TORCH_THREADS", "2"))
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self._outputs = ["logits", "ssl4"] if self.layer4 else None
        self._lock = threading.Lock()
        self.version = "w2v2-aasist-asvspoof2019-LA"

    def analyse(self, wav: np.ndarray) -> tuple[float, np.ndarray | None]:
        """The anti-spoof score and, with the layer-4 graph, the replay detector's input (else None)."""
        from amfa.factors.voice.replay import layer4_mean
        x = pad_waveform(pad_input(wav))[None, :].astype(np.float32)
        with self._lock:
            out = self.sess.run(self._outputs, {"wav": x})
        spoof, bona = out[0][0]
        return float(bona - spoof), (layer4_mean(out[1]) if self.layer4 else None)

    def score(self, wav: np.ndarray) -> float:
        return self.analyse(wav)[0]


class EcapaSpeaker:
    def __init__(self) -> None:
        torch = _torch()
        from speechbrain.inference.speaker import EncoderClassifier

        local = artifacts.verify_directory(artifacts.ECAPA_DIR, artifacts.ECAPA_PINS)
        # hyperparams.yaml names the hub repo as pretrained_path; point it at the verified local copy
        self.clf = EncoderClassifier.from_hparams(source=str(local), savedir=str(local),
                                                  overrides={"pretrained_path": str(local)},
                                                  run_opts={"device": "cpu"})
        self.clf.eval()
        self._torch = torch
        self._lock = threading.Lock()
        self.version = "ecapa-tdnn-voxceleb"

    def embed(self, wav: np.ndarray) -> np.ndarray:
        x = self._torch.from_numpy(wav.astype(np.float32)).unsqueeze(0)
        with self._lock, self._torch.inference_mode():
            e = self.clf.encode_batch(x).squeeze().cpu().numpy().astype(np.float32)
        n = float(np.linalg.norm(e))
        return e / n if n > 0 else e


@lru_cache(maxsize=1)
def pad() -> W2V2AasistPAD | RawNet2PAD:
    return RawNet2PAD() if PAD_MODEL == "rawnet2" else W2V2AasistPAD()


@lru_cache(maxsize=1)
def speaker() -> EcapaSpeaker:
    return EcapaSpeaker()


def replay_head():
    """The replay detector, or None when its weights are not installed (it then decides nothing)."""
    from amfa.factors.voice import replay
    return replay.head()


def spoof_check(wav: np.ndarray) -> dict:
    """Both anti-spoof checks on one recording, from one pass of W2V2-AASIST. It is a spoof if W2V2-AASIST hears synthetic
    speech (score at or below PAD_THRESHOLD) or the replay detector, reading the same model's layer 4, hears a loudspeaker
    (score at or below its threshold). The detector also learned from our own phone recordings of five speakers and from
    simulated live and replayed voices in simulated rooms (scripts/voice_replay_train.py, voice_replay_augment.py), so that
    room echo alone does not read as a loudspeaker. Measured 2026-12-19, by detectors never trained on the clips judged:
    16.2% of ASVspoof 2017 replays accepted (17.6% from unheard loudspeakers); 10.0% of Svarah, 0% of NISP and 11.5% of
    ASVspoof's real voices refused; on our phone, each speaker judged by a detector that never heard that speaker, 0 of 44
    replays (all through one laptop) and 0 of 15 text-to-speech playbacks accepted, 0 of 58 live recordings of four speakers
    refused but 11 of 15 of a fifth's (her own phone, held close, in an echoey room); in rooms never trained on, 0 of 73
    simulated replays accepted. A replay-only verdict gets a retry and then another check, never a lock (core/orchestrator)."""
    p = pad()
    score, emb = p.analyse(wav) if hasattr(p, "analyse") else (p.score(wav), None)
    head = replay_head() if emb is not None else None
    replay = head.score(emb) if head is not None else None
    synthetic = score <= PAD_THRESHOLD
    replayed = replay is not None and replay <= head.threshold
    return {"score": score, "spoof": synthetic or replayed,
            "why": "SYNTHETIC" if synthetic else "REPLAYED" if replayed else None,
            "replayScore": None if replay is None else round(replay, 4),
            "replayThreshold": None if head is None else round(head.threshold, 4),
            "model": p.version + (f" + {head.version}" if head is not None else "")}


# The spoken-phrase check. "enforce" (default): a check whose words were not spoken fails, so a recording of anything else,
# made before the random prompt existed, cannot pass. "advisory" only notes it (that let a replayed recording of a
# different sentence through on 2026-12-06); "off" skips it.
PROMPT_CHECK = (os.getenv("AMFA_VOICE_PROMPT_CHECK", "enforce") or "enforce").lower()
# Measured 2026-12-16: the right prompt scored recall 0.86-1.0 (text-to-speech, also replayed), another prompt at most 0.57
# and other speech at most 0.14; 3 of 4 digits also has to be heard, the part an attacker cannot guess.
PROMPT_MIN_RECALL = float(os.getenv("AMFA_VOICE_PROMPT_MIN_RECALL", "0.7"))
PROMPT_MIN_DIGITS = float(os.getenv("AMFA_VOICE_PROMPT_MIN_DIGITS", "0.75"))
# What voice setup asks a customer to read (the app's Setup.SENTENCES and the web setup page's); each recording has to
# contain one of them.
ENROL_SENTENCES = ("My voice confirms my identity for my bank.",
                   "Seven orange rivers flow past the quiet mountain.",
                   "I approve payments only when I start them myself.")
ENROL_MIN_RECALL = float(os.getenv("AMFA_VOICE_ENROL_MIN_RECALL", "0.6"))
DIGIT_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]


def prompt_tokens(prompt: str) -> list[str]:
    out = []
    for t in prompt.lower().replace(",", " ").replace(".", " ").split():
        out.append(DIGIT_WORDS[int(t)] if t.isdigit() and len(t) == 1 else t)
    return out


def _lcs(a: list[str], b: list[str]) -> int:
    dp = [0] * (len(b) + 1)
    for x in a:
        prev = 0
        for j, y in enumerate(b, 1):
            cur = dp[j]
            dp[j] = prev + 1 if x == y else max(dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


class PromptASR:
    """Two small offline recognisers, US-English and Indian-English (artifacts.ASR_IN_DIR says why): a recording passes when
    either one hears what was asked. Each listens only for the words that could be asked, so it cannot drift into other words."""

    def __init__(self) -> None:
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        self.models = [Model(str(artifacts.verify_directory(artifacts.ASR_DIR, artifacts.ASR_PINS)))]
        if artifacts.resolve(artifacts.ASR_IN_DIR).exists():
            self.models.append(Model(str(artifacts.verify_directory(artifacts.ASR_IN_DIR, artifacts.ASR_IN_PINS))))
        self.version = "vosk-small-en-us-0.15" + (" + vosk-small-en-in-0.4" if len(self.models) > 1 else "")

    def heard(self, wav: np.ndarray, vocab: list[str], model=None) -> list[str]:
        import json
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(model or self.models[0], 16000, json.dumps(sorted(set(vocab)) + ["[unk]"]))
        rec.AcceptWaveform((np.clip(wav, -1, 1) * 32767).astype(np.int16).tobytes())
        return [w for w in json.loads(rec.FinalResult()).get("text", "").split() if w != "[unk]"]

    def _each(self, wav: np.ndarray, vocab: list[str]) -> list[list[str]]:
        return [self.heard(wav, vocab, m) for m in getattr(self, "models", [None])]

    def check(self, wav: np.ndarray, prompt: str) -> dict:
        want = prompt_tokens(prompt)
        digits = [w for w in want if w in DIGIT_WORDS]
        best = None
        for heard in self._each(wav, want + DIGIT_WORDS):
            recall = _lcs(want, heard) / max(len(want), 1)
            digit_recall = _lcs(digits, [w for w in heard if w in DIGIT_WORDS]) / len(digits) if digits else 1.0
            r = {"spoken": recall >= PROMPT_MIN_RECALL and digit_recall >= PROMPT_MIN_DIGITS,
                 "recall": round(recall, 3), "digitRecall": round(digit_recall, 3), "heardTokens": len(heard), "model": self.version}
            if best is None or (r["spoken"], r["recall"] + r["digitRecall"]) > (best["spoken"], best["recall"] + best["digitRecall"]):
                best = r
        return best

    def check_sentence(self, wav: np.ndarray, sentences=ENROL_SENTENCES) -> dict:
        """Which setup sentence, if any, this recording reads."""
        wants = [prompt_tokens(x) for x in sentences]
        best = None
        for heard in self._each(wav, [w for x in wants for w in x]):
            recalls = [_lcs(w, heard) / max(len(w), 1) for w in wants]
            i = int(np.argmax(recalls))
            r = {"spoken": recalls[i] >= ENROL_MIN_RECALL, "sentence": i, "recall": round(recalls[i], 3),
                 "heardTokens": len(heard), "model": self.version}
            if best is None or r["recall"] > best["recall"]:
                best = r
        return best


@lru_cache(maxsize=1)
def asr() -> PromptASR:
    return PromptASR()
