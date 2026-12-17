"""Общие помощники стилей окна: пружины, математика, шрифты/перенос текста, потоковое
проявление букв, кэшированные тени/ауры (9-slice) и иконки. Только QPainter, без GL."""
from __future__ import annotations

import math
import re
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen,
)

# ---------------------------------------------------------------- математика
TAU = math.tau


def clamp(x: float, a: float, b: float) -> float:
    return a if x < a else b if x > b else x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smooth(a: float, b: float, x: float) -> float:
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ease_out_cubic(x: float) -> float:
    u = 1 - clamp(x, 0.0, 1.0)
    return 1 - u * u * u


def ease_in_cubic(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return x * x * x


def ease_in_out_cubic(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def spring_ease(x: float, zeta: float = 0.7, omega: float = 14.0) -> float:
    """Step-response пружины на x in [0..1] (может перелетать 1), в конце мягко садится в 1."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if zeta < 0.9999:
        wd = omega * math.sqrt(1 - zeta * zeta)
        y = 1 - math.exp(-zeta * omega * x) * (math.cos(wd * x) + zeta * omega / wd * math.sin(wd * x))
    elif zeta < 1.0001:
        y = 1 - math.exp(-omega * x) * (1 + omega * x)
    else:
        s = math.sqrt(zeta * zeta - 1)
        r1, r2 = -omega * (zeta - s), -omega * (zeta + s)
        y = 1 - (r2 * math.exp(r1 * x) - r1 * math.exp(r2 * x)) / (r2 - r1)
    k = smooth(0.88, 1.0, x)
    return y + (1 - y) * k


def _lin(v: float) -> float:
    v /= 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _unlin(v: float) -> float:
    return 255.0 * (v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)


def mix_lin(a, b, t: float, out: list) -> list:
    """Смешение цветов в линейном свете (без «грязных» середин)."""
    for i in range(3):
        out[i] = _unlin(lerp(_lin(a[i]), _lin(b[i]), t))
    return out


def mix(a, b, t: float, out: list | None = None) -> list:
    out = out if out is not None else [0.0, 0.0, 0.0]
    for i in range(3):
        out[i] = a[i] + (b[i] - a[i]) * t
    return out


def qcol(c, a: float = 1.0) -> QColor:
    """[r,g,b] 0..255 + альфа 0..1 -> QColor."""
    return QColor(int(c[0] + 0.5), int(c[1] + 0.5), int(c[2] + 0.5), int(clamp(a, 0.0, 1.0) * 255 + 0.5))


class Spring:
    """Пружина массы 1 (точное аналитическое решение, стабильна при любом dt)."""
    __slots__ = ("pos", "vel", "target", "k", "d")

    def __init__(self, pos: float = 0.0, k: float = 180.0, d: float | None = None):
        self.pos = float(pos)
        self.vel = 0.0
        self.target = self.pos
        self.k = float(k)
        self.d = float(d) if d is not None else 2 * math.sqrt(self.k) * 0.8

    def snap(self, v: float) -> "Spring":
        self.pos = self.target = float(v)
        self.vel = 0.0
        return self

    def step(self, dt: float) -> float:
        if dt > 0.05:
            dt = 0.05
        if dt <= 0:
            return self.pos
        w0 = math.sqrt(self.k)
        z = self.d / (2 * w0)
        x = self.pos - self.target
        v = self.vel
        if z < 0.9999:
            wd = w0 * math.sqrt(1 - z * z)
            e = math.exp(-z * w0 * dt)
            c, s = math.cos(wd * dt), math.sin(wd * dt)
            b = (v + z * w0 * x) / wd
            nx = e * (x * c + b * s)
            nv = e * (v * c + s * (-z * w0 * b - x * wd))
        elif z < 1.0001:
            e = math.exp(-w0 * dt)
            b = v + w0 * x
            nx = e * (x + b * dt)
            nv = e * (b - w0 * (x + b * dt))
        else:
            q = math.sqrt(z * z - 1)
            r1, r2 = -w0 * (z - q), -w0 * (z + q)
            c2 = (v - r1 * x) / (r2 - r1)
            c1 = x - c2
            e1, e2 = math.exp(r1 * dt), math.exp(r2 * dt)
            nx = c1 * e1 + c2 * e2
            nv = c1 * r1 * e1 + c2 * r2 * e2
        self.pos = self.target + nx
        self.vel = nv
        return self.pos


# ---------------------------------------------------------------------- модель
class Model:
    """Кадровая модель для стилей (аналог m из studio/CONTRACT.md)."""

    W = 760
    H = 440

    def __init__(self) -> None:
        self.t = 0.0
        self.dt = 1 / 60
        self.state = "listening"
        self.state_t = 0.0
        self.level = 0.0
        self.slow = 0.0
        self.vis = 1.0
        self.dpr = 1.0
        self.show_transcript = True
        self.transcript_text = ""
        self.transcript_final = True
        self.reply_text = ""
        self.reply_shown = 0.0
        self.reply_streaming = False
        self.success_label = ""
        self.success_sub = ""
        self.success_t = 0.0
        self.pending_to = ""
        self.pending_text = ""
        self.pending_remaining = 0.0
        self.pending_total = 1.0
        self.alarm_label = "Таймер"
        self.bg_luma = 0.1
        self.bg_rgb = (20, 20, 24)


# --------------------------------------------------------------------- шрифты
FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", "Arial", "DejaVu Sans"]
FAMILIES_DISPLAY = ["Segoe UI Variable Display", "Segoe UI Variable Text", "Segoe UI", "Inter",
                    "Helvetica Neue", "Arial", "DejaVu Sans"]
_WEIGHTS = {400: QFont.Normal, 500: QFont.Medium, 600: QFont.DemiBold, 700: QFont.Bold}


class TextFont:
    """QFont + кэш ширин строк (QFontMetricsF дорогой, ширины не меняются)."""
    __slots__ = ("qf", "fm", "px", "_w", "ascent")

    def __init__(self, px: float, weight: int = 400, italic: bool = False,
                 spacing: float = 0.0, display: bool = False):
        qf = QFont()
        qf.setFamilies(FAMILIES_DISPLAY if display else FAMILIES)
        qf.setPixelSize(max(1, int(px + 0.5)))
        qf.setWeight(_WEIGHTS.get(weight, QFont.Normal))
        qf.setItalic(italic)
        qf.setStyleStrategy(QFont.PreferAntialias)
        if spacing:
            qf.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        self.qf = qf
        self.fm = QFontMetricsF(qf)
        self.px = px
        self._w: dict[str, float] = {}
        self.ascent = self.fm.ascent()

    def w(self, s: str) -> float:
        v = self._w.get(s)
        if v is None:
            v = self.fm.horizontalAdvance(s)
            if len(self._w) > 4000:
                self._w.clear()
            self._w[s] = v
        return v


_WRAP: dict = {}


def wrap(font: TextFont, text: str, max_w: float, max_lines: int = 99) -> list[str]:
    """Перенос по словам (кириллица), длинное слово рвётся дефисом; хвост — «…»."""
    key = (id(font), round(max_w, 1), max_lines, text)
    hit = _WRAP.get(key)
    if hit is not None:
        return hit
    lines: list[str] = []
    over = False
    cur = ""

    def push(s: str) -> None:
        nonlocal over
        if len(lines) < max_lines:
            lines.append(s)
        else:
            over = True

    for w in re.split(r"\s+", str(text)):
        if not w or over:
            continue
        trial = f"{cur} {w}" if cur else w
        if font.w(trial) <= max_w:
            cur = trial
            continue
        if cur:
            push(cur)
            cur = ""
        while font.w(w) > max_w and len(w) > 2 and not over:
            lo, hi = 1, len(w) - 1
            while lo < hi:
                mid = (lo + hi + 1) >> 1
                if font.w(w[:mid] + "-") <= max_w:
                    lo = mid
                else:
                    hi = mid - 1
            push(w[:lo] + "-")
            w = w[lo:]
        cur = w
    if cur and not over:
        push(cur)
    if over and lines:
        s = lines[-1]
        while len(s) > 1 and font.w(s + "…") > max_w:
            s = re.sub(r"[\s\-]+$", "", s[:-1])
        lines[-1] = s + "…"
    if len(_WRAP) > 300:
        _WRAP.clear()
    _WRAP[key] = lines
    return lines


def draw_text(p: QPainter, font: TextFont, color: QColor, x: float, y: float, s: str) -> None:
    """Строка по базовой линии y."""
    p.setFont(font.qf)
    p.setPen(color)
    p.drawText(QPointF(x, y), s)


def reveal_lines(p: QPainter, font: TextFont, lines, x: float, y: float, lh: float, shown: float,
                 color: QColor, alpha: float = 1.0, fade: int = 6, dy: float = 2.5,
                 align: str = "left", line_alpha=None) -> None:
    """Рисует строки с потоковым проявлением последних ~fade символов (альфа по символу, сдвиг y).
    shown >= длины текста — всё видно. y — базовая линия первой строки."""
    p.setFont(font.qf)
    ga0 = p.opacity()
    left = shown
    n = len(lines)
    pen_c = QColor(color)
    for i in range(n):
        if left <= 0:
            break
        ln = lines[i]
        ln_len = len(ln)
        la = (line_alpha[i] if line_alpha is not None else 1.0) * alpha
        if la <= 0.003:
            left -= ln_len
            continue
        full = min(ln_len, int(math.floor(max(0.0, left - fade))))
        tail = min(ln_len, int(math.ceil(left)))
        w = font.w(ln)
        ox = x - w / 2 if align == "center" else (x - w if align == "right" else x)
        yy = y + i * lh
        p.setOpacity(ga0 * la)
        p.setPen(pen_c)
        if full > 0:
            p.drawText(QPointF(ox, yy), ln if full >= ln_len else ln[:full])
        for j in range(full, tail):
            t = clamp((left - j) / fade, 0.0, 1.0)
            e = t * t * (3 - 2 * t)
            ch = ln[j]
            if ch == " ":
                continue
            w_pre = font.w(ln[:j + 1])
            gx = ox + w_pre - font.w(ch)
            p.setOpacity(ga0 * la * e)
            p.drawText(QPointF(gx, yy + dy * (1 - e)), ch)
        left -= ln_len
    p.setOpacity(ga0)


# ------------------------------------------------------------ тени и ауры (9-slice)
_MASKS: dict[int, tuple] = {}
_TINTS: "OrderedDict[tuple, QImage]" = OrderedDict()
_TINT_MAX = 48


def _mask(sigma: int):
    """Гаусс-размытый прямоугольник (Alpha8) для 9-slice: края E px, центр 2 px (плоский)."""
    hit = _MASKS.get(sigma)
    if hit:
        return hit
    pad = int(math.ceil(2.5 * sigma))
    edge = pad + int(math.ceil(2.0 * sigma))
    side = 2 * edge + 2
    k = 1.0 / (sigma * math.sqrt(2.0))
    prof = [0.5 * (math.erf((i + 0.5 - pad) * k) - math.erf((i + 0.5 - (side - pad)) * k)) for i in range(side)]
    data = bytearray()
    for j in range(side):
        fj = prof[j]
        data.extend(int(255 * fj * fi + 0.5) for fi in prof)
    img = QImage(bytes(data), side, side, side, QImage.Format_Alpha8).copy()
    _MASKS[sigma] = (img, pad, edge, side)
    return _MASKS[sigma]


def _tinted(sigma: int, rgb) -> QImage:
    key = (sigma, int(rgb[0]) >> 2, int(rgb[1]) >> 2, int(rgb[2]) >> 2)
    hit = _TINTS.get(key)
    if hit is not None:
        _TINTS.move_to_end(key)
        return hit
    mask, _pad, _edge, side = _mask(sigma)
    img = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(key[1] << 2 | 2, key[2] << 2 | 2, key[3] << 2 | 2, 255))
    q = QPainter(img)
    q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    q.drawImage(0, 0, mask)
    q.end()
    _TINTS[key] = img
    if len(_TINTS) > _TINT_MAX:
        _TINTS.popitem(last=False)
    return img


def draw_glow(p: QPainter, x: float, y: float, w: float, h: float, blur: float, rgb, alpha: float) -> None:
    """Мягкое свечение/тень вокруг прямоугольника (x,y,w,h): 9 drawImage из кэшированного спрайта.
    blur — как canvas shadowBlur (σ = blur/2). Это замена QGraphicsDropShadowEffect."""
    if alpha <= 0.004 or w <= 0 or h <= 0:
        return
    sigma = max(1, int(round(blur / 2.0)))
    _m, pad, edge, side = _mask(sigma)
    img = _tinted(sigma, rgb)
    tx, ty = x - pad, y - pad
    tw, th = w + 2 * pad, h + 2 * pad
    cw = min(float(edge), tw / 2.0)
    ch = min(float(edge), th / 2.0)
    mw, mh = tw - 2 * cw, th - 2 * ch
    sm = side - 2 * edge
    xs = (tx, tx + cw, tx + cw + mw)
    ys = (ty, ty + ch, ty + ch + mh)
    ws = (cw, mw, cw)
    hs = (ch, mh, ch)
    sxs = (0, edge, side - edge)
    sws = (edge, sm, edge)
    ga = p.opacity()
    p.setOpacity(ga * clamp(alpha, 0.0, 1.0))
    for r in range(3):
        if hs[r] <= 0:
            continue
        for c in range(3):
            if ws[c] <= 0:
                continue
            p.drawImage(QRectF(xs[c], ys[r], ws[c], hs[r]), img, QRectF(sxs[c], sxs[r], sws[c], sws[r]))
    p.setOpacity(ga)


SHADOW_RGB = (10, 10, 20)


def draw_shadow(p: QPainter, x: float, y: float, w: float, h: float, dy: float, blur: float, alpha: float) -> None:
    """Многослойная чистая тень тела (ambient + средняя + контактная), как lib.shadow в студии."""
    draw_glow(p, x, y + dy * 0.9, w, h, blur, SHADOW_RGB, alpha * 0.55)
    draw_glow(p, x, y + dy * 0.45, w, h, max(4.0, blur * 0.38), SHADOW_RGB, alpha * 0.62)
    draw_glow(p, x, y + max(1.0, dy * 0.12), w, h, max(2.0, blur * 0.1), SHADOW_RGB, alpha * 0.5)


# --------------------------------------------------------------------- иконки
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _arc_to_beziers(path: QPainterPath, x1, y1, rx, ry, phi, fa, fs, x2, y2) -> None:
    if rx == 0 or ry == 0:
        path.lineTo(x2, y2)
        return
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0.0, num / den)) * (-1 if fa == fs else 1)
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dth > 0:
        dth -= TAU
    elif fs and dth < 0:
        dth += TAU
    n = max(1, int(math.ceil(abs(dth) / (math.pi / 2) - 1e-9)))
    d = dth / n
    t = 4 / 3 * math.tan(d / 4)
    a = th1
    for _ in range(n):
        ca, sa_ = math.cos(a), math.sin(a)
        cb, sb = math.cos(a + d), math.sin(a + d)
        p1 = (ca - t * sa_, sa_ + t * ca)
        p2 = (cb + t * sb, sb - t * cb)

        def tr(px, py):
            return (cx + cp * rx * px - sp * ry * py, cy + sp * rx * px + cp * ry * py)
        c1, c2, e = tr(*p1), tr(*p2), tr(cb, sb)
        path.cubicTo(c1[0], c1[1], c2[0], c2[1], e[0], e[1])
        a += d


def svg_path(d: str) -> QPainterPath:
    """Мини-парсер SVG path (M L H V C A Z, абсолютные и относительные) -> QPainterPath."""
    path = QPainterPath()
    toks = re.findall(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    i = 0
    cx = cy = sx = sy = 0.0
    cmd = ""

    def num() -> float:
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "zZ":
                path.closeSubpath()
                cx, cy = sx, sy
                continue
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            x, y = num(), num()
            if rel:
                x, y = cx + x, cy + y
            path.moveTo(x, y)
            cx, cy, sx, sy = x, y, x, y
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = num(), num()
            if rel:
                x, y = cx + x, cy + y
            path.lineTo(x, y)
            cx, cy = x, y
        elif c == "H":
            x = num()
            cx = cx + x if rel else x
            path.lineTo(cx, cy)
        elif c == "V":
            y = num()
            cy = cy + y if rel else y
            path.lineTo(cx, cy)
        elif c == "C":
            v = [num() for _ in range(6)]
            if rel:
                v = [v[0] + cx, v[1] + cy, v[2] + cx, v[3] + cy, v[4] + cx, v[5] + cy]
            path.cubicTo(*v)
            cx, cy = v[4], v[5]
        elif c == "A":
            rx, ry, rot, fa, fs, x, y = (num() for _ in range(7))
            if rel:
                x, y = cx + x, cy + y
            _arc_to_beziers(path, cx, cy, rx, ry, math.radians(rot), int(fa), int(fs), x, y)
            cx, cy = x, y
        else:  # неизвестная команда — пропускаем число
            i += 1
    return path


ICON_PATHS = {
    "bell": [svg_path("M6 16.4V11a6 6 0 0 1 12 0v5.4l1.7 2.1H4.3z"), svg_path("M10 21a2.2 2.2 0 0 0 4 0"),
             svg_path("M12 3.2V5")],
    "send": [svg_path("M21.2 3.6L2.9 10.8c-.7.3-.7 1.3.1 1.5l4.5 1.4 1.8 5.5c.2.7 1 .8 1.5.3l2.4-2.3 4.4 3.3"
                      "c.6.4 1.4.1 1.6-.6L22.7 4.9c.2-.9-.7-1.6-1.5-1.3z"), svg_path("M7.6 13.8l9.8-6.2")],
}
_CHECK = ((5.0, 12.6), (9.6, 17.2), (19.0, 7.2))
_CHECK_LEN = 4.6 * math.sqrt(2) + math.hypot(9.4, 10.0)


def draw_icon(p: QPainter, name: str, x: float, y: float, size: float, rgb, line_w: float = 1.8,
              progress: float = 1.0, alpha: float = 1.0) -> None:
    """Иконка на сетке 24x24 (stroke, round caps). 'check' рисуется путём по progress."""
    s = size / 24.0
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    pen = QPen(qcol(rgb, alpha), line_w / s)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if name == "check":
        pr = clamp(progress, 0.0, 1.0)
        if pr > 0:
            want = _CHECK_LEN * pr
            path = QPainterPath(QPointF(*_CHECK[0]))
            l1 = math.hypot(_CHECK[1][0] - _CHECK[0][0], _CHECK[1][1] - _CHECK[0][1])
            if want <= l1:
                f = want / l1
                path.lineTo(_CHECK[0][0] + (_CHECK[1][0] - _CHECK[0][0]) * f,
                            _CHECK[0][1] + (_CHECK[1][1] - _CHECK[0][1]) * f)
            else:
                path.lineTo(*_CHECK[1])
                l2 = math.hypot(_CHECK[2][0] - _CHECK[1][0], _CHECK[2][1] - _CHECK[1][1])
                f = min(1.0, (want - l1) / l2)
                path.lineTo(_CHECK[1][0] + (_CHECK[2][0] - _CHECK[1][0]) * f,
                            _CHECK[1][1] + (_CHECK[2][1] - _CHECK[1][1]) * f)
            p.drawPath(path)
    else:
        for path in ICON_PATHS.get(name, ()):
            p.drawPath(path)
    p.restore()


def polyline_path(xs, ys, n: int) -> QPainterPath:
    path = QPainterPath(QPointF(xs[0], ys[0]))
    for i in range(1, n):
        path.lineTo(xs[i], ys[i])
    return path
