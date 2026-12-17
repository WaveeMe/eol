"""Запись с микрофона: sounddevice InputStream, 16 кГц моно float32."""
from __future__ import annotations

import logging
import threading
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)


def _get_sd():
    import sounddevice as sd  # ленивый импорт
    return sd


def _cfg_value(path: str, default):
    try:
        from eol.core.config import cfg
        return cfg.get_path(path, default)
    except Exception:
        return default


class Recorder:
    def __init__(self, sample_rate: int | None = None, device=None,
                 max_seconds: float | None = None,
                 on_autostop: Callable[[], None] | None = None) -> None:
        self.sample_rate = int(sample_rate or _cfg_value("audio.sample_rate", 16000))
        self.device = device if device is not None else _cfg_value("audio.input_device", None)
        self.max_seconds = max_seconds
        self.on_autostop = on_autostop
        self.level: float = 0.0
        self._chunks: list[np.ndarray] = []
        self._frames = 0
        self._recording = False
        self._stream = None
        self._lock = threading.Lock()

    # --- поток ---
    def open(self) -> None:
        """Pre-open: стрим крутится вхолостую, start() тогда мгновенный."""
        with self._lock:
            if self._stream is not None:
                if getattr(self._stream, "active", True):
                    return
                try:  # поток умер (микрофон отключали) — открыть заново
                    self._stream.close()
                except Exception:
                    log.debug("close dead stream", exc_info=True)
                self._stream = None
            sd = _get_sd()
            # блок 50 мс: ~20 вызовов callback/с вместо сотен; latency="low" — без лишней буферизации
            stream = sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32",
                                    device=self.device, callback=self._callback,
                                    blocksize=int(self.sample_rate * 0.05), latency="low")
            stream.start()
            self._stream = stream

    def close(self) -> None:
        with self._lock:
            s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                log.exception("close stream failed")

    def _callback(self, indata, frames, time_info, status) -> None:
        if not self._recording:  # простой: ничего не считаем и не копируем
            return
        data = np.asarray(indata, dtype=np.float32)
        if data.ndim > 1:
            data = data.mean(axis=1)
        lvl = float(min(1.0, np.sqrt(np.mean(data ** 2)))) if data.size else 0.0
        autostop = False
        with self._lock:
            if not self._recording:
                return
            self.level = lvl
            self._chunks.append(data.copy())
            self._frames += len(data)
            if self._limit_frames and self._frames >= self._limit_frames:
                self._recording = False
                self.level = 0.0
                autostop = True
        if autostop:
            cb = self.on_autostop
            if cb:
                threading.Thread(target=cb, daemon=True).start()

    # --- API ---
    @property
    def recording(self) -> bool:
        return self._recording

    def start(self, max_seconds: float | None = None) -> None:
        if max_seconds is not None:
            self.max_seconds = max_seconds
        self._limit_frames = int(self.max_seconds * self.sample_rate) if self.max_seconds else 0
        self.open()
        with self._lock:
            self._chunks = []
            self._frames = 0
            self._recording = True

    def stop(self) -> np.ndarray:
        with self._lock:
            self._recording = False
            self.level = 0.0
            chunks, self._chunks = self._chunks, []
            self._frames = 0
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks).astype(np.float32)

    _limit_frames = 0


def record_once(seconds: float = 3.0, device: int | str | None = None) -> np.ndarray:
    """Разовая запись указанной длительности (для калибровки/UI-мастера)."""
    if seconds <= 0:
        return np.zeros(0, dtype=np.float32)
    done = threading.Event()
    rec = Recorder(device=device, max_seconds=seconds, on_autostop=done.set)
    try:
        rec.start(max_seconds=seconds)
        done.wait(timeout=float(seconds) + 0.5)
        return rec.stop()
    finally:
        rec.close()
