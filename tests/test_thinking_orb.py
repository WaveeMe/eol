"""Тесты порта thinking-orbs: геометрия против золотого набора оригинала + виджет (offscreen)."""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from eol.ui import thinking_orb_engine as eng

GOLDEN = json.loads((Path(__file__).parent / "data" / "orbs-golden.json").read_text(encoding="utf-8"))
TOL = GOLDEN["tolerance"]


def test_all_nine_states():
    assert set(eng.STATES) == {c["state"] for c in GOLDEN["cases"]}
    assert len(eng.STATES) == 9


@pytest.mark.parametrize("key", sorted(GOLDEN["resolved"]))
def test_resolved_presets_match(key):
    state, size = key.rsplit("-", 1)
    mode, speed, opts = eng.resolve_preset(state, int(size))
    exp = GOLDEN["resolved"][key]
    assert mode == exp["mode"]
    assert speed == pytest.approx(exp["speed"])
    assert set(opts) == set(exp["opts"])
    for k, v in exp["opts"].items():
        assert opts[k] == pytest.approx(v, abs=1e-9), k


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["key"])
def test_geometry_matches_golden(case):
    mode, _speed, opts = eng.resolve_preset(case["state"], case["size"])
    dots, lines = eng.MODE_FRAMES[mode](case["size"], case["t"], opts)
    assert len(dots) == case["dotCount"]
    assert len(lines) == case["lineCount"]
    flat = [v for d in dots for v in d]
    assert flat == pytest.approx(case["dots"], abs=TOL)
    flat_l = [v for ln in lines for v in ln]
    assert flat_l == pytest.approx(case["lines"], abs=TOL)


def test_js_round_half_up():
    assert eng.js_round(2.5) == 3 and eng.js_round(0.5) == 1 and eng.js_round(1.4) == 1


def test_arbitrary_size_and_extra():
    for st in eng.STATES:
        dots, lines = eng.make_frame(st, 140, 1.23)
        assert dots
    dots, _ = eng.make_frame("shaping", 80, 0.5, extra={"shape": 2})
    assert len(dots) >= 6


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_widget_renders_every_state(qapp):
    from eol.ui.thinking_orb import ThinkingOrb
    for st in eng.STATES:
        w = ThinkingOrb(state=st, size=96)
        img = w.render_image(t=1.0)
        assert img.width() == 96 and any(img.pixelColor(x, y).alpha() > 0
                                         for x in range(0, 96, 4) for y in range(0, 96, 4)), st


def test_widget_state_color_idle_fps(qapp):
    from eol.ui.thinking_orb import ThinkingOrb, EOL_STATE_MAP
    w = ThinkingOrb(size=64)
    w.set_state("listening")
    assert w.state == "listening"
    w.set_eol_state("thinking")
    assert w.state == EOL_STATE_MAP["thinking"]
    w.set_color("#ff8800")
    assert w.render_image(t=0.7).pixelColor(32, 32) is not None
    w.set_idle(True)
    assert w._timer.interval() > 30
    w.set_idle(False)
    assert w._timer.interval() <= 17
    with pytest.raises(ValueError):
        w.set_state("nope")
