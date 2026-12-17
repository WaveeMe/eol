"""Тест мастера первого запуска в offscreen."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from eol.ui import wizard as w

app = QApplication.instance() or QApplication([])


def _patch(monkeypatch):
    saved: list[dict] = []
    said: list[str] = []
    monkeypatch.setattr(w, "load_config", lambda: {"llm_model": "qwen3:4b", "voice": "aidar"})
    monkeypatch.setattr(w, "save_config", lambda c: saved.append(dict(c)))
    monkeypatch.setattr(w, "say", lambda text, voice=None: said.append(text))
    monkeypatch.setattr(w, "record_once", lambda **kw: b"audio")
    monkeypatch.setattr(w, "transcribe", lambda a: "привет")
    monkeypatch.setattr(w.Checks, "audio_devices", staticmethod(lambda: [(3, "Mic")]))
    monkeypatch.setattr(w.Checks, "ollama_status", staticmethod(lambda m="": (True, "ok")))
    monkeypatch.setattr(w.Checks, "wake_timers_enabled", staticmethod(lambda: True))
    monkeypatch.setattr(w.Checks, "telegram_path", staticmethod(lambda: "C:/t.exe"))
    monkeypatch.setattr(w.Checks, "send_to_saved", staticmethod(lambda t: (True, "ok")))
    monkeypatch.setattr(w.Checks, "enable_autostart", staticmethod(lambda: (True, "ok")))
    monkeypatch.setattr(w.Checks, "overlay_preview", staticmethod(lambda m: (True, m)))
    return saved, said


def test_full_pass(monkeypatch):
    saved, said = _patch(monkeypatch)
    wiz = w.Wizard()
    pages = wiz.pages
    assert len(pages) == 10
    wiz.next()                                   # 1 -> 2
    pages[1].combo.setCurrentIndex(1)
    pages[1].listen()
    wiz.wait_threads()
    app.processEvents()
    assert "привет" in pages[1].result.text()
    wiz.next()
    pages[2].radios["eugene"].setChecked(True)
    wiz.next()
    pages[3].toggle.setChecked(True)
    wiz.next()
    pages[4].cursor.setChecked(True)
    for _ in range(5):                           # 5 -> 10
        wiz.next()
    wiz.wait_threads()
    assert wiz.index == 9
    pages[8].check.setChecked(True)
    wiz.next()                                   # финиш
    assert saved and saved[-1]["first_run_done"] is True
    c = saved[-1]
    assert c["voice"] == "eugene" and c["hotkey_mode"] == "toggle"
    assert c["overlay_position"] == "cursor" and c["microphone"] == 3
    assert c["autostart"] is True and c["llm_model"] == "qwen3:4b"
    assert w.PHRASE in said


def test_skip(monkeypatch):
    saved, _ = _patch(monkeypatch)
    wiz = w.Wizard()
    wiz.pages[2].radios["eugene"].setChecked(True)
    for _ in range(9):
        wiz.skip()
    wiz.wait_threads()
    wiz.next()
    c = saved[-1]
    assert c["first_run_done"] is True
    assert c["voice"] == "aidar"      # пропущенный шаг не записан
    assert "hotkey_mode" not in c


def test_checks_safe_on_non_windows():
    assert w.Checks.enable_wake_timers()[0] is False or w.IS_WINDOWS
    assert w.Checks.module_status("eol.nonexistent")[0] is False


def test_hotkey_page_emits_keyboard_names(monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    _patch(monkeypatch)
    wiz = w.Wizard()
    hp = wiz.pages[3]
    hp.eventFilter(hp.edit, QKeyEvent(QEvent.KeyPress, Qt.Key_F9, Qt.NoModifier, ""))
    assert hp.edit.text() == "f9"
    hp.eventFilter(hp.edit, QKeyEvent(QEvent.KeyPress, Qt.Key_F9, Qt.ControlModifier, ""))
    assert hp.edit.text() == "ctrl+f9"
    hp.eventFilter(hp.edit, QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier, " "))
    assert hp.edit.text() == "space"
    wiz.reject()


def test_overlay_preview_uses_instance(monkeypatch):
    import eol.ui.overlay as ov_mod
    seen = []

    class FakeOverlay:
        def __init__(self, position_mode=None):
            pass

        def preview(self, mode):
            seen.append(mode)

    monkeypatch.setattr(ov_mod, "Overlay", FakeOverlay)
    monkeypatch.delattr(w.Checks, "_preview_overlay", raising=False)
    ok, _ = w.Checks.overlay_preview("cursor")
    assert ok and seen == ["cursor"]


def test_wizard_reject_waits_for_pull_thread(monkeypatch):
    from PySide6.QtCore import QThread
    _patch(monkeypatch)
    wiz = w.Wizard()
    stopped = []

    class DummyPull(QThread):
        def stop(self):
            stopped.append(True)

        def run(self):
            pass

    mp = wiz.pages[5]
    mp._pull = DummyPull(mp)
    mp._pull.start()
    wiz.reject()
    assert not mp._pull.isRunning()


def test_hotkey_page_both_alt_default_and_preset(monkeypatch):
    _patch(monkeypatch)
    wiz = w.Wizard()
    hp = wiz.pages[3]
    assert hp.edit.text() == "both alt"
    hp.edit.setText("f9")
    hp.both_alt_btn.click()
    assert hp.edit.text() == "both alt"
    wiz.reject()
