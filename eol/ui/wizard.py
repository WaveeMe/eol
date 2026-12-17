"""Мастер первого запуска «Эола»: 10 шагов, любой можно пропустить.

Системные проверки (ollama, powercfg, Telegram) вынесены в класс Checks:
на не-Windows они возвращают «недоступно» и не падают — в тестах их подменяют.
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from eol.ui._compat import KeyCapture, flat_view, load_config, qt_key_to_hotkey, record_once, save_config, say, transcribe

IS_WINDOWS = sys.platform.startswith("win")
GUID_SLEEP = "SUB_SLEEP"
GUID_WAKE_TIMERS = "BD3B718A-0680-4D9D-8AB2-E1D2B4AC806D"
PHRASE = "К вашим услугам, сэр."


# ---- системные проверки ---------------------------------------------------
class Checks:
    """Все обращения к системе. Возвращают (ok, сообщение), не бросают."""

    @staticmethod
    def _run(cmd: list[str], timeout: int = 20, encoding: str = "utf-8") -> tuple[int, str]:
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                               encoding=encoding, errors="replace")
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        except Exception as e:  # нет файла, таймаут и т.п.
            return -1, str(e)

    @staticmethod
    def audio_devices() -> list[tuple[Any, str]]:
        """Устройства ввода: (индекс, имя). Пусто, если sounddevice нет."""
        try:
            import sounddevice as sd  # type: ignore
            return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                    if d.get("max_input_channels", 0) > 0]
        except Exception:
            return []

    @staticmethod
    def ollama_status(model: str = "qwen3:4b") -> tuple[bool, str]:
        if not shutil.which("ollama"):
            return False, "Ollama не найдена"
        code, out = Checks._run(["ollama", "list"])
        if code != 0:
            return False, "Ollama не отвечает"
        if model in out:
            return True, f"Модель {model} установлена"
        return False, f"Модель {model} не загружена"

    @staticmethod
    def module_status(name: str) -> tuple[bool, str]:
        try:
            importlib.import_module(name)
            return True, "готово"
        except Exception:
            return False, "недоступно"

    @staticmethod
    def telegram_path() -> Optional[str]:
        if not IS_WINDOWS:
            return None
        cands = [os.path.join(os.environ.get("APPDATA", ""), "Telegram Desktop", "Telegram.exe"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Telegram Desktop", "Telegram.exe"),
                 os.path.join(os.environ.get("ProgramFiles", ""), "Telegram Desktop", "Telegram.exe")]
        return next((p for p in cands if os.path.isfile(p)), None)

    @staticmethod
    def wake_timers_enabled() -> Optional[bool]:
        """True/False или None, если проверить нельзя."""
        if not IS_WINDOWS:
            return None
        code, out = Checks._run(["powercfg", "/q", "SCHEME_CURRENT", GUID_SLEEP, GUID_WAKE_TIMERS],
                                encoding="oem" if IS_WINDOWS else "utf-8")  # powercfg пишет в cp866
        if code != 0:
            return None
        low = out.lower()
        for line in low.splitlines():
            if "переменного тока" in line or "ac power" in line:
                return line.strip().endswith(("0x00000001", "0x00000002"))
        return None

    @staticmethod
    def enable_wake_timers() -> tuple[bool, str]:
        if not IS_WINDOWS:
            return False, "Доступно только в Windows"
        code, out = Checks._run(["powercfg", "/setacvalueindex", "SCHEME_CURRENT",
                                 GUID_SLEEP, GUID_WAKE_TIMERS, "1"])
        if code == 0:
            code, out = Checks._run(["powercfg", "/setactive", "SCHEME_CURRENT"])
        if code != 0:
            return False, "Не удалось (нужны права администратора): " + out.strip()[:200]
        return True, "Таймеры пробуждения включены"

    @staticmethod
    def send_to_saved(text: str) -> tuple[bool, str]:
        try:
            mod = importlib.import_module("eol.telegram.desktop_automation")
            mod.send_to_saved(text)
            return True, "Отправлено в Избранное"
        except Exception as e:
            return False, f"Недоступно: {e}"

    @staticmethod
    def enable_autostart() -> tuple[bool, str]:
        try:
            mod = importlib.import_module("eol.tools.system")
            mod.enable_autostart()
            return True, "Автозапуск включён"
        except Exception as e:
            return False, f"Недоступно: {e}"

    @staticmethod
    def overlay_preview(mode: str, overlay: Any = None, style: str | None = None) -> tuple[bool, str]:
        try:
            mod = importlib.import_module("eol.ui.overlay")
            target = overlay
            if target is None:
                from PySide6.QtWidgets import QApplication
                app = QApplication.instance()
                if app is not None:
                    for w in app.topLevelWidgets():
                        if isinstance(w, mod.Overlay):
                            target = w
                            break
            if target is None:
                target = getattr(Checks, "_preview_overlay", None)
                if target is None:
                    target = mod.Overlay(position_mode=mode)
                    Checks._preview_overlay = target
            if style is not None:
                target.preview(mode, style=style)
            else:
                target.preview(mode)
            return True, "Показано"
        except Exception:
            return False, "Предпросмотр пока недоступен"


# ---- фоновые потоки -------------------------------------------------------
class FuncThread(QThread):
    """Выполняет fn() в потоке; результат — сигналом done, ошибка — failed."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QObject] = None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception as e:
            self.failed.emit(str(e))


class PullThread(QThread):
    """`ollama pull` с построчным логом."""
    line = Signal(str)
    finished_ok = Signal(bool)

    def __init__(self, model: str, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._model = model
        self._proc: Optional[subprocess.Popen] = None

    def stop(self) -> None:
        self.requestInterruption()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def run(self) -> None:
        try:
            p = subprocess.Popen(["ollama", "pull", self._model], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace")
            self._proc = p
            assert p.stdout is not None
            for raw in p.stdout:
                if self.isInterruptionRequested():
                    break
                s = raw.strip()
                if s:
                    self.line.emit(s)
            self.finished_ok.emit(p.wait() == 0)
        except Exception as e:
            self.line.emit(f"Ошибка: {e}")
            self.finished_ok.emit(False)
        finally:
            self._proc = None


# ---- страницы -------------------------------------------------------------
class Page(QWidget):
    """Базовая страница: заголовок + пояснение + тело."""
    title = ""
    hint = ""

    def __init__(self, wiz: "Wizard"):
        super().__init__()
        self.wiz = wiz
        self.lay = QVBoxLayout(self)
        t = QLabel(f"<h2>{self.title}</h2>")
        self.lay.addWidget(t)
        if self.hint:
            h = QLabel(self.hint)
            h.setWordWrap(True)
            self.lay.addWidget(h)
        self.build()
        self.lay.addStretch(1)

    def build(self) -> None: ...
    def on_enter(self) -> None: ...
    def collect(self) -> dict[str, Any]:
        return {}

    def _status(self) -> QLabel:
        s = QLabel("")
        s.setWordWrap(True)
        self.lay.addWidget(s)
        return s

    def _button(self, text: str, slot: Callable[[], None]) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(slot)
        self.lay.addWidget(b)
        return b


class WelcomePage(Page):
    title = "Приветствие"
    hint = "Здравствуйте! Я Эол, ваш офлайн-ассистент. Давайте всё настроим."

    def build(self) -> None:
        self._button("Повторить", self.speak)

    def on_enter(self) -> None:
        self.speak()

    def speak(self) -> None:
        self.wiz.run_bg(lambda: say("Здравствуйте! Я Эол. Давайте всё настроим."))


class MicPage(Page):
    title = "Микрофон"
    hint = "Выберите микрофон и скажите что-нибудь."

    def build(self) -> None:
        self.combo = QComboBox()
        self.lay.addWidget(self.combo)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.lay.addWidget(self.level)
        self.btn = self._button("Скажите что-нибудь", self.listen)
        self.result = self._status()
        self.combo.addItem("По умолчанию", None)
        for idx, name in Checks.audio_devices():
            self.combo.addItem(name, idx)
        current = self.wiz.current.get("microphone")
        if current is not None:
            i = self.combo.findData(current)
            if i < 0:
                self.combo.addItem(str(current), current)
                i = self.combo.count() - 1
            self.combo.setCurrentIndex(i)

    def listen(self) -> None:
        self.result.setText("Слушаю…")
        self.level.setValue(0)

        device = self.combo.currentData()

        def job() -> str:
            audio = record_once() if device is None else record_once(device=device)
            return transcribe(audio)

        def ok(text: str) -> None:
            self.level.setValue(100 if text else 5)
            self.result.setText(f"Услышал: {text}" if text else "Ничего не расслышал")

        self.wiz.run_bg(job, ok, lambda e: self.result.setText(f"Ошибка записи: {e}"))

    def collect(self) -> dict[str, Any]:
        return {"microphone": self.combo.currentData()}


class VoicePage(Page):
    title = "Голос"
    hint = "Прослушайте голоса и выберите один."
    VOICES = (("aidar", "Айдар"), ("eugene", "Евгений"))

    def build(self) -> None:
        self.group = QButtonGroup(self)
        self.radios: dict[str, QRadioButton] = {}
        for key, name in self.VOICES:
            row = QHBoxLayout()
            r = QRadioButton(name)
            self.group.addButton(r)
            self.radios[key] = r
            b = QPushButton("Прослушать")
            b.clicked.connect(lambda _=False, k=key: self.preview(k))
            row.addWidget(r)
            row.addWidget(b)
            self.lay.addLayout(row)
        self.radios.get(self.wiz.current.get("voice"), self.radios["aidar"]).setChecked(True)

    def preview(self, key: str) -> None:
        self.wiz.run_bg(lambda: say("Добрый день, сэр. Как вам мой голос?", voice=key))

    def collect(self) -> dict[str, Any]:
        return {"voice": next(k for k, r in self.radios.items() if r.isChecked())}


class HotkeyPage(Page):
    title = "Горячая клавиша"
    hint = "По умолчанию — оба Alt (левый + правый). Нажмите поле или кнопку, чтобы изменить."

    def build(self) -> None:
        self.edit = QLineEdit(str(self.wiz.current.get("hotkey") or "both alt"))
        self.edit.setPlaceholderText("Нажмите клавишу…")
        self.edit.setReadOnly(True)
        self.edit.installEventFilter(self)
        self.lay.addWidget(self.edit)
        row = QHBoxLayout()
        self.both_alt_btn = QPushButton("Оба Alt (левый + правый)")
        self.both_alt_btn.clicked.connect(lambda: self.edit.setText("both alt"))
        self.cap_btn = QPushButton("Задать клавишу…")
        self._capture = KeyCapture(self.edit)
        self._capture.captured.connect(self._on_captured)
        self.cap_btn.clicked.connect(self._start_capture)
        row.addWidget(self.both_alt_btn)
        row.addWidget(self.cap_btn)
        self.lay.addLayout(row)
        self.hold = QRadioButton("Удержание (говорю, пока держу)")
        self.toggle = QRadioButton("Переключение (нажал — нажал)")
        (self.toggle if self.wiz.current.get("hotkey_mode") == "toggle" else self.hold).setChecked(True)
        self.lay.addWidget(self.hold)
        self.lay.addWidget(self.toggle)

    def _start_capture(self) -> None:
        if self._capture.capture():
            self.cap_btn.setEnabled(False)
            self.edit.setText("…нажмите клавишу")

    def _on_captured(self, name: str) -> None:
        self.cap_btn.setEnabled(True)
        self.edit.setText(name or "both alt")

    def eventFilter(self, obj: QObject, ev: Any) -> bool:  # перехват клавиши в поле
        if obj is self.edit and ev.type() == ev.Type.KeyPress:
            name = qt_key_to_hotkey(ev)
            if name:
                self.edit.setText(name)
            return True
        return super().eventFilter(obj, ev)

    def collect(self) -> dict[str, Any]:
        return {"hotkey": self.edit.text() or "both alt",
                "hotkey_mode": "hold" if self.hold.isChecked() else "toggle"}


class OverlayPage(Page):
    title = "Позиция оверлея"
    hint = "Где показывать окошко ассистента."

    def build(self) -> None:
        self.bottom = QRadioButton("Внизу по центру")
        self.cursor = QRadioButton("У курсора")
        (self.cursor if self.wiz.current.get("overlay_position") == "cursor" else self.bottom).setChecked(True)
        for r in (self.bottom, self.cursor):
            r.toggled.connect(self.preview)
            self.lay.addWidget(r)
        from eol.ui.styles import DEFAULT_STYLE, STYLE_LABELS, STYLE_NAMES, normalize_style
        self.lay.addWidget(QLabel("Стиль окна"))
        self.style_combo = QComboBox()
        for k in STYLE_NAMES:
            self.style_combo.addItem(STYLE_LABELS[k], k)
        cur = normalize_style(self.wiz.current.get("overlay_style") or DEFAULT_STYLE)
        self.style_combo.setCurrentIndex(max(0, self.style_combo.findData(cur)))
        self.style_combo.currentIndexChanged.connect(lambda *_: self.preview())
        self.lay.addWidget(self.style_combo)
        self.info = self._status()

    def preview(self) -> None:
        try:
            ok, msg = Checks.overlay_preview(self._mode(), style=self.style_combo.currentData())
        except TypeError:  # старая подмена/реализация без параметра style
            ok, msg = Checks.overlay_preview(self._mode())
        self.info.setText(msg)

    def _mode(self) -> str:
        return "bottom_center" if self.bottom.isChecked() else "cursor"

    def collect(self) -> dict[str, Any]:
        return {"overlay_position": self._mode(), "overlay_style": self.style_combo.currentData()}


class ModelsPage(Page):
    title = "Модели"
    hint = "Нужны Ollama с языковой моделью, распознавание GigaAM и голос Silero."
    MODEL = "qwen3:4b"

    def build(self) -> None:
        self.MODEL = str(self.wiz.current.get("llm_model") or type(self).MODEL)
        self.ollama = self._status()
        self.stt = self._status()
        self.tts = self._status()
        self.pull_btn = self._button(f"Загрузить {self.MODEL}", self.pull)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.lay.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(100)
        self.lay.addWidget(self.log)
        self._pull: Optional[PullThread] = None

    def on_enter(self) -> None:
        self.ollama.setText("Ollama: проверка…")
        self.stt.setText("GigaAM: проверка…")
        self.tts.setText("Silero: проверка…")
        self.wiz.run_bg(lambda: (Checks.ollama_status(self.MODEL),
                                 Checks.module_status("eol.audio.stt"),
                                 Checks.module_status("eol.audio.tts")), self._show)

    def _show(self, res: tuple) -> None:
        for lbl, name, (ok, msg) in zip((self.ollama, self.stt, self.tts),
                                        ("Ollama", "GigaAM", "Silero"), res):
            lbl.setText(f"{name}: {msg}")

    def pull(self) -> None:
        self.pull_btn.setEnabled(False)
        self.progress.setRange(0, 0)  # бегущий индикатор
        self._pull = PullThread(self.MODEL, self)
        self._pull.line.connect(self.log.appendPlainText)
        self._pull.finished_ok.connect(self._pulled)
        self._pull.start()

    def _pulled(self, ok: bool) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(1 if ok else 0)
        self.log.appendPlainText("Ollama: готово" if ok else "Ollama: загрузка не удалась")
        # GigaAM и Silero скачиваются отдельно (один раз, нужен интернет)
        self.log.appendPlainText("Загружаю GigaAM и Silero…")
        self.progress.setRange(0, 0)

        def dl() -> str:
            from eol.audio import stt, tts
            stt.download_models()
            tts.load()
            return "ok"

        def done(_r) -> None:
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            self.pull_btn.setEnabled(True)
            self.log.appendPlainText("GigaAM и Silero загружены")

        def fail(msg: str) -> None:
            self.progress.setRange(0, 1)
            self.pull_btn.setEnabled(True)
            self.log.appendPlainText(f"Не удалось загрузить модели: {msg}")

        self.wiz.run_bg(dl, done, fail)


class TelegramPage(Page):
    title = "Telegram"
    hint = ("Нужен Telegram Desktop с включёнными уведомлениями Windows: "
            "Параметры → Система → Уведомления → Telegram → Вкл.")

    def build(self) -> None:
        self.state = self._status()
        self._button("Отправить себе в Избранное", self.test)

    def on_enter(self) -> None:
        p = Checks.telegram_path()
        self.state.setText(f"Telegram Desktop найден: {p}" if p else "Telegram Desktop не найден")

    def test(self) -> None:
        self.wiz.run_bg(lambda: Checks.send_to_saved("Проверка связи от Эола"),
                        lambda r: self.state.setText(r[1]))


class WakePage(Page):
    title = "Таймеры пробуждения"
    hint = "Чтобы будильник сработал из сна, Windows должна разрешать таймеры пробуждения."

    def build(self) -> None:
        self.state = self._status()
        self._button("Включить", self.enable)

    def on_enter(self) -> None:
        self.state.setText("проверка…")
        self.wiz.run_bg(Checks.wake_timers_enabled, lambda v: self.state.setText(
            "Включены" if v else "Выключены" if v is False else "Не удалось проверить"))

    def enable(self) -> None:
        self.wiz.run_bg(Checks.enable_wake_timers, lambda r: self.state.setText(r[1]))


class AutostartPage(Page):
    title = "Автозапуск"
    hint = "Запускать Эола вместе с Windows."

    def build(self) -> None:
        self.check = QCheckBox("Запускать при входе в систему")
        self.check.setChecked(bool(self.wiz.current.get("autostart", False)))
        self.lay.addWidget(self.check)
        self.state = self._status()

    def collect(self) -> dict[str, Any]:
        if self.check.isChecked():
            ok, msg = Checks.enable_autostart()
            self.state.setText(msg)
        return {"autostart": self.check.isChecked()}


class DonePage(Page):
    title = "Готово"
    hint = PHRASE

    def on_enter(self) -> None:
        self.wiz.run_bg(lambda: say(PHRASE))


PAGES: tuple[type[Page], ...] = (WelcomePage, MicPage, VoicePage, HotkeyPage, OverlayPage,
                                 ModelsPage, TelegramPage, WakePage, AutostartPage, DonePage)


# ---- сам мастер -----------------------------------------------------------
class Wizard(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, overlay: Optional[Any] = None):
        super().__init__(parent)
        # текущие настройки: повторный прогон мастера не должен сбрасывать их на умолчания
        self.current: dict[str, Any] = flat_view(dict(load_config()))
        self.overlay = overlay
        self.setWindowTitle("Эол — первый запуск")
        self.resize(520, 420)
        self._threads: list[FuncThread] = []
        self._skipped: set[int] = set()
        self.stack = QStackedWidget()
        self.pages = [cls(self) for cls in PAGES]
        for p in self.pages:
            self.stack.addWidget(p)
        self.step = QLabel("")
        self.back_btn = QPushButton("Назад")
        self.skip_btn = QPushButton("Пропустить")
        self.next_btn = QPushButton("Далее")
        self.back_btn.clicked.connect(self.back)
        self.skip_btn.clicked.connect(self.skip)
        self.next_btn.clicked.connect(self.next)
        row = QHBoxLayout()
        row.addWidget(self.step)
        row.addStretch(1)
        for b in (self.back_btn, self.skip_btn, self.next_btn):
            row.addWidget(b)
        lay = QVBoxLayout(self)
        lay.addWidget(self.stack)
        lay.addLayout(row)
        self._goto(0)

    # -- фон
    def run_bg(self, fn: Callable[[], Any], ok: Optional[Callable[[Any], None]] = None,
               err: Optional[Callable[[str], None]] = None) -> FuncThread:
        t = FuncThread(fn, self)
        if ok:
            t.done.connect(ok)
        if err:
            t.failed.connect(err)
        t.finished.connect(lambda: self._threads.remove(t) if t in self._threads else None)
        self._threads.append(t)
        t.start()
        return t

    def wait_threads(self, ms: int = 5000) -> None:
        for t in list(self._threads):
            t.wait(ms)
        for p in self.pages:
            pull = getattr(p, "_pull", None)
            if isinstance(pull, QThread) and pull.isRunning():
                if hasattr(pull, "stop"):
                    pull.stop()
                else:
                    pull.requestInterruption()
                pull.wait(ms)

    def reject(self) -> None:
        self.wait_threads()
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.wait_threads()
        super().closeEvent(event)

    # -- навигация
    @property
    def index(self) -> int:
        return self.stack.currentIndex()

    def _goto(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        last = i == len(self.pages) - 1
        self.step.setText(f"Шаг {i + 1} из {len(self.pages)}")
        self.back_btn.setEnabled(i > 0)
        self.skip_btn.setVisible(not last)
        self.next_btn.setText("Завершить" if last else "Далее")
        self.pages[i].on_enter()

    def next(self) -> None:
        if self.index == len(self.pages) - 1:
            self.finish()
            return
        self._skipped.discard(self.index)
        self._goto(self.index + 1)

    def skip(self) -> None:
        self._skipped.add(self.index)
        self._goto(self.index + 1)

    def back(self) -> None:
        if self.index > 0:
            self._goto(self.index - 1)

    # -- финиш
    def finish(self) -> None:
        cfg = dict(load_config())  # не теряем прочие ключи
        for i, p in enumerate(self.pages):
            if i not in self._skipped:
                cfg.update(p.collect())
        cfg["first_run_done"] = True
        save_config(cfg)
        self.wait_threads()
        self.accept()


def run_wizard(parent: Optional[QWidget] = None) -> bool:
    """Показать мастер; True, если пройден до конца."""
    return Wizard(parent).exec() == QDialog.DialogCode.Accepted
