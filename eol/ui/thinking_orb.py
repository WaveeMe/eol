"""Виджет «думающих орбов» (QPainter) + демо-сетка из 9 состояний.

Порт ``thinking-orbs`` (MIT, Copyright (c) 2026 Jakub Antalik) —
https://github.com/Jakubantalik/Libraries.dev/tree/main/packages/thinking-orbs
Текст лицензии: LICENSE-thirdparty. Математика — в ``thinking_orb_engine`` (без Qt).

Состояния орба: working, searching, solving, listening, connecting, weaving,
composing, breathing, shaping. Для Эола есть соответствие ``EOL_STATE_MAP``
(слушаю → listening, думаю → working, говорю → composing, ожидание → breathing).

Виджет в оверлей пока НЕ встроен — это отдельный модуль.

Демо:  python -m eol.ui.thinking_orb --demo [--light] [--size 140] [--color "#5ad"]
       python -m eol.ui.thinking_orb --demo --snapshot grid.png   (без окна, в PNG)
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from typing import Optional, Tuple

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import thinking_orb_engine as eng

ORB_STATES = eng.STATES

# состояния Эола (overlay/orb.py) -> состояния орба
EOL_STATE_MAP = {
    "idle": "breathing",
    "listening": "listening",
    "thinking": "working",
    "searching": "searching",
    "speaking": "composing",
    "alarm": "connecting",
}

FPS_ACTIVE = 60
FPS_IDLE = 15


def parse_color(value) -> Optional[Tuple[int, int, int]]:
    """'#rgb' / '#rrggbb' / 'rgb(r,g,b)' / QColor / (r,g,b) -> (r, g, b) или None."""
    if value is None:
        return None
    if isinstance(value, QColor):
        return value.red(), value.green(), value.blue()
    if isinstance(value, (tuple, list)) and len(value) >= 3:
        return int(value[0]), int(value[1]), int(value[2])
    s = str(value).strip()
    m = re.fullmatch(r"#([0-9a-fA-F]{3})", s)
    if m:
        return tuple(int(c * 2, 16) for c in m.group(1))  # type: ignore[return-value]
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", s)
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)[^)]*\)", s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    raise ValueError(f"не понял цвет: {value!r}")


def ink_rgb(w: float, dark: bool, tint: Optional[Tuple[int, int, int]]) -> Tuple[int, int, int]:
    """Значение чернил -> RGB (как inkColor в оригинале)."""
    w = min(1.0, max(0.0, w))
    if tint is None:
        g = eng.js_round((1 - w if dark else w) * 255)
        return g, g, g
    if dark:
        return tuple(eng.js_round(c * (1 - w)) for c in tint)  # type: ignore[return-value]
    return tuple(eng.js_round(c + (255 - c) * w) for c in tint)  # type: ignore[return-value]


def paint_frame(p: QPainter, frame: eng.Frame, dark: bool, tint=None) -> None:
    """Нарисовать готовый кадр: сначала линии, затем точки (дальние -> ближние)."""
    dots, lines = frame
    if lines:
        pen = QPen()
        pen.setCapStyle(Qt.FlatCap)
        for x1, y1, x2, y2, white, a, w in lines:
            r, g, b = ink_rgb(white, dark, tint)
            pen.setColor(QColor(r, g, b, int(round(min(1.0, a) * 255))))
            pen.setWidthF(w)
            p.setPen(pen)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.setPen(Qt.NoPen)
    pt = QPointF()
    for x, y, _z, r, white, a in dots:
        cr, cg, cb = ink_rgb(white, dark, tint)
        p.setBrush(QColor(cr, cg, cb, int(round(min(1.0, a) * 255))))
        pt.setX(x)
        pt.setY(y)
        p.drawEllipse(pt, r, r)


class ThinkingOrb(QWidget):
    """Прозрачный виджет с орбом. Фон не рисует — кладите на любую подложку.

    state       одно из ORB_STATES
    size        сторона квадрата в пикселях (любая; пресет подбирается 64/32/20 по ближайшему)
    dark        True — светлые «чернила» для тёмного фона, False — тёмные для светлого
    color       None (серая шкала) или '#rrggbb' / QColor — тонировка с сохранением глубины
    speed       множитель скорости поверх пресета
    dots        множитель плотности точек (1 = как настроено автором)
    dot_size    множитель радиуса точек
    opts        сырые параметры движка поверх пресета (shape=0/1/2 фиксирует фигуру в shaping)
    """

    def __init__(self, state: str = "working", size: int = 64, *, dark: bool = True, color=None,
                 speed: float = 1.0, dots: float = 1.0, dot_size: float = 1.0, opts=None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._dark = dark
        self._tint = parse_color(color)
        self._speed = speed
        self._dots = dots
        self._dot_size = dot_size
        self._extra = dict(opts or {})
        self._idle = False
        self._paused = False
        self._t = 0.0
        self._last = time.monotonic()
        self._state = "working"
        self._size = 64
        self._mode = ""
        self._preset_speed = 1.0
        self._opts: eng.Opts = {}
        self._state = state if state in eng.STATE_TO_MODE else "working"
        self.set_orb_size(size)
        self.set_state(state)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._apply_interval()
        self._timer.start()

    # --- параметры -------------------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state not in eng.STATE_TO_MODE:
            raise ValueError(f"неизвестное состояние орба: {state!r}; есть {ORB_STATES}")
        self._state = state
        self._rebuild()
        self.update()

    def set_eol_state(self, eol_state: str) -> None:
        """Состояние Эола (idle/listening/thinking/searching/speaking/alarm) -> орб."""
        self.set_state(EOL_STATE_MAP.get(eol_state, "breathing"))
        self.set_idle(eol_state == "idle")

    def set_orb_size(self, size: int) -> None:
        self._size = max(12, int(size))
        self.setFixedSize(self._size, self._size)
        self._rebuild()
        self.update()

    def set_color(self, color) -> None:
        self._tint = parse_color(color)
        self.update()

    def set_dark(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.0, speed)

    def set_density(self, dots: float = 1.0, dot_size: float = 1.0) -> None:
        self._dots = dots
        self._dot_size = dot_size
        self._rebuild()
        self.update()

    def set_idle(self, idle: bool) -> None:
        """Простой: анимация плавная, но 15 кадров/с вместо 60 — меньше нагрузки на ПК."""
        self._idle = bool(idle)
        self._apply_interval()

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        self._last = time.monotonic()
        self._timer.stop() if self._paused else self._timer.start()

    def _apply_interval(self) -> None:
        self._timer.setInterval(round(1000 / (FPS_IDLE if self._idle else FPS_ACTIVE)))

    def _rebuild(self) -> None:
        mode, speed, opts = eng.resolve_preset(self._state, eng.nearest_preset_size(self._size))
        if self._dots != 1.0:
            opts = eng.scale_counts(opts, max(0.1, self._dots))
        if self._dot_size != 1.0:
            opts = eng.scale_radii(opts, self._dot_size)
        self._mode, self._preset_speed = mode, speed
        self._opts = {**opts, **self._extra}

    # --- рендер ----------------------------------------------------------------------
    def frame(self, t: Optional[float] = None) -> eng.Frame:
        return eng.MODE_FRAMES[self._mode](self._size, self._t if t is None else t, self._opts)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, 0.25)
        self._last = now
        self._t += dt * self._preset_speed * self._speed
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        paint_frame(p, self.frame(), self._dark, self._tint)
        p.end()

    def render_image(self, t: float = 0.0) -> QImage:
        """Прозрачный QImage кадра в момент t (для тестов и снимков)."""
        img = QImage(self._size, self._size, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        paint_frame(p, self.frame(t), self._dark, self._tint)
        p.end()
        return img

    def showEvent(self, ev) -> None:
        if not self._paused:
            self._last = time.monotonic()
            self._timer.start()
        super().showEvent(ev)

    def hideEvent(self, ev) -> None:
        self._timer.stop()  # скрытый орб не тратит CPU
        super().hideEvent(ev)


# --------------------------------------------------------------------------- демо

def build_demo(size: int = 120, dark: bool = True, color=None) -> QWidget:
    from PySide6.QtWidgets import QGridLayout, QLabel
    w = QWidget()
    w.setWindowTitle("thinking-orbs · 9 состояний")
    bg, fg = ("#0d0f14", "#9aa3b2") if dark else ("#f4f5f7", "#444b57")
    w.setStyleSheet(f"background:{bg};")
    grid = QGridLayout(w)
    grid.setSpacing(18)
    grid.setContentsMargins(24, 24, 24, 24)
    for i, st in enumerate(ORB_STATES):
        orb = ThinkingOrb(st, size, dark=dark, color=color)
        lab = QLabel(st)
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(f"color:{fg}; font: 11pt 'Segoe UI';")
        r, c = divmod(i, 3)
        cell = QWidget()
        from PySide6.QtWidgets import QVBoxLayout
        lay = QVBoxLayout(cell)
        lay.setAlignment(Qt.AlignCenter)
        lay.addWidget(orb, 0, Qt.AlignCenter)
        lay.addWidget(lab)
        grid.addWidget(cell, r, c)
    return w


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="thinking-orbs: демо сетки из 9 состояний")
    ap.add_argument("--demo", action="store_true", help="показать сетку всех состояний")
    ap.add_argument("--light", action="store_true", help="светлая подложка")
    ap.add_argument("--size", type=int, default=120)
    ap.add_argument("--color", default=None, help="тонировка, напр. '#5ad0ff'")
    ap.add_argument("--snapshot", default=None, metavar="PNG", help="сохранить сетку в PNG и выйти")
    ap.add_argument("--t", type=float, default=2.0, help="момент времени для --snapshot, с")
    a = ap.parse_args(argv)
    if not (a.demo or a.snapshot):
        ap.print_help()
        return 0
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    w = build_demo(a.size, not a.light, a.color)
    if a.snapshot:
        for orb in w.findChildren(ThinkingOrb):
            orb._t = a.t
            orb._timer.stop()
        w.adjustSize()
        w.show()
        app.processEvents()
        ok = w.grab().save(a.snapshot)
        print("saved" if ok else "FAILED", a.snapshot)
        return 0 if ok else 1
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
