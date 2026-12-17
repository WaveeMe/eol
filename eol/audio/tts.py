"""TTS: Silero v5_ru на CPU (v4_ru запасной). Очередь, фоновые потоки синтеза и воспроизведения."""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from pathlib import Path
from typing import Iterable

from collections import OrderedDict

import numpy as np

from eol.core import profiler
from eol.core.events import bus

log = logging.getLogger(__name__)

MODEL_URL = "https://models.silero.ai/models/tts/ru/v4_ru.pt"  # оставлено для совместимости
MODEL_URL_FMT = "https://models.silero.ai/models/tts/ru/{name}.pt"
DEFAULT_MODEL = "v5_ru"  # tts.model: v5_ru (по умолчанию, ~140 МБ) | v4_ru (запасная, 39 МБ)
FALLBACK_MODEL = "v4_ru"
MAX_CHUNK = 800

# ---------------- числа -> слова ----------------
_ONES_M = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
_ONES_F = ["", "одна", "две"] + _ONES_M[3:]
_TEENS = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
          "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят",
         "восемьдесят", "девяносто"]
_HUND = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот",
         "восемьсот", "девятьсот"]
_SCALES = [("тысяча", "тысячи", "тысяч", True), ("миллион", "миллиона", "миллионов", False),
           ("миллиард", "миллиарда", "миллиардов", False)]


def _plural(n: int, one: str, few: str, many: str) -> str:
    if 11 <= n % 100 <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def _triplet(n: int, fem: bool) -> list[str]:
    w = []
    if n >= 100:
        w.append(_HUND[n // 100])
    n %= 100
    if 10 <= n < 20:
        w.append(_TEENS[n - 10])
    else:
        if n >= 20:
            w.append(_TENS[n // 10])
        if n % 10:
            w.append((_ONES_F if fem else _ONES_M)[n % 10])
    return w


def int_to_words(n: int, fem: bool = False) -> str:
    if n < 0:
        return "минус " + int_to_words(-n, fem)
    if n == 0:
        return "ноль"
    if n >= 10 ** 12:
        return " ".join(int_to_words(int(d)) for d in str(n))
    parts: list[str] = []
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    for i in range(len(groups) - 1, -1, -1):
        g = groups[i]
        if not g:
            continue
        if i == 0:
            parts += _triplet(g, fem)
        else:
            one, few, many, f = _SCALES[i - 1]
            parts += _triplet(g, f)
            parts.append(_plural(g, one, few, many))
    return " ".join(parts)


_NUM_RE = re.compile(r"(?<![\w.])(-?)(\d+)(?:[.,](\d+))?(\s?%)?")


def normalize_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        neg, whole, frac, pct = m.group(1), m.group(2), m.group(3), m.group(4)
        out = ("минус " if neg else "") + int_to_words(int(whole), fem=bool(frac))
        if frac:
            out += " " + ("целая" if int(whole) % 10 == 1 and int(whole) % 100 != 11 else "целых")
            den = len(frac)
            names = {1: ("десятая", "десятых"), 2: ("сотая", "сотых"), 3: ("тысячная", "тысячных")}
            fv = int(frac)
            if den in names:
                out += " " + int_to_words(fv, fem=True) + " " + (
                    names[den][0] if fv % 10 == 1 and fv % 100 != 11 else names[den][1])
            else:
                out = ("минус " if neg else "") + int_to_words(int(whole)) + " запятая " + " ".join(
                    int_to_words(int(d)) for d in frac)
        if pct:
            out += " процентов" if not frac else " процента"
        return out
    return _NUM_RE.sub(repl, text)


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK:
        return [text]
    parts, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", text):
        if len(cur) + len(s) + 1 > MAX_CHUNK and cur:
            parts.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()
    if cur:
        parts.append(cur)
    return [p[i:i + MAX_CHUNK] for p in parts for i in range(0, len(p), MAX_CHUNK)]


# ---------------- бэкенды ----------------
class _SileroSynth:
    def __init__(self) -> None:
        self.model = None
        self.sample_rate = 24000
        self.v5 = False
        self._lock = threading.RLock()

    def load(self) -> None:
        with self._lock:
            import torch
            from eol.core.config import cfg, ROOT
            self.sample_rate = int(cfg.get_path("tts.sample_rate", 24000))
            d = Path(cfg.get_path("tts.model_dir", "models/silero"))
            d = d if d.is_absolute() else ROOT / d
            d.mkdir(parents=True, exist_ok=True)
            name = str(cfg.get_path("tts.model", DEFAULT_MODEL))
            path = d / f"{name}.pt"
            if not path.exists():
                try:
                    part = str(path) + ".part"
                    torch.hub.download_url_to_file(MODEL_URL_FMT.format(name=name), part)
                    os.replace(part, str(path))
                except Exception:
                    if name == FALLBACK_MODEL:
                        raise
                    log.exception("Не удалось скачать %s, откат на %s", name, FALLBACK_MODEL)
                    name = FALLBACK_MODEL
                    path = d / f"{name}.pt"
                    if not path.exists():
                        part = str(path) + ".part"
                        torch.hub.download_url_to_file(MODEL_URL_FMT.format(name=name), part)
                        os.replace(part, str(path))
            self.v5 = name.startswith("v5")
            n = int(cfg.get_path("tts.threads", 4))
            torch.set_num_threads(max(1, min(n, torch.get_num_threads())))
            try:
                torch.set_num_interop_threads(1)
            except RuntimeError:  # уже зафиксировано
                pass
            imp = torch.package.PackageImporter(str(path))
            self.model = imp.load_pickle("tts_models", "model")
            self.model.to("cpu")
            try:
                self.model.eval()
            except Exception:
                pass
            # Прогрев PyTorch JIT на 1 слове при загрузке, чтобы первый ответ не тормозил (~850мс -> ~160мс)
            try:
                with torch.inference_mode():
                    kw = dict(put_accent=True, put_yo=True)
                    if self.v5:
                        kw.update(put_stress_homo=True, put_yo_homo=True)
                    self.model.apply_tts(text="да", speaker=_get_speaker(),
                                         sample_rate=self.sample_rate, **kw)
            except Exception:
                log.debug("TTS warmup apply_tts failed", exc_info=True)

    def unload(self) -> None:
        with self._lock:
            self.model = None
        import gc
        gc.collect()
        log.info("TTS выгружен")

    def __call__(self, text: str, speaker: str) -> tuple[np.ndarray, int]:
        with self._lock:
            if self.model is None:
                self.load()
            import torch
            with torch.inference_mode():
                kw = dict(put_accent=True, put_yo=True)
                if self.v5:  # омографы (замок/зАмок) — только в v5
                    kw.update(put_stress_homo=True, put_yo_homo=True)
                audio = self.model.apply_tts(text=text, speaker=speaker, sample_rate=self.sample_rate, **kw)
            a = audio.numpy().astype(np.float32)
        from eol.core.config import cfg
        from eol.audio import postfx
        return postfx.process(a, self.sample_rate, cfg.get_path), self.sample_rate


class _SDPlayer:
    def __init__(self) -> None:
        self._stream = None
        self._stream_cfg: tuple[int, object] | None = None
        self._stream_lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._armed = False

    def arm(self) -> None:
        """Сбросить флаг остановки заранее: stop() между проверкой и play() не должен потеряться."""
        self._stop_evt.clear()
        self._armed = True

    def _get_stream(self, sd, sr: int, dev):
        with self._stream_lock:
            if self._stream is not None and self._stream_cfg == (sr, dev):
                if not getattr(self._stream, "active", False):
                    self._stream.start()
                return self._stream
            self._close_stream_locked()
            stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32",
                                     device=dev, latency="low")
            stream.start()
            self._stream = stream
            self._stream_cfg = (sr, dev)
            return stream

    def _close_stream_locked(self) -> None:
        s, self._stream = self._stream, None
        self._stream_cfg = None
        if s is not None:
            try:
                s.abort()
            except Exception:
                pass
            try:
                s.close()
            except Exception:
                pass

    def play(self, audio: np.ndarray, sr: int) -> None:
        import sounddevice as sd
        from eol.core.config import cfg
        global _playing
        if not self._armed:
            self._stop_evt.clear()
        self._armed = False
        if self._stop_evt.is_set():
            return
        dev = cfg.get_path("audio.output_device", None)
        _playing = (audio, sr, time.perf_counter())
        try:
            if hasattr(sd, "OutputStream"):
                try:
                    stream = self._get_stream(sd, sr, dev)
                    buf = np.asarray(audio, dtype=np.float32).reshape(-1, 1)
                    block = max(512, int(sr * 0.04))
                    for i in range(0, len(buf), block):
                        if self._stop_evt.is_set():
                            with self._stream_lock:
                                self._close_stream_locked()  # сбросить хвост буфера
                            return
                        stream.write(buf[i:i + block])
                    return
                except Exception:
                    with self._stream_lock:
                        self._close_stream_locked()
                    if self._stop_evt.is_set():
                        return
                    log.debug("OutputStream failed, falling back to sd.play", exc_info=True)
            sd.play(audio, sr, device=dev)
            sd.wait()
        finally:
            _playing = None

    def stop(self) -> None:
        # поток здесь не закрываем: close() во время write() из другого потока роняет PortAudio
        self._stop_evt.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass


_playing = None  # (audio, sr, t0) текущего воспроизведения — для уровня в оверлее
_synth = None   # callable(text, speaker) -> (np.ndarray, sample_rate)
_player = None  # объект с play(audio, sr) (блокирующий) и stop()
_speaker: str | None = None

_lock = threading.Lock()
_cond = threading.Condition(_lock)
_text_q: queue.Queue = queue.Queue()
_play_q: queue.Queue = queue.Queue(maxsize=2)
_pending = 0
_gen = 0
_emitted_speaking = False
_threads: list[threading.Thread] = []


def set_backend(synth, player) -> None:
    """Подмена синтезатора/плеера (для тестов)."""
    global _synth, _player
    _synth, _player = synth, player


def set_speaker(name: str) -> None:
    global _speaker
    _speaker = name


def _get_speaker() -> str:
    if _speaker:
        return _speaker
    from eol.core.config import cfg
    return cfg.get_path("tts.speaker", "aidar")


def load() -> None:
    global _synth, _player
    with _model_lock:
        if _synth is None:
            s = _SileroSynth()
            s.load()
            _synth = s
        elif isinstance(_synth, _SileroSynth) and _synth.model is None:  # после unload()
            _synth.load()
        if _player is None:
            _player = _SDPlayer()
    _ensure_threads()


def _ensure_threads() -> None:
    global _synth, _player
    with _lock:
        if _threads and all(t.is_alive() for t in _threads):
            return
        if _synth is None:
            _synth = _SileroSynth()
        if _player is None:
            _player = _SDPlayer()
        _threads.clear()
        for fn in (_synth_loop, _play_loop):
            t = threading.Thread(target=fn, daemon=True, name=fn.__name__)
            t.start()
            _threads.append(t)


def _finish_one(gen: int) -> None:
    """Одна единица работы завершена (сыграна или отброшена)."""
    global _pending, _emitted_speaking
    emit_idle = False
    with _cond:
        if gen == _gen:
            _pending = max(0, _pending - 1)
        if _pending == 0 and _emitted_speaking:
            _emitted_speaking = False
            emit_idle = True
        _cond.notify_all()
    if emit_idle:
        bus.emit("state_changed", {"state": "idle"})


_CACHE_MAX = 32
_cache: "OrderedDict[tuple[str, str], tuple[np.ndarray, int]]" = OrderedDict()
_model_lock = threading.RLock()
_cache_lock = threading.Lock()
_on_activity = None  # callable без аргументов: «TTS использован» (сброс таймера выгрузки)


def set_activity_hook(fn) -> None:
    global _on_activity
    _on_activity = fn


def loaded() -> bool:
    with _model_lock:
        return _synth is not None and getattr(_synth, "model", True) is not None


def unload() -> None:
    """Освободить модель Silero (потоки остаются спать на очереди; кэш фраз сохраняется)."""
    if is_speaking():
        return
    with _model_lock:
        u = getattr(_synth, "unload", None)
        if u:
            u()


def _synth_cached(text: str, speaker: str):
    key = (text, speaker)
    with _cache_lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit
    with _model_lock:
        res = _synth(text, speaker)
    if len(text) <= 80:  # кэшируем только короткие повторяющиеся фразы
        with _cache_lock:
            _cache[key] = res
            while len(_cache) > _CACHE_MAX:
                _cache.popitem(last=False)
    return res


def _synth_loop() -> None:
    while True:
        gen, text, voice = _text_q.get()
        with _cond:
            if gen != _gen:
                continue
        hook = _on_activity
        if hook:
            hook()
        try:
            profiler.mark("tts_synth_start")
            res = _synth_cached(text, voice or _get_speaker())
            profiler.mark("tts_synth_done")
        except Exception:
            log.exception("TTS synth failed")
            _finish_one(gen)
            continue
        while True:
            with _cond:
                if gen != _gen:
                    break
            try:
                _play_q.put((gen, res), timeout=0.05)
                break
            except queue.Full:
                continue


def _play_loop() -> None:
    global _emitted_speaking
    while True:
        gen, res = _play_q.get()
        audio, sr = res
        emit = False
        with _cond:
            if gen != _gen:
                continue
            if not _emitted_speaking:
                _emitted_speaking = True
                emit = True
        if emit:
            bus.emit("state_changed", {"state": "speaking"})
        try:
            with _cond:
                should_play = (gen == _gen)
                arm = getattr(_player, "arm", None)
                if should_play and arm:
                    arm()
            if should_play:
                profiler.mark("tts_first_audio")
                profiler.end()  # замер «клавиша отпущена -> первый звук»
                _player.play(audio, sr)
        except Exception:
            log.exception("TTS playback failed")
        _finish_one(gen)


def say(text: str, block: bool = False, voice: str | None = None) -> None:
    global _pending
    text = normalize_numbers(text or "").strip()
    if not re.search(r"\w", text):
        return
    _ensure_threads()
    chunks = _split_long(text)
    with _lock:
        gen = _gen
        _pending += len(chunks)
    for c in chunks:
        _text_q.put((gen, c, voice))
    if block:
        wait()


def say_sentences(sentences: Iterable[str], block: bool = False) -> None:
    """Озвучивает поток предложений по мере поступления; синтез идёт, пока играет предыдущее."""
    start_gen = _gen
    for s in sentences:
        if _gen != start_gen:  # stop() прервал
            break
        say(s)
    if block:
        wait()


def wait(timeout: float | None = None) -> bool:
    with _cond:
        return _cond.wait_for(lambda: _pending == 0, timeout)


def output_level() -> float:
    """RMS (0..1) того, что звучит сейчас, окно 40 мс; 0, если тишина."""
    cur = _playing
    if cur is None:
        return 0.0
    audio, sr, t0 = cur
    try:
        i = int((time.perf_counter() - t0) * sr)
        w = max(1, int(sr * 0.04))
        seg = np.asarray(audio[max(0, i - w): i + w], dtype="float32")
        if seg.size == 0:
            return 0.0
        return float(min(1.0, np.sqrt(np.mean(seg ** 2))))
    except Exception:
        return 0.0


def is_speaking() -> bool:
    return _pending > 0


def stop() -> None:
    """Немедленно прервать речь и очистить очередь."""
    global _gen, _pending, _emitted_speaking
    with _cond:
        _gen += 1
        _pending = 0
        was = _emitted_speaking
        _emitted_speaking = False
        for q in (_text_q, _play_q):
            try:
                while True:
                    q.get_nowait()
            except queue.Empty:
                pass
        _cond.notify_all()
    if _player is not None:
        try:
            _player.stop()
        except Exception:
            log.exception("player.stop failed")
    if was:
        bus.emit("state_changed", {"state": "idle"})
