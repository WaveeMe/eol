"""Трей Эола и точка входа UI."""
from __future__ import annotations

import math
import sys
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from eol.ui._compat import BusBridge, load_config
from eol.ui.overlay import Overlay


def make_vortex_icon(size: int = 64) -> QIcon:
    """Иконка-«вихрь»: спираль, нарисованная программно."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = size / 2
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(24, 28, 48))
    p.drawEllipse(QPointF(c, c), c - 1, c - 1)
    pen = QPen(QColor(120, 170, 255), max(2.0, size / 16))
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    prev = None
    steps = 90
    for i in range(steps + 1):
        t = i / steps
        ang = t * 3.5 * 2 * math.pi
        r = t * (c - size * 0.12)
        pt = QPointF(c + r * math.cos(ang), c + r * math.sin(ang))
        if prev is not None:
            p.drawLine(prev, pt)
        prev = pt
    p.end()
    return QIcon(pm)


class Tray(QSystemTrayIcon):
    """Иконка в трее с меню."""

    def __init__(self, app_core: Any = None, overlay: Overlay | None = None):
        super().__init__(make_vortex_icon())
        self.app_core = app_core
        self.overlay = overlay
        self._windows: list[Any] = []  # держим ссылки на открытые окна
        self.setToolTip("Эол")

        menu = QMenu()
        self.act_settings = QAction("Настройки", menu)
        self.act_shortcuts = QAction("Ярлыки", menu)
        self.act_add = QAction("Добавить ярлык", menu)
        self.act_quit = QAction("Выход", menu)
        self.act_settings.triggered.connect(self.open_settings)
        self.act_shortcuts.triggered.connect(self.open_shortcuts)
        self.act_add.triggered.connect(self.open_add_shortcut)
        self.act_quit.triggered.connect(self.quit_app)
        menu.addActions([self.act_settings, self.act_shortcuts, self.act_add])
        menu.addSeparator()
        menu.addAction(self.act_quit)
        self._menu = menu
        self.setContextMenu(menu)

    # ---- открытие окон (ленивый импорт: файлы пишут другие агенты) -----
    def _remove_window(self, win: Any) -> None:
        self._windows = [w for w in self._windows if w is not win]

    def _show(self, win: Any) -> None:
        if win not in self._windows:
            self._windows.append(win)
            if hasattr(win, "destroyed"):
                win.destroyed.connect(lambda *_args, w=win: self._remove_window(w))
        win.show()
        win.raise_()
        win.activateWindow()

    def open_settings(self) -> None:
        self._open("eol.ui.settings", "SettingsWindow", tab="general")

    def open_shortcuts(self) -> None:
        self._open("eol.ui.settings", "SettingsWindow", tab="shortcuts")

    def open_add_shortcut(self) -> None:
        self._open("eol.ui.shortcut_editor", "ShortcutEditor")

    def open_wizard(self) -> None:
        self._open("eol.ui.wizard", "Wizard", overlay=self.overlay)

    def _open(self, module: str, cls_name: str, **kwargs: Any) -> None:
        try:
            mod = __import__(module, fromlist=[cls_name])
            cls = getattr(mod, cls_name)
            for existing in list(self._windows):
                if isinstance(existing, cls):
                    # закрытое окно не переиспользуем: в нём старые значения настроек
                    if getattr(existing, "isVisible", lambda: True)() is False:
                        self._remove_window(existing)
                        continue
                    if "tab" in kwargs and hasattr(existing, "tabs"):
                        existing.tabs.setCurrentIndex(1 if kwargs["tab"] == "shortcuts" else 0)
                    self._show(existing)
                    return
            try:
                win = cls(**kwargs)
            except TypeError:  # окно не принимает часть аргументов
                kwargs.pop("overlay", None)
                win = cls(**kwargs)
            self._show(win)
        except Exception as exc:  # окна может ещё не быть
            self.showMessage("Эол", f"Не удалось открыть окно: {exc}")

    def quit_app(self) -> None:
        """Полный выход: остановить ядро и закрыть приложение."""
        shutdown = getattr(self.app_core, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                pass
        self.hide()
        QApplication.quit()


def build_ui(app_core: Any = None) -> tuple[QApplication, Tray, Overlay]:
    """Собирает UI без запуска цикла (для тестов)."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    bridge = BusBridge()
    overlay = Overlay(bridge)
    try:
        from eol.audio import tts as _tts
        overlay.set_level_sources(
            listen=lambda: float(getattr(getattr(app_core, "rec", None), "level", 0.0) or 0.0),
            speak=_tts.output_level)
    except Exception:
        pass
    tray = Tray(app_core, overlay)
    tray.bridge = bridge  # type: ignore[attr-defined]  # держим мост живым
    tray.show()
    return app, tray, overlay


def run_ui(app_core: Any = None) -> int:
    """Точка входа: блокирующий цикл Qt."""
    app, tray, _overlay = build_ui(app_core)
    try:
        first_done = bool(load_config().get("first_run_done", False))
    except Exception:
        first_done = True
    if not first_done:
        tray.open_wizard()
    return app.exec()
