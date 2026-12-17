"""Звуки «ветра» для начала/конца записи. Генерируются программно (numpy -> wav).

Файлы лежат в eol/audio/sounds/ (кладутся в сборку PyInstaller как данные); если их нет —
ensure_sounds() создаёт их заново. Выключатель и громкость: config.yaml -> sounds.enabled / sounds.volume.
Воспроизведение — winsound (Windows, асинхронно), чтобы не мешать sounddevice, на котором работает TTS.
"""
from __future__ import annotations

import logging
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SR = 22050
SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"
NAMES = ("wind_start", "wind_end")
_path_cache: dict[tuple[Path, str], Path] = {}


def _bandpass_noise(n: int, lo: float, hi: float, rng: np.random.Generator) -> np.ndarray:
    """Белый шум, ограниченный полосой [lo, hi] Гц (через FFT)."""
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    mask = np.exp(-(((f - (lo + hi) / 2) / ((hi - lo) / 2 + 1e-9)) ** 2))
    out = np.fft.irfft(spec * mask, n)
    return out / (np.max(np.abs(out)) + 1e-9)


def make_wind(rising: bool, duration: float = 0.28, seed: int = 7) -> np.ndarray:
    """Короткий порыв ветра: вверх (старт записи) или вниз (конец). float32 в [-1, 1]."""
    rng = np.random.default_rng(seed + (0 if rising else 1))
    n = int(SR * duration)
    t = np.linspace(0, 1, n)
    low = _bandpass_noise(n, 200, 900, rng)
    high = _bandpass_noise(n, 1200, 4200, rng)
    mix = t if rising else 1 - t  # к концу порыва растёт (или падает) «свист»
    sig = low * (1 - mix) + high * mix * 0.8
    env = np.sin(np.pi * t) ** 1.5  # плавное нарастание и затухание, без щелчков
    sig = sig * env
    sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.7
    return sig.astype(np.float32)


def write_wav(path: Path, data: np.ndarray, sr: int = SR) -> None:
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def ensure_sounds(directory: Path | None = None) -> Path:
    d = Path(directory) if directory else sounds_dir()
    d.mkdir(parents=True, exist_ok=True)
    for name, rising in (("wind_start", True), ("wind_end", False)):
        p = d / f"{name}.wav"
        if not p.exists():
            write_wav(p, make_wind(rising))
    return d


def sounds_dir() -> Path:
    try:
        from eol.core.config import resource_path
        bundled = resource_path("eol/audio/sounds")
        if bundled.exists():
            return bundled
    except Exception:
        pass
    return SOUNDS_DIR


def _cfg(path: str, default):
    try:
        from eol.core.config import cfg
        return cfg.get_path(path, default)
    except Exception:
        return default


def enabled() -> bool:
    return bool(_cfg("sounds.enabled", True))


def _play_file(path: Path) -> None:
    import winsound  # только Windows; на других ОС ImportError ловится в play()
    # SND_MEMORY вместе с SND_ASYNC Python не поддерживает (RuntimeError) — играем из файла
    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def play(name: str) -> bool:
    """Проиграть звук без блокировки. False — выключено/нет файла/нет winsound."""
    if not enabled() or name not in NAMES:
        return False
    try:
        base = sounds_dir()
        key = (base, name)
        path = _path_cache.get(key)
        if path is None:
            path = ensure_sounds(base) / f"{name}.wav"
            _path_cache[key] = path
        _play_file(path)
        return True
    except Exception:
        log.debug("sound %s not played", name, exc_info=True)
        return False


def play_start() -> bool:
    return play("wind_start")


def play_end() -> bool:
    return play("wind_end")


if __name__ == "__main__":  # python -m eol.audio.sounds -> пересоздать файлы
    for n in NAMES:
        (SOUNDS_DIR / f"{n}.wav").unlink(missing_ok=True)
    print(ensure_sounds(SOUNDS_DIR))
