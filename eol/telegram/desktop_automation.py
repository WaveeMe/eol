"""Управление окном Telegram Desktop. Изолировано, чтобы легко чинить после обновлений.

Вся работа с ОС — через Backend; в тестах подставляется FakeBackend.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any, Protocol

log = logging.getLogger(__name__)


class TelegramNotFound(RuntimeError):
    pass


class TelegramFocusError(TelegramNotFound):
    """Окно есть, но не вышло на передний план: печатать нельзя — текст уйдёт в чужое окно."""


class Backend(Protocol):
    def foreground_window(self) -> Any: ...
    def find_telegram_window(self) -> Any | None: ...
    def launch_telegram(self) -> None: ...
    def show_and_focus(self, hwnd: Any) -> None: ...
    def minimize(self, hwnd: Any) -> None: ...
    def restore_focus(self, hwnd: Any) -> None: ...
    def hotkey(self, *keys: str) -> None: ...
    def paste_text(self, text: str) -> None: ...
    def sleep(self, seconds: float) -> None: ...


def _user32():
    """Return ctypes.windll.user32 with 64-bit-safe argtypes and restype."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    wnd_enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.GetForegroundWindow.argtypes = []
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowTextW.restype = ctypes.c_int
    u.EnumWindows.argtypes = [wnd_enum_proc, wintypes.LPARAM]
    u.EnumWindows.restype = wintypes.BOOL
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.ShowWindow.restype = wintypes.BOOL
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsIconic.restype = wintypes.BOOL
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.SetForegroundWindow.restype = wintypes.BOOL
    u.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    u.AllowSetForegroundWindow.restype = wintypes.BOOL
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u.AttachThreadInput.restype = wintypes.BOOL
    u.BringWindowToTop.argtypes = [wintypes.HWND]
    u.BringWindowToTop.restype = wintypes.BOOL
    u.SetFocus.argtypes = [wintypes.HWND]
    u.SetFocus.restype = wintypes.HWND
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsWindowVisible.restype = wintypes.BOOL
    u.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
    u.SendInput.restype = wintypes.UINT
    return u


_VK_MAP = {
    "ctrl": 0x11, "control": 0x11,
    "alt": 0x12, "shift": 0x10,
    "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "down": 0x28, "up": 0x26,
    "f": 0x46, "v": 0x56, "a": 0x41, "c": 0x43,
}


def _send_vk_combo(*keys: str) -> bool:
    """Layout-independent Win32 SendInput for key combinations (returns False if unmapped)."""
    import ctypes
    from ctypes import wintypes

    vks: list[int] = []
    for k in keys:
        kl = k.strip().lower()
        if kl in _VK_MAP:
            vks.append(_VK_MAP[kl])
        elif len(kl) == 1 and kl.isalnum() and ord(kl) < 128:
            vks.append(ord(kl.upper()))
        else:
            return False

    ulong_ptr = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ulong_ptr)]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ulong_ptr)]

    class _INPUT_U(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_U)]

    events: list[_INPUT] = []
    for vk in vks:
        events.append(_INPUT(type=1, u=_INPUT_U(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0))))
    for vk in reversed(vks):
        events.append(_INPUT(type=1, u=_INPUT_U(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=2, time=0, dwExtraInfo=0))))

    arr = (_INPUT * len(events))(*events)
    sent = _user32().SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(_INPUT))
    return sent == len(events)


class WindowsBackend:
    """Реальная реализация: ctypes + pyperclip + keyboard. Не проверена на живом Windows."""

    TITLE_HINT = "Telegram"

    def foreground_window(self):
        return _user32().GetForegroundWindow()

    def find_telegram_window(self):
        import ctypes
        from ctypes import wintypes
        u = _user32()
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            if not u.IsWindowVisible(hwnd):
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(hwnd, buf, n + 1)
                # главное окно: заголовок «Telegram» (иногда «Telegram (N)»)
                if buf.value.startswith(self.TITLE_HINT) and self._is_telegram_exe(hwnd):
                    found.append(hwnd)
                    return False
            return True
        u.EnumWindows(cb, 0)
        return found[0] if found else None

    @staticmethod
    def _is_telegram_exe(hwnd) -> bool:
        import ctypes
        from ctypes import wintypes
        import psutil
        pid = wintypes.DWORD()
        _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            return psutil.Process(pid.value).name().lower() == "telegram.exe"
        except Exception:
            return False

    def launch_telegram(self) -> None:
        import os
        try:
            os.startfile("tg://")  # type: ignore[attr-defined]
        except OSError as exc:
            raise TelegramNotFound("не удалось запустить Telegram (протокол tg:// недоступен)") from exc

    @staticmethod
    def _focus_window(hwnd) -> None:
        """Focus hwnd reliably across Windows foreground lock via AttachThreadInput + ALT unlock."""
        import ctypes
        from ctypes import wintypes
        u = _user32()
        u.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            u.ShowWindow(hwnd, 5)  # SW_SHOW
        if u.SetForegroundWindow(hwnd) and u.GetForegroundWindow() == hwnd:
            return
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        target_tid = u.GetWindowThreadProcessId(hwnd, None)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentThreadId.argtypes = []
        k32.GetCurrentThreadId.restype = wintypes.DWORD
        cur_tid = k32.GetCurrentThreadId()
        attached_fg = False
        attached_tg = False
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(u.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid and target_tid != fg_tid:
            attached_tg = bool(u.AttachThreadInput(cur_tid, target_tid, True))
        try:
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.SetFocus(hwnd)
        finally:
            if attached_tg:
                u.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                u.AttachThreadInput(cur_tid, fg_tid, False)
        if u.GetForegroundWindow() != hwnd:
            # Windows foreground lock fallback: brief ALT tap unlocks SetForegroundWindow
            _send_vk_combo("alt")
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)

    @staticmethod
    def _wait_modifiers_released(timeout: float = 2.0) -> None:
        """Отправка по клавише: пока Alt ещё зажат, Esc стал бы Alt+Esc."""
        u = _user32()
        end = time.monotonic() + timeout
        while time.monotonic() < end and any(u.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12)):
            time.sleep(0.03)

    def show_and_focus(self, hwnd) -> bool:
        u = _user32()
        self._wait_modifiers_released()
        for _ in range(3):
            self._focus_window(hwnd)
            if u.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.15)
        return False

    def minimize(self, hwnd) -> None:
        u = _user32()
        u.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        if u.GetForegroundWindow() == hwnd:
            time.sleep(0.1)
            u.ShowWindow(hwnd, 6)

    def restore_focus(self, hwnd) -> None:
        if not hwnd:
            return
        self._focus_window(hwnd)

    def hotkey(self, *keys: str) -> None:
        if sys.platform == "win32" and _send_vk_combo(*keys):
            return
        import keyboard
        keyboard.send("+".join(keys))

    def paste_text(self, text: str) -> None:
        import pyperclip
        old = None
        try:
            old = pyperclip.paste()
        except Exception:
            pass
        pyperclip.copy(text)
        self.hotkey("ctrl", "v")
        self.sleep(0.45)
        if old is not None:
            try:
                pyperclip.copy(old)
            except Exception:
                pass

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class TelegramDesktop:
    def __init__(self, backend: Backend | None = None, step_delay: float = 0.35,
                 launch_timeout: float = 8.0) -> None:
        self.backend = backend or WindowsBackend()
        self.step_delay = step_delay
        self.launch_timeout = launch_timeout
        self._lock = threading.Lock()  # две отправки не должны печатать одновременно

    def _find_or_launch(self):
        b = self.backend
        hwnd = b.find_telegram_window()
        if hwnd:
            return hwnd
        b.launch_telegram()
        waited = 0.0
        while waited < self.launch_timeout:
            b.sleep(0.5)
            waited += 0.5
            hwnd = b.find_telegram_window()
            if hwnd:
                b.sleep(1.0)
                return hwnd
        raise TelegramNotFound("окно Telegram Desktop не найдено")

    def send_message(self, contact: str | None, text: str) -> None:
        """Развернуть → поиск → имя → Enter → текст → Enter → свернуть → вернуть фокус.

        contact=None — писать в уже открытый чат.
        """
        with self._lock:
            self._send_locked(contact, text)

    def _send_locked(self, contact: str | None, text: str) -> None:
        b = self.backend
        prev = b.foreground_window()
        hwnd = self._find_or_launch()
        try:
            if b.show_and_focus(hwnd) is False:
                raise TelegramFocusError("не удалось активировать окно Telegram")
            b.sleep(self.step_delay * 2)
            if contact:
                for _ in range(3):
                    b.hotkey("esc")
                    b.sleep(0.12)
                b.hotkey("ctrl", "f")
                b.sleep(self.step_delay)
                b.hotkey("ctrl", "a")
                b.hotkey("backspace")
                b.paste_text(contact)
                b.sleep(0.65)  # дать поиску отработать
                b.hotkey("down")
                b.sleep(0.1)
                b.hotkey("enter")
                b.sleep(self.step_delay)
            b.paste_text(text)
            b.sleep(0.2)
            b.hotkey("enter")
            b.sleep(max(0.4, self.step_delay * 2))
        finally:
            try:
                b.minimize(hwnd)
            finally:
                if prev and prev != hwnd:
                    b.restore_focus(prev)


def send_to_saved(text: str) -> None:
    """Тест мастера: отправить сообщение в «Избранное» (поиск по имени чата «Избранное»)."""
    TelegramDesktop().send_message("Избранное", text)
