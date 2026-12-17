"""Тесты оверлея и трея (offscreen)."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from eol.ui.overlay import Overlay, format_countdown
from eol.ui.tray import build_ui


_BRIDGE = []


def _br():
    """Мост из build_ui (сигналы эквивалентны событиям шины)."""
    return _BRIDGE[0]


@pytest.fixture(scope="module")
def ui():
    app, tray, overlay = build_ui(None)
    overlay.set_style("classic")  # эти тесты — про прежнюю капсулу (дефолт теперь morph_island)
    _BRIDGE[:] = [tray.bridge]
    overlay.pending_alive = lambda: None
    yield app, tray, overlay


def test_bridge_via_real_bus_payload():
    from eol.ui import _compat
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    br = _compat.BusBridge()
    got = []
    br.state_changed.connect(got.append)
    _compat.bus.emit("state_changed", {"state": "listening"})
    QApplication.processEvents()
    assert got == ["listening"]
    br.cleanup()
    _compat.bus.emit("state_changed", {"state": "thinking"})
    QApplication.processEvents()
    assert got == ["listening"]


def test_countdown_format():
    assert format_countdown(300) == "05:00"
    assert format_countdown(61.2) == "01:02"
    assert format_countdown(-5) == "00:00"


def test_states(ui):
    _, _, ov = ui
    _br().state_changed.emit("listening")
    assert ov.state == "listening" and ov._title.text() == "Слушаю" and ov._icon.text() == "🎙"
    _br().state_changed.emit("thinking")
    assert ov.state == "thinking" and ov._title.text() == "Думаю"
    _br().reply.emit("Привет, сэр")
    assert ov.state == "speaking" and ov._body.text() == "Привет, сэр" and ov._icon.text() == "🔊"
    _br().state_changed.emit("idle")
    assert ov.state == "idle"


def test_alarm(ui):
    _, _, ov = ui
    _br().alarm_ring.emit()
    assert ov.state == "alarm" and "таймер" in ov._title.text()
    _br().state_changed.emit("idle")  # будильник не гасится состоянием
    assert ov.state == "alarm"
    _br().alarm_stop.emit()
    assert ov.state == "idle"


def test_pending_countdown(ui):
    _, _, ov = ui
    _br().pending_send.emit("Мама", "Скоро буду", time.time() + 300)
    assert ov.state == "pending_send"
    assert "Мама" in ov._title.text() and "05:00" in ov._title.text()
    assert ov._body.text() == "Скоро буду" and "Alt" in ov._hint.text()
    ov.pending_deadline = time.time() + 65
    ov._refresh_countdown()
    assert "01:05" in ov._title.text() or "01:04" in ov._title.text()
    ov.pending_deadline = time.time() - 1
    ov._refresh_countdown()
    assert ov.state == "idle"


def test_position_and_flags(ui):
    from PySide6.QtCore import Qt
    _, _, ov = ui
    ov.set_position_mode("cursor")
    assert ov._position_mode == "cursor"
    ov.set_position_mode("bottom_center")
    ov.preview("bottom_center")
    assert ov.state == "speaking"
    assert ov._preview_timer.isActive()
    assert ov.windowFlags() & Qt.WindowStaysOnTopHint
    assert ov.testAttribute(Qt.WA_TransparentForMouseEvents)


def test_config_changed_updates_position_live(ui):
    from eol.ui import _compat
    from PySide6.QtWidgets import QApplication
    _, _, ov = ui
    _compat.bus.emit("config_changed", {"ui": {"overlay_position": "cursor"}})
    QApplication.processEvents()
    assert ov._position_mode == "cursor"
    _compat.bus.emit("config_changed", {"ui": {"overlay_position": "bottom_center"}})
    QApplication.processEvents()
    assert ov._position_mode == "bottom_center"


def test_tray(ui):
    _, tray, _ = ui
    assert not tray.icon().isNull()
    assert [a.text() for a in tray.contextMenu().actions() if a.text()] == [
        "Настройки", "Ярлыки", "Добавить ярлык", "Выход"]


def test_tray_reuses_dialog_and_removes_on_destroyed(ui, monkeypatch):
    import sys
    import types
    from PySide6.QtWidgets import QDialog

    _, tray, _ = ui
    created = []

    class FakeWin(QDialog):
        def __init__(self, **kwargs):
            super().__init__()
            created.append(self)

    mod = types.ModuleType("eol.ui.fake_dlg")
    mod.FakeWin = FakeWin
    monkeypatch.setitem(sys.modules, "eol.ui.fake_dlg", mod)

    tray._open("eol.ui.fake_dlg", "FakeWin")
    tray._open("eol.ui.fake_dlg", "FakeWin")
    assert len(created) == 1
    assert created[0] in tray._windows
    created[0].deleteLater()
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()
    assert created[0] not in tray._windows


def test_quit_calls_shutdown(ui):
    _, tray, _ = ui
    called = []

    class Core:
        def shutdown(self):
            called.append(1)

    tray.app_core = Core()
    tray.quit_app()
    assert called == [1]


def test_overlay_horizontal_hud_proportions(ui):
    from PySide6.QtWidgets import QHBoxLayout
    _, _, ov = ui
    assert isinstance(ov.layout(), QHBoxLayout)
    _br().state_changed.emit("listening")
    assert ov.height() <= 108
    assert ov.width() >= 150
    _br().state_changed.emit("idle")


def test_overlay_linger_after_speaking_and_cancel(ui):
    from eol.ui import _compat
    from PySide6.QtWidgets import QApplication
    _, _, ov = ui
    _compat.bus.emit("config_changed", {"ui": {"overlay_linger_s": 5.0}})
    QApplication.processEvents()
    assert ov._linger_s == 5.0

    _br().reply.emit("Готово.")
    assert ov.isVisible() and ov.state == "speaking"
    _br().state_changed.emit("idle")
    assert ov.state == "idle"
    assert ov._linger_timer.isActive()
    assert ov.isVisible()

    # Новая активация отменяет linger
    _br().state_changed.emit("listening")
    assert not ov._linger_timer.isActive()

    # Истечение linger скрывает окно
    _br().reply.emit("Сделано.")
    _br().state_changed.emit("idle")
    _br().state_changed.emit("idle")  # повторный idle от ядра не сбрасывает linger
    assert ov._linger_timer.isActive()
    assert ov._body.text() == "Сделано."
    ov._on_linger_done()
    assert not ov._linger_timer.isActive()
    assert ov.reply_text == ""


def test_searching_state(ui):
    _, _, ov = ui
    _br().state_changed.emit("searching")
    assert ov.state == "searching"
    assert ov._title.text() == "Ищу в интернете"
    assert not ov._orb.isHidden()
    _br().state_changed.emit("idle")


# ---- регрессии ----------------------------------------------------------
@pytest.fixture
def ov():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    w = Overlay(position_mode="bottom_center", style="classic")
    w.pending_alive = lambda: None  # модуль Telegram «не загружен»
    w._linger_s = 5.0
    yield w
    w.hide()
    w.deleteLater()


def _finish_fade(w):
    w._anim.setCurrentTime(w._anim.duration())


def test_pending_returns_after_speech(ov):
    ov.show_pending("Мама", "Скоро буду", time.time() + 300)
    ov.show_reply("Отправить?")
    ov.set_state("speaking")
    ov.set_state("idle")  # TTS договорил
    ov.set_state("pending_send")  # main._after_speech
    assert ov.state == "pending_send" and ov._tick.isActive()
    ov.set_state("idle")  # отмена / отправка
    assert ov.state == "idle" and ov.pending_deadline == 0.0


def test_pending_alive_probe(ov):
    alive = [True]
    ov.pending_alive = lambda: alive[0]
    ov.show_pending("Мама", "Скоро буду", time.time() + 300)
    ov.set_state("idle")  # запоздавший idle от TTS
    assert ov.state == "pending_send"
    ov.show_reply("Напоминаю")
    ov.set_state("idle")
    assert ov.state == "pending_send"
    ov.set_state("speaking")
    alive[0] = False  # отправили коротким нажатием во время речи
    ov.set_state("idle")
    ov.set_state("pending_send")
    assert ov.state != "pending_send" and ov.pending_deadline == 0.0


def test_pending_without_contact(ov):
    ov.show_pending("None", "текст", time.time() + 300)
    assert "None" not in ov._title.text()


def test_alarm_survives_tts_and_states(ov):
    ov.alarm_ring()
    for state in ("speaking", "idle", "thinking", "pending_send"):
        ov.set_state(state)
        assert ov.state == "alarm"
    ov.show_reply("x")
    assert ov.state == "alarm"
    ov.alarm_stop()
    assert ov.state == "idle"


def test_tts_only_utterance_does_not_show_old_reply(ov):
    ov.show_reply("Старый ответ")
    ov.set_state("speaking")
    ov.set_state("idle")
    ov.set_state("speaking")
    assert ov.reply_text == "" and ov._body.isHidden()
    ov.set_state("idle")  # без текста linger не нужен
    assert not ov._linger_timer.isActive()


def test_gap_between_sentences_keeps_text(ov):
    ov.show_reply("Первое.")
    ov.set_state("speaking")
    ov.show_reply("Первое. Второе.")
    ov.set_state("idle")
    ov.set_state("speaking")
    assert ov._body.text() == "Первое. Второе."


def test_long_reply_shows_tail_and_wraps_long_words(ov):
    ov.show_reply("Начало. " + "слово " * 400 + "КОНЕЦ.")
    assert ov._body.text().startswith("…") and ov._body.text().endswith("КОНЕЦ.")
    assert ov._body.heightForWidth(ov._body.width()) <= 160 and ov.height() < 220
    ov.show_reply("https://example.com/" + "a" * 120)
    assert "\u200b" in ov._body.text() and ov.width() <= 460
    ov.show_pending("Мама", "НАЧАЛО " + "слово " * 400, time.time() + 300)
    assert ov._body.text().startswith("НАЧАЛО") and ov._body.text().endswith("…")


def test_multiline_width_uses_longest_line(ov):
    ov.show_reply("да\n\n" * 5)
    assert ov.width() < 220


def test_fade_in_finishing_during_linger_does_not_hide(ov):
    ov.show_reply("Готово")
    ov.set_state("idle")
    _finish_fade(ov)
    assert ov.isVisible() and ov._linger_timer.isActive()
    for _ in range(100):
        ov._orb.model.advance(0.05, 0.0)
    ov._orb_tick()
    assert not ov._orb_timer.isActive()


def test_fade_out_keeps_content_then_hides(ov):
    ov.set_state("listening")
    _finish_fade(ov)
    size = ov.size()
    ov.set_state("idle")
    assert ov.size() == size and ov._title.text() == "Слушаю"
    ov.set_state("thinking")  # показ во время затухания
    _finish_fade(ov)
    assert ov.isVisible()
    ov.set_state("idle")
    _finish_fade(ov)
    assert not ov.isVisible() and not ov._orb_timer.isActive() and not ov._tick.isActive()


def test_position_anchored_to_appearance_screen(ov, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor, QGuiApplication
    geo = QGuiApplication.primaryScreen().availableGeometry()
    cursor = [QPoint(geo.x() + 100, geo.y() + 100)]
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda *a: cursor[0]))
    ov.set_position_mode("cursor")
    ov.set_state("thinking")
    first = ov.pos()
    cursor[0] = QPoint(geo.x() + 300, geo.y() + 300)
    ov.show_reply("текст")
    assert ov.pos() == first
    cursor[0] = QPoint(geo.x() + geo.width() - 1, geo.y() + geo.height() - 1)
    ov.set_state("listening")
    assert ov.x() + ov.width() == geo.x() + geo.width()
    assert ov.y() + ov.height() == geo.y() + geo.height()


def test_preview_restores_mode_and_respects_work(ov):
    ov.preview("cursor")
    ov.set_state("idle")
    assert ov.state == "speaking"
    ov._end_preview()
    assert ov._position_mode == "bottom_center" and ov.state == "idle"
    ov.alarm_ring()
    ov.preview("cursor")
    assert ov.state == "alarm" and ov._position_mode == "bottom_center"


def test_empty_config_payload_rereads_file(ov, monkeypatch):
    from eol.ui import overlay
    monkeypatch.setattr(overlay, "load_config",
                        lambda: {"ui": {"overlay_position": "cursor", "overlay_linger_s": 3}})
    ov._on_config_changed({})
    assert ov._position_mode == "cursor" and ov._linger_s == 3.0


def test_size_restored_after_dpi_rescale(ov):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication
    ov.set_state("listening")
    size = ov.size()
    ov.setMinimumSize(0, 0)
    ov.resize(QSize(int(size.width() / 1.25), int(size.height() / 1.25)))  # как WM_DPICHANGED
    for _ in range(3):
        QApplication.processEvents()
    assert ov.size() == size


def test_wind_thread_timing_and_interrupt(ov):
    from eol.ui import reveal
    ov.set_state("listening")
    assert ov._anim.duration() == reveal.IN_MS == 760 and ov._frame == reveal.CLOSED
    ov._anim.setCurrentTime(300)
    mid = ov._frame
    assert 0 < mid.thread < 1 and mid.text == 0
    ov.set_state("thinking")  # повторный показ не перезапускает нить
    assert ov._anim.currentTime() >= 300
    ov.set_state("idle")  # исчезнуть с середины: без скачка
    assert ov._anim.duration() == reveal.OUT_MS == 540
    ov._anim.setCurrentTime(1)
    assert abs(ov._frame.thread - mid.thread) < 0.02 and abs(ov._frame.fill - mid.fill) < 0.02
    ov._anim.setCurrentTime(200)
    low = ov._frame
    ov.set_state("listening")  # снова показать на середине исчезания
    ov._anim.setCurrentTime(1)
    assert abs(ov._frame.thread - low.thread) < 0.02 and abs(ov._frame.orb - low.orb) < 0.02
    _finish_fade(ov)
    assert ov._frame == reveal.OPEN and ov.isVisible()
    ov.set_state("idle")
    _finish_fade(ov)
    assert not ov.isVisible() and ov._frame == reveal.CLOSED
