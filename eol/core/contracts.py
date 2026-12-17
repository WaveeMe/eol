"""Общий контракт Эола. Не менять без согласования всех потоков."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable

# Состояния ассистента (payload события state_changed: {"state": ...})
STATES = ("idle", "listening", "thinking", "speaking", "alarm", "pending_send")

# События шины:
#   state_changed{state}, transcript{text}, reply{text},
#   alarm_ring{id,kind,label}, alarm_stop{},
#   pending_send{contact,text,deadline}, hotkey_press{kind: "short"|"hold"}
EVENTS = (
    "state_changed", "transcript", "reply", "alarm_ring",
    "alarm_stop", "pending_send", "hotkey_press", "fast_done",
)
# fast_done{text}: fast_router выполнил команду без LLM (ToolResult.ok) — оверлей показывает success


@dataclass
class ToolResult:
    ok: bool
    speech: str | None = None          # готовая фраза для озвучки (минуя LLM)
    data: dict = field(default_factory=dict)


# Перехватчики нажатия главной клавиши. Каждый — callable() -> bool:
# True, если нажатие поглощено (будильник погашен, TG отправлен).
# Опрашиваются по порядку ДО начала записи.
hotkey_interceptors: list[Callable[[str], bool]] = []
# сигнатура: interceptor(kind: "short"|"hold") -> bool
