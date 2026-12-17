"""«Оптическое проявление»: появление и исчезание готового слоя окна (reveal из дизайн-студии).

Вариант windDir='right', qtSafe — без blur-фильтров: расфокус имитируется стопкой слегка
смещённых копий с убывающей альфой, плюс градиентная маска «ветром», сдвиг 18 px и масштаб 1.03->1.
Вход приходит с наветренной (левой) стороны, выход уносится вправо; результат детерминирован
по p (0..1) и направлению ('in'|'out'). Слои — QImage ARGB32_Premultiplied с devicePixelRatio."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter

from eol.ui.styles.common import clamp, ease_in_cubic, smooth

IN_MS = 560
OUT_MS = 380
SOFT = 0.55
WIND = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
_RAMP_ST = (0.0, 0.25, 0.5, 0.75, 1.0)
_RAMP_AL = (1.0, 0.9, 0.5, 0.1, 0.0)


def params(p: float, direction: str) -> tuple[float, float, float, float, float]:
    """(alpha, blur, offset, scale, e) для прогресса p и направления."""
    if direction == "in":
        e = 1 - (1 - p) ** 3.1
        return smooth(0, 0.5, e), 10 * (1 - e) ** 1.5, -18 * (1 - e), 1 + 0.028 * (1 - e), e
    e = p * p * (3 - 2 * p) * 0.4 + p * 0.6
    return 1 - smooth(0.4, 1, p), 10 * p ** 1.25, 18 * ease_in_cubic(p), 1 - 0.02 * ease_in_cubic(p), e


class OpticalReveal:
    def __init__(self) -> None:
        self._scratch: QImage | None = None

    def _get_scratch(self, layer: QImage) -> QImage:
        s = self._scratch
        if s is None or s.size() != layer.size() or s.devicePixelRatio() != layer.devicePixelRatio():
            s = QImage(layer.size(), QImage.Format_ARGB32_Premultiplied)
            s.setDevicePixelRatio(layer.devicePixelRatio())
            self._scratch = s
        s.fill(Qt.transparent)
        return s

    def compose(self, dst: QPainter, layer: QImage, bounds: QRectF, p: float, direction: str = "in",
                wind: str = "right") -> None:
        p = clamp(p, 0.0, 1.0)
        direction = "out" if direction == "out" else "in"
        if direction == "in":
            if p <= 0:
                return
            if p >= 1:
                dst.drawImage(QPointF(0, 0), layer)
                return
        else:
            if p >= 1:
                return
            if p <= 0:
                dst.drawImage(QPointF(0, 0), layer)
                return
        dx, dy = WIND.get(wind, WIND["right"])
        alpha, blur, off, scale, e = params(p, direction)
        is_in = direction == "in"
        drift = (1 if is_in else -1) * 2 * math.sin((1 - (e if is_in else 1 - e)) * math.pi)
        sc = self._get_scratch(layer)
        lw, lh = layer.width() / layer.devicePixelRatio(), layer.height() / layer.devicePixelRatio()
        cx, cy = bounds.x() + bounds.width() / 2, bounds.y() + bounds.height() / 2
        g = QPainter(sc)
        g.setRenderHint(QPainter.SmoothPixmapTransform, True)
        g.translate(cx + dx * off - dy * drift, cy + dy * off + dx * drift)
        g.scale(scale, scale)
        g.translate(-cx, -cy)
        if blur > 0.25:  # qtSafe: стопка смещённых копий с убывающей альфой (имитация расфокуса)
            bb = blur * 0.55
            g.setOpacity(0.2)
            for ox, oy in ((bb, 0), (-bb, 0), (0, bb * 0.7), (0, -bb * 0.7)):
                g.drawImage(QPointF(ox, oy), layer)
            g.setOpacity(0.35 + 0.65 * (1 - blur / 10))
            g.drawImage(QPointF(0, 0), layer)
            g.setOpacity(0.6 * (1 - blur / 10))
            g.drawImage(QPointF(0, 0), layer)
        else:
            g.drawImage(QPointF(0, 0), layer)
        # «ветер»: маска-градиент вдоль направления
        g.resetTransform()
        g.setOpacity(1.0)
        g.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        ext = (abs(dx) * bounds.width() + abs(dy) * bounds.height()) / 2 + 22
        gr = QLinearGradient(cx - dx * ext, cy - dy * ext, cx + dx * ext, cy + dy * ext)
        edge = (e if is_in else p) * (1 + SOFT)
        f0, f1 = edge - SOFT, edge
        for st, al in zip(_RAMP_ST, _RAMP_AL):
            # вход: 1 у наветренной стороны, 0 за фронтом; выход: 0 там, где уже унесло
            a = al if is_in else 1 - al
            gr.setColorAt(clamp(f0 + (f1 - f0) * st, 0.0, 1.0), QColor(0, 0, 0, int(a * 255)))
        g.fillRect(QRectF(0, 0, lw, lh), QBrush(gr))
        g.end()
        ga = dst.opacity()
        dst.setOpacity(ga * alpha)
        dst.drawImage(QPointF(0, 0), sc)
        dst.setOpacity(ga)
