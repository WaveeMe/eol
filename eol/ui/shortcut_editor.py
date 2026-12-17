"""Диалог добавления/редактирования ярлыка (программа / сайт / папка)."""
from __future__ import annotations

import os
import re

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton,
    QVBoxLayout,
)
from PySide6.QtCore import Qt

from eol.ui._compat import delete_shortcut, record_once, save_shortcut, transcribe

TYPES: dict[str, str] = {"program": "Программа", "site": "Сайт", "folder": "Папка"}
_DETACHED_WORKERS: list[QThread] = []


class RecordWorker(QThread):
    """Записывает фразу и распознаёт её вне GUI-потока."""
    recognized = Signal(str)
    failed = Signal(str)

    def run(self) -> None:
        try:
            # имена берём из модуля, чтобы их можно было подменить в тестах
            text = transcribe(record_once())
        except Exception as exc:  # ошибки микрофона/STT не должны ронять UI
            self.failed.emit(str(exc) or exc.__class__.__name__)
            return
        self.recognized.emit((text or "").strip())


def normalize_target(kind: str, target: str) -> tuple[str, str | None]:
    """Возвращает (цель, ошибка). Для сайта добавляет https://, для остальных проверяет путь."""
    target = target.strip().strip('"')
    if not target:
        return target, "Укажите цель ярлыка."
    if kind in ("site", "website"):
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", target):
            target = "https://" + target
        host = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", target).split("/")[0]
        if "." not in host and host != "localhost":
            return target, "Некорректный адрес сайта."
        return target, None
    if kind == "program" and not os.path.isfile(target):
        return target, "Файл программы не найден."
    if kind == "folder" and not os.path.isdir(target):
        return target, "Папка не найдена."
    return target, None


class ShortcutEditor(QDialog):
    def __init__(self, shortcut: dict | None = None, parent=None) -> None:
        super().__init__(parent)
        self._shortcut = shortcut
        self._worker: RecordWorker | None = None
        self.setWindowTitle("Изменить ярлык" if shortcut else "Добавить ярлык")
        self.setMinimumWidth(460)
        self._build()
        if shortcut:
            self._load(shortcut)

    # ---- интерфейс ----
    def _build(self) -> None:
        root = QVBoxLayout(self)

        row = QHBoxLayout()
        self._group = QButtonGroup(self)
        self._radios: dict[str, QRadioButton] = {}
        for key, title in TYPES.items():
            rb = QRadioButton(title)
            self._radios[key] = rb
            self._group.addButton(rb)
            rb.toggled.connect(self._on_type_changed)
            row.addWidget(rb)
        self._radios["program"].setChecked(True)
        root.addLayout(row)

        trow = QHBoxLayout()
        self.target_edit = QLineEdit()
        self.browse_btn = QPushButton("Обзор…")
        self.browse_btn.clicked.connect(self._browse)
        trow.addWidget(self.target_edit, 1)
        trow.addWidget(self.browse_btn)
        root.addLayout(trow)

        root.addWidget(QLabel("Названия (алиасы):"))
        self.alias_list = QListWidget()
        root.addWidget(self.alias_list)

        arow = QHBoxLayout()
        self.alias_edit = QLineEdit()
        self.alias_edit.setPlaceholderText("Новое название")
        self.alias_edit.returnPressed.connect(self._add_manual)
        self.add_btn = QPushButton("Добавить")
        self.add_btn.clicked.connect(self._add_manual)
        self.delete_btn = QPushButton("Удалить")
        self.delete_btn.clicked.connect(self._delete_alias)
        arow.addWidget(self.alias_edit, 1)
        arow.addWidget(self.add_btn)
        arow.addWidget(self.delete_btn)
        root.addLayout(arow)

        self.record_btn = QPushButton("Записать название")
        self.record_btn.clicked.connect(self._start_record)
        root.addWidget(self.record_btn)
        self.status_label = QLabel("")
        root.addWidget(self.status_label)
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #c0392b;")
        root.addWidget(self.error_label)

        brow = QHBoxLayout()
        brow.addStretch(1)
        self.save_btn = QPushButton("Сохранить")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._save)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        brow.addWidget(self.save_btn)
        brow.addWidget(cancel)
        root.addLayout(brow)
        self._on_type_changed()

    def _load(self, sc: dict) -> None:
        kind = sc.get("type", "program")
        if kind == "website":
            kind = "site"
        rb = self._radios.get(kind)
        if rb:
            rb.setChecked(True)
        self.target_edit.setText(str(sc.get("target", "")))
        for a in sc.get("aliases", []):
            self._append_alias(a)

    # ---- данные ----
    def kind(self) -> str:
        return next(k for k, rb in self._radios.items() if rb.isChecked())

    def aliases(self) -> list[str]:
        items = (self.alias_list.item(i).text().strip() for i in range(self.alias_list.count()))
        return [t for t in items if t]

    def _append_alias(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)  # правка двойным кликом
        self.alias_list.addItem(item)

    def _on_type_changed(self, *_: object) -> None:
        self.browse_btn.setVisible(self.kind() != "site")
        self.target_edit.setPlaceholderText(
            "youtube.com" if self.kind() == "site" else "Путь")

    def _browse(self) -> None:
        if self.kind() == "folder":
            path = QFileDialog.getExistingDirectory(self, "Выберите папку")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Выберите программу", "", "Программы (*.exe *.lnk)")
        if path:
            self.target_edit.setText(os.path.normpath(path))

    # ---- алиасы ----
    def _add_manual(self) -> None:
        text = self.alias_edit.text().strip()
        if text:
            self._append_alias(text)
            self.alias_edit.clear()

    def _delete_alias(self) -> None:
        row = self.alias_list.currentRow()
        if row >= 0:
            self.alias_list.takeItem(row)

    # ---- запись голоса ----
    def _start_record(self) -> None:
        if self._worker is not None:
            return
        self.record_btn.setEnabled(False)
        self.status_label.setText("Говорите…")
        self.error_label.clear()
        self._worker = RecordWorker(self)
        self._worker.recognized.connect(self._on_recognized)
        self._worker.failed.connect(self._on_record_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_recognized(self, text: str) -> None:
        if not text:
            self.status_label.setText("Ничего не распознано, попробуйте ещё раз.")
            return
        self.status_label.setText(f"Распознано: {text}")
        self._append_alias(text)  # ровно как распознано

    def _on_record_failed(self, message: str) -> None:
        self.status_label.setText("")
        self.error_label.setText(f"Ошибка записи: {message}")

    def _on_worker_finished(self) -> None:
        self.record_btn.setEnabled(True)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    # ---- сохранение ----
    def _save(self) -> None:
        kind = self.kind()
        target, err = normalize_target(kind, self.target_edit.text())
        if err is None and not self.aliases():
            err = "Добавьте хотя бы одно название."
        if err:
            self.error_label.setText(err)
            return
        self.target_edit.setText(target)
        aliases = self.aliases()
        try:
            self._store(kind, target, aliases)
        except Exception as exc:
            self.error_label.setText(f"Не удалось сохранить: {exc}")
            return
        self.accept()

    def _store(self, kind: str, target: str, aliases: list[str]) -> None:
        if not self._shortcut:
            save_shortcut(kind, target, aliases)
            return
        sid = self._shortcut.get("id")
        try:
            save_shortcut(kind, target, aliases, id=sid)
        except TypeError:  # старая сигнатура без id: удаляем и создаём заново
            delete_shortcut(sid)
            save_shortcut(kind, target, aliases)

    def done(self, result: int) -> None:
        # никогда не уничтожаем работающий RecordWorker при закрытии диалога
        if self._worker is not None:
            w = self._worker
            self._worker = None
            w.setParent(None)
            for sig, slot in (
                (w.recognized, self._on_recognized),
                (w.failed, self._on_record_failed),
                (w.finished, self._on_worker_finished),
            ):
                try:
                    sig.disconnect(slot)
                except Exception:
                    pass
            w.finished.connect(w.deleteLater)
            if w.isRunning() and not w.wait(5000):
                _DETACHED_WORKERS.append(w)
                w.finished.connect(lambda: _DETACHED_WORKERS.remove(w) if w in _DETACHED_WORKERS else None)
        super().done(result)
