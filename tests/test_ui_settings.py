import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from eol.ui import _compat, settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_save_keeps_unknown_keys(app, monkeypatch):
    saved = []
    monkeypatch.setattr(settings, "load_config", lambda: {"hotkey": "f9", "extra": 42, "voice": "eugene"})
    monkeypatch.setattr(settings, "save_config", saved.append)
    w = settings.SettingsWindow()
    assert w.voice_combo.currentData() == "eugene"
    w.unload_spin.setValue(7)
    w.mode_combo.setCurrentIndex(1)
    w.autostart_check.setChecked(True)
    w.save()
    cfg = saved[0]
    assert cfg["extra"] == 42 and cfg["hotkey"] == "f9"
    assert cfg["unload_timeout_min"] == 7 and cfg["hotkey_mode"] == "toggle"
    assert cfg["autostart"] is True and cfg["llm_model"] == "qwen3:4b" and cfg["user_name"] == "сэр"


def test_shortcuts_table_and_delete(app, monkeypatch):
    items = [{"id": 1, "type": "app", "target": "notepad.exe", "aliases": ["блокнот", "заметки"]},
             {"id": 2, "type": "url", "target": "https://x.ru", "aliases": []}]
    deleted = []
    monkeypatch.setattr(settings, "list_shortcuts", lambda: list(items))
    monkeypatch.setattr(settings, "delete_shortcut", lambda id: (deleted.append(id), items.pop(0)))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    w = settings.SettingsWindow(tab="shortcuts")
    assert w.tabs.currentIndex() == 1
    assert w.table.rowCount() == 2
    assert w.table.item(0, 2).text() == "блокнот, заметки"
    w.table.selectRow(0)
    w.remove_shortcut()
    assert deleted == [1] and w.table.rowCount() == 1


def test_editor_opened_and_table_refreshed(app, monkeypatch):
    """Редактор подменён заглушкой (настоящий exec() заблокировал бы тест)."""
    import sys
    import types

    calls = []
    items: list[dict] = []

    class FakeEditor:
        def __init__(self, shortcut=None, parent=None):
            calls.append(shortcut)

        def exec(self):
            items.append({"id": 9, "type": "folder", "target": "C:/x", "aliases": ["икс"]})
            return 1

    mod = types.ModuleType("eol.ui.shortcut_editor")
    mod.ShortcutEditor = FakeEditor
    monkeypatch.setitem(sys.modules, "eol.ui.shortcut_editor", mod)
    monkeypatch.setattr(settings, "list_shortcuts", lambda: list(items))
    w = settings.SettingsWindow(tab="shortcuts")
    w.add_shortcut()
    assert calls == [None] and w.table.rowCount() == 1
    w.table.selectRow(0)
    w.edit_shortcut()
    assert calls[1]["id"] == 9


def test_hotkey_edit_ctrl_letter(app):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    he = settings.HotkeyEdit()
    ev = QKeyEvent(QEvent.KeyPress, Qt.Key_F, Qt.ControlModifier, "\x06")
    he.keyPressEvent(ev)
    assert he.text() == "ctrl+f"


def test_power_unload_and_mic_types(app, monkeypatch):
    saved = []
    monkeypatch.setattr(settings, "_input_devices", lambda: [(3, "USB Mic")])
    monkeypatch.setattr(settings, "load_config", lambda: {
        "power": {"unload_after_s": 300},
        "audio": {"input_device": "USB Mic"},
        "user_name": "капитан",
    })
    monkeypatch.setattr(settings, "save_config", saved.append)
    w = settings.SettingsWindow()
    assert w.unload_spin.value() == 5
    assert w.name_edit.text() == "капитан"
    assert w.mic_combo.currentData() == 3
    w.unload_spin.setValue(12)
    w.save()
    assert saved[0]["power"]["unload_after_s"] == 720
    assert saved[0]["user_name"] == "капитан"


def test_shortcut_type_names_localized():
    assert settings._TYPE_NAMES["program"] == "Программа"
    assert settings._TYPE_NAMES["site"] == "Сайт"
    assert settings._TYPE_NAMES["folder"] == "Папка"


def test_both_alt_default_and_preset(app, monkeypatch):
    monkeypatch.setattr(settings, "load_config", lambda: {})
    w = settings.SettingsWindow()
    assert w.hotkey_edit.text() == "both alt"
    w.hotkey_edit.setText("f9")
    w.both_alt_btn.click()
    assert w.hotkey_edit.text() == "both alt"


def test_linger_and_show_console_settings(app, monkeypatch):
    saved = []
    monkeypatch.setattr(settings, "load_config", lambda: {
        "ui": {"overlay_linger_s": 25},
        "debug": {"show_console": True},
    })
    monkeypatch.setattr(settings, "save_config", saved.append)
    w = settings.SettingsWindow()
    assert w.linger_spin.value() == 25
    assert w.console_check.isChecked() is True
    w.linger_spin.setValue(0)
    w.console_check.setChecked(False)
    w.save()
    assert saved[0]["overlay_linger_s"] == 0
    assert saved[0]["show_console"] is False
