import threading
import time

import numpy as np

from eol.audio import tts
from eol.brain.llm import SentenceSplitter
from eol.core import profiler
from eol.core.idle import IdleUnloader


def test_profiler_disabled_is_noop():
    profiler.set_enabled(False)
    profiler.begin()
    profiler.mark("stt")
    assert profiler.end() is None


def test_profiler_line(tmp_path, monkeypatch):
    monkeypatch.setattr(profiler, "_write_file", lambda line: None)
    profiler.set_enabled(True)
    try:
        profiler.begin()
        profiler.mark("stt")
        profiler.mark("stt")  # повтор игнорируется
        profiler.mark("route")
        line = profiler.end()
        assert line.startswith("[lat] stt=") and "route=" in line and "total=" in line
        assert line.count("stt=") == 1
        assert profiler.end() is None  # уже закрыто
    finally:
        profiler.set_enabled(None)


def test_profiler_end_concurrent(monkeypatch):
    monkeypatch.setattr(profiler, "_write_file", lambda line: None)
    profiler.set_enabled(True)
    try:
        profiler.begin()
        profiler.mark("stt")
        results, errs = [], []

        def worker():
            try:
                results.append(profiler.end())
            except Exception as e:
                errs.append(e)

        ts = [threading.Thread(target=worker) for _ in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        assert not errs
        assert sum(1 for r in results if r is not None) == 1
    finally:
        profiler.set_enabled(None)


def test_idle_unloader_fires_once_and_touch_defers():
    fired = threading.Event()
    u = IdleUnloader(fired.set, 0.15)
    u.touch()
    time.sleep(0.08)
    u.touch()  # откладывает
    assert not fired.wait(0.1)
    assert fired.wait(0.5)


def test_idle_unloader_busy_postpones_and_zero_disables():
    state = {"busy": True}
    fired = threading.Event()
    u = IdleUnloader(fired.set, 0.1, busy=lambda: state["busy"])
    u.touch()
    assert not fired.wait(0.3)
    state["busy"] = False
    assert fired.wait(0.5)
    off = IdleUnloader(lambda: (_ for _ in ()).throw(AssertionError), 0)
    off.touch()
    assert off._timer is None


def test_early_clause_split():
    sp = SentenceSplitter(early_min=20)
    out = sp.feed("Конечно, сэр, сейчас всё сделаю, как вы просили. Готово.") + sp.flush()
    assert out[0].endswith(",") or "," in out[0]
    assert len(out[0]) >= 20 and out[-1].endswith("Готово.")
    assert "".join(out).replace(" ", "") == "Конечно,сэр,сейчасвсёсделаю,каквыпросили.Готово.".replace(" ", "")


def test_early_clause_off_and_short():
    assert SentenceSplitter().feed("Да, сэр, конечно, сделано. ") == ["Да, сэр, конечно, сделано."]
    sp = SentenceSplitter(early_min=40)
    assert sp.feed("Да, сэр. ") == ["Да, сэр."]


def test_tts_cache_and_unload():
    calls = []

    def synth(text, speaker):
        calls.append(text)
        return np.zeros(10, dtype=np.float32), 24000

    class P:
        def play(self, a, sr): pass
        def stop(self): pass

    tts.set_backend(synth, P())
    tts._cache.clear()
    tts.set_speaker("aidar")
    tts.say("Готово, сэр.")
    tts.wait(2)
    tts.say("Готово, сэр.")
    tts.wait(2)
    assert calls == ["Готово, сэр."]  # второй раз из кэша
    assert ("Готово, сэр.", "aidar") in tts._cache
    tts.unload()  # не-Silero бэкенд: не падает и сохраняет кэш
    assert ("Готово, сэр.", "aidar") in tts._cache
    tts.stop()


def test_barge_in_stops_tts_and_bumps_epoch():
    import types
    import main as eol_main

    stops = []
    starts = []
    fake_core = types.SimpleNamespace(
        _epoch=0,
        tts=types.SimpleNamespace(stop=lambda: stops.append(True)),
        rec=types.SimpleNamespace(start=lambda: starts.append(True)),
    )
    ok = eol_main.Core._on_record_start(fake_core)
    assert ok is True
    assert fake_core._epoch == 1
    assert stops == [True]
    assert starts == [True]
