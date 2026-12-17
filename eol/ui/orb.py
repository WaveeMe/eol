"""Анимированный «шар» голоса для оверлея: GLSL-шейдер (QOpenGLWidget) с простым запасным режимом.

Запасной режим (QPainter, без OpenGL) включается сам, если OpenGL недоступен или шейдер
не скомпилировался, либо принудительно: EOL_ORB=simple.
"""
from __future__ import annotations

import logging
import math
import os
import sys
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient

log = logging.getLogger("eol.ui.orb")

# состояние -> (веса x=слушаю, y=думаю, z=Эол говорит, w=таймер; основной цвет; второй цвет)
PALETTE = {
    "idle":      ((0, 0, 0, 0), (.55, .62, .80), (.40, .45, .65)),
    "listening": ((1, 0, 0, 0), (.12, .88, .92), (.22, .46, 1.0)),
    "thinking":  ((0, 1, 0, 0), (.68, .48, 1.0), (1.0, .42, .76)),
    "searching": ((0, 1, 0, 0), (.18, .68, 1.0), (.56, .38, 1.0)),
    "speaking":  ((0, 0, 1, 0), (1.0, .58, .22), (1.0, .30, .46)),
    "alarm":     ((0, 0, 0, 1), (1.0, .35, .35), (1.0, .72, .28)),
}
ORB_STATES = ("listening", "thinking", "searching", "speaking", "alarm")
SIZE = 84


class OrbModel:
    """Плавное перетекание состояний и уровня голоса (как в эскизе)."""

    def __init__(self) -> None:
        self.state = "idle"
        w, c, c2 = PALETTE["idle"]
        self.w, self.c, self.c2 = list(w), list(c), list(c2)
        self.level = 0.0
        self.slow = 0.0
        self.t = 0.0

    def set_state(self, state: str) -> None:
        self.state = state if state in PALETTE else "idle"

    def raw_level(self, level: float) -> float:
        if self.state == "idle":
            return 0.0
        if self.state == "thinking":
            breath = 0.5 + 0.5 * math.sin(self.t * 5.6)
            return 0.15 + 0.85 * (breath ** 1.3)
        if self.state == "searching":
            breath = 0.5 + 0.5 * math.sin(self.t * 7.2)
            return 0.22 + 0.78 * (breath ** 1.2)
        if self.state == "alarm":
            return .85 if math.sin(self.t * 12.57) > 0 else .15
        return max(0.0, min(1.0, level))

    def advance(self, dt: float, level: float) -> None:
        dt = min(max(dt, 0.0), .1)
        self.t += dt
        tw, tc, tc2 = PALETTE[self.state]
        k = 1 - math.exp(-dt * 5)
        for i in range(4):
            self.w[i] += (tw[i] - self.w[i]) * k
        for i in range(3):
            self.c[i] += (tc[i] - self.c[i]) * k
            self.c2[i] += (tc2[i] - self.c2[i]) * k
        raw = self.raw_level(level)
        self.level += (raw - self.level) * (1 - math.exp(-dt * (30 if raw > self.level else 8)))
        self.slow += (self.level - self.slow) * (1 - math.exp(-dt * 1.8))


def _paint_simple(p: QPainter, m: OrbModel, w: int, h: int) -> None:
    """Гладкий прозрачный орб на QPainter (без чёрного квадрата DWM на Windows)."""
    p.setRenderHint(QPainter.Antialiasing, True)
    side = min(w, h)
    half = side * 0.49
    cx, cy = w / 2.0, h / 2.0
    r0 = side * 0.23
    e = max(0.0, min(1.0, m.level))
    col = QColor.fromRgbF(*m.c)
    col2 = QColor.fromRgbF(*m.c2)
    r = r0 * (1.0 + 0.28 * e)

    # 1. Внешнее мягкое свечение (плавный спад к нулю до края виджета — никакой рамки)
    halo_r = min(half, r * (1.75 + 0.35 * e))
    g = QRadialGradient(cx, cy, halo_r)
    c0 = QColor(col)
    c0.setAlphaF(0.42 + 0.36 * e)
    c_mid = QColor(col2)
    c_mid.setAlphaF(0.14 + 0.16 * e)
    c1 = QColor(col2)
    c1.setAlphaF(0.0)
    g.setColorAt(0.0, c0)
    g.setColorAt(0.50, c_mid)
    g.setColorAt(1.0, c1)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), halo_r, halo_r)

    # 2. Пульсирующие волны (две смещённые по фазе для живой пульсации)
    if e > 0.04 or m.state in ("listening", "thinking", "speaking", "alarm"):
        speed = 1.25 if m.state == "thinking" else (2.2 if m.state == "alarm" else 1.55)
        for offset in (0.0, 0.5):
            phase = (m.t * speed + offset) % 1.0
            ripple_r = min(half - 1.5, r * (1.02 + 0.68 * phase))
            fade = (1.0 - phase) ** 1.4
            ripple_a = fade * (0.18 + 0.62 * e)
            if ripple_a > 0.02:
                rc = QColor(col if offset == 0.0 else col2)
                rc.setAlphaF(min(1.0, ripple_a))
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(rc, max(1.1, 1.8 * (1.0 - phase) + 0.6 * e)))
                p.drawEllipse(QPointF(cx, cy), ripple_r, ripple_r)

    # 3. Тело сферы: тёмная основа + вращающиеся плазменные облака внутри круга
    p.save()
    clip = QPainterPath()
    clip.addEllipse(QPointF(cx, cy), r, r)
    p.setClipPath(clip)

    base = QRadialGradient(cx, cy, r * 1.05)
    b0 = QColor(col2).darker(230)
    b0.setAlpha(245)
    b1 = QColor(12, 14, 24, 250)
    base.setColorAt(0.0, b0)
    base.setColorAt(1.0, b1)
    p.setPen(Qt.NoPen)
    p.setBrush(base)
    p.drawEllipse(QPointF(cx, cy), r, r)

    # Три плавно вращающихся световых пятна (насыщенная плазма в цветах состояния)
    rot = 2.6 if m.state == "thinking" else (1.8 if m.state == "speaking" else 1.35)
    bright_col = QColor(col).lighter(145)
    lobes = (
        (m.t * rot,              r * 0.34, r * (0.95 + 0.18 * e), col,        0.95),
        (-m.t * rot * 0.8 + 2.1, r * 0.38, r * (0.92 + 0.15 * e), col2,       0.90),
        (m.t * rot * 1.35 + 4.2, r * 0.22, r * (0.58 + 0.20 * e), bright_col, 0.55 + 0.35 * e),
    )
    for ang, dist, rad, lcol, alpha in lobes:
        lx = cx + math.cos(ang) * dist
        ly = cy + math.sin(ang) * dist
        lg = QRadialGradient(lx, ly, rad)
        lc0 = QColor(lcol)
        lc0.setAlphaF(min(1.0, alpha))
        lc1 = QColor(lcol)
        lc1.setAlphaF(0.0)
        lg.setColorAt(0.0, lc0)
        lg.setColorAt(1.0, lc1)
        p.setBrush(lg)
        p.drawEllipse(QPointF(lx, ly), rad, rad)

    # Тонкий стеклянный блик сверху слева (без «молочного» засвета)
    spec = QRadialGradient(cx - r * 0.34, cy - r * 0.38, r * 0.52)
    spec.setColorAt(0.0, QColor(255, 255, 255, int(65 + 45 * e)))
    spec.setColorAt(0.50, QColor(255, 255, 255, 14))
    spec.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(spec)
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.restore()

    # 4. Тонкий светящийся ободок сферы
    p.setBrush(Qt.NoBrush)
    ring = QColor(col).lighter(120)
    ring.setAlphaF(0.65 + 0.32 * e)
    p.setPen(QPen(ring, max(1.3, 1.5 + 0.6 * e)))
    p.drawEllipse(QPointF(cx, cy), r, r)


try:
    from PySide6.QtWidgets import QWidget
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
    from PySide6.QtOpenGL import (
        QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
        QOpenGLShader, QOpenGLShaderProgram, QOpenGLVertexArrayObject,
    )
    from PySide6.QtGui import (
        QOffscreenSurface, QOpenGLContext, QSurfaceFormat,
        QVector2D, QVector3D, QVector4D,
    )
    _HAVE_GL = True
except Exception:  # pragma: no cover
    from PySide6.QtWidgets import QWidget
    _HAVE_GL = False


class OrbSimple(QWidget):
    """Орб без OpenGL."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.model = OrbModel()
        self.gl_ok = False
        self.setFixedSize(SIZE, SIZE)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def advance(self, dt: float, level: float) -> None:
        self.model.advance(dt, level)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        _paint_simple(p, self.model, self.width(), self.height())


if _HAVE_GL:
    class OrbFBO(QWidget):
        """Орб на GLSL-шейдере через offscreen FBO -> QImage (без чёрного квадрата DWM)."""

        def __init__(self, parent=None) -> None:
            super().__init__(parent)
            self.model = OrbModel()
            self.gl_ok = False
            self._ctx: QOpenGLContext | None = None
            self._surf: QOffscreenSurface | None = None
            self._fbo: QOpenGLFramebufferObject | None = None
            self._prog: QOpenGLShaderProgram | None = None
            self._vao: QOpenGLVertexArrayObject | None = None
            self._u: dict[str, int] = {}
            self._last_img: QImage | None = None
            self.setFixedSize(SIZE, SIZE)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.destroyed.connect(self._cleanup_gl)
            try:
                self._init_gl()
            except Exception as exc:  # иначе полусобранный виджет останется поверх панели
                log.warning("OpenGL-орб не создан: %s", exc)

        def _init_gl(self) -> None:
            fmt = QSurfaceFormat()
            fmt.setVersion(3, 3)
            fmt.setProfile(QSurfaceFormat.CoreProfile)
            fmt.setAlphaBufferSize(8)
            ctx = QOpenGLContext(self)
            ctx.setFormat(fmt)
            if not ctx.create():
                raise RuntimeError("QOpenGLContext.create failed")
            surf = QOffscreenSurface(None, self)
            surf.setFormat(ctx.format())
            surf.create()
            if not surf.isValid():
                raise RuntimeError("QOffscreenSurface invalid")
            if not ctx.makeCurrent(surf):
                raise RuntimeError("makeCurrent failed")
            try:
                from eol.ui.orb_shader import FRAG, VERT
                prog = QOpenGLShaderProgram(self)
                if not (prog.addShaderFromSourceCode(QOpenGLShader.Vertex, VERT)
                        and prog.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAG)
                        and prog.link()):
                    raise RuntimeError(prog.log())
                vao = QOpenGLVertexArrayObject(self)
                vao.create()
                self._ctx = ctx
                self._surf = surf
                self._prog = prog
                self._vao = vao
                self._u = {
                    name: prog.uniformLocation(name)
                    for name in ("uRes", "uTime", "uLevel", "uLevelSlow", "uState", "uCol", "uCol2", "uSeed")
                }
                self.gl_ok = True
            finally:
                ctx.doneCurrent()

        def _cleanup_gl(self, *_args) -> None:
            self.gl_ok = False
            self._u = {}
            ctx, surf = self._ctx, self._surf
            made = False
            if ctx is not None and surf is not None and ctx.isValid() and surf.isValid():
                try:
                    made = ctx.makeCurrent(surf)
                except Exception:
                    made = False
            try:
                if self._fbo is not None:
                    self._fbo = None
                if self._vao is not None:
                    try:
                        self._vao.destroy()
                    except Exception:
                        pass
                    self._vao = None
                if self._prog is not None:
                    try:
                        self._prog.release()
                    except Exception:
                        pass
                    self._prog.deleteLater()
                    self._prog = None
            finally:
                if made and ctx is not None:
                    try:
                        ctx.doneCurrent()
                    except Exception:
                        pass
            self._ctx = None
            self._surf = None

        def advance(self, dt: float, level: float) -> None:
            self.model.advance(dt, level)
            if self.gl_ok:
                self._last_img = self._render_fbo()
            self.update()

        def _render_fbo(self) -> QImage | None:
            ctx, surf, pr, vao = self._ctx, self._surf, self._prog, self._vao
            if not self.gl_ok or ctx is None or surf is None or pr is None or vao is None:
                return None
            ratio = max(1.0, float(self.devicePixelRatioF()))
            w = max(1, int(round(self.width() * ratio)))
            h = max(1, int(round(self.height() * ratio)))
            if not ctx.makeCurrent(surf):
                return None
            try:
                if self._fbo is None or self._fbo.size().width() != w or self._fbo.size().height() != h:
                    fbo_fmt = QOpenGLFramebufferObjectFormat()
                    fbo_fmt.setInternalTextureFormat(0x8058)  # GL_RGBA8: гарантируем альфа-канал
                    self._fbo = QOpenGLFramebufferObject(w, h, fbo_fmt)
                self._fbo.bind()
                try:
                    f = ctx.functions()
                    f.glViewport(0, 0, w, h)
                    f.glDisable(0x0BE2)  # GL_BLEND off: прямая запись RGBA в FBO
                    f.glClearColor(0.0, 0.0, 0.0, 0.0)
                    f.glClear(0x4000)  # GL_COLOR_BUFFER_BIT
                    m, u = self.model, self._u
                    pr.bind()
                    try:
                        uniforms = (
                            ("uRes", QVector2D(w, h)),
                            ("uTime", float(m.t)),
                            ("uLevel", float(m.level)),
                            ("uLevelSlow", float(m.slow)),
                            ("uState", QVector4D(*m.w)),
                            ("uCol", QVector3D(*m.c)),
                            ("uCol2", QVector3D(*m.c2)),
                            ("uSeed", 0.0),
                        )
                        for name, val in uniforms:
                            loc = u.get(name, -1)
                            if loc >= 0:
                                if isinstance(val, float):
                                    f.glUniform1f(loc, val)
                                else:
                                    pr.setUniformValue(loc, val)
                        vao.bind()
                        try:
                            f.glDrawArrays(4, 0, 3)  # GL_TRIANGLES
                        finally:
                            vao.release()
                    finally:
                        pr.release()
                finally:
                    self._fbo.release()
                img = self._fbo.toImage()
                img.setDevicePixelRatio(ratio)
                return img
            finally:
                ctx.doneCurrent()

        def paintEvent(self, _e) -> None:  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            img = self._last_img
            if img is None and self.gl_ok:
                img = self._render_fbo()
                self._last_img = img
            if img is not None and not img.isNull():
                p.drawImage(self.rect(), img)
            else:
                _paint_simple(p, self.model, self.width(), self.height())

    class OrbGL(QOpenGLWidget):
        """Орб на GLSL-шейдере; при любой проблеме с GL рисует запасной вариант."""

        def __init__(self, parent=None) -> None:
            super().__init__(parent)
            fmt = QSurfaceFormat()
            fmt.setVersion(3, 3)
            fmt.setProfile(QSurfaceFormat.CoreProfile)
            fmt.setAlphaBufferSize(8)
            self.setFormat(fmt)
            self.model = OrbModel()
            self.gl_ok = False
            self._prog = None
            self._vao = None
            self._u: dict[str, int] = {}
            self._ctx_connected = False
            self.setFixedSize(SIZE, SIZE)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WA_TranslucentBackground)

        def advance(self, dt: float, level: float) -> None:
            self.model.advance(dt, level)
            self.update()

        def _cleanup_gl(self) -> None:
            self.gl_ok = False
            self._u = {}
            ctx = self.context()
            made_current = False
            if ctx is not None and ctx.isValid():
                try:
                    self.makeCurrent()
                    made_current = True
                except Exception:
                    made_current = False
            try:
                if self._vao is not None:
                    try:
                        self._vao.destroy()
                    except Exception:
                        pass
                    self._vao = None
                if self._prog is not None:
                    try:
                        self._prog.release()
                    except Exception:
                        pass
                    self._prog.deleteLater()
                    self._prog = None
            finally:
                if made_current:
                    try:
                        self.doneCurrent()
                    except Exception:
                        pass

        def initializeGL(self) -> None:  # noqa: N802
            ctx = self.context() or QOpenGLContext.currentContext()
            if ctx is not None and not self._ctx_connected:
                ctx.aboutToBeDestroyed.connect(self._cleanup_gl)
                self._ctx_connected = True
            try:
                from eol.ui.orb_shader import FRAG, VERT
                prog = QOpenGLShaderProgram(self)
                if not (prog.addShaderFromSourceCode(QOpenGLShader.Vertex, VERT)
                        and prog.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAG)
                        and prog.link()):
                    raise RuntimeError(prog.log())
                self._vao = QOpenGLVertexArrayObject(self)
                self._vao.create()
                self._prog = prog
                self._u = {
                    name: prog.uniformLocation(name)
                    for name in ("uRes", "uTime", "uLevel", "uLevelSlow", "uState", "uCol", "uCol2", "uSeed")
                }
                self.gl_ok = True
            except Exception as exc:
                log.warning("шейдер оверлея недоступен, простой режим: %s", exc)
                self._cleanup_gl()

        def paintGL(self) -> None:  # noqa: N802
            ctx = QOpenGLContext.currentContext()
            if ctx is None:
                return
            f = ctx.functions()
            ratio = self.devicePixelRatioF()
            w, h = int(self.width() * ratio), int(self.height() * ratio)
            f.glViewport(0, 0, w, h)
            f.glClearColor(0, 0, 0, 0)
            f.glClear(0x4000)  # GL_COLOR_BUFFER_BIT
            if not self.gl_ok or self._prog is None or self._vao is None:
                return
            m, pr, u = self.model, self._prog, self._u
            pr.bind()
            try:
                uniforms = (
                    ("uRes", QVector2D(w, h)),
                    ("uTime", float(m.t)),
                    ("uLevel", float(m.level)),
                    ("uLevelSlow", float(m.slow)),
                    ("uState", QVector4D(*m.w)),
                    ("uCol", QVector3D(*m.c)),
                    ("uCol2", QVector3D(*m.c2)),
                    ("uSeed", 0.0),
                )
                for name, val in uniforms:
                    loc = u.get(name, -1)
                    if loc >= 0:
                        if isinstance(val, float) and hasattr(f, "glUniform1f"):
                            f.glUniform1f(loc, val)
                        else:
                            pr.setUniformValue(loc, val)
                self._vao.bind()
                try:
                    f.glDrawArrays(4, 0, 3)  # GL_TRIANGLES
                finally:
                    self._vao.release()
            finally:
                pr.release()


def _discard(widget) -> None:
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


def make_orb(parent=None):
    """Создаёт виджет орба: GLSL-шейдер через offscreen FBO (без чёрного квадрата DWM).

    EOL_ORB=simple отключает OpenGL, EOL_ORB=gl использует QOpenGLWidget напрямую.
    """
    platform = os.environ.get("QT_QPA_PLATFORM", "")
    mode = os.environ.get("EOL_ORB", "").lower()
    if _HAVE_GL and mode != "simple" and platform not in ("offscreen", "minimal"):
        try:
            if mode == "gl":
                return OrbGL(parent)
            orb = OrbFBO(parent)
            if orb.gl_ok:
                return orb
            _discard(orb)
        except Exception as exc:  # pragma: no cover
            log.warning("OpenGL-орб не создан: %s", exc)
    return OrbSimple(parent)


class LevelClock:
    """Дельта времени между кадрами."""

    def __init__(self) -> None:
        self._last = time.perf_counter()

    def dt(self) -> float:
        now = time.perf_counter()
        d, self._last = now - self._last, now
        return d

    def reset(self) -> None:
        self._last = time.perf_counter()
