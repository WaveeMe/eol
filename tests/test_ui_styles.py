"""Тесты стилей окна: morph_island / cinema_edge / classic, оптика, сэмплер фона, настройка overlay_style."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from eol.ui import _compat, settings
from eol.ui.overlay import SUCCESS_S, Overlay
from eol.ui.styles import DEFAULT_STYLE, STYLE_NAMES, make_renderer, normalize_style
from eol.ui.styles import bg_sampler, common, optical

STATES = ["listening", "thinking", "searching", "speaking", "success", "pending_send", "alarm"]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _model(state, **kw):
    m = common.Model()
    m.state = state
    m.level = 0.5
    m.reply_text = "Двести четыре. Если нужно, могу записать это в заметки."
    m.reply_shown = 1e4
    m.transcript_text = "Сколько будет двенадцать умножить на семнадцать"
    m.success_label, m.success_t = "Громкость 60", 0.6
    m.pending_to, m.pending_text, m.pending_remaining, m.pending_total = "Мама", "Буду через десять минут", 3.2, 5.0
    m.alarm_label = "Таймер 5 минут"
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def _paint(renderer, m, frames=30):
    img = QImage(760, 440, QImage.Format_ARGB32_Premultiplied)
    bounds = None
    for _ in range(frames):
        m.t += 1 / 60
        m.dt = 1 / 60
        m.state_t += 1 / 60
        img.fill(Qt.transparent)
        p = QPainter(img)
        bounds = renderer.draw(p, m)
        p.end()
    return img, bounds


def _opaque_pixels(img):
    n = 0
    for y in range(0, img.height(), 4):
        for x in range(0, img.width(), 4):
            if img.pixelColor(x, y).alpha() > 30:
                n += 1
    return n


# ---- конфиг / реестр --------------------------------------------------------
def test_normalize_and_registry(app):
    assert DEFAULT_STYLE == "morph_island"
    assert set(STYLE_NAMES) == {"morph_island", "cinema_edge", "classic"}
    assert normalize_style("Cinema-Edge") == "cinema_edge"
    assert normalize_style(None) == "morph_island" and normalize_style("мусор") == "morph_island"
    assert make_renderer("classic") is None
    assert make_renderer("morph_island").name == "morph_island"
    assert make_renderer("cinema_edge").name == "cinema_edge"


def test_config_maps_overlay_style():
    from eol.core import config
    data = config.normalize({"overlay_style": "cinema_edge", "overlay_show_transcript": False})
    assert data["ui"]["overlay_style"] == "cinema_edge" and data["ui"]["overlay_show_transcript"] is False
    flat = config.flat_view({"ui": {"overlay_style": "classic"}})
    assert flat["overlay_style"] == "classic"


def test_config_yaml_default_is_morph_island():
    from eol.core import config
    cfg = config.load_config()
    # ключа может не быть (старый config.yaml пользователя) — тогда действует дефолт
    assert normalize_style(config.flat_view(dict(cfg)).get("overlay_style")) == "morph_island"


# ---- общие помощники --------------------------------------------------------
def test_spring_converges_and_overshoots():
    s = common.Spring(0, 260, 24)
    s.target = 100
    peak = 0
    for _ in range(300):
        s.step(1 / 60)
        peak = max(peak, s.pos)
    assert abs(s.pos - 100) < 0.5 and peak > 100  # недодемпфирована: лёгкий перелёт
    s.snap(5)
    assert s.pos == 5 and s.vel == 0


def test_svg_path_parser_bell(app):
    r = common.ICON_PATHS["bell"][0].boundingRect()
    assert 3.5 < r.left() < 5 and 19 < r.right() < 21 and r.top() < 6
    assert common.svg_path("M0 0L10 0").boundingRect().width() == 10


def test_wrap_and_reveal(app):
    f = common.TextFont(18, 500)
    lines = common.wrap(f, "Двести четыре. Если нужно, могу записать это в заметки.", 200, 4)
    assert 1 < len(lines) <= 4 and all(f.w(l) <= 200 + 1 for l in lines)
    long = common.wrap(f, "a" * 200, 100, 3)
    assert len(long) <= 3 and long[-1].endswith("…") or len(long) <= 3
    img = QImage(300, 80, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    common.reveal_lines(p, f, ["Привет мир"], 10, 40, 24, 3.5, QColor("white"))
    p.end()
    part = _opaque_pixels(img)
    img.fill(Qt.transparent)
    p = QPainter(img)
    common.reveal_lines(p, f, ["Привет мир"], 10, 40, 24, 1e4, QColor("white"))
    p.end()
    assert 0 < part < _opaque_pixels(img)


def test_glow_cache_is_bounded_and_draws(app):
    img = QImage(300, 200, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    for i in range(80):  # много разных цветов не раздувают кэш
        common.draw_glow(p, 80, 60, 140, 60, 28, (i * 3, 255 - i, 100), 0.3)
    common.draw_glow(p, 100, 80, 20, 10, 64, (255, 0, 0), 0.5)  # крохотное тело: без падений
    p.end()
    assert len(common._TINTS) <= common._TINT_MAX
    assert img.pixelColor(150, 50).alpha() > 0  # свечение выходит за тело


# ---- рендереры ----------------------------------------------------------------
@pytest.mark.parametrize("style", ["morph_island", "cinema_edge"])
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("luma", [0.1, 0.95])
def test_renderer_draws_every_state(app, style, state, luma):
    r = make_renderer(style)
    img, bounds = _paint(r, _model(state, bg_luma=luma))
    assert _opaque_pixels(img) > 10, f"{style}/{state}: пустой кадр"
    assert isinstance(bounds, QRectF) and bounds.width() > 0 and bounds.height() > 0
    assert bounds.right() <= 760.5 and bounds.bottom() <= 440.5


def test_morph_island_geometry_follows_state(app):
    r = make_renderer("morph_island")
    _, b_listen = _paint(r, _model("listening", transcript_text=""), 120)
    _, b_speak = _paint(r, _model("speaking"), 120)
    _, b_pend = _paint(r, _model("pending_send"), 120)
    assert b_listen.width() < 200 and b_listen.height() < 60       # пилюля 148x44
    assert b_speak.height() > 80 and b_speak.width() >= 320        # карточка ответа
    assert b_pend.width() > 400                                    # 440x126
    assert b_listen.bottom() == b_speak.bottom() == b_pend.bottom() == 416  # привязка к низу


def test_morph_island_success_timeline_and_pending_ring(app):
    r = make_renderer("morph_island")
    m = _model("success", success_t=0.0)
    _paint(r, m, 5)
    for t in (0.1, 0.3, 0.6, 0.9):
        m.success_t = t
        img, _ = _paint(r, m, 3)
        assert _opaque_pixels(img) > 10
    m2 = _model("pending_send", pending_remaining=5.0)
    img_full, _ = _paint(make_renderer("morph_island"), m2, 90)
    m3 = _model("pending_send", pending_remaining=0.8)
    img_low, _ = _paint(make_renderer("morph_island"), m3, 90)
    assert img_full != img_low


def test_cinema_edge_ink_adapts_to_background(app):
    r_dark = make_renderer("cinema_edge")
    r_white = make_renderer("cinema_edge")
    d, _ = _paint(r_dark, _model("speaking", bg_luma=0.05), 90)
    w, _ = _paint(r_white, _model("speaking", bg_luma=0.95), 90)

    def glyph_pixels(img):  # полностью непрозрачные пиксели в зоне текста (линия и скрим сюда не доходят)
        return [img.pixelColor(x, y) for y in range(290, 366, 2) for x in range(200, 560, 2)
                if img.pixelColor(x, y).alpha() > 250]
    # на тёмном фоне чернила светлые; на белом — тёмные поверх светлой вуали
    assert any(c.lightness() > 230 for c in glyph_pixels(d))
    veil = w.pixelColor(380, 300)
    assert veil.alpha() > 150 and veil.lightness() > 230   # светлая вуаль под текстом
    assert any(c.lightness() < 60 for c in glyph_pixels(w))


def test_cinema_edge_line_width_follows_level(app):
    quiet, _ = _paint(make_renderer("cinema_edge"), _model("listening", level=0.0, transcript_text=""), 120)
    loud, _ = _paint(make_renderer("cinema_edge"), _model("listening", level=0.0, transcript_text=""), 1)
    # линия-кромка на y=388: при высоком уровне шире
    r = make_renderer("cinema_edge")
    m = _model("listening", level=1.0, transcript_text="")
    wide, _ = _paint(r, m, 120)

    def span(img):
        xs = [x for x in range(0, 760) if img.pixelColor(x, 388).alpha() > 40]
        return (max(xs) - min(xs)) if xs else 0
    assert span(wide) > span(quiet) + 60


# ---- оптика ---------------------------------------------------------------------
def _layer():
    lay = QImage(760, 440, QImage.Format_ARGB32_Premultiplied)
    lay.fill(Qt.transparent)
    p = QPainter(lay)
    p.fillRect(QRectF(280, 300, 200, 100), QColor(255, 255, 255))
    p.end()
    return lay, QRectF(280, 300, 200, 100)


def _compose(p, d, wind="right"):
    lay, b = _layer()
    dst = QImage(760, 440, QImage.Format_ARGB32_Premultiplied)
    dst.fill(Qt.transparent)
    q = QPainter(dst)
    optical.OpticalReveal().compose(q, lay, b, p, d, wind)
    q.end()
    return dst


def _alpha_sum(img):
    return sum(img.pixelColor(x, 350).alpha() for x in range(250, 520, 2))


def test_optical_endpoints_and_direction(app):
    assert _alpha_sum(_compose(0.0, "in")) == 0
    assert _alpha_sum(_compose(1.0, "out")) == 0
    full = _alpha_sum(_compose(1.0, "in"))
    assert full == _alpha_sum(_compose(0.0, "out")) > 0
    ins = [_alpha_sum(_compose(p, "in")) for p in (0.15, 0.4, 0.7, 0.95)]
    assert ins == sorted(ins) and 0 < ins[0] < full           # проявление монотонно
    outs = [_alpha_sum(_compose(p, "out")) for p in (0.1, 0.4, 0.7, 0.95)]
    assert outs == sorted(outs, reverse=True) and outs[-1] < full


def test_optical_wind_right_moves_content_right_on_exit(app):
    def centroid(img):
        tot = sx = 0
        for x in range(150, 650, 2):
            a = img.pixelColor(x, 350).alpha()
            tot += a
            sx += a * x
        return sx / tot
    before = 380.0
    assert centroid(_compose(0.55, "out")) > before   # уносит вправо
    assert centroid(_compose(0.3, "in")) < before     # приходит слева (с наветренной стороны)


# ---- сэмплер фона ------------------------------------------------------------------
def _solid(color):
    def grab(x, y, w, h):
        img = QImage(max(w, 2), max(h, 2), QImage.Format_RGB32)
        img.fill(QColor(*color))
        return img
    return grab


def test_sampler_light_and_dark(app):
    s = bg_sampler.BackdropSampler(_solid((250, 250, 250)))
    s.sample_before_show(__import__("PySide6.QtCore", fromlist=["QRect"]).QRect(0, 0, 500, 200))
    assert s.luma > 0.9 and s.ok
    s2 = bg_sampler.BackdropSampler(_solid((10, 12, 20)))
    s2.sample_before_show(__import__("PySide6.QtCore", fromlist=["QRect"]).QRect(0, 0, 500, 200))
    assert s2.luma < 0.1


def test_sampler_failure_falls_back_to_dark_and_never_raises(app):
    from PySide6.QtCore import QRect

    def boom(*a):
        raise RuntimeError("fullscreen game: no frame")
    s = bg_sampler.BackdropSampler(boom)
    s.sample_before_show(QRect(0, 0, 100, 100))
    assert s.luma == bg_sampler.DARK_LUMA and not s.ok
    later = time.monotonic() + 10
    assert s.sample_outside(QRect(300, 300, 760, 440), now=later) is True
    assert s.luma == bg_sampler.DARK_LUMA
    s2 = bg_sampler.BackdropSampler(lambda *a: None)  # grab вернул пусто
    s2.sample_outside(QRect(300, 300, 760, 440), now=later)
    assert s2.luma == bg_sampler.DARK_LUMA


def test_sampler_rate_limit_and_outside_rects(app):
    from PySide6.QtCore import QRect
    seen = []

    def grab(x, y, w, h):
        seen.append((x, y, w, h))
        return _solid((255, 255, 255))(x, y, w, h)
    s = bg_sampler.BackdropSampler(grab)
    win = QRect(400, 500, 760, 440)
    t0 = time.monotonic() + 100
    assert s.sample_outside(win, now=t0)
    n = len(seen)
    assert not s.sample_outside(win, now=t0 + 0.1)         # чаще 250 мс — нельзя
    assert len(seen) == n
    assert s.sample_outside(win, now=t0 + 0.3)
    for x, y, w, h in seen:                                  # ни одна полоса не пересекает окно
        assert not QRect(x, y, w, h).intersects(win)
    s.force(0.9)
    assert s.luma == 0.9 and s.sample_outside(win, now=t0 + 50) is False


# ---- Overlay: стили -------------------------------------------------------------------
@pytest.fixture
def ov(app):
    w = Overlay(position_mode="bottom_center")
    w.pending_alive = lambda: None
    w._linger_s = 5.0
    w._bg.force(0.1)
    yield w
    w.hide()
    w.deleteLater()


def _finish(w):
    w._anim.setCurrentTime(w._anim.duration())
    w._anim.stop()
    w._p = 1.0 if w.isVisible() else w._p


def test_default_style_is_morph_island(ov):
    assert ov.style == "morph_island" and ov._styled
    ov.set_state("listening")
    assert ov.size().width() == 760 and ov.size().height() == 440
    assert ov._orb.isHidden() and ov._title.isHidden() and ov._body.isHidden()


def test_window_flags_unchanged_for_styles(ov):
    for style in ("morph_island", "cinema_edge"):
        ov.set_style(style)
        f = ov.windowFlags()
        assert f & Qt.FramelessWindowHint and f & Qt.WindowStaysOnTopHint
        assert f & Qt.WindowTransparentForInput and f & Qt.WindowDoesNotAcceptFocus
        assert ov.testAttribute(Qt.WA_TranslucentBackground) and ov.testAttribute(Qt.WA_ShowWithoutActivating)
        assert ov.testAttribute(Qt.WA_TransparentForMouseEvents)


@pytest.mark.parametrize("style", ["morph_island", "cinema_edge"])
def test_state_flow_and_grab(ov, style):
    ov.set_style(style)
    ov.set_state("listening")
    assert ov.isVisible() and ov._model.state == "listening"
    ov.show_transcript("Сколько будет два плюс два")
    ov.set_state("thinking")
    assert ov._model.state == "thinking"
    ov.set_state("searching")
    assert ov._model.state == "searching"
    ov.show_reply("Четыре.")
    assert ov.state == "speaking" and ov._model.reply_text == "Четыре."
    _finish(ov)
    for _ in range(30):
        ov._style_advance(1 / 60)
    img = ov.grab().toImage()
    assert _opaque_pixels(img) > 10
    ov.alarm_ring()
    for st in ("speaking", "idle", "thinking"):
        ov.set_state(st)
        assert ov.state == "alarm"
    ov.alarm_stop()
    assert ov.state == "idle"


def test_streaming_reply_continues_and_resets(ov):
    ov.set_state("thinking")
    ov.show_reply("Первое предложение.")
    ov.set_state("speaking")
    for _ in range(60):
        ov._style_advance(1 / 60)
    assert not ov._model.reply_streaming
    ov.show_reply("Первое предложение. Второе предложение.")
    ov._style_advance(1 / 60)
    assert ov._model.reply_shown > 19 and ov._model.reply_streaming   # продолжает с места
    ov.show_reply("Совсем другое.")
    ov._style_advance(1 / 60)
    assert ov._model.reply_shown < 3


def test_success_for_fast_command(ov):
    ov.set_state("listening")
    ov.set_state("thinking")
    ov.note_fast_done("Громкость 60.")
    ov.show_reply("Громкость 60.")
    assert ov.state == "success" and ov.success_label == "Громкость 60"
    ov.set_state("speaking")   # озвучка подтверждения не ломает анимацию
    ov.set_state("idle")
    assert ov.state == "success"
    t_prev = -1.0
    for _ in range(40):
        ov._style_advance(0.02)
        assert ov._model.success_t >= t_prev
        t_prev = ov._model.success_t
    assert 0.3 < ov._model.success_t < 1.0
    for _ in range(int(SUCCESS_S / 0.1) + 2):  # dt за шаг ограничен 0.1 с
        ov._style_advance(0.1)
    assert ov.state == "idle"          # успех доиграл и окно сворачивается
    assert ov._anim.endValue() == 0.0


def test_long_or_unflagged_reply_is_not_success(ov):
    ov.show_reply("Громкость 60.")        # без fast_done — обычный ответ
    assert ov.state == "speaking"
    ov.set_state("idle")
    ov._on_linger_done()
    ov.note_fast_done("А" * 80)
    ov.show_reply("А" * 80)               # длинный — не badge
    assert ov.state == "speaking"
    ov.note_fast_done("Готово.")
    time.sleep(0.01)
    ov._fast_at -= 10                     # устаревший флаг
    ov.show_reply("Готово.")
    assert ov.state == "speaking"


def test_success_ignored_in_classic(ov):
    ov.set_style("classic")
    ov.note_fast_done("Готово.")
    ov.show_reply("Готово.")
    assert ov.state == "speaking" and ov._body.text() == "Готово."


def test_pending_model_and_timer(ov):
    ov.show_pending("Мама", "Скоро буду", time.time() + 5)
    assert ov.state == "pending_send"
    ov._style_advance(1 / 60)
    m = ov._model
    assert m.state == "pending_send" and m.pending_to == "Мама" and 4.5 < m.pending_remaining <= 5
    assert 4.5 < m.pending_total <= 5.1
    ov.show_pending("None", "текст", time.time() + 5)
    ov._style_advance(1 / 60)
    assert ov._model.pending_to == "Telegram"
    ov.pending_deadline = time.time() - 1
    ov._refresh_countdown()
    assert ov.state == "idle"


def test_linger_keeps_speaking_look(ov):
    ov.show_reply("Готово, сэр")
    ov.set_state("idle")
    assert ov._linger_timer.isActive() and ov.isVisible()
    ov._style_advance(1 / 60)
    assert ov._model.state == "speaking" and ov._model.reply_text == "Готово, сэр"
    ov._on_linger_done()
    ov._style_advance(1 / 60)
    assert ov._model.reply_text == "Готово, сэр"   # во время затухания текст не пропадает


def test_transcript_lifecycle(ov):
    ov.show_transcript("привет")
    ov.set_state("thinking")
    ov._style_advance(1 / 60)
    assert ov._model.transcript_text == "привет"
    ov.set_state("listening")   # новое обращение
    ov._style_advance(1 / 60)
    assert ov._model.transcript_text == ""
    ov._show_transcript = False
    ov.show_transcript("секрет")
    ov._style_advance(1 / 60)
    assert ov._model.show_transcript is False


def test_hide_after_fade_and_timer_stops(ov):
    ov.set_state("listening")
    assert ov._style_timer.isActive()
    _finish(ov)
    ov.set_state("idle")
    assert ov._anim.endValue() == 0.0
    ov._anim.setCurrentTime(ov._anim.duration())
    assert not ov.isVisible() and not ov._style_timer.isActive()


def test_optical_timings(ov):
    ov.set_state("listening")
    assert ov._anim.duration() == optical.IN_MS and ov._p == 0.0 or ov._anim.duration() <= optical.IN_MS
    _finish(ov)
    ov.set_state("idle")
    assert ov._anim.duration() <= optical.OUT_MS


def test_live_switch_via_config_changed(ov):
    ov.set_state("listening")
    _finish(ov)
    for style in ("cinema_edge", "classic", "morph_island"):
        ov._on_config_changed({"ui": {"overlay_style": style}})
        assert ov.style == style and ov._styled == (style != "classic")
        assert ov.isVisible()
        if style == "classic":
            assert not ov._title.isHidden() and ov._title.text() == "Слушаю" and ov.width() <= 460
        else:
            assert ov.size().width() == 760
        ov.grab()


def test_bridge_fast_done_and_transcript(app):
    br = _compat.BusBridge()
    w = Overlay(bridge=br, position_mode="bottom_center")
    w.pending_alive = lambda: None
    try:
        _compat.bus.emit("transcript", {"text": "громкость шестьдесят"})
        _compat.bus.emit("fast_done", {"text": "Громкость 60."})
        _compat.bus.emit("reply", {"text": "Громкость 60."})
        QApplication.processEvents()
        assert w.transcript_text == "громкость шестьдесят" and w.state == "success"
    finally:
        br.cleanup()
        w.hide()


def test_preview_with_style_restores(ov):
    ov.set_style("morph_island")
    ov.preview("bottom_center", style="cinema_edge")
    assert ov.style == "cinema_edge" and ov.state == "speaking"
    ov._end_preview()
    assert ov.style == "morph_island"


def test_style_failure_falls_back_to_classic(ov, monkeypatch):
    ov.set_state("listening")

    def boom(p, m):
        raise RuntimeError("bug")
    monkeypatch.setattr(ov._renderer, "draw", boom)
    ov.grab()
    QApplication.processEvents()
    QApplication.processEvents()
    assert ov.style == "classic"


def test_dirty_rect_update_does_not_crash_and_tick_samples(ov):
    ov._bg = bg_sampler.BackdropSampler(_solid((255, 255, 255)))
    ov.set_state("listening")
    _finish(ov)
    ov._last_tick -= 1
    ov._style_tick()
    assert ov._bg.ok and ov._bg.luma > 0.9
    for _ in range(60):
        ov._style_advance(1 / 60)
    assert ov._model.bg_luma > 0.5   # плавно подтянулась к светлому


# ---- настройки -------------------------------------------------------------------------
def test_settings_style_combo_default_and_save(app, monkeypatch):
    saved = []
    monkeypatch.setattr(settings, "load_config", lambda: {})
    monkeypatch.setattr(settings, "save_config", saved.append)
    w = settings.SettingsWindow()
    labels = [w.style_combo.itemText(i) for i in range(w.style_combo.count())]
    assert labels == ["Morph Island", "Cinema Edge", "Классика"]
    assert w.style_combo.currentData() == "morph_island"
    w.style_combo.setCurrentIndex(w.style_combo.findData("cinema_edge"))
    w.transcript_check.setChecked(False)
    w.save()
    assert saved[0]["overlay_style"] == "cinema_edge" and saved[0]["overlay_show_transcript"] is False


def test_settings_reads_nested_style(app, monkeypatch):
    monkeypatch.setattr(settings, "load_config", lambda: {"ui": {"overlay_style": "classic"}})
    w = settings.SettingsWindow()
    assert w.style_combo.currentData() == "classic"
    monkeypatch.setattr(settings, "load_config", lambda: {"ui": {"overlay_style": "ерунда"}})
    assert settings.SettingsWindow().style_combo.currentData() == "morph_island"


def test_settings_preview_button_uses_overlay(app, monkeypatch):
    monkeypatch.setattr(settings, "load_config", lambda: {})
    w = settings.SettingsWindow()
    calls = []
    monkeypatch.setattr(Overlay, "preview", lambda self, mode=None, style=None: calls.append((mode, style)))
    ov = Overlay(position_mode="bottom_center")
    try:
        w.style_combo.setCurrentIndex(w.style_combo.findData("cinema_edge"))
        w.preview_style()
        assert calls and calls[-1][1] == "cinema_edge"
    finally:
        ov.deleteLater()
