"""Простая потокобезопасная шина событий."""
from __future__ import annotations
import logging
import threading
from collections import defaultdict
from typing import Callable

log = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable[[dict], None]]] = defaultdict(list)
        self._lock = threading.Lock()

    def on(self, event: str, handler: Callable[[dict], None]) -> None:
        with self._lock:
            self._handlers[event].append(handler)

    def off(self, event: str, handler: Callable[[dict], None]) -> None:
        with self._lock:
            if handler in self._handlers[event]:
                self._handlers[event].remove(handler)

    def emit(self, event: str, payload: dict | None = None) -> None:
        payload = payload or {}
        with self._lock:
            handlers = list(self._handlers[event])
        for h in handlers:
            try:
                h(payload)
            except Exception:  # обработчик не должен ронять эмиттера
                log.exception("handler for %s failed", event)


bus = EventBus()
