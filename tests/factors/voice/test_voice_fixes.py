"""The voice fixes from the December 2026 phone tests: P12 (a replayed recording of other words passed), P21 (silent
recordings enrolled, a silent check passed once) and the anti-spoof model switched on. Scripted models, no weights."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from amfa.common import artifacts
from amfa.common.contract import PadMode
from amfa.common.media import audio_quality, speech_seconds
from amfa.engine.policy import TenantPolicy
from amfa.factors.base import internal_auth
from amfa.factors.voice import models as vm
from amfa.factors.voice import service
from tests.factors.voice.test_service import QUALITY, FakePad, FakeSpeaker, enrol

SR = 16000
RNG = np.random.default_rng(5)

# ---- what counts as speech (media.speech_seconds) -----------------------------------------------------------------------------

def voice(seconds=3.0):
    """Something with a voice's structure: a pitch that glides between 110 and 190 Hz, its harmonics, and syllables."""
    t = np.arange(int(SR * seconds)) / SR
    f0 = 150 + 40 * np.sin(2 * np.pi * 0.7 * t)
    phase = 2 * np.pi * np.cumsum(f0) / SR
    w = sum(np.sin(k * phase) / k for k in range(1, 8))
    return (0.3 * w * (np.sin(2 * np.pi * 3 * t) > -0.3)).astype(np.float32)


def breathing(seconds=8.0):
    """A "silent" phone recording: low room noise, a breath or rustle every second, taps on the case."""
    n = int(SR * seconds)
    w = RNG.standard_normal(n) * 0.003
    for i in RNG.integers(0, n - 6000, size=int(seconds)):
        k = int(RNG.integers(1500, 6000))
        w[i:i + k] += np.hanning(k) * RNG.standard_normal(k) * RNG.uniform(0.05, 0.3)
    for i in RNG.integers(0, n - 3, size=3):
        w[i:i + 3] += RNG.uniform(-0.9, 0.9, 3)
    return w.astype(np.float32)


def test_a_voice_counts_as_speech():
    assert speech_seconds(voice()) > 1.5


@pytest.mark.parametrize("name,wav", [
    ("digital silence", np.zeros(4 * SR, np.float32)),
    ("faint hiss", (RNG.standard_normal(4 * SR) * 3e-4).astype(np.float32)),
    ("loud white noise", (RNG.standard_normal(4 * SR) * 0.2).astype(np.float32)),
    ("mains hum", (0.2 * np.sin(2 * np.pi * 50 * np.arange(4 * SR) / SR)).astype(np.float32)),
])
def test_noise_is_not_speech(name, wav):
    assert speech_seconds(wav) < service.MIN_SPEECH_S, name


def test_breathing_and_rustle_is_not_speech_though_the_old_loudness_measure_called_it_speech():
    """P21: recordings like this had a second or more of "voiced" (loud) frames, and three of them enrolled."""
    w = breathing()
    q = audio_quality(w)
    assert q["voicedS"] >= service.MIN_VOICED_S                    # the old measure is fooled
    assert q["speechS"] < service.MIN_SPEECH_S                     # the new one is not
    assert service._quality_problem(q) == "NOT_ENOUGH_SPEECH"


def test_a_voice_passes_the_quality_check():
    assert service._quality_problem(audio_quality(voice())) is None


# ---- the spoken-phrase check (models.PromptASR) -------------------------------------------------------------------------------

def asr_hearing(words):
    a = vm.PromptASR.__new__(vm.PromptASR)
    a.version = "scripted"
    a.heard = lambda wav, vocab, model=None: words.split()
    return a


PROMPT = "canyon garden orbit 1 8 4 7"


PROMPT = "canyon garden orbit 1 8 4 7"


def test_the_phrase_check_is_enforced_by_default():
    assert vm.PROMPT_CHECK == "enforce"


def test_the_right_words_pass():
    assert asr_hearing("canyon garden orbit one eight four seven").check(None, PROMPT)["spoken"]


def test_other_words_fail():
    """P12: a recording of a different sentence."""
    r = asr_hearing("the river is quiet today").check(None, PROMPT)
    assert not r["spoken"] and r["recall"] < vm.PROMPT_MIN_RECALL


def test_the_words_without_the_digits_fail():
    """The three words come from a list of 16; the four digits are what a recording made beforehand cannot hold."""
    r = asr_hearing("canyon garden orbit one two").check(None, PROMPT)
    assert not r["spoken"] and r["digitRecall"] < vm.PROMPT_MIN_DIGITS


def test_one_digit_misheard_still_passes():
    assert asr_hearing("canyon garden orbit one eight five seven").check(None, PROMPT)["spoken"]


def test_silence_fails():
    assert not asr_hearing("").check(None, PROMPT)["spoken"]


def test_each_setup_sentence_is_recognised_and_other_speech_is_not():
    for i, sentence in enumerate(vm.ENROL_SENTENCES):
        r = asr_hearing(" ".join(vm.prompt_tokens(sentence))).check_sentence(None)
        assert r["spoken"] and r["sentence"] == i
    assert not asr_hearing("orbit garden").check_sentence(None)["spoken"]


# ---- the service --------------------------------------------------------------------------------------------------------------

class FakeASR:
    version = "fake-asr"

    def __init__(self):
        self.spoken = True

    def check(self, wav, prompt):
        return {"spoken": self.spoken, "recall": 1.0 if self.spoken else 0.1, "digitRecall": 1.0 if self.spoken else 0.0,
                "heardTokens": 7, "model": self.version}

    def check_sentence(self, wav):
        return {"spoken": self.spoken, "sentence": 0, "recall": 1.0 if self.spoken else 0.1, "heardTokens": 7,
                "model": self.version}


@pytest.fixture


def env(monkeypatch):
    pad, asr = FakePad(), FakeASR()
    quality = dict(QUALITY)
    monkeypatch.setattr(vm, "speaker", lambda: FakeSpeaker())
    monkeypatch.setattr(vm, "pad", lambda: pad)
    monkeypatch.setattr(vm, "asr", lambda: asr)
    monkeypatch.setattr(vm, "replay_head", lambda: None)
    monkeypatch.setattr(service, "decode_audio",
                        lambda data: (np.full(16000, float(data), dtype=np.float32), f"d{data}", dict(quality)))
    service.app.dependency_overrides[internal_auth] = lambda: None
    yield TestClient(service.app), pad, asr, quality
    service.app.dependency_overrides.clear()


def check(client, tenant, code, pad_mode=PadMode.TERMINAL, prompt=PROMPT):
    body = {"tenantId": tenant, "userId": "cu_1", "sessionId": "s", "transactionId": "t",
            "challenge": {"prompt": prompt}, "padMode": pad_mode.value, "payload": {"audio": str(code)}}
    return client.post("/factor/verify", json=body).json()


def setup(client, tenant, codes=("1.01", "1.02", "1.03")):
    body = {"tenantId": tenant, "userId": "cu_1", "payload": {"samples": list(codes)}}
    return client.post("/factor/enroll", json=body).json()


def test_a_live_voice_saying_the_prompt_passes(env):
    client, pad, asr, _ = env
    enrol("tn_f1", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD + 3
    r = check(client, "tn_f1", 1.0)
    assert r["status"] == "PASSED" and r["failureReason"] is None and r["pad"]["verdict"] == "BONAFIDE"


def test_a_recording_of_other_words_fails_even_in_the_owners_voice(env):
    """P12: the owner's own voice, the wrong words, ₹5,000 sent. Now the check fails."""
    client, pad, asr, _ = env
    enrol("tn_f2", {"cu_1": 1})
    asr.spoken = False
    r = check(client, "tn_f2", 1.0)
    assert r["status"] == "FAILED" and r["failureReason"] == "PROMPT_NOT_SPOKEN"


def test_a_spoof_is_refused_outright(env):
    client, pad, asr, _ = env
    enrol("tn_f3", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD - 2
    r = check(client, "tn_f3", 1.0)
    assert r["status"] == "SPOOF_DETECTED" and r["failureReason"] == "PRESENTATION_ATTACK_DETECTED"
    assert r["livenessPassed"] is False and r["pad"]["verdict"] == "SPOOF"


def test_a_silent_check_fails(env):
    """P21: a silent check passed once."""
    client, pad, asr, quality = env
    enrol("tn_f4", {"cu_1": 1})
    quality["speechS"] = 0.0
    r = check(client, "tn_f4", 1.0)
    assert r["status"] == "FAILED" and r["failureReason"] == "NOT_ENOUGH_SPEECH"


def test_setup_from_silent_recordings_is_refused(env):
    """P21: three silent recordings enrolled."""
    client, _, _, quality = env
    quality["speechS"] = 0.0
    r = setup(client, "tn_f5")
    assert r["enrolled"] is False and r["reason"] == "NOT_ENOUGH_SPEECH"


def test_setup_without_the_sentences_is_refused(env):
    client, _, asr, _ = env
    asr.spoken = False
    r = setup(client, "tn_f6")
    assert r["enrolled"] is False and r["reason"] == "SENTENCE_NOT_SPOKEN"


def test_setup_from_recorded_or_synthetic_voices_is_refused(env):
    client, pad, _, _ = env
    pad.score_value = vm.PAD_THRESHOLD - 2
    r = setup(client, "tn_f7")
    assert r["enrolled"] is False and r["reason"] == "REJECTED_SPOOF"


def test_setup_from_three_live_readings_works(env):
    client, pad, _, _ = env
    pad.score_value = vm.PAD_THRESHOLD + 3
    r = setup(client, "tn_f8")
    assert r["enrolled"] is True and len(r["quality"]["sentenceRecall"]) == 3


# ---- defaults and the model file ----------------------------------------------------------------------------------------------

def test_banks_refuse_voice_spoofs_by_default():
    assert TenantPolicy.model_fields["padModes"].default_factory()["VOICE"] == "terminal"


def test_the_anti_spoof_model_file_is_pinned_with_its_licence():
    pin = next(p for p in artifacts.PINS if p.path == "voice/w2v2_aasist/w2v2-aasist.onnx")
    assert len(pin.sha256) == 64 and pin.license == "MIT"


# ---- the second (Indian-English) recogniser -----------------------------------------------------------------------------------

def test_either_recogniser_hearing_the_prompt_is_enough_and_neither_is_not():
    a = vm.PromptASR.__new__(vm.PromptASR)
    a.version, a.models = "us + in", ["us", "in"]
    heard = {"us": "canyon garden orbit one", "in": "canyon garden orbit one eight four seven"}
    a.heard = lambda wav, vocab, model=None: heard[model].split()
    assert a.check(None, PROMPT)["spoken"]                        # US-English missed three digits, Indian-English none
    heard["in"] = "canyon garden orbit two"
    assert not a.check(None, PROMPT)["spoken"]


# ---- the replay detector (XLS-R layer 4 of W2V2-AASIST) -----------------------------------------------------------------------

class FakeHead:
    version = "fake-replay"
    threshold = 0.0

    def __init__(self, value):
        self.value = value

    def score(self, wav):
        return self.value


def test_a_voice_played_from_a_loudspeaker_is_refused_and_the_reason_kept(env, monkeypatch):
    client, pad, asr, _ = env
    enrol("tn_r1", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD + 5                       # W2V2-AASIST hears real speech...
    monkeypatch.setattr(vm, "replay_head", lambda: FakeHead(-1.0))  # ...the replay detector hears a loudspeaker
    r = check(client, "tn_r1", 1.0)
    # refused, under its own reason: a real voice in an echoey room can look the same, so the session retries, then substitutes
    assert r["status"] == "SPOOF_DETECTED" and r["failureReason"] == "REPLAY_SUSPECTED"
    assert r["detail"]["antiSpoof"]["why"] == "REPLAYED" and r["pad"]["model"].endswith("fake-replay")


def test_synthetic_speech_is_refused_whatever_the_replay_detector_says(env, monkeypatch):
    client, pad, asr, _ = env
    enrol("tn_r2", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD - 1
    monkeypatch.setattr(vm, "replay_head", lambda: FakeHead(3.0))
    r = check(client, "tn_r2", 1.0)
    assert r["status"] == "SPOOF_DETECTED" and r["detail"]["antiSpoof"]["why"] == "SYNTHETIC"


def test_a_live_voice_passes_both_and_the_replay_score_is_recorded(env, monkeypatch):
    client, pad, asr, _ = env
    enrol("tn_r3", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD + 5
    monkeypatch.setattr(vm, "replay_head", lambda: FakeHead(2.5))
    r = check(client, "tn_r3", 1.0)
    assert r["status"] == "PASSED" and r["detail"]["antiSpoof"] == {"why": None, "replayScore": 2.5, "replayThreshold": 0.0}


def test_setup_from_recordings_played_back_is_refused(env, monkeypatch):
    client, pad, _, _ = env
    pad.score_value = vm.PAD_THRESHOLD + 5
    monkeypatch.setattr(vm, "replay_head", lambda: FakeHead(-1.0))
    r = setup(client, "tn_r4")
    assert r["enrolled"] is False and r["reason"] == "REJECTED_SPOOF" and r["quality"]["spoofWhy"] == ["REPLAYED"] * 3


def test_the_shipped_replay_detector_reads_layer_4_and_was_judged_on_clips_it_never_heard():
    from amfa.factors.voice import replay
    h = replay.head()
    assert h is not None and len(h.coef) == len(h.mean) == 1024
    assert "CC BY-NC" in h.card["licences"]["ASVspoof 2017 v2"]
    # trained on our own phone recordings too (five speakers, replays through one laptop), each speaker judged by a head
    # that never heard that speaker
    assert h.card["trainedOn"]["ownSpeakers"] == 5 and h.card["trainedOn"]["ownRecordings"] > 0
    assert h.card["trainedOn"]["simulatedClips"] > 0                         # simulated rooms: echo alone is not a loudspeaker
    assert h.card["measured"]["sets"]["libri_replay_sim_test (spoof)"][0] == 0.0     # simulated replays, rooms never trained on
    sets = h.card["measured"]["sets"]
    assert sets["own_replay (spoof)"] == [0.0, 44] and sets["own_tts (spoof)"] == [0.0, 15]
    assert sets["asv17_eval (spoof)"][0] < 25 and sets["nisp (live)"][0] <= 5 and sets["svarah (live)"][0] <= 10
    by_speaker = h.card["measured"]["ownBySpeakerNeverHeard"]
    assert sum(v["liveRefused"][0] == 0.0 for v in by_speaker.values()) >= 4   # the fifth: see voice_replay_train.py
    assert h.card["measured"]["asvspoof2017Eval"]["replayAcceptedUnheardLoudspeakers"][1] > 1000


def test_layer4_mean_averages_frames_of_the_first_item():
    from amfa.factors.voice.replay import layer4_mean
    a = np.zeros((3, 1, 4), np.float32)
    a[:, 0, 0] = [1, 2, 3]
    assert layer4_mean(a).tolist() == [2.0, 0.0, 0.0, 0.0]


def test_without_the_layer4_graph_there_is_no_replay_score(env, monkeypatch):
    client, pad, asr, _ = env
    enrol("tn_r5", {"cu_1": 1})
    pad.score_value = vm.PAD_THRESHOLD + 5
    monkeypatch.setattr(pad, "analyse", lambda wav: (pad.score_value, None), raising=False)
    monkeypatch.setattr(vm, "replay_head", lambda: FakeHead(-1.0))   # weights installed, but nothing to read
    r = check(client, "tn_r5", 1.0)
    assert r["status"] == "PASSED" and r["detail"]["antiSpoof"] == {"why": None, "replayScore": None, "replayThreshold": None}


def test_the_layer4_graph_is_pinned_and_built_from_the_pinned_model():
    pin = next(p for p in artifacts.PINS if p.path == "voice/w2v2_aasist/w2v2-aasist-l4.onnx")
    assert len(pin.sha256) == 64 and pin.license == "MIT" and pin.source.startswith("derived: scripts/voice_pad_layer4.py")
    src = [p.path for p in artifacts.PINS]
    assert src.index("voice/w2v2_aasist/w2v2-aasist.onnx") < src.index(pin.path)     # fetched before it is built


# ---- the voiceprint line ------------------------------------------------------------------------------------------------------

def test_the_voiceprint_line_holds_false_accepts_near_one_in_a_thousand():
    """2026-12-19: on NISP (345 Indian speakers, one studio microphone) 1.76% of impostor trials passed 0.50 and 0.11%
    pass 0.62; on our phone no impostor scored above 0.44. The old line, 0.25, let one teammate pass as another."""
    assert 0.60 <= vm.MATCH_THRESHOLD <= 0.65 and vm.IDENT_THRESHOLD >= vm.MATCH_THRESHOLD
