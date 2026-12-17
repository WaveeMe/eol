import threading
import time

import numpy as np
import pytest

from eol.audio import tts
from eol.core.events import bus


class FakePlayer:
    def __init__(self, delay=0.05):
        self.played, self.delay = [], delay
        self._stop = threading.Event()

    def play(self, audio, sr):
        self._stop.clear()
        self.played.append(len(audio))
        self._stop.wait(self.delay)

    def stop(self):
        self._stop.set()


@pytest.fixture
def env():
    events, texts = [], []
    h = lambda p: events.append(p["state"])
    bus.on("state_changed", h)

    def synth(text, speaker):
        texts.append((text, speaker))
        return np.zeros(len(text), dtype=np.float32), 24000

    pl = FakePlayer()
    tts.set_backend(synth, pl)
    tts.set_speaker("aidar")
    yield events, texts, pl
    tts.stop()
    bus.off("state_changed", h)


def test_say_block_and_events(env):
    events, texts, pl = env
    tts.say("Привет, сэр", block=True)
    time.sleep(0.05)
    assert texts == [("Привет, сэр", "aidar")]
    assert events == ["speaking", "idle"]
    assert not tts.is_speaking()


def test_say_sentences_order(env):
    events, texts, pl = env
    tts.set_speaker("eugene")
    tts.say_sentences(iter(["Раз.", "Два.", "Три."]), block=True)
    time.sleep(0.05)
    assert [t for t, _ in texts] == ["Раз.", "Два.", "Три."]
    assert all(s == "eugene" for _, s in texts)
    assert pl.played == [4, 4, 4]
    assert events == ["speaking", "idle"]


def test_stop_clears_queue(env):
    events, texts, pl = env
    pl.delay = 2.0
    for i in range(5):
        tts.say(f"Фраза {i}")
    time.sleep(0.1)
    assert tts.is_speaking()
    tts.stop()
    assert not tts.is_speaking()
    time.sleep(0.2)
    assert len(pl.played) <= 2
    assert events[-1] == "idle"


def test_empty_text_ignored(env):
    tts.say("  ...  ")
    assert not tts.is_speaking()


@pytest.mark.parametrize("n,exp", [
    (0, "ноль"), (1, "один"), (14, "четырнадцать"), (21, "двадцать один"),
    (101, "сто один"), (2000, "две тысячи"), (1001, "одна тысяча один"),
    (25000, "двадцать пять тысяч"), (1000000, "один миллион"),
    (-5, "минус пять"), (111111, "сто одиннадцать тысяч сто одиннадцать"),
])
def test_int_to_words(n, exp):
    assert tts.int_to_words(n) == exp


def test_normalize_numbers():
    assert tts.normalize_numbers("Сейчас 21 градус") == "Сейчас двадцать один градус"
    assert tts.normalize_numbers("50%") == "пятьдесят процентов"
    assert tts.normalize_numbers("3,5") == "три целых пять десятых"
    assert tts.normalize_numbers("без цифр") == "без цифр"


def test_postfx_shape_and_peak():
    from eol.audio import postfx
    sr = 24000
    a = (0.5 * np.sin(2 * np.pi * 200 * np.arange(sr) / sr)).astype(np.float32)
    cfg = {"tts.fx.enabled": True}.get
    out = postfx.process(a, sr, lambda k, d=None: cfg(k, d))
    assert out.dtype == np.float32 and len(out) > len(a) and np.abs(out).max() <= 0.98
    assert postfx.process(a, sr, lambda k, d=None: d) is a  # выключено по умолчанию


def test_say_voice_override(env):
    events, texts, pl = env
    tts.say("Тест голоса", block=True, voice="xenia")
    tts.say("Обычный голос", block=True)
    assert texts == [("Тест голоса", "xenia"), ("Обычный голос", "aidar")]


def test_postfx_rt60_zero_safe():
    from eol.audio import postfx
    a = np.ones(100, dtype=np.float32) * 0.2
    assert postfx._impulse(24000, 0.0).size == 0
    assert postfx.room(a, 24000, wet=0.2, rt60=0.0) is a


def test_sdplayer_reuses_stream_and_fallback(monkeypatch):
    import sys
    import types
    opened = []
    writes = []

    class FakeStream:
        def __init__(self, **kw):
            opened.append(kw)
            self.active = False

        def start(self):
            self.active = True

        def write(self, data):
            writes.append(len(data))

        def abort(self):
            self.active = False

        def close(self):
            self.active = False

    played_fallback = []
    fake_sd = types.SimpleNamespace(
        OutputStream=FakeStream,
        play=lambda a, sr, device=None: played_fallback.append((len(a), sr)),
        wait=lambda: None,
        stop=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)

    p = tts._SDPlayer()
    a = np.ones(1200, dtype=np.float32)
    p.play(a, 24000)
    p.play(a, 24000)
    assert len(opened) == 1  # поток переиспользован
    assert len(writes) == 4  # 1200 / 960 -> 2 блока * 2 вызова
    p.stop()

    # Fallback если OutputStream недоступен
    fake_sd_no_stream = types.SimpleNamespace(
        play=lambda a, sr, device=None: played_fallback.append((len(a), sr)),
        wait=lambda: None,
        stop=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd_no_stream)
    p2 = tts._SDPlayer()
    p2.play(a, 24000)
    assert played_fallback == [(1200, 24000)]
