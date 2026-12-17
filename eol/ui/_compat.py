"""Общий слой для UI: безопасные импорты ядра + мост шины событий в Qt-поток.

Ядро (eol.core, eol.tools, eol.audio) пишут другие потоки; пока их нет,
UI работает на заглушках, чтобы его можно было проверить в offscreen.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal

# ---- шина событий -------------------------------------------------------
try:
    from eol.core.events import bus  # type: ignore
except Exception:  # заглушка
    class _StubBus:
        def __init__(self):
            self._h = {}

        def on(self, event, handler):
            self._h.setdefault(event, []).append(handler)

        def off(self, event, handler):
            lst = self._h.get(event)
            if lst and handler in lst:
                lst.remove(handler)

        def emit(self, event, payload=None):
            for h in list(self._h.get(event, [])):
                h(payload or {})

    bus = _StubBus()

# ---- конфиг ---------------------------------------------------------------
try:
    from eol.core.config import load_config  # type: ignore
except Exception:
    def load_config() -> dict:
        return {
            "hotkey": "both alt", "hotkey_mode": "hold",
            "overlay_position": "bottom_center", "microphone": None,
            "voice": "aidar", "llm_model": "qwen3:4b", "unload_timeout_min": 10,
            "user_name": "сэр", "autostart": False, "first_run_done": False,
        }

try:
    from eol.core.config import flat_view  # type: ignore
except Exception:
    def flat_view(data: dict) -> dict:
        return dict(data)

try:
    from eol.core.config import save_config  # type: ignore
except Exception:
    def save_config(cfg: dict) -> None:  # noqa: D401
        pass

# ---- ярлыки ---------------------------------------------------------------
try:
    from eol.tools.apps import list_shortcuts, save_shortcut, delete_shortcut  # type: ignore
except Exception:
    _SC: list[dict] = []

    def list_shortcuts():
        return list(_SC)

    def save_shortcut(type, target, aliases, id=None):
        _SC.append({"id": id or len(_SC) + 1, "type": type, "target": target, "aliases": list(aliases)})

    def delete_shortcut(id):
        _SC[:] = [s for s in _SC if s["id"] != id]

# ---- аудио ----------------------------------------------------------------
try:
    from eol.audio.recorder import record_once  # type: ignore
except Exception:
    try:
        from eol.audio.recorder import Recorder as _Recorder  # type: ignore

        def record_once(seconds: float = 3.0, device=None):
            return _Recorder().record_once(seconds=seconds, device=device)
    except Exception:
        def record_once(seconds: float = 3.0, device=None):
            raise RuntimeError("recorder недоступен")

try:
    from eol.audio.stt import transcribe  # type: ignore
except Exception:
    try:
        from eol.audio.stt import STT as _STT  # type: ignore

        def transcribe(audio) -> str:
            return _STT().transcribe(audio)
    except Exception:
        def transcribe(audio) -> str:
            return ""

try:
    from eol.audio.tts import say  # type: ignore
except Exception:
    def say(text, block: bool = False, voice=None):
        pass


class BusBridge(QObject):
    """Переводит события шины (любой поток) в Qt-сигналы (Qt-поток)."""
    state_changed = Signal(str)
    transcript = Signal(str)
    reply = Signal(str)
    alarm_ring = Signal()
    alarm_stop = Signal()
    pending_send = Signal(str, str, float)  # contact, text, deadline (unix ts)
    fast_done = Signal(str)  # быстрая команда fast_router выполнена: текст подтверждения (для success)
    config_changed = Signal(dict)

    def __init__(self):
        super().__init__()
        self._subs: list[tuple[str, object]] = []
        self._subscribe("state_changed", lambda p: self.state_changed.emit(str(p.get("state", "idle"))))
        self._subscribe("transcript", lambda p: self.transcript.emit(str(p.get("text", ""))))
        self._subscribe("reply", lambda p: self.reply.emit(str(p.get("text", ""))))
        self._subscribe("alarm_ring", lambda p: self.alarm_ring.emit())
        self._subscribe("alarm_stop", lambda p: self.alarm_stop.emit())
        self._subscribe("pending_send", lambda p: self.pending_send.emit(
            str(p.get("contact") or ""), str(p.get("text", "")), float(p.get("deadline", 0.0))))
        self._subscribe("fast_done", lambda p: self.fast_done.emit(str(p.get("text", ""))))
        self._subscribe("config_changed", lambda p: self.config_changed.emit(dict(p) if isinstance(p, dict) else {}))
        self.destroyed.connect(self.cleanup)

    def _subscribe(self, event: str, handler) -> None:
        bus.on(event, handler)
        self._subs.append((event, handler))

    def cleanup(self, *_args) -> None:
        if not hasattr(self, "_subs"):
            return
        off = getattr(bus, "off", None)
        for event, handler in self._subs:
            if callable(off):
                try:
                    off(event, handler)
                except Exception:
                    pass
        self._subs.clear()


_QT_KEYS = {
    Qt.Key_Space: "space", Qt.Key_Return: "enter", Qt.Key_Enter: "enter",
    Qt.Key_Tab: "tab", Qt.Key_Backspace: "backspace", Qt.Key_Delete: "delete",
    Qt.Key_Insert: "insert", Qt.Key_Home: "home", Qt.Key_End: "end",
    Qt.Key_PageUp: "page up", Qt.Key_PageDown: "page down",
    Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Left: "left", Qt.Key_Right: "right",
    Qt.Key_CapsLock: "caps lock", Qt.Key_Pause: "pause", Qt.Key_ScrollLock: "scroll lock",
    Qt.Key_Escape: "esc", Qt.Key_Print: "print screen",
}
_MODIFIER_KEYS = {Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr}


def qt_key_to_hotkey(e) -> str:
    """Convert a Qt QKeyEvent into a `keyboard`-compatible hotkey string (e.g. 'ctrl+f9')."""
    key = e.key()
    if key in (Qt.Key_unknown, 0):
        return ""
    if key == Qt.Key_AltGr:
        return "right alt"
    parts: list[str] = []
    mods = e.modifiers()
    if mods & Qt.ControlModifier:
        parts.append("ctrl")
    if mods & Qt.AltModifier:
        parts.append("alt")
    if mods & Qt.ShiftModifier:
        parts.append("shift")
    if mods & Qt.MetaModifier:
        parts.append("win")
    if key in _MODIFIER_KEYS:
        return "+".join(parts) if parts else ""
    if key in _QT_KEYS:
        name = _QT_KEYS[key]
    elif Qt.Key_F1 <= key <= Qt.Key_F24:
        name = f"f{key - Qt.Key_F1 + 1}"
    elif Qt.Key_A <= key <= Qt.Key_Z:
        name = chr(ord("a") + (key - Qt.Key_A))
    elif Qt.Key_0 <= key <= Qt.Key_9:
        name = chr(ord("0") + (key - Qt.Key_0))
    else:
        txt = e.text()
        name = txt.lower() if txt and txt.isprintable() and txt.strip() else ""
        if not name:
            return ""
    return "+".join(parts + [name])


class KeyCapture(QObject):
    """Захват клавиши/сочетания через `keyboard` (видит правый Alt, Win и т.п., чего не видит Qt).

    capture() работает в фоновом потоке; результат приходит сигналом captured(str) в Qt-поток.
    Пустая строка — таймаут или `keyboard` недоступен.
    """
    captured = Signal(str)

    def __init__(self, parent: QObject | None = None, capture_fn=None, timeout: float = 10.0):
        super().__init__(parent)
        self._fn = capture_fn
        self.timeout = timeout
        self.busy = False

    def capture(self) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work() -> None:
            name = ""
            try:
                fn = self._fn
                if fn is None:
                    from eol.input.hotkey import capture_key as fn  # type: ignore
                name = fn(self.timeout) or ""
            except Exception:
                name = ""
            finally:
                self.busy = False
                self.captured.emit(name)

        threading.Thread(target=work, daemon=True, name="eol-key-capture").start()
        return True
