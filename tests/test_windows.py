import pytest

from eol.tools import windows as win
from eol.tools.windows import WindowInfo


class FakeWindowBackend:
    def __init__(self, wins: list[WindowInfo], fg: int | None = None):
        self.wins = wins
        self.fg = fg
        self.actions: list[tuple] = []

    def list_windows(self) -> list[WindowInfo]:
        return list(self.wins)

    def foreground_hwnd(self) -> int | None:
        return self.fg

    def minimize(self, hwnd: int) -> bool:
        self.actions.append(("min", hwnd))
        return True

    def focus(self, hwnd: int, maximize: bool = False) -> bool:
        self.actions.append(("focus", hwnd, maximize))
        return True

    def close(self, hwnd: int) -> bool:
        self.actions.append(("close", hwnd))
        return True


@pytest.fixture
def fake_win():
    b = FakeWindowBackend([
        WindowInfo(101, "OBS 30.2 - Profile", "obs64.exe", visible=True, minimized=False),
        WindowInfo(102, "Telegram", "Telegram.exe", visible=True, minimized=True),
        WindowInfo(103, "Google Chrome", "chrome.exe", visible=True, minimized=False),
        WindowInfo(104, "My Custom Editor", "editor.exe", visible=True, minimized=False),
    ], fg=103)
    win.set_backend(b)
    yield b
    win.set_backend(None)


def test_find_window_aliases_and_fuzzy(fake_win):
    assert win.find_window("обс студия").hwnd == 101
    assert win.find_window("телеграм").hwnd == 102
    assert win.find_window("браузер").hwnd == 103
    assert win.find_window("Custom Editor").hwnd == 104
    assert win.find_window("несуществующее_окно_xyz") is None


def test_window_minimize(fake_win):
    r_cur = win.window_minimize("")
    assert r_cur.ok and r_cur.speech == "Свернул." and ("min", 103) in fake_win.actions

    r_obs = win.window_minimize("обс")
    assert r_obs.ok and r_obs.speech == "Свернул." and ("min", 101) in fake_win.actions

    r_all = win.window_minimize("all")
    assert r_all.ok and r_all.speech == "Свернул всё." and r_all.data["count"] == 3  # 102 already minimized

    r_miss = win.window_minimize("нет такого")
    assert not r_miss.ok and r_miss.speech == "Окно не найдено."


def test_window_focus_and_maximize(fake_win, monkeypatch):
    r_max = win.window_focus("", maximize=True)
    assert r_max.ok and r_max.speech == "Развернул." and ("focus", 103, True) in fake_win.actions

    r_tg = win.window_focus("телеграм", maximize=False)
    assert r_tg.ok and r_tg.speech == "Открыл." and ("focus", 102, False) in fake_win.actions

    # Fallback to apps.open_target when window is closed and not maximize
    from eol.tools import apps
    from eol.core.contracts import ToolResult
    monkeypatch.setattr(apps, "resolve", lambda q: {"name": "Steam", "type": "program", "target": "Steam", "source": "builtin"} if q == "стим" else None)
    monkeypatch.setattr(apps, "open_target", lambda q: ToolResult(True, "Открываю Steam."))
    r_app = win.window_focus("стим", maximize=False)
    assert r_app.ok and "Steam" in r_app.speech

    assert not win.window_focus("абракадабра", maximize=True).ok


def test_window_close(fake_win):
    r_cur = win.window_close("")
    assert r_cur.ok and r_cur.speech == "Закрыл." and ("close", 103) in fake_win.actions

    r_obs = win.window_close("обс студия")
    assert r_obs.ok and r_obs.speech == "Закрыл." and ("close", 101) in fake_win.actions

    r_miss = win.window_close("нет такого")
    assert not r_miss.ok and r_miss.speech == "Окно не найдено."
