"""Режим игры: сообщение ждёт короткого нажатия клавиши, через 5 минут — отмена."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

TIMEOUT_S = 300.0


def dative(name: str) -> str:
    """Грубое склонение имени в дательный падеж: Саша → Саше, Антон → Антону."""
    n = name.strip()
    if len(n) < 2:
        return n
    low = n.lower()
    if low.endswith(("а", "я")):
        return n[:-1] + ("е" if low.endswith("а") or not low.endswith("ия") else "и")
    if low.endswith("й"):
        return n[:-1] + "ю"
    if low.endswith("ь"):
        return n[:-1] + "ю"
    if low[-1] in "бвгджзклмнпрстфхцчшщ":
        return n + "у"
    return n  # уже в дательном / иностранное имя


@dataclass
class PendingMessage:
    contact: str | None
    text: str
    deadline: float


class PendingSend:
    def __init__(self, send: Callable[[str | None, str], None],
                 say: Callable[[str], None] | None = None,
                 emit: Callable[[str, dict], None] | None = None,
                 timeout_s: float = TIMEOUT_S,
                 clock: Callable[[], float] = time.time) -> None:
        self._send = send
        self._say = say or (lambda t: None)
        self._emit = emit or (lambda e, p: None)
        self.timeout_s = timeout_s
        self._clock = clock
        self._lock = threading.Lock()
        self._msg: PendingMessage | None = None
        self._timer: threading.Timer | None = None

    @property
    def current(self) -> PendingMessage | None:
        return self._msg

    def start(self, contact: str | None, text: str) -> PendingMessage:
        """Заменяет предыдущее ожидающее сообщение (без озвучки отмены)."""
        with self._lock:
            self._cancel_timer()
            self._msg = PendingMessage(contact, text, self._clock() + self.timeout_s)
            self._timer = threading.Timer(self.timeout_s, self._on_timeout)
            self._timer.daemon = True
            self._timer.start()
            msg = self._msg
        self._emit("pending_send", {"contact": contact, "text": text, "deadline": msg.deadline})
        self._emit("state_changed", {"state": "pending_send"})
        return msg

    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def _take(self) -> PendingMessage | None:
        with self._lock:
            msg, self._msg = self._msg, None
            self._cancel_timer()
        return msg

    def _on_timeout(self) -> None:
        msg = self._take()
        if msg:
            self._finish_cancel(msg)

    def _finish_cancel(self, msg: PendingMessage) -> None:
        who = f" {dative(msg.contact)}" if msg.contact else ""
        self._emit("state_changed", {"state": "idle"})
        self._say(f"Сообщение{who} отменено.")

    def cancel(self, speak: bool = True) -> bool:
        msg = self._take()
        if not msg:
            return False
        if speak:
            self._finish_cancel(msg)
        else:
            self._emit("state_changed", {"state": "idle"})
        return True

    def confirm(self) -> bool:
        """Отправить ожидающее сообщение (в отдельном потоке — хук не блокируем)."""
        msg = self._take()
        if not msg:
            return False
        self._emit("state_changed", {"state": "idle"})

        def run():
            try:
                self._send(msg.contact, msg.text)
            except Exception:
                log.exception("pending send failed")
                self._say("Не отправилось.")
        threading.Thread(target=run, name="eol-tg-send", daemon=True).start()
        return True

    def interceptor(self, kind: str) -> bool:
        """Для hotkey_interceptors: короткое нажатие отправляет; удержание — новая команда."""
        if self._msg is None:
            return False
        if kind == "short":
            return self.confirm()
        return False
