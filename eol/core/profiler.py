"""Профилировщик задержек по этапам. Включается в config.yaml: debug.profile: true.

Выключен -> mark()/begin() ничего не делают (нулевая нагрузка).
Включён -> на каждую реплику одна строка в лог и в файл logs/latency.log (рядом с exe):
  [lat] stt=412ms route=3ms llm_first_token=380ms first_sentence=910ms tts_first_audio=1240ms total=1450ms
Время «от отпускания клавиши» (begin вызывается при stop записи).
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("eol.latency")

_lock = threading.Lock()
_marks: list[tuple[str, float]] = []
_t0: float | None = None
_enabled_override: bool | None = None


def enabled() -> bool:
    if _enabled_override is not None:
        return _enabled_override
    try:
        from eol.core.config import cfg
        return bool(cfg.get_path("debug.profile", False))
    except Exception:
        return False


def set_enabled(value: bool | None) -> None:  # для тестов
    global _enabled_override
    _enabled_override = value


def begin() -> None:
    """Начало реплики (клавиша отпущена)."""
    global _t0
    if not enabled():
        return
    with _lock:
        _t0 = time.perf_counter()
        _marks.clear()


def mark(name: str, once: bool = True) -> None:
    """Метка этапа. once=True: повторная метка с тем же именем игнорируется."""
    if _t0 is None or not enabled():
        return
    now = time.perf_counter()
    with _lock:
        if once and any(n == name for n, _ in _marks):
            return
        _marks.append((name, now))


def end() -> str | None:
    """Завершить реплику: сформировать строку, записать в лог/файл, вернуть её."""
    global _t0
    if not enabled():
        return None
    with _lock:
        if _t0 is None:
            return None
        t0, marks = _t0, list(_marks)
        _t0 = None
        _marks.clear()
    prev, parts = t0, []
    for name, t in marks:
        parts.append(f"{name}={(t - prev) * 1000:.0f}ms")
        prev = t
    parts.append(f"total={(prev - t0) * 1000:.0f}ms")
    line = "[lat] " + " ".join(parts)
    log.info(line)
    _write_file(line)
    return line


def _write_file(line: str) -> None:
    try:
        from eol.core.config import ROOT
        d = ROOT / "logs"
        d.mkdir(exist_ok=True)
        with open(d / "latency.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except Exception:
        pass
