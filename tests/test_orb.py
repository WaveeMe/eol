"""Тесты орба оверлея (без OpenGL: offscreen -> простой режим)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np


def test_model_blends_and_levels():
    from eol.ui.orb import OrbModel
    m = OrbModel()
    m.set_state("speaking")
    for _ in range(120):
        m.advance(1 / 60, 0.9)
    assert m.w[2] > .95 and m.c[0] > .9 and m.level > .8
    m.set_state("idle")
    for _ in range(300):
        m.advance(1 / 60, 0.9)
    assert m.level < .05 and sum(m.w) < .05


def test_shader_source_present():
    from eol.ui import orb_shader
    assert "void main" in orb_shader.FRAG and orb_shader.FRAG.startswith("#version 330 core")
    assert "gl_VertexID" in orb_shader.VERT


def test_overlay_orb_follows_state_and_level():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from eol.ui.overlay import Overlay
    ov = Overlay(position_mode="bottom_center", style="classic")  # орб — часть стиля classic
    ov.set_level_sources(listen=lambda: 0.2, speak=lambda: 0.2)
    ov.set_state("listening")
    assert ov._orb.model.state == "listening" and not ov._orb.isHidden() and ov._icon.isHidden()
    assert ov._orb_timer.isActive()
    for _ in range(30):
        ov._orb_tick()
    assert ov._orb.model.level > 0.0
    ov.set_state("idle")
    assert not ov._orb_timer.isActive()
    ov.alarm_ring(); ov.alarm_stop()


def test_tts_output_level():
    from eol.audio import tts
    import time
    assert tts.output_level() == 0.0
    tts._playing = (np.full(16000, .5, dtype="float32"), 16000, time.perf_counter())
    try:
        assert 0.4 < tts.output_level() <= 0.6
    finally:
        tts._playing = None


def test_orb_gl_caches_int_uniform_locations(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from eol.ui import orb

    if not orb._HAVE_GL:
        return

    set_calls = []

    class FakeProg:
        def __init__(self, parent=None):
            pass

        def addShaderFromSourceCode(self, *a):
            return True

        def link(self):
            return True

        def uniformLocation(self, name):
            return {"uRes": 0, "uTime": 1, "uLevel": 2, "uLevelSlow": 3,
                    "uState": 4, "uCol": 5, "uCol2": 6, "uSeed": 7}[name]

        def bind(self):
            pass

        def release(self):
            set_calls.append("released")

        def deleteLater(self):
            pass

        def setUniformValue(self, loc, val):
            assert isinstance(loc, int)
            set_calls.append(loc)

    class FakeVAO:
        def __init__(self, parent=None):
            pass

        def create(self):
            pass

        def bind(self):
            pass

        def release(self):
            pass

        def destroy(self):
            pass

    class FakeFuncs:
        def glViewport(self, *a): pass
        def glClearColor(self, *a): pass
        def glClear(self, *a): pass
        def glDrawArrays(self, *a): pass

    class FakeCtx:
        class _Sig:
            def connect(self, fn): pass

        aboutToBeDestroyed = _Sig()

        def isValid(self):
            return True

        def functions(self):
            return FakeFuncs()

    monkeypatch.setattr(orb, "QOpenGLShaderProgram", FakeProg)
    monkeypatch.setattr(orb, "QOpenGLVertexArrayObject", FakeVAO)
    monkeypatch.setattr(orb.QOpenGLContext, "currentContext", staticmethod(lambda: FakeCtx()))

    g = orb.OrbGL()
    monkeypatch.setattr(g, "context", lambda: FakeCtx())
    g.initializeGL()
    assert g.gl_ok and len(g._u) == 8
    g.paintGL()
    assert set_calls[:8] == [0, 1, 2, 3, 4, 5, 6, 7]
    assert set_calls[-1] == "released"
    g._cleanup_gl()
    assert not g.gl_ok and g._prog is None and g._vao is None


def test_thinking_pulse_oscillates_strongly():
    from eol.ui.orb import OrbModel
    m = OrbModel()
    m.set_state("thinking")
    levels = []
    for _ in range(120):
        m.advance(1 / 60, 0.0)
        levels.append(m.level)
    assert min(levels[20:]) < 0.35
    assert max(levels[20:]) > 0.75


def test_listen_level_shaping():
    from eol.ui.overlay import _shape_listen_level
    assert _shape_listen_level(0.0) == 0.06
    assert _shape_listen_level(0.005) == 0.06
    assert _shape_listen_level(0.08) > 0.65
    assert _shape_listen_level(0.5) == 1.0


def test_searching_pulse_and_palette():
    from eol.ui.orb import ORB_STATES, PALETTE, OrbModel
    assert "searching" in ORB_STATES and "searching" in PALETTE
    m = OrbModel()
    m.set_state("searching")
    levels = []
    for _ in range(120):
        m.advance(1 / 60, 0.0)
        levels.append(m.level)
    assert min(levels[20:]) < 0.35
    assert max(levels[20:]) > 0.80


def test_failed_gl_orb_leaves_no_stray_child(monkeypatch):
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from eol.ui import orb

    if not orb._HAVE_GL:
        return

    def boom(self):
        raise RuntimeError("нет GL")

    monkeypatch.setattr(orb.OrbFBO, "_init_gl", boom)
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")  # только проверка в make_orb
    monkeypatch.delenv("EOL_ORB", raising=False)
    parent = QWidget()
    child = orb.make_orb(parent)
    assert isinstance(child, orb.OrbSimple)
    assert parent.findChildren(QWidget) == [child]
