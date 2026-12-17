"""Выгрузка тяжёлых моделей после простоя (RAM/VRAM под игру) без опроса.

Один threading.Timer перевзводится при каждом touch(); пока ничего не происходит — поток спит
(0% CPU, ни одного пробуждения до срабатывания). Таймер одноразовый.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)


class IdleUnloader:
    def __init__(self, unload: Callable[[], None], after_s: float, busy: Callable[[], bool] = lambda: False) -> None:
        self._unload, self.after_s, self._busy = unload, float(after_s), busy
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def touch(self) -> None:
        """Модели только что использовались/нужны: отложить выгрузку."""
        if self.after_s <= 0:
            return
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.after_s, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def cancel(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None

    def _fire(self) -> None:
        if self._busy():  # идёт речь/запись — подождать ещё
            self.touch()
            return
        try:
            self._unload()
        except Exception:
            log.exception("idle unload failed")
