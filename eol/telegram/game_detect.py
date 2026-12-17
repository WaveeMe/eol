"""Определение «игрового» режима: полный экран / SHQueryUserNotificationState."""
from __future__ import annotations

import logging
import sys
from typing import Callable

log = logging.getLogger(__name__)

# Значения QUERY_USER_NOTIFICATION_STATE
QUNS_BUSY = 2                  # в Windows 10/11 часто срабатывает от Focus Assist / обычных окон
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4
GAME_STATES = {QUNS_RUNNING_D3D_FULL_SCREEN}


def _query_state() -> int | None:
    """SHQueryUserNotificationState через ctypes. None — если недоступно."""
    if sys.platform != "win32":
        return None
    import ctypes
    sh = ctypes.windll.shell32
    sh.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
    sh.SHQueryUserNotificationState.restype = ctypes.c_long
    state = ctypes.c_int(0)
    hr = sh.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value if hr == 0 else None


def _user32():
    """Return ctypes.windll.user32 with 64-bit-safe argtypes and restype."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.GetForegroundWindow.argtypes = []
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetDesktopWindow.argtypes = []
    u.GetDesktopWindow.restype = wintypes.HWND
    u.GetShellWindow.argtypes = []
    u.GetShellWindow.restype = wintypes.HWND
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.restype = wintypes.BOOL
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.MonitorFromWindow.restype = wintypes.HMONITOR
    u.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    u.GetMonitorInfoW.restype = wintypes.BOOL
    return u


def _foreground_is_fullscreen() -> bool:
    """Активное окно (не рабочий стол/оболочка) закрывает весь монитор."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    u = _user32()
    hwnd = u.GetForegroundWindow()
    if not hwnd or hwnd in (u.GetDesktopWindow(), u.GetShellWindow()):
        return False
    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    mon = u.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    if not mon:
        return False

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return False
    m = mi.rcMonitor
    return (rect.left <= m.left and rect.top <= m.top
            and rect.right >= m.right and rect.bottom >= m.bottom)


def is_game_running(query_state: Callable[[], int | None] = _query_state,
                    fullscreen_check: Callable[[], bool] = _foreground_is_fullscreen) -> bool:
    """True, если сейчас полноэкранная игра/приложение."""
    try:
        state = query_state()
        if state in GAME_STATES:
            return True
        return bool(fullscreen_check())
    except Exception:
        log.exception("game detection failed")
        return False
