"""Telegram через управление окном Telegram Desktop (без API)."""
from __future__ import annotations


_listener = None


def start() -> None:
    """Запустить слушатель уведомлений и зарегистрировать перехват клавиши."""
    from eol.core import contracts
    from eol.telegram import tools
    from eol.telegram.notifications import NotificationListener
    global _listener
    stop()
    if tools.pending.interceptor not in contracts.hotkey_interceptors:
        contracts.hotkey_interceptors.append(tools.pending.interceptor)
    _listener = NotificationListener()
    _listener.start()


def stop() -> None:
    global _listener
    listener = _listener
    _listener = None
    if listener:
        listener.stop()
