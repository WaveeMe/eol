"""Лёгкая постобработка голоса: «тёплый» тембр и еле заметная комната. Только numpy, ~несколько мс на фразу."""
from __future__ import annotations

import numpy as np

_ir_cache: dict[tuple[int, float, float], np.ndarray] = {}


def _eq_curve(freqs: np.ndarray, warmth_db: float, air_db: float) -> np.ndarray:
    """Плавная АЧХ: подъём низов (~120-300 Гц, «грудь») и мягкий спад выше 6 кГц («без шипения»)."""
    low = warmth_db * np.exp(-0.5 * ((freqs - 180.0) / 120.0) ** 2)
    hi = air_db * (1.0 / (1.0 + np.exp(-(freqs - 6500.0) / 900.0)))  # air_db < 0 = срез
    # убрать гул ниже 60 Гц
    hp = -12.0 * np.exp(-((freqs / 55.0) ** 2))
    return 10.0 ** ((low + hi + hp) / 20.0)


def warm_eq(audio: np.ndarray, sr: int, warmth_db: float = 2.5, air_db: float = -2.0) -> np.ndarray:
    n = len(audio)
    if n == 0:
        return audio
    spec = np.fft.rfft(audio.astype(np.float32))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    out = np.fft.irfft(spec * _eq_curve(freqs, warmth_db, air_db), n)
    return out.astype(np.float32)


def _impulse(sr: int, rt60: float, seed: int = 7) -> np.ndarray:
    if rt60 <= 0 or sr <= 0:
        return np.zeros(0, dtype=np.float32)
    key = (sr, rt60, seed)
    ir = _ir_cache.get(key)
    if ir is None:
        length = int(sr * rt60)
        if length <= 0:
            return np.zeros(0, dtype=np.float32)
        rng = np.random.default_rng(seed)
        t = np.arange(length) / sr
        ir = rng.standard_normal(length) * np.exp(-6.9 * t / rt60)  # -60 дБ за rt60
        # приглушить верха хвоста — комната «тёплая», без блеска
        ir = np.convolve(ir, np.ones(4) / 4, mode="same")
        ir[0] = 0.0
        ir = (ir / (np.abs(ir).sum() + 1e-9)).astype(np.float32)
        _ir_cache[key] = ir
    return ir


def room(audio: np.ndarray, sr: int, wet: float = 0.10, rt60: float = 0.28) -> np.ndarray:
    """Короткая реверберация кабинета. wet 0..0.3; хвост добавляется к длине аудио."""
    if wet <= 0 or rt60 <= 0 or len(audio) == 0:
        return audio
    ir = _impulse(sr, rt60)
    if len(ir) == 0:
        return audio
    n = len(audio) + len(ir)
    size = 1 << (n - 1).bit_length()
    tail = np.fft.irfft(np.fft.rfft(audio, size) * np.fft.rfft(ir, size), size)[:n]
    dry = np.concatenate([audio, np.zeros(len(ir), dtype=np.float32)])
    return (dry * (1.0 - wet) + tail * wet * 8.0).astype(np.float32)


def fade_edges(audio: np.ndarray, sr: int, ms: float = 6.0) -> np.ndarray:
    k = min(int(sr * ms / 1000), len(audio) // 2)
    if k > 0:
        ramp = np.linspace(0.0, 1.0, k, dtype=np.float32)
        audio = audio.copy()
        audio[:k] *= ramp
        audio[-k:] *= ramp[::-1]
    return audio


def process(audio: np.ndarray, sr: int, cfg_get) -> np.ndarray:
    """cfg_get(path, default). Включается tts.fx.enabled."""
    if not cfg_get("tts.fx.enabled", False):
        return audio
    out = warm_eq(audio, sr, float(cfg_get("tts.fx.warmth_db", 2.5)), float(cfg_get("tts.fx.air_db", -2.0)))
    out = room(out, sr, float(cfg_get("tts.fx.room_wet", 0.10)), float(cfg_get("tts.fx.room_rt60", 0.28)))
    peak = float(np.abs(out).max()) if len(out) else 0.0
    if peak > 0.98:
        out = out * (0.98 / peak)
    return fade_edges(out, sr)
