import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication, QDialog

from eol.ui import shortcut_editor as se

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def saved(monkeypatch):
    calls: list = []
    monkeypatch.setattr(se, "save_shortcut", lambda *a, **k: calls.append((a, k)))
    return calls


def wait_record(dlg):
    for _ in range(200):
        _app.processEvents()
        if dlg._worker is None:
            return
        QThread.msleep(20)
    raise AssertionError("поток записи не завершился")


def test_record_alias_and_save(monkeypatch, saved):
    monkeypatch.setattr(se, "record_once", lambda: b"audio")
    monkeypatch.setattr(se, "transcribe", lambda a: "тегешко")
    dlg = se.ShortcutEditor()
    dlg._radios["site"].setChecked(True)
    dlg.target_edit.setText("youtube.com")
    dlg.record_btn.click()
    assert not dlg.record_btn.isEnabled()
    assert dlg.status_label.text() == "Говорите…"
    wait_record(dlg)
    assert dlg.record_btn.isEnabled()
    assert dlg.aliases() == ["тегешко"]
    assert "Распознано: тегешко" in dlg.status_label.text()
    dlg.alias_edit.setText("ютуб")
    dlg.add_btn.click()
    dlg._save()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert saved == [(("site", "https://youtube.com", ["тегешко", "ютуб"]), {})]


def test_mic_error(monkeypatch):
    def boom():
        raise RuntimeError("нет микрофона")
    monkeypatch.setattr(se, "record_once", boom)
    dlg = se.ShortcutEditor()
    dlg.record_btn.click()
    wait_record(dlg)
    assert "нет микрофона" in dlg.error_label.text()
    assert dlg.record_btn.isEnabled() and dlg.alias_list.count() == 0


def test_validation(saved, tmp_path):
    dlg = se.ShortcutEditor()
    dlg.target_edit.setText(str(tmp_path / "nope.exe"))
    dlg.alias_edit.setText("х")
    dlg.add_btn.click()
    dlg._save()
    assert dlg.error_label.text() and not saved
    dlg._radios["folder"].setChecked(True)
    dlg.target_edit.setText(str(tmp_path))
    dlg.alias_list.takeItem(0)
    dlg._save()
    assert "хотя бы одно" in dlg.error_label.text() and not saved
    dlg.alias_edit.setText("проекты")
    dlg.add_btn.click()
    dlg._save()
    assert saved == [(("folder", str(tmp_path), ["проекты"]), {})]


def test_edit_with_id(saved):
    dlg = se.ShortcutEditor({"id": 7, "type": "site", "target": "https://a.ru", "aliases": ["а"]})
    assert dlg.kind() == "site" and dlg.aliases() == ["а"]
    dlg._save()
    assert saved == [(("site", "https://a.ru", ["а"]), {"id": 7})]


def test_edit_fallback_typeerror(monkeypatch):
    log: list = []

    def old_save(type, target, aliases):
        log.append(("save", type))

    monkeypatch.setattr(se, "save_shortcut", old_save)
    monkeypatch.setattr(se, "delete_shortcut", lambda i: log.append(("del", i)))
    dlg = se.ShortcutEditor({"id": 3, "type": "website", "target": "a.ru", "aliases": ["а"]})
    dlg._save()
    assert log == [("del", 3), ("save", "site")]
    assert dlg.result() == QDialog.DialogCode.Accepted


def test_done_detaches_running_worker(monkeypatch):
    import threading
    gate = threading.Event()
    monkeypatch.setattr(se, "record_once", lambda: (gate.wait(2.0), b"audio")[1])
    monkeypatch.setattr(se, "transcribe", lambda a: "тест")
    dlg = se.ShortcutEditor()
    dlg.record_btn.click()
    worker = dlg._worker
    assert worker is not None
    gate.set()
    dlg.reject()
    assert dlg._worker is None
    assert worker.wait(2000)
