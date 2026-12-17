"""Медиа-клавиши Windows (пауза / следующий / предыдущий) и запуск музыки."""
from __future__ import annotations

import random
import webbrowser

try:
    from eol.tools.registry import tool
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import tool, ToolResult  # type: ignore

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

# /watch?list= сразу запускает плейлист, /playlist?list= только показывает его
MUSIC_URL = "https://music.youtube.com/watch?list=RDTMAK5uy_kset8DisdE7LSD4TNjEVvrKRTmG7a56sY"

ACTIONS = {
    "pause": VK_MEDIA_PLAY_PAUSE, "play": VK_MEDIA_PLAY_PAUSE, "toggle": VK_MEDIA_PLAY_PAUSE,
    "next": VK_MEDIA_NEXT_TRACK, "prev": VK_MEDIA_PREV_TRACK, "previous": VK_MEDIA_PREV_TRACK,
}


def _press(vk: int) -> None:
    import ctypes  # ленивo: windll есть только на Windows
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


@tool("media", "Медиа: pause, next, prev.",
      {"type": "object", "properties": {"action": {"type": "string",
                                                    "enum": ["pause", "next", "prev"]}},
       "required": ["action"]},
      fast_patterns=[r"\b(пауз|поставь на паузу)", r"следующ\w+ (трек|песн)", r"предыдущ\w+ (трек|песн)"])
def media(action: str) -> ToolResult:
    vk = ACTIONS.get((action or "").lower())
    if vk is None:
        return ToolResult(False, "Не понял.", {"error": "bad_action"})
    try:
        _press(vk)
    except Exception as e:
        return ToolResult(False, "Не вышло.", {"error": str(e)})
    return ToolResult(True, "Готово.", {"action": action, "vk": vk})


@tool("play_music", "Включить музыку: открыть плейлист YouTube Music.",
      {"type": "object", "properties": {}})
def play_music() -> ToolResult:
    try:
        if not webbrowser.open(MUSIC_URL):
            return ToolResult(False, "Не вышло открыть браузер.", {"error": "no_browser"})
    except Exception as e:
        return ToolResult(False, "Не вышло.", {"error": str(e)})
    return ToolResult(True, "Включаю.", {"url": MUSIC_URL})
