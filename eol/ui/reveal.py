"""«Ветряная нить»: появление и исчезание капсулы (кадры и отрисовка нити)."""
from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

IN_MS = 760
OUT_MS = 540
_TAIL = 0.22      # длина яркой ленты в долях периметра
_SAMPLES = 40
_OUT_CUBIC = QEasingCurve(QEasingCurve.OutCubic)
_IN_CUBIC = QEasingCurve(QEasingCurve.InCubic)


class Frame(NamedTuple):
    """Всё от 0 до 1."""
    thread: float  # длина нити: 1 — обе половины встретились
    fill: float    # заливка стекла следом за нитью
    glow: float    # яркость самой ленты
    orb: float
    text: float


CLOSED = Frame(0.0, 0.0, 0.0, 0.0, 0.0)
OPEN = Frame(1.0, 1.0, 0.0, 1.0, 1.0)


def _seg(t: float, a: float, b: float) -> float:
    return max(0.0, min(1.0, (t - a) / (b - a)))


def _lerp(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def frame_at(opening: bool, t: float, start: Frame) -> Frame:
    """Кадр через t мс. Движение начинается с кадра start, поэтому прерывание не даёт скачка."""
    out, inc = _OUT_CUBIC.valueForProgress, _IN_CUBIC.valueForProgress
    if opening:
        if t >= IN_MS:
            return OPEN
        glow = _lerp(start.glow, 1.0, _seg(t, 0, 80)) * (1.0 - out(_seg(t, 520, IN_MS)))
        return Frame(
            _lerp(start.thread, 1.0, out(_seg(t, 40, 520))),
            _lerp(start.fill, 1.0, out(_seg(t, 140, 640))),
            glow,
            _lerp(start.orb, 1.0, out(_seg(t, 0, 160))),
            _lerp(start.text, 1.0, out(_seg(t, 360, IN_MS))),
        )
    if t >= OUT_MS:
        return CLOSED
    return Frame(
        start.thread * (1.0 - inc(_seg(t, 60, 460))),
        start.fill * (1.0 - inc(_seg(t, 40, 420))),
        _lerp(start.glow, 1.0, out(_seg(t, 0, 140))) * (1.0 - inc(_seg(t, 420, OUT_MS))),
        start.orb * (1.0 - inc(_seg(t, 380, OUT_MS))),
        start.text * (1.0 - inc(_seg(t, 0, 180))),
    )


def _contour(rect: QRectF, radius: float, start_x: float) -> QPainterPath:
    """Контур капсулы по часовой стрелке, начиная с точки над орбом."""
    d = 2.0 * radius
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    sx = max(left + radius, min(right - radius, start_x))
    path = QPainterPath(QPointF(sx, top))
    path.lineTo(right - radius, top)
    path.arcTo(right - d, top, d, d, 90, -90)
    path.lineTo(right, bottom - radius)
    path.arcTo(right - d, bottom - d, d, d, 0, -90)
    path.lineTo(left + radius, bottom)
    path.arcTo(left, bottom - d, d, d, 270, -90)
    path.lineTo(left, top + radius)
    path.arcTo(left, top, d, d, 180, -90)
    path.lineTo(sx, top)
    return path


def _point(path: QPainterPath, length: float, d: float) -> QPointF:
    return path.pointAtPercent(path.percentAtLength(d % length))


def fill_clip(rect: QRectF, radius: float, orb_center: QPointF, fill: float) -> QPainterPath:
    """Сектор капсулы, уже залитый стеклом: расходится от орба в обе стороны."""
    path = _contour(rect, radius, orb_center.x())
    length = path.length()
    reach = fill * length / 2.0
    clip = QPainterPath(orb_center)
    for i in range(_SAMPLES * 2 + 1):
        clip.lineTo(_point(path, length, -reach + reach * i / _SAMPLES))
    clip.closeSubpath()
    return clip


def paint_thread(p: QPainter, rect: QRectF, radius: float, start_x: float,
                 frame: Frame, color: QColor) -> None:
    """Две световые ленты от верха орба: тонкая рамка позади, яркая голова впереди."""
    if frame.thread <= 0.001:
        return
    path = _contour(rect, radius, start_x)
    length = path.length()
    head = frame.thread * length / 2.0
    tail = max(0.0, head - _TAIL * length)
    p.save()
    p.setBrush(Qt.NoBrush)
    for side in (1.0, -1.0):
        if tail > 0.5:  # рамка за лентой
            rim = QColor(color)
            rim.setAlphaF(0.9 * frame.glow)
            line = QPainterPath(_point(path, length, 0.0))
            for i in range(1, _SAMPLES + 1):
                line.lineTo(_point(path, length, side * tail * i / _SAMPLES))
            p.setPen(QPen(rim, 1.5))
            p.drawPath(line)
        prev = _point(path, length, side * tail)
        for i in range(1, _SAMPLES + 1):
            f = i / _SAMPLES  # 0 — хвост, 1 — голова
            point = _point(path, length, side * _lerp(tail, head, f))
            white = _seg(f, 0.8, 1.0) * 0.9
            col = QColor.fromRgbF(*(_lerp(c, 1.0, white) for c in
                                    (color.redF(), color.greenF(), color.blueF())))
            alpha = f ** 1.3 * frame.glow
            width = _lerp(1.5, 4.0, f ** 1.5)
            for scale, strength in ((3.0, 0.22), (1.0, 1.0)):  # свечение и сама лента
                col.setAlphaF(alpha * strength)
                cap = Qt.RoundCap if i == _SAMPLES else Qt.FlatCap  # без «бусин» на стыках
                p.setPen(QPen(col, width * scale, Qt.SolidLine, cap))
                p.drawLine(prev, point)
            prev = point
    p.restore()
