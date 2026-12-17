import numpy as np

from eol.audio import stt


def test_log_mel_shape():
    sr = 16000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    m = stt.log_mel(x)
    assert m.shape == (64, 1 + sr // 160) and np.isfinite(m).all()
    m80 = stt.log_mel(x, n_mels=80, n_fft=400, win_length=400)
    assert m80.shape == (80, 1 + sr // 160)


def test_mel_energy_at_low_band_for_low_tone():
    sr = 16000
    x = np.sin(2 * np.pi * 300 * np.arange(sr) / sr).astype(np.float32)
    m = stt.log_mel(x).mean(axis=1)
    assert m.argmax() < 16


def test_ctc_greedy():
    vocab = ["а", "б", "▁"]  # blank = 3
    ids = [0, 0, 3, 0, 2, 1, 1, 3]
    logits = np.full((len(ids), 4), -5.0)
    for i, k in enumerate(ids):
        logits[i, k] = 5.0
    assert stt.ctc_greedy_decode(logits, vocab) == "аа б"


def test_load_vocab(tmp_path):
    p = tmp_path / "v.txt"
    p.write_text("а 0\nб 1\n▁ 2\n", encoding="utf-8")
    assert stt.load_vocab(p) == ["а", "б", "▁"]


def test_silent_or_short_returns_empty():
    s = stt.STT()
    assert s.transcribe(np.zeros(16000, dtype=np.float32)) == ""
    assert s.transcribe(np.ones(100, dtype=np.float32)) == ""


def test_module_transcribe_lazy_cached(monkeypatch):
    calls = []

    class FakeSTT:
        def transcribe(self, audio):
            calls.append(len(audio))
            return "привет"

    monkeypatch.setattr(stt, "_default_stt", None)
    monkeypatch.setattr(stt, "STT", FakeSTT)
    a = np.ones(3200, dtype=np.float32) * 0.1
    assert stt.transcribe(a) == "привет"
    assert stt.transcribe(a) == "привет"
    assert calls == [3200, 3200]
