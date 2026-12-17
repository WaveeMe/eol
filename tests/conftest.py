"""Страховка: тесты не должны трогать настоящий рабочий стол и звук пользователя."""
import pytest


class _NoWindows:
    def list_windows(self):
        return []

    def foreground_hwnd(self):
        return None

    def minimize(self, hwnd):
        return False

    def focus(self, hwnd, maximize=False):
        return False

    def close(self, hwnd):
        return False


@pytest.fixture(autouse=True)
def _no_real_side_effects(monkeypatch):
    from eol.tools import windows
    monkeypatch.setattr(windows, "_backend", _NoWindows())
