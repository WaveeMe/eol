"""Окно настроек «Эола»: вкладки «Общие» и «Ярлыки»."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from eol.ui.styles import DEFAULT_STYLE, STYLE_LABELS, STYLE_NAMES, normalize_style
from eol.ui._compat import (
    KeyCapture, delete_shortcut, flat_view, list_shortcuts, load_config,
    qt_key_to_hotkey, save_config, say,
)

_MODES = [("hold", "Удержание"), ("toggle", "Переключение")]
_POSITIONS = [("bottom_center", "Внизу по центру"), ("cursor", "У курсора")]
_STYLES = [(k, STYLE_LABELS[k]) for k in STYLE_NAMES]  # Morph Island / Cinema Edge / Классика
_VOICES = ["aidar", "eugene"]
_TYPE_NAMES = {
    "program": "Программа", "site": "Сайт", "folder": "Папка",
    "app": "Приложение", "url": "Ссылка", "website": "Сайт", "file": "Файл",
}


class HotkeyEdit(QLineEdit):
    """Поле перехвата: нажатая комбинация записывается в виде «ctrl+shift+f».

    Правый Alt (AltGr) и одиночные модификаторы тоже допустимы.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setPlaceholderText("Нажмите сочетание клавиш…")

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        name = qt_key_to_hotkey(e)
        if name:
            self.setText(name)


def _input_devices() -> list[tuple[int, str]]:
    """Устройства ввода: (индекс, имя) через sounddevice (пусто, если недоступен)."""
    try:
        import sounddevice as sd  # type: ignore
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                if d.get("max_input_channels", 0) > 0]
    except Exception:
        return []


def _set_combo_by_data(combo: QComboBox, value: Any) -> None:
    i = combo.findData(value)
    combo.setCurrentIndex(i if i >= 0 else 0)


class SettingsWindow(QDialog):
    def __init__(self, tab: str = "general", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Эол — настройки")
        self.setMinimumSize(560, 460)
        self._cfg: dict[str, Any] = flat_view(dict(load_config()))

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_general(), "Общие")
        self.tabs.addTab(self._build_shortcuts(), "Ярлыки")
        self.tabs.setCurrentIndex(1 if tab == "shortcuts" else 0)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Сохранить")
        buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(self.tabs)
        lay.addWidget(buttons)
        self.refresh_shortcuts()

    # ---- вкладка «Общие» --------------------------------------------------
    def _build_general(self) -> QWidget:
        cfg = self._cfg
        w = QWidget()
        form = QFormLayout(w)

        self.hotkey_edit = HotkeyEdit()
        self.hotkey_edit.setText(str(cfg.get("hotkey", "both alt")))
        self.hotkey_edit.setToolTip("Нажмите сочетание клавиш, «Задать…» или «Оба Alt» (левый + правый)")
        self.mode_combo = QComboBox()
        for k, label in _MODES:
            self.mode_combo.addItem(label, k)
        _set_combo_by_data(self.mode_combo, cfg.get("hotkey_mode", "hold"))
        row = QHBoxLayout()
        self.both_alt_btn = QPushButton("Оба Alt")
        self.both_alt_btn.setToolTip("Выбрать оба Alt (левый + правый одновременно)")
        self.both_alt_btn.clicked.connect(lambda: self.hotkey_edit.setText("both alt"))
        self.capture_btn = QPushButton("Задать…")
        self.capture_btn.setToolTip("Нажмите кнопку, затем нужную клавишу или сочетание (до 10 с)")
        self._capture = KeyCapture(self)
        self._capture.captured.connect(self._on_captured)
        self.capture_btn.clicked.connect(self.start_capture)
        row.addWidget(self.hotkey_edit, 1)
        row.addWidget(self.both_alt_btn)
        row.addWidget(self.capture_btn)
        row.addWidget(self.mode_combo)
        form.addRow("Горячая клавиша", row)

        self.position_combo = QComboBox()
        for k, label in _POSITIONS:
            self.position_combo.addItem(label, k)
        _set_combo_by_data(self.position_combo, cfg.get("overlay_position", "bottom_center"))
        form.addRow("Позиция оверлея", self.position_combo)

        self.style_combo = QComboBox()
        for k, label in _STYLES:
            self.style_combo.addItem(label, k)
        style_val = cfg.get("overlay_style")
        if style_val is None and isinstance(cfg.get("ui"), dict):
            style_val = cfg["ui"].get("overlay_style")
        _set_combo_by_data(self.style_combo, normalize_style(style_val or DEFAULT_STYLE))
        self.style_preview_btn = QPushButton("Предпросмотр")
        self.style_preview_btn.setToolTip("Показать окно выбранного стиля на несколько секунд")
        self.style_preview_btn.clicked.connect(self.preview_style)
        srow = QHBoxLayout()
        srow.addWidget(self.style_combo, 1)
        srow.addWidget(self.style_preview_btn)
        form.addRow("Стиль окна", srow)

        self.transcript_check = QCheckBox("Показывать мой вопрос в окне")
        show_tr = cfg.get("overlay_show_transcript")
        if show_tr is None and isinstance(cfg.get("ui"), dict):
            show_tr = cfg["ui"].get("overlay_show_transcript")
        self.transcript_check.setChecked(True if show_tr is None else bool(show_tr))
        form.addRow(self.transcript_check)

        self.linger_spin = QSpinBox()
        self.linger_spin.setRange(0, 60)
        self.linger_spin.setSuffix(" сек")
        linger_val = cfg.get("overlay_linger_s")
        if linger_val is None and isinstance(cfg.get("ui"), dict):
            linger_val = cfg["ui"].get("overlay_linger_s")
        self.linger_spin.setValue(max(0, min(60, int(10 if linger_val is None else linger_val))))
        form.addRow("Задержка скрытия окна (сек)", self.linger_spin)

        self.mic_combo = QComboBox()
        self.mic_combo.addItem("По умолчанию", None)
        for idx, name in _input_devices():
            self.mic_combo.addItem(name, idx)
        mic = cfg.get("microphone")
        if mic is None and isinstance(cfg.get("audio"), dict):
            mic = cfg["audio"].get("input_device")
        if mic is not None:
            if self.mic_combo.findData(mic) >= 0:
                _set_combo_by_data(self.mic_combo, mic)
            elif isinstance(mic, str) and self.mic_combo.findText(mic) >= 0:
                self.mic_combo.setCurrentIndex(self.mic_combo.findText(mic))
            else:
                self.mic_combo.addItem(str(mic), mic)  # сохранённое устройство сейчас не подключено
                _set_combo_by_data(self.mic_combo, mic)
        else:
            self.mic_combo.setCurrentIndex(0)
        form.addRow("Микрофон", self.mic_combo)

        self.voice_combo = QComboBox()
        for v in _VOICES:
            self.voice_combo.addItem(v, v)
        _set_combo_by_data(self.voice_combo, cfg.get("voice", "aidar"))
        self.test_btn = QPushButton("Проверить")
        self.test_btn.clicked.connect(self._test_voice)
        vrow = QHBoxLayout()
        vrow.addWidget(self.voice_combo, 1)
        vrow.addWidget(self.test_btn)
        form.addRow("Голос", vrow)

        self.model_edit = QLineEdit(str(cfg.get("llm_model") or "qwen3:4b"))
        form.addRow("Модель LLM", self.model_edit)

        self.unload_spin = QSpinBox()
        self.unload_spin.setRange(1, 1440)
        self.unload_spin.setSuffix(" мин")
        power_cfg = cfg.get("power") if isinstance(cfg.get("power"), dict) else {}
        if "unload_after_s" in power_cfg and power_cfg["unload_after_s"] is not None:
            unload_min = max(1, min(1440, round(float(power_cfg["unload_after_s"]) / 60)))
        else:
            unload_min = int(cfg.get("unload_timeout_min", 10) or 10)
        self.unload_spin.setValue(unload_min)
        form.addRow("Выгружать модель через", self.unload_spin)

        self.name_edit = QLineEdit(str(cfg.get("user_name") or "сэр"))
        form.addRow("Обращение", self.name_edit)

        self.autostart_check = QCheckBox("Запускать вместе с Windows")
        self.autostart_check.setChecked(bool(cfg.get("autostart", False)))
        form.addRow(self.autostart_check)

        self.console_check = QCheckBox("Показывать консоль (логи)")
        show_con = cfg.get("show_console")
        if show_con is None and isinstance(cfg.get("debug"), dict):
            show_con = cfg["debug"].get("show_console")
        self.console_check.setChecked(bool(show_con))
        form.addRow(self.console_check)

        self.wizard_btn = QPushButton("Запустить мастер настройки заново")
        self.wizard_btn.clicked.connect(self._run_wizard)
        form.addRow(self.wizard_btn)
        return w

    def start_capture(self) -> None:
        """Захват через `keyboard`: ловит и правый Alt, и Win-сочетания, недоступные Qt."""
        if self._capture.capture():
            self.capture_btn.setEnabled(False)
            self.hotkey_edit.setPlaceholderText("Нажмите клавишу или сочетание…")
            self.hotkey_edit.clear()

    def _on_captured(self, name: str) -> None:
        self.capture_btn.setEnabled(True)
        self.hotkey_edit.setPlaceholderText("Нажмите сочетание клавиш…")
        if name:
            self.hotkey_edit.setText(name)
        else:
            self.hotkey_edit.setText(str(self._cfg.get("hotkey", "both alt")))

    def preview_style(self) -> None:
        """Предпросмотр выбранного стиля в живом оверлее (ничего не сохраняет)."""
        try:
            from eol.ui.overlay import Overlay
            app = QApplication.instance()
            target = next((w for w in app.topLevelWidgets() if isinstance(w, Overlay)), None)
            if target is None:
                target = getattr(self, "_preview_overlay", None) or Overlay(
                    position_mode=self.position_combo.currentData())
                self._preview_overlay = target
            target.preview(self.position_combo.currentData(), style=self.style_combo.currentData())
        except Exception as exc:
            QMessageBox.warning(self, "Эол", f"Предпросмотр недоступен: {exc}")

    def _test_voice(self) -> None:
        try:
            say("К вашим услугам, сэр.", voice=self.voice_combo.currentData())
        except Exception as exc:
            QMessageBox.warning(self, "Эол", f"Не удалось озвучить: {exc}")

    def _run_wizard(self) -> None:
        try:
            from eol.ui.wizard import Wizard  # type: ignore
            Wizard(parent=self).exec()
        except Exception as exc:
            QMessageBox.warning(self, "Эол", f"Мастер настройки недоступен: {exc}")

    def collect(self) -> dict[str, Any]:
        """Конфиг из полей поверх исходного (незнакомые ключи сохраняются)."""
        cfg = dict(self._cfg)
        mins = self.unload_spin.value()
        power_cfg = dict(cfg.get("power")) if isinstance(cfg.get("power"), dict) else {}
        power_cfg["unload_after_s"] = mins * 60
        cfg.update({
            "hotkey": self.hotkey_edit.text().strip() or "both alt",
            "hotkey_mode": self.mode_combo.currentData(),
            "overlay_position": self.position_combo.currentData(),
            "overlay_style": self.style_combo.currentData(),
            "overlay_show_transcript": self.transcript_check.isChecked(),
            "overlay_linger_s": self.linger_spin.value(),
            "microphone": self.mic_combo.currentData(),
            "voice": self.voice_combo.currentData(),
            "llm_model": self.model_edit.text().strip() or "qwen3:4b",
            "power": power_cfg,
            "unload_timeout_min": mins,
            "user_name": self.name_edit.text().strip() or "сэр",
            "autostart": self.autostart_check.isChecked(),
            "show_console": self.console_check.isChecked(),
        })
        return cfg

    def save(self) -> None:
        save_config(self.collect())
        self.accept()

    # ---- вкладка «Ярлыки» -------------------------------------------------
    def _build_shortcuts(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Тип", "Цель", "Алиасы"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(1, 240)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit_shortcut())
        lay.addWidget(self.table)

        row = QHBoxLayout()
        for text, slot in (("Добавить", self.add_shortcut), ("Изменить", self.edit_shortcut),
                           ("Удалить", self.remove_shortcut)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def refresh_shortcuts(self) -> None:
        self._shortcuts: list[dict] = list(list_shortcuts())
        self.table.setRowCount(len(self._shortcuts))
        for r, s in enumerate(self._shortcuts):
            kind = str(s.get("type", ""))
            cells = (_TYPE_NAMES.get(kind, kind), str(s.get("target", "")),
                     ", ".join(s.get("aliases", [])))
            for c, text in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(text))

    def _selected(self) -> dict | None:
        r = self.table.currentRow()
        return self._shortcuts[r] if 0 <= r < len(self._shortcuts) else None

    def _open_editor(self, shortcut: dict | None) -> None:
        try:
            from eol.ui.shortcut_editor import ShortcutEditor  # type: ignore
            ShortcutEditor(shortcut, self).exec()
        except Exception as exc:
            QMessageBox.warning(self, "Эол", f"Редактор ярлыков недоступен: {exc}")
        self.refresh_shortcuts()

    def add_shortcut(self) -> None:
        self._open_editor(None)

    def edit_shortcut(self) -> None:
        s = self._selected()
        if s is not None:
            self._open_editor(s)

    def remove_shortcut(self) -> None:
        s = self._selected()
        if s is None:
            return
        answer = QMessageBox.question(self, "Эол", f"Удалить ярлык «{s.get('target', '')}»?")
        if answer == QMessageBox.Yes:
            delete_shortcut(s["id"])
            self.refresh_shortcuts()
