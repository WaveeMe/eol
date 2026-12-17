"""Горячая клавиша Эола: чистая state machine + привязка к `keyboard`."""
from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
import time
from typing import Callable

from eol.core import contracts
from eol.core.config import cfg
from eol.core.events import bus as _default_bus

log = logging.getLogger(__name__)

# Внутренние фазы клавиши
IDLE, PRESSED, HOLD, TOGGLE, DEFER = "idle", "pressed", "hold", "toggle", "defer"

ALTGR_SCAN_CODE = 541
VK_LMENU = 0xA4
VK_RMENU = 0xA5
KEY_ALIASES = {"right alt": ("right alt", "alt gr", ALTGR_SCAN_CODE),
               "alt gr": ("right alt", "alt gr", ALTGR_SCAN_CODE)}
_BOTH_ALT_ALIASES = {
    "both alt", "both_alt", "left alt+right alt", "right alt+left alt",
    "lalt+ralt", "ralt+lalt",
}


def normalize_hotkey(key: str) -> str:
    """Нормализует имя горячей клавиши (в т.ч. алиасы 'both alt')."""
    s = (key or "").strip()
    low = s.lower()
    if low in _BOTH_ALT_ALIASES:
        return "both alt"
    if "+" in low:
        parts = {p.strip() for p in low.split("+") if p.strip()}
        if parts in ({"left alt", "right alt"}, {"left alt", "alt gr"}, {"alt", "alt gr"}, {"lalt", "ralt"}):
            return "both alt"
    return s


def is_both_alt(key: str) -> bool:
    return normalize_hotkey(key) == "both alt"


_user32 = ctypes.windll.user32 if sys.platform.startswith("win") else None


def _win_key_pressed(vk: int) -> bool:
    if _user32 is None:
        return False
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def _noop(*a, **k) -> None:
    return None


class HotkeyStateMachine:
    """Реализует диаграмму «Горячая клавиша». Без железа и без потоков (tick() зовут снаружи)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 hold_ms: float | None = None, toggle_autostop_s: float | None = None,
                 pending_timeout_s: float = 300.0,
                 mode: str | None = None,
                 on_record_start: Callable[[], object] = _noop,
                 on_record_stop: Callable[[], None] = _noop,
                 on_interrupt_speech: Callable[[], None] = _noop,
                 on_cancel_pending: Callable[[], None] = _noop,
                 on_warmup: Callable[[], None] = _noop,
                 bus=_default_bus, interceptors: list | None = None,
                 subscribe: bool = True) -> None:
        hk = cfg.get("hotkey", {}) or {}
        self.clock = clock
        self.hold_s = (hold_ms if hold_ms is not None else hk.get("hold_threshold_ms", 300)) / 1000.0
        self.autostop_s = (toggle_autostop_s if toggle_autostop_s is not None
                           else hk.get("toggle_autostop_s", 60))
        self.pending_timeout_s = pending_timeout_s
        raw_mode = (mode or "hybrid").lower()
        self.mode = raw_mode if raw_mode in ("hold", "toggle", "hybrid") else "hybrid"
        self.on_record_start, self.on_record_stop = on_record_start, on_record_stop
        self.on_interrupt_speech, self.on_cancel_pending = on_interrupt_speech, on_cancel_pending
        self.on_warmup = on_warmup
        self.bus = bus
        self.interceptors = contracts.hotkey_interceptors if interceptors is None else interceptors
        self.assistant_state = "idle"
        self.phase = IDLE
        self._down = False
        self._ignore_up = False
        self._t_down = 0.0
        self._t_toggle = 0.0
        self._t_pending = 0.0
        self._emitting = threading.local()
        self._alarm = False  # звонит будильник (state_changed перебивается речью TTS, поэтому отдельный флаг)
        self._lock = threading.RLock()
        if subscribe and bus is not None:
            bus.on("state_changed", self._on_bus_state)
            bus.on("alarm_ring", self._on_alarm_ring)
            bus.on("alarm_stop", self._on_alarm_stop)

    # --- внешние события ---
    def _on_bus_state(self, payload: dict) -> None:
        if getattr(self._emitting, "active", False):
            return
        self.set_state(payload.get("state", "idle"))

    def _on_alarm_ring(self, payload: dict) -> None:
        self._alarm = True

    def _on_alarm_stop(self, payload: dict) -> None:
        self._alarm = False

    def set_state(self, state: str) -> None:
        with self._lock:
            if state == "pending_send" and self.assistant_state != "pending_send":
                self._t_pending = self.clock()
            self.assistant_state = state

    def _emit_state(self, state: str) -> None:
        with self._lock:
            self.assistant_state = state
            if state == "pending_send":
                self._t_pending = self.clock()
        if self.bus is not None:
            self._emitting.active = True
            try:
                self.bus.emit("state_changed", {"state": state})
            finally:
                self._emitting.active = False

    def _emit_press(self, kind: str) -> None:
        if self.bus is not None:
            self.bus.emit("hotkey_press", {"kind": kind})

    # --- действия ---
    def _start_recording(self) -> bool:
        try:
            ok = self.on_record_start()
        except Exception:
            log.exception("on_record_start failed")
            ok = False
        if ok is False:
            self.phase = IDLE
            self._down = False
            return False
        self.phase = PRESSED
        self._emit_state("listening")
        self.on_warmup()
        return True

    def _stop_recording(self) -> None:
        self.phase = IDLE
        # сначала «thinking»: обработка в фоне может мгновенно выдать idle (пустая запись),
        # и тогда «thinking» затёр бы его и завис
        self._emit_state("thinking")
        self.on_record_stop()

    def _interceptors_active(self) -> bool:
        return bool(self.interceptors) and (
            self._alarm or self.assistant_state in ("alarm", "pending_send"))

    def _decide(self, kind: str, t_origin: float) -> None:
        """Решение по отложенному нажатию (интерсепторы известны kind)."""
        self._emit_press(kind)
        for ic in list(self.interceptors):
            try:
                if ic(kind):
                    self.phase = IDLE
                    if kind == "hold":
                        self._ignore_up = True
                    return
            except Exception:
                log.exception("hotkey interceptor failed")
        # не поглощено -> обычная запись, как будто нажали только что
        if not self._start_recording():
            return
        self._t_down = t_origin
        if self.mode == "toggle":
            self.phase = TOGGLE
            self._t_toggle = self.clock()
        elif self.mode == "hold":
            if self._down:
                self.phase = HOLD
            else:
                self._stop_recording()
        elif kind == "hold":
            self.phase = HOLD
        elif not self._down:
            self.phase = TOGGLE
            self._t_toggle = self.clock()

    # --- вход ---
    def key_down(self) -> None:
        with self._lock:
            if self._down:  # автоповтор
                return
            self._down = True
            self._ignore_up = False
            now = self.clock()
            self._t_down = now
            if self.phase == TOGGLE:
                self._emit_press("short")
                self._stop_recording()
                self._ignore_up = True
                return
            if self._interceptors_active():
                self.phase = DEFER
                return
            if self.assistant_state == "speaking":
                self.on_interrupt_speech()
            if not self._start_recording():
                return
            if self.mode == "toggle":
                self.phase = TOGGLE
                self._t_toggle = now
                self._emit_press("short")

    def key_up(self) -> None:
        with self._lock:
            if not self._down:
                return
            self._down = False
            if self._ignore_up:
                self._ignore_up = False
                return
            now = self.clock()
            held = now - self._t_down
            if self.phase == DEFER:
                self._decide("hold" if held >= self.hold_s else "short", self._t_down)
                if self.phase == HOLD:
                    self._stop_recording()
            elif self.phase == PRESSED:
                if self.mode == "hold" or held >= self.hold_s:
                    self._emit_press("hold")
                    self._stop_recording()
                else:
                    self._emit_press("short")
                    self.phase = TOGGLE
                    self._t_toggle = now
            elif self.phase == HOLD:
                self._stop_recording()

    def tick(self) -> None:
        with self._lock:
            now = self.clock()
            if self.phase == PRESSED and self._down and now - self._t_down >= self.hold_s:
                self.phase = HOLD
                self._emit_press("hold")
            elif self.phase == DEFER and self._down and now - self._t_down >= self.hold_s:
                self._decide("hold", self._t_down)
            elif self.phase == TOGGLE and now - self._t_toggle >= self.autostop_s:
                self._stop_recording()
            if self.assistant_state == "pending_send" and self.phase == IDLE \
                    and now - self._t_pending >= self.pending_timeout_s:
                self.on_cancel_pending()
                self._emit_state("idle")


_MOD_ALIASES = {"win": "windows", "windows": "windows", "ctrl": "ctrl",
                "control": "ctrl", "shift": "shift", "alt": "alt"}


def _parse_key(key: str) -> tuple[list[str], str]:
    if "+" in key:
        parts = [p.strip().lower() for p in key.split("+") if p.strip()]
        if len(parts) > 1:
            return [_MOD_ALIASES.get(p, p) for p in parts[:-1]], parts[-1]
    return [], key


class HotkeyListener:
    """Привязка горячей клавиши: GetAsyncKeyState для 'both alt' (без хука) или `keyboard` для прочих."""

    def __init__(self, sm: HotkeyStateMachine, key: str | None = None,
                 suppress: bool | None = None, tick_interval: float = 0.03,
                 poll_interval: float = 0.02,
                 key_state_fn: Callable[[int], bool] | None = None) -> None:
        hk = cfg.get("hotkey", {}) or {}
        self.sm = sm
        raw_key = key or (hk.get("key", "both alt") if isinstance(hk, dict) else str(hk))
        self.key = normalize_hotkey(raw_key)
        self.suppress = (hk.get("suppress", False) if isinstance(hk, dict) else False) if suppress is None else suppress
        self.tick_interval = tick_interval
        self.poll_interval = poll_interval
        self._key_state_fn: Callable[[int], bool] = key_state_fn or _win_key_pressed
        self._kb = None
        self._handles: list = []
        self._modifiers: list[str] = []
        self._both_alt = is_both_alt(self.key)
        self._poll_down = False
        self._thread: threading.Thread | None = None
        self._dispatch_thread: threading.Thread | None = None
        self._dispatch_q: queue.SimpleQueue = queue.SimpleQueue()
        self._stop = threading.Event()
        self._wake = threading.Event()

    def _targets(self) -> list:
        _, trigger = _parse_key(self.key)
        return list(KEY_ALIASES.get(trigger.lower(), (trigger,)))

    def _modifiers_pressed(self) -> bool:
        if not self._modifiers:
            return True
        is_pressed = getattr(self._kb, "is_pressed", None)
        if is_pressed is None:
            return True
        return all(is_pressed(m) for m in self._modifiers)

    def _dispatch(self, ev_type: str) -> None:
        if self._dispatch_thread and self._dispatch_thread.is_alive():
            self._dispatch_q.put(ev_type)
        elif ev_type == "down":
            self.sm.key_down()
        else:
            self.sm.key_up()

    def _dispatch_loop(self) -> None:
        while True:
            ev_type = self._dispatch_q.get()
            if ev_type is None:
                break
            try:
                if ev_type == "down":
                    self.sm.key_down()
                else:
                    self.sm.key_up()
            except Exception:
                log.exception("hotkey dispatch failed")

    def _callback(self, event) -> bool:
        if event.event_type == "down":
            if not self._modifiers_pressed():
                return True
            self._wake.set()  # разбудить тикер (определение hold)
            self._dispatch("down")
        else:
            if self._modifiers and not self.sm._down:
                return True
            self._dispatch("up")
        return not self.suppress  # False -> событие подавляется (нет Alt-меню)

    def _ensure_kb(self):
        if self._kb is None:
            import keyboard  # ленивый импорт
            self._kb = keyboard
        return self._kb

    def _bind(self) -> None:
        self._both_alt = is_both_alt(self.key)
        self._poll_down = False
        if self._both_alt:
            self._modifiers = []
            return
        kb = self._ensure_kb()
        self._modifiers, _ = _parse_key(self.key)
        for t in self._targets():
            try:
                self._handles.append(kb.hook_key(t, self._callback, suppress=self.suppress))
            except Exception as e:  # у раскладки может не быть такого имени
                log.debug("hook_key(%r) skipped: %s", t, e)
        if not self._handles:
            raise RuntimeError(f"не удалось привязать клавишу {self.key!r}")

    def _unbind(self) -> None:
        if self._poll_down:
            self._poll_down = False
            self._dispatch("up")
        if self._kb is not None:
            for h in self._handles:
                try:
                    self._kb.unhook(h)
                except Exception:
                    pass
        self._handles.clear()

    def _poll_both_alt(self) -> None:
        down = bool(self._key_state_fn(VK_LMENU) and self._key_state_fn(VK_RMENU))
        if down != self._poll_down:
            self._poll_down = down
            self._dispatch("down" if down else "up")

    def _tick_loop(self) -> None:
        # Для 'both alt' опрашиваем GetAsyncKeyState без хука; в остальных режимах спим в простое.
        while not self._stop.is_set():
            if self._both_alt:
                if self._stop.wait(self.poll_interval):
                    break
                try:
                    self._poll_both_alt()
                except Exception:
                    log.exception("both-alt poll failed")
            else:
                active = self.sm.phase != IDLE or self.sm.assistant_state == "pending_send"
                if active:
                    if self._stop.wait(self.tick_interval):
                        break
                else:
                    self._wake.wait(2.0)
                    self._wake.clear()
                    if self._stop.is_set():
                        break
            try:
                self.sm.tick()
            except Exception:
                log.exception("tick failed")

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._dispatch_thread = threading.Thread(target=self._dispatch_loop, name="hotkey-dispatch", daemon=True)
        self._dispatch_thread.start()
        self._bind()
        self._thread = threading.Thread(target=self._tick_loop, name="hotkey-tick", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._dispatch_q.put(None)
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None
        if self._dispatch_thread:
            self._dispatch_thread.join(timeout=1)
            self._dispatch_thread = None
        self._unbind()

    def rebind(self, key: str) -> None:
        old_key = self.key
        self.key = normalize_hotkey(key)
        if self._thread is not None or self._kb is not None:
            self._unbind()
            try:
                self._bind()
            except Exception:
                self.key = old_key
                self._bind()
                raise
            self._wake.set()


def capture_key(timeout: float = 10.0) -> str:
    """Ждёт нажатия клавиши/сочетания, возвращает имя ('right alt', 'ctrl+f9'). '' при таймауте."""
    import keyboard
    pressed: list[str] = []
    done = threading.Event()
    result: list[str] = []

    def norm(e) -> str:
        return "alt gr" if e.scan_code == ALTGR_SCAN_CODE else (e.name or str(e.scan_code))

    def cb(e) -> None:
        if done.is_set():
            return
        if _win_key_pressed(VK_LMENU) and _win_key_pressed(VK_RMENU):
            result.append("both alt")
            done.set()
            return
        name = norm(e)
        if e.event_type == "down":
            if name not in pressed:
                pressed.append(name)
            pset = {p.lower() for p in pressed}
            if pset in ({"alt", "alt gr"}, {"left alt", "right alt"}, {"left alt", "alt gr"}):
                result.append("both alt")
                done.set()
        elif pressed and not done.is_set():
            result.append("+".join(pressed))
            done.set()

    h = keyboard.hook(cb)
    try:
        done.wait(timeout)
    finally:
        keyboard.unhook(h)
    return result[0] if result else ""
