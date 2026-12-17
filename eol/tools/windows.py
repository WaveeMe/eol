"""Управление окнами Windows: свернуть, развернуть/переключиться, закрыть."""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from typing import Protocol

from rapidfuzz import fuzz

from eol.tools.registry import tool

try:
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import ToolResult  # type: ignore

log = logging.getLogger(__name__)

SW_MAXIMIZE = 3
SW_MINIMIZE = 6
SW_RESTORE = 9
WM_CLOSE = 0x0010

WINDOW_ALIASES: dict[str, tuple[str, ...]] = {
    "обс": ("obs64.exe", "obs32.exe", "obs"),
    "обс студия": ("obs64.exe", "obs32.exe", "obs"),
    "обс студио": ("obs64.exe", "obs32.exe", "obs"),
    "obs": ("obs64.exe", "obs32.exe", "obs"),
    "obs studio": ("obs64.exe", "obs32.exe", "obs"),
    "телеграм": ("telegram.exe", "telegram"),
    "телеграмм": ("telegram.exe", "telegram"),
    "телега": ("telegram.exe", "telegram"),
    "тг": ("telegram.exe", "telegram"),
    "браузер": ("chrome.exe", "browser.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe"),
    "хром": ("chrome.exe",),
    "яндекс": ("browser.exe", "yandex"),
    "эдж": ("msedge.exe",),
    "дискорд": ("discord.exe", "discord"),
    "дс": ("discord.exe", "discord"),
    "стим": ("steam.exe", "steam"),
    "спотифай": ("spotify.exe", "spotify"),
    "проводник": ("explorer.exe",),
    "блокнот": ("notepad.exe",),
    "код": ("code.exe",),
    "вс код": ("code.exe",),
    "калькулятор": ("calculatorapp.exe", "calc.exe"),
    "ворд": ("winword.exe",),
    "эксель": ("excel.exe",),
    "афтер эффект": ("afterfx.exe",),
    "афтер эффектс": ("afterfx.exe",),
    "авторэффект": ("afterfx.exe",),
    "премьер": ("adobe premiere pro.exe",),
    "фотошоп": ("photoshop.exe",),
}

_SKIP_TITLES = {"program manager", "windows input experience", "msctfime ui", "default ime"}
_CUR_WINDOW_WORDS = {"", "окно", "это окно", "текущее окно", "активное окно"}
_ALL_WINDOW_WORDS = {"all", "все", "всё", "все окна"}


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    exe: str = ""
    visible: bool = True
    minimized: bool = False
    pid: int = 0


class WindowBackend(Protocol):
    def list_windows(self) -> list[WindowInfo]: ...
    def foreground_hwnd(self) -> int | None: ...
    def minimize(self, hwnd: int) -> bool: ...
    def focus(self, hwnd: int, maximize: bool = False) -> bool: ...
    def close(self, hwnd: int) -> bool: ...


def _proc_exe(pid: int) -> str:
    if not pid:
        return ""
    try:
        import psutil
        return (psutil.Process(pid).name() or "").lower()
    except Exception:
        return ""


class Win32WindowBackend:
    def _u32(self):
        import ctypes
        return ctypes.windll.user32

    def list_windows(self) -> list[WindowInfo]:
        if sys.platform != "win32":
            return []
        import ctypes
        from ctypes import wintypes

        u32 = self._u32()
        own_pid = os.getpid()
        out: list[WindowInfo] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum(hwnd, _lp):
            if not u32.IsWindowVisible(hwnd):
                return True
            length = u32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            u32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title.lower() in _SKIP_TITLES:
                return True
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own_pid:
                return True
            exe = _proc_exe(pid.value)
            out.append(WindowInfo(
                hwnd=int(hwnd),
                title=title,
                exe=exe,
                visible=True,
                minimized=bool(u32.IsIconic(hwnd)),
                pid=int(pid.value),
            ))
            return True

        u32.EnumWindows(_enum, 0)
        return out

    def foreground_hwnd(self) -> int | None:
        if sys.platform != "win32":
            return None
        hwnd = int(self._u32().GetForegroundWindow() or 0)
        return hwnd or None

    def minimize(self, hwnd: int) -> bool:
        if sys.platform != "win32":
            return False
        return bool(self._u32().ShowWindow(hwnd, SW_MINIMIZE))

    def focus(self, hwnd: int, maximize: bool = False) -> bool:
        if sys.platform != "win32":
            return False
        import ctypes
        u32 = self._u32()
        k32 = ctypes.windll.kernel32
        cmd = SW_MAXIMIZE if maximize else (SW_RESTORE if u32.IsIconic(hwnd) else 5)
        u32.ShowWindow(hwnd, cmd)

        fg = u32.GetForegroundWindow()
        cur_tid = k32.GetCurrentThreadId()
        fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
        tgt_tid = u32.GetWindowThreadProcessId(hwnd, None)
        attached_fg = bool(fg_tid and fg_tid != cur_tid and u32.AttachThreadInput(cur_tid, fg_tid, True))
        attached_tgt = bool(tgt_tid and tgt_tid != cur_tid and u32.AttachThreadInput(cur_tid, tgt_tid, True))
        try:
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
            u32.SetFocus(hwnd)
        finally:
            if attached_tgt:
                u32.AttachThreadInput(cur_tid, tgt_tid, False)
            if attached_fg:
                u32.AttachThreadInput(cur_tid, fg_tid, False)
        return True

    def close(self, hwnd: int) -> bool:
        if sys.platform != "win32":
            return False
        return bool(self._u32().PostMessageW(hwnd, WM_CLOSE, 0, 0))


_backend: WindowBackend | None = None


def _get_backend() -> WindowBackend:
    return _backend if _backend is not None else Win32WindowBackend()


def set_backend(b: WindowBackend | None) -> None:
    global _backend
    _backend = b


def _norm(s: str) -> str:
    t = (s or "").lower().replace("ё", "е").strip(" .,!?\"'«»")
    for p in ("окно ", "приложение ", "программу "):
        if t.startswith(p):
            t = t[len(p):].strip()
    return t


def find_window(target: str, visible_only: bool = False,
                windows: list[WindowInfo] | None = None,
                strict: bool = False) -> WindowInfo | None:
    """strict=True — для закрытия: короткие/неточные запросы не должны попадать в чужое окно."""
    q = _norm(target)
    if not q:
        return None
    wins = windows if windows is not None else _get_backend().list_windows()
    if visible_only:
        wins = [w for w in wins if w.visible and not w.minimized]
    if not wins:
        return None

    # 1. Точное или нечёткое совпадение по словарю алиасов
    alias_hits = WINDOW_ALIASES.get(q)
    if alias_hits is None:
        best_alias, best_score = None, 0.0
        for k, v in WINDOW_ALIASES.items():
            sc = fuzz.ratio(q, k)
            if sc >= 82 and sc > best_score:
                best_alias, best_score = v, sc
        alias_hits = best_alias

    if alias_hits:
        candidates = []
        for w in wins:
            exe_l = w.exe.lower()
            title_l = w.title.lower()
            if any(exe_l == a or (not a.endswith(".exe") and a in title_l) for a in alias_hits):
                candidates.append(w)
        if candidates:
            candidates.sort(key=lambda w: (w.minimized, -len(w.title)))
            return candidates[0]

    if strict and len(q) < 3:
        return None

    # 2. Прямое вхождение в заголовок или имя exe
    sub_hits = []
    for w in wins:
        exe_stem = w.exe.lower().removesuffix(".exe")
        if q in w.title.lower() or (exe_stem and q in exe_stem):
            sub_hits.append(w)
    if sub_hits:
        sub_hits.sort(key=lambda w: (w.minimized, len(w.title)))
        return sub_hits[0]

    # 3. Нечёткий поиск по заголовку/exe
    best_w, best_s = None, 0.0
    for w in wins:
        exe_stem = w.exe.lower().removesuffix(".exe")
        s = max(fuzz.partial_ratio(q, w.title.lower()),
                fuzz.ratio(q, exe_stem) if exe_stem else 0.0)
        if s >= (90 if strict else 75) and s > best_s:
            best_w, best_s = w, s
    return best_w


@tool("window_minimize", "Свернуть активное окно, указанное окно или все окна (target='all').",
      {"type": "object", "properties": {"target": {"type": "string"}}})
def window_minimize(target: str = "") -> ToolResult:
    b = _get_backend()
    q = _norm(target)
    if q in _ALL_WINDOW_WORDS:
        wins = [w for w in b.list_windows() if w.visible and not w.minimized]
        n = sum(1 for w in wins if b.minimize(w.hwnd))
        return ToolResult(True, "Свернул всё.", {"count": n})
    if q in _CUR_WINDOW_WORDS:
        hwnd = b.foreground_hwnd()
        if not hwnd:
            return ToolResult(False, "Окно не найдено.", {"error": "no_foreground"})
        b.minimize(hwnd)
        return ToolResult(True, "Свернул.", {"hwnd": hwnd})
    w = find_window(q, visible_only=True) or find_window(q, visible_only=False)
    if not w:
        return ToolResult(False, "Окно не найдено.", {"error": "not_found", "target": target})
    b.minimize(w.hwnd)
    return ToolResult(True, "Свернул.", {"hwnd": w.hwnd, "title": w.title})


@tool("window_focus", "Развернуть, открыть или переключиться на окно (maximize=True — на весь экран).",
      {"type": "object", "properties": {"target": {"type": "string"}, "maximize": {"type": "boolean"}}})
def window_focus(target: str = "", maximize: bool = False) -> ToolResult:
    b = _get_backend()
    q = _norm(target)
    if q in _CUR_WINDOW_WORDS:
        hwnd = b.foreground_hwnd()
        if not hwnd:
            return ToolResult(False, "Окно не найдено.", {"error": "no_foreground"})
        b.focus(hwnd, maximize=maximize)
        return ToolResult(True, "Развернул." if maximize else "Открыл.", {"hwnd": hwnd})
    w = find_window(q, visible_only=False)
    if w:
        b.focus(w.hwnd, maximize=maximize)
        return ToolResult(True, "Развернул." if maximize else "Открыл.", {"hwnd": w.hwnd, "title": w.title})
    if not maximize:
        try:
            from eol.tools import apps
            if apps.resolve(q):
                return apps.open_target(q)
        except Exception:
            pass
    return ToolResult(False, "Окно не найдено.", {"error": "not_found", "target": target})


@tool("window_close", "Закрыть активное окно или указанное окно.",
      {"type": "object", "properties": {"target": {"type": "string"}}})
def window_close(target: str = "") -> ToolResult:
    b = _get_backend()
    q = _norm(target)
    if q in _CUR_WINDOW_WORDS:
        hwnd = b.foreground_hwnd()
        if not hwnd:
            return ToolResult(False, "Окно не найдено.", {"error": "no_foreground"})
        b.close(hwnd)
        return ToolResult(True, "Закрыл.", {"hwnd": hwnd})
    if q in _ALL_WINDOW_WORDS:
        return ToolResult(False, "Все окна не закрываю.", {"error": "close_all_refused"})
    w = find_window(q, visible_only=False, strict=True)
    if not w:
        return ToolResult(False, "Окно не найдено.", {"error": "not_found", "target": target})
    b.close(w.hwnd)
    return ToolResult(True, "Закрыл.", {"hwnd": w.hwnd, "title": w.title})
