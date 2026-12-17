"""Уведомления Windows от Telegram Desktop. Буфер только в ОЗУ (~50 последних)."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TELEGRAM_APP_NAMES = ("telegram",)


@dataclass
class Notification:
    sender: str
    text: str
    ts: float = field(default_factory=time.time)
    read: bool = False


class NotificationBuffer:
    def __init__(self, maxlen: int = 50) -> None:
        self._items: deque[Notification] = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def add(self, sender: str, text: str, ts: float | None = None) -> Notification:
        n = Notification(sender.strip(), text.strip(), ts if ts is not None else time.time())
        with self._lock:
            self._items.append(n)
        return n

    def all(self) -> list[Notification]:
        with self._lock:
            return list(self._items)

    def unread(self, sender: str | None = None) -> list[Notification]:
        return [n for n in self.all() if not n.read and (sender is None or n.sender == sender)]

    def last(self) -> Notification | None:
        items = self.all()
        return items[-1] if items else None

    def mark_read(self, items: list[Notification]) -> None:
        with self._lock:
            for n in items:
                n.read = True

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


buffer = NotificationBuffer()


def parse_toast_texts(texts: list[str]) -> tuple[str, str] | None:
    """Telegram: первая строка — отправитель, остальные — текст."""
    texts = [t for t in (x.strip() for x in texts) if t]
    if not texts:
        return None
    if len(texts) >= 3 and texts[0].lower() in ("telegram", "telegram desktop"):
        texts = texts[1:]
    if len(texts) < 2:
        return (texts[0], "") if texts else None
    return texts[0], " ".join(texts[1:])


class NotificationListener:
    """Опрашивает UserNotificationListener (winsdk). Только Windows."""

    def __init__(self, target: NotificationBuffer = buffer, poll_s: float = 3.0) -> None:
        self.target = target
        self.poll_s = poll_s
        self._seen: set[int] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.access_denied = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="eol-tg-notify", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            asyncio.run(self._loop())
        except Exception:
            log.exception("notification listener crashed")

    async def _loop(self) -> None:
        from winsdk.windows.ui.notifications import NotificationKinds
        from winsdk.windows.ui.notifications.management import (
            UserNotificationListener, UserNotificationListenerAccessStatus)
        listener = UserNotificationListener.current
        status = await listener.request_access_async()
        if status != UserNotificationListenerAccessStatus.ALLOWED:
            self.access_denied = True
            log.warning("Windows notification access denied")
            return
        while not self._stop.is_set():
            try:
                items = await listener.get_notifications_async(NotificationKinds.TOAST)
                for un in items:
                    if un.id in self._seen:
                        continue
                    self._seen.add(un.id)
                    app = (un.app_info.display_info.display_name or "").lower()
                    if not any(a in app for a in TELEGRAM_APP_NAMES):
                        continue
                    binding = un.notification.visual.get_binding("ToastGeneric")
                    texts = [t.text for t in binding.get_text_elements()] if binding else []
                    parsed = parse_toast_texts(texts)
                    if parsed:
                        self.target.add(*parsed)
            except Exception:
                log.exception("poll notifications failed")
            await asyncio.sleep(self.poll_s)
