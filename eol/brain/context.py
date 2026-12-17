"""Краткосрочный контекст диалога (только ОЗУ, автосброс после тишины)."""
from __future__ import annotations

import threading
import time
from typing import Callable

MAX_TURNS = 6
IDLE_RESET_S = 600.0  # 10 минут


class Context:
    def __init__(self, max_turns: int = MAX_TURNS, idle_s: float = IDLE_RESET_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.max_turns = max_turns
        self.idle_s = idle_s
        self._clock = clock
        self._turns: list[dict] = []
        self._last = clock()
        self._lock = threading.Lock()

    def _expire(self) -> None:
        if self._turns and self._clock() - self._last > self.idle_s:
            self._turns.clear()

    def add(self, role: str, text: str) -> None:
        with self._lock:
            self._expire()
            self._turns.append({"role": role, "content": text})
            del self._turns[:-self.max_turns]
            self._last = self._clock()

    def messages(self) -> list[dict]:
        with self._lock:
            self._expire()
            return [dict(t) for t in self._turns]

    def reset(self) -> None:
        with self._lock:
            self._turns.clear()
            self._last = self._clock()
