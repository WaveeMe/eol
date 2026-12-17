"""Оверлей Эола: полупрозрачная панель поверх окон, не перехватывает ввод."""
from __future__ import annotations

import logging
import math
import re
import sys
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QImage, QLinearGradient,
    QPainter, QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from eol.ui import reveal
from eol.ui._compat import BusBridge, flat_view, load_config
from eol.ui.orb import ORB_STATES, PALETTE, LevelClock, make_orb
from eol.ui.styles import DEFAULT_STYLE, make_renderer, normalize_style
from eol.ui.styles import optical as _optical
from eol.ui.styles.bg_sampler import BackdropSampler
from eol.ui.styles.common import Model as _StyleModel

log = logging.getLogger("eol.ui.overlay")

ORB_FPS_MS = 16  # ~60 к/с, пока орб на экране
LEVEL_GAIN = 4.0  # базовый множитель (сохранено для совместимости)
_NOISE_GATE = 0.008


def _shape_listen_level(rms: float, t: float | None = None) -> float:
    """Порог шума + нелинейный буст для живой пульсации от речи."""
    gated = max(0.0, float(rms) - _NOISE_GATE)
    if gated <= 0.0:
        if t is not None:
            return 0.14 + 0.12 * math.sin(t * 3.8)
        return 0.06  # лёгкое «живое» дыхание, пока микрофон открыт
    return min(1.0, 0.18 + 0.82 * ((gated * 12.0) ** 0.55))


def _shape_speak_level(rms: float) -> float:
    """Мягкая компрессия уровня TTS для выразительной пульсации."""
    val = max(0.0, float(rms))
    if val <= 0.0:
        return 0.0
    return min(1.0, (val * 5.0) ** 0.75)

HINT_PENDING = "Два Alt — отправить, удержать и сказать «отмена»"
# Состояние -> (значок, подпись по умолчанию)
_STATES = {
    "listening": ("🎙", "Слушаю"),
    "thinking": ("💭", "Думаю"),
    "searching": ("🌐", "Ищу в интернете"),
    "speaking": ("🔊", ""),
    "alarm": ("⏰", "Звонит таймер"),
    "pending_send": ("✉", ""),
}
_MARGIN = 48  # отступ от нижнего края экрана
_MIN_WIDTH = 160
_MAX_WIDTH = 460
_BODY_MAX_H = 160  # выше этого текст обрезается многоточием
_SENTENCE_GAP_S = 3.0  # пауза TTS между предложениями одного ответа
# --- стили morph_island / cinema_edge: окно-слой фиксированного размера, всё рисует QPainter ---
STYLE_W, STYLE_H = 760, 440
SUCCESS_S = 1.7  # длительность анимации success (быстрая команда)
SUCCESS_MAX_CHARS = 36  # подтверждение длиннее — это обычный ответ, не success
_FAST_WINDOW_S = 3.0  # fast_done и reply должны прийти почти одновременно
_REPLY_CPS = 90.0  # скорость потокового проявления ответа, символов/с
_STYLE_STATES = ("listening", "thinking", "searching", "speaking", "success", "pending_send", "alarm")


def format_countdown(seconds: float) -> str:
    """Секунды -> mm:ss (не меньше 00:00)."""
    s = max(0, int(seconds + 0.999))
    return f"{s // 60:02d}:{s % 60:02d}"


def _telegram_pending_alive() -> bool | None:
    """Ждёт ли ещё сообщение отправки; None — модуль Telegram не загружен, неизвестно."""
    pending = getattr(sys.modules.get("eol.telegram.tools"), "pending", None)
    return None if pending is None else pending.current is not None


def _soft_wrap(text: str) -> str:
    """Убирает пустые строки и разрешает перенос внутри длинных слов и ссылок."""
    text = re.sub(r"\s*\n\s*", "\n", text.strip())
    return re.sub(r"\S{25,}", lambda m: "\u200b".join(re.findall(r".{1,16}", m.group(0))), text)


class Overlay(QWidget):
    """Некликабельная панель состояния ассистента."""

    def __init__(self, bridge: BusBridge | None = None, position_mode: str | None = None,
                 style: str | None = None):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)

        self.state = "idle"
        self.reply_text = ""
        self.pending_contact = ""
        self.pending_text = ""
        self.pending_deadline = 0.0
        self._position_mode = "bottom_center"
        self._preview = False
        self._mode_before_preview = "bottom_center"
        self._anchor = None  # положение курсора в момент появления панели
        self._reply_fresh = False  # reply пришёл, а TTS о нём ещё не сообщил
        self._reply_at = 0.0
        self._target_size = None  # размер, посчитанный _fit_size
        self.pending_alive = _telegram_pending_alive
        self.pending_total = 1.0
        self.transcript_text = ""
        self.success_label = ""
        self.success_t0 = 0.0
        self._fast_text = ""
        self._fast_at = 0.0
        self._style_before_preview: str | None = None
        self._success_el: float | None = None
        self._reply_prev = ""
        self._luma_s = 0.1
        self._dir_in = True
        self._last_vis = "listening"

        self._icon = QLabel(alignment=Qt.AlignCenter)
        self._icon.setFont(QFont("Segoe UI Emoji", 20))
        self._icon.setFixedSize(44, 44)
        self._title = QLabel(wordWrap=True)
        self._body = QLabel(wordWrap=True)
        self._hint = QLabel(HINT_PENDING, wordWrap=True)
        for lab, css in (
            (self._title, "color:#f4f6fb;font-family:'Segoe UI',sans-serif;font-size:15px;font-weight:600;background:transparent;"),
            (self._body, "color:#eef1f9;font-family:'Segoe UI',sans-serif;font-size:14.5px;font-weight:500;background:transparent;"),
            (self._hint, "color:#8fa8ff;font-family:'Segoe UI',sans-serif;font-size:11.5px;background:transparent;"),
            (self._icon, "color:white;background:transparent;"),
        ):
            lab.setStyleSheet(css)
            lab.setTextFormat(Qt.PlainText)
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 22, 6)
        lay.setSpacing(10)
        self._orb = make_orb(self)
        self._orb.hide()
        lay.addWidget(self._orb, 0, Qt.AlignVCenter)
        lay.addWidget(self._icon, 0, Qt.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 2, 0, 2)
        text_col.setSpacing(2)
        text_col.setAlignment(Qt.AlignVCenter)
        for w in (self._title, self._body, self._hint):
            text_col.addWidget(w)
        lay.addLayout(text_col, 1)

        self._listen_level = lambda: 0.0
        self._speak_level = lambda: 0.0
        self._clock = LevelClock()
        self._orb_timer = QTimer(self)
        self._orb_timer.setInterval(ORB_FPS_MS)
        self._orb_timer.timeout.connect(self._orb_tick)
        self.setMaximumWidth(460)
        self.setMinimumWidth(164)

        # появление/исчезание «Ветряная нить»: start/end = 0→1 или 1→0, кадр считает reveal
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._on_anim_step)
        self._anim.finished.connect(self._on_fade_done)
        self._frame = reveal.CLOSED
        self._frame_from = reveal.CLOSED
        self._accent = PALETTE["idle"][1]  # цвет последнего активного состояния
        self._effects = []
        for w in (self._orb, self._icon, self._title, self._body, self._hint):
            effect = QGraphicsOpacityEffect(w)
            effect.setEnabled(False)
            w.setGraphicsEffect(effect)
            kind = "orb" if w in (self._orb, self._icon) else "text"
            self._effects.append((effect, kind))

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._refresh_countdown)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(3000)
        self._preview_timer.timeout.connect(self._end_preview)

        self._linger_s = 10.0
        self._linger_timer = QTimer(self)
        self._linger_timer.setSingleShot(True)
        self._linger_timer.timeout.connect(self._on_linger_done)

        mode = position_mode
        try:
            flat_cfg = flat_view(dict(load_config()))
        except Exception:
            flat_cfg = {}
        if mode is None:
            mode = flat_cfg.get("overlay_position", "bottom_center")
        try:
            self._linger_s = max(0.0, float(flat_cfg.get("overlay_linger_s", 10.0)))
        except (TypeError, ValueError):
            self._linger_s = 10.0
        try:
            self._show_transcript = bool(flat_cfg.get("overlay_show_transcript", True))
        except Exception:
            self._show_transcript = True
        self.set_position_mode(mode)

        # стиль окна (morph_island | cinema_edge | classic)
        self.style = normalize_style(style if style is not None else flat_cfg.get("overlay_style", DEFAULT_STYLE))
        self._renderer = make_renderer(self.style)
        self._styled = self._renderer is not None
        self._model = _StyleModel()
        self._optical = _optical.OpticalReveal()
        self._bg = BackdropSampler()
        self._layer: QImage | None = None
        self._p = 0.0  # прогресс показа 0..1 (стили); для classic не используется
        self._bounds = QRectF(0, 0, STYLE_W, STYLE_H)
        self._dirty_prev = QRectF()
        self._t0 = time.monotonic()
        self._last_tick = self._t0
        self._style_timer = QTimer(self)
        self._style_timer.setInterval(ORB_FPS_MS)
        self._style_timer.timeout.connect(self._style_tick)
        self._render()

        if bridge is not None:
            self.connect_bridge(bridge)

    # ---- подключение к шине -------------------------------------------
    def connect_bridge(self, bridge: BusBridge) -> None:
        bridge.state_changed.connect(self.set_state)
        bridge.reply.connect(self.show_reply)
        bridge.alarm_ring.connect(self.alarm_ring)
        bridge.alarm_stop.connect(self.alarm_stop)
        bridge.pending_send.connect(self.show_pending)
        bridge.config_changed.connect(self._on_config_changed)
        bridge.transcript.connect(self.show_transcript)
        bridge.fast_done.connect(self.note_fast_done)

    def _on_config_changed(self, cfg: dict) -> None:
        flat: dict = {}
        if not cfg:  # save_config шлёт пустой payload — перечитываем файл
            try:
                cfg = dict(load_config())
            except Exception:
                return
        try:
            flat = flat_view(dict(cfg))
            mode = flat.get("overlay_position")
        except Exception:
            mode = None
        if mode is None and isinstance(cfg, dict):
            ui_cfg = cfg.get("ui")
            if isinstance(ui_cfg, dict):
                mode = ui_cfg.get("overlay_position")
            else:
                mode = cfg.get("overlay_position")
        if mode:
            self.set_position_mode(str(mode))
            self._mode_before_preview = self._position_mode

        style = flat.get("overlay_style")
        if style is None and isinstance(cfg, dict):
            ui_cfg = cfg.get("ui")
            style = ui_cfg.get("overlay_style") if isinstance(ui_cfg, dict) else cfg.get("overlay_style")
        if style is not None and not self._preview:
            self.set_style(str(style))
        show_tr = flat.get("overlay_show_transcript")
        if show_tr is None and isinstance(cfg, dict) and isinstance(cfg.get("ui"), dict):
            show_tr = cfg["ui"].get("overlay_show_transcript")
        if show_tr is not None:
            self._show_transcript = bool(show_tr)

        linger = flat.get("overlay_linger_s")
        if linger is None and isinstance(cfg, dict):
            ui_cfg = cfg.get("ui")
            if isinstance(ui_cfg, dict):
                linger = ui_cfg.get("overlay_linger_s")
            else:
                linger = cfg.get("overlay_linger_s")
        if linger is not None:
            try:
                self._linger_s = max(0.0, float(linger))
            except (TypeError, ValueError):
                pass

    # ---- публичные методы ---------------------------------------------
    def set_level_sources(self, listen=None, speak=None) -> None:
        """Источники уровня голоса 0..1: микрофон (слушаю) и вывод TTS (говорит Эол)."""
        if listen is not None:
            self._listen_level = listen
        if speak is not None:
            self._speak_level = speak

    def set_position_mode(self, mode: str) -> None:
        mode = mode if mode in ("bottom_center", "cursor") else "bottom_center"
        if mode == self._position_mode:
            return
        self._position_mode = mode
        self._anchor = None
        if self.isVisible():
            self._reposition()

    def set_state(self, state: str) -> None:
        """Смена состояния от ядра: listening/thinking/searching/speaking/idle."""
        if self.state == "alarm":
            return  # будильник гасится только alarm_stop (его озвучка тоже шлёт speaking/idle)
        if self.state == "success":
            # озвучка подтверждения шлёт speaking/idle — анимация success доигрывает сама
            if state != "listening" and not (state == "pending_send" and self._pending_active()):
                return
            self._end_success()
        if self._preview:
            if state == "idle":
                return  # предпросмотр закроет свой таймер
            self._cancel_preview()
        if state == "idle":
            self._on_idle()
        elif state == "pending_send":
            if self._pending_active():
                self._linger_timer.stop()
                self._set("pending_send")
        elif state in ("listening", "thinking", "searching", "speaking"):
            self._linger_timer.stop()
            if state != "speaking":
                self.reply_text = ""
            elif self.state != "speaking" and not (
                    self._reply_fresh and time.monotonic() - self._reply_at < _SENTENCE_GAP_S):
                self.reply_text = ""  # озвучка без reply: старый ответ не показываем
            self._reply_fresh = False
            if state == "listening" and self.state != "listening":
                self._anchor = None  # новое обращение — панель там, где пользователь
                self.transcript_text = ""
            self._set(state)

    def show_reply(self, text: str) -> None:
        if not text or not text.strip():
            return
        self._cancel_preview()
        if self._styled and self._is_fast_confirmation(text):
            self._start_success(text)
            return
        if self.state == "success":
            self._end_success()
        self.reply_text = text
        self._reply_fresh = True
        self._reply_at = time.monotonic()
        if self.state != "alarm":
            self._linger_timer.stop()
            self._set("speaking")

    def alarm_ring(self) -> None:
        self._cancel_preview()
        self._linger_timer.stop()
        if self.state != "alarm":
            self._anchor = None
        self._set("alarm")

    def alarm_stop(self) -> None:
        if self.state == "alarm":
            self.reply_text = ""
            self._reply_fresh = False
            self._set("pending_send" if self._pending_active() else "idle")

    def show_pending(self, contact: str, text: str, deadline: float) -> None:
        self._cancel_preview()
        if contact == "None":  # мост превращает contact=None в строку
            contact = ""
        self.pending_contact, self.pending_text, self.pending_deadline = contact, text, deadline
        self.pending_total = max(0.5, deadline - time.time())
        if self.state == "success":
            self._end_success()
        if self.state != "alarm":
            self._linger_timer.stop()
            self._set("pending_send")

    def preview(self, mode: str | None = None, style: str | None = None) -> None:
        """Предпросмотр для мастера/настроек: показать панель в выбранной позиции и стиле."""
        if not self._preview:
            if self.state != "idle":
                return  # не перебиваем работу ассистента
            self._mode_before_preview = self._position_mode
            self._style_before_preview = None
        if mode:
            self.set_position_mode(mode)
        if style:
            style = normalize_style(style)
            if style != self.style:
                if self._style_before_preview is None:
                    self._style_before_preview = self.style
                self.set_style(style)
        self._linger_timer.stop()
        self._preview = True
        self.reply_text = "Так я буду выглядеть"
        self._set("speaking")
        self._preview_timer.start()

    # ---- внутреннее ----------------------------------------------------
    def _on_idle(self) -> None:
        alive = self.pending_alive()
        if self.state == "pending_send":
            # idle здесь — отмена/отправка/таймаут; но запоздавший idle от TTS отсчёт не гасит
            if alive and self._pending_active():
                return
            self.pending_deadline = 0.0
            self._set("idle")
            return
        if alive is False:
            self.pending_deadline = 0.0
        elif alive and self._pending_active():
            self._linger_timer.stop()
            self._set("pending_send")
            return
        if self.state == "idle" and self._linger_timer.isActive():
            return  # повторный idle от ядра после tts не должен сбрасывать linger
        if self.state == "speaking" and self.reply_text and self._linger_s > 0 and self.isVisible():
            self.state = "idle"
            self._tick.stop()
            self._orb.model.set_state("idle")
            self._linger_timer.start(int(self._linger_s * 1000))
            self.update()
            return
        self._linger_timer.stop()
        self._set("idle")

    def _on_linger_done(self) -> None:
        self._linger_timer.stop()
        if self.state == "idle":
            self.reply_text = ""
            self._set("idle")

    def _cancel_preview(self) -> None:
        if not self._preview:
            return
        self._preview = False
        self._preview_timer.stop()
        self.reply_text = ""
        if self._position_mode != self._mode_before_preview:
            self._position_mode = self._mode_before_preview  # окно двигать не надо
            self._anchor = None
        if self._style_before_preview is not None:
            before, self._style_before_preview = self._style_before_preview, None
            self.set_style(before)

    def _end_preview(self) -> None:
        if self._preview:
            self._cancel_preview()
            self._set("idle")

    def _pending_active(self) -> bool:
        return self.pending_deadline > time.time() and self.pending_alive() is not False

    def _set(self, state: str) -> None:
        fading_out = (self._anim.state() == QVariantAnimation.Running
                      and self._anim.endValue() == 0.0)
        self.state = state
        if state == "pending_send":
            self._tick.start()
        else:
            self._tick.stop()
        if state not in ("idle", "success"):
            self._success_el = None
        if state == "idle":
            # содержимое не перерисовываем: гаснет то, что было на экране
            self._orb_timer.stop()
            self._orb.model.set_state("idle")
            if self.isVisible():
                self._fade(0.0)
            return
        if fading_out or not self.isVisible():
            self._anchor = None  # новое появление
        self._render()
        self._reposition()
        if not self.isVisible():
            if self._styled:
                self._p = 0.0
                self._dir_in = True
                self._bg_before_show()
            else:
                self._apply_frame(reveal.CLOSED)  # до show(): иначе мигнёт готовая панель
            self.show()
        self._fade(1.0)

    def _orb_tick(self) -> None:
        dt = self._clock.dt()
        level = 0.0
        try:
            if self.state == "listening":
                level = _shape_listen_level(self._listen_level(), self._orb.model.t)
            elif self.state == "speaking":
                level = _shape_speak_level(self._speak_level())
        except Exception:
            level = 0.0
        self._orb.advance(dt, level)
        model = self._orb.model
        if self.state == "idle" and model.level < 0.02 and sum(model.w) < 0.02:
            self._orb_timer.stop()  # орб успокоился — не крутим 60 к/с весь linger

    def _countdown_text(self) -> str:
        return format_countdown(self.pending_deadline - time.time())

    def _refresh_countdown(self) -> None:
        """Раз в секунду: обновить отсчёт; по истечении — скрыть."""
        if self.state != "pending_send":
            return
        if not self._pending_active():
            self.pending_deadline = 0.0
            self._set("idle")
            return
        self._render()

    def _render(self) -> None:
        if self._styled:
            self._render_styled()
            return
        icon, title = _STATES.get(self.state, ("", ""))
        body, hint = "", ""
        if self.state == "speaking":
            body = self.reply_text
        elif self.state == "pending_send":
            title = f"Отправить {self.pending_contact or 'сообщение'}? ⏳ {self._countdown_text()}"
            body = self.pending_text
            hint = HINT_PENDING
        orb = self.state in ORB_STATES
        self._accent = PALETTE.get(self.state, PALETTE["idle"])[1]
        self._orb.model.set_state(self.state)
        self._orb.setVisible(orb)
        self._icon.setVisible(not orb)
        if orb:
            if not self._orb_timer.isActive():
                self._clock.reset()
                self._orb_timer.start()
        else:
            self._orb_timer.stop()
        self._icon.setText(icon)
        self._title.setText(_soft_wrap(title))
        self._body.setText(_soft_wrap(body))
        self._hint.setText(hint)
        self._title.setVisible(bool(title))
        self._body.setVisible(bool(body))
        self._hint.setVisible(bool(hint))
        self._fit_size()
        if self.isVisible():
            self._reposition()

    def _fit_size(self) -> None:
        """Подгоняет ширину и высоту капсулы под текст (без пустот и без обрезки строк)."""
        orb_active = self.state in ORB_STATES
        left_w = self._orb.width() if orb_active else self._icon.width()
        chrome_w = 10 + left_w + 10 + 24  # левый отступ + орб + spacing + правый отступ
        max_text_w = _MAX_WIDTH - chrome_w

        text_w = 0
        for lab in (self._title, self._body, self._hint):
            if not lab.isHidden() and lab.text():
                lab.ensurePolished()  # иначе font() ещё без размера из стиля
                fm = QFontMetrics(lab.font())
                w = max(fm.horizontalAdvance(line) for line in lab.text().split("\n")) + 10
                text_w = max(text_w, w)

        text_w = min(max_text_w, max(48, text_w))
        total_w = max(_MIN_WIDTH, min(_MAX_WIDTH, chrome_w + text_w))
        avail_w = total_w - chrome_w

        text_h = 0
        visible_labels = 0
        for lab in (self._title, self._body, self._hint):
            if not lab.isHidden() and lab.text():
                lab.setFixedWidth(avail_w)
                if lab is self._body:
                    self._elide_body(avail_w)
                h = lab.heightForWidth(avail_w)
                if h < 0:
                    h = lab.sizeHint().height()
                text_h += h
                visible_labels += 1
        if visible_labels > 1:
            text_h += (visible_labels - 1) * 2

        left_h = self._orb.height() if orb_active else self._icon.height()
        total_h = max(left_h + 12, text_h + 22)
        self._target_size = QSize(int(total_w), int(total_h))
        self.setFixedSize(self._target_size)

    def _elide_body(self, width: int) -> None:
        """Длинный ответ — показываем конец (то, что звучит сейчас), сообщение — начало."""
        body = self._body
        text = body.text()
        if body.heightForWidth(width) <= _BODY_MAX_H:
            return
        tail = self.state == "speaking"

        def cut(n: int) -> str:
            return "…" + text[-n:].lstrip() if tail else text[:n].rstrip() + "…"

        lo, hi = 1, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            body.setText(cut(mid))
            if body.heightForWidth(width) <= _BODY_MAX_H:
                lo = mid
            else:
                hi = mid - 1
        # не режем слово посередине, если пробел близко
        if tail:
            space = text.find(" ", len(text) - lo)
            if 0 <= space - (len(text) - lo) < 30:
                lo = len(text) - space - 1
        else:
            space = text.rfind(" ", 0, lo + 1)
            if lo - space < 30 and space > 0:
                lo = space
        body.setText(cut(lo))

    def _fade(self, target: float) -> None:
        """Появиться (1.0) или исчезнуть (0.0), продолжая с текущего кадра."""
        if self._styled:
            self._fade_styled(target)
            return
        running = self._anim.state() == QVariantAnimation.Running
        if running and self._anim.endValue() == target:
            return  # уже движемся туда: повторные события не перезапускают нить
        if not running and target == 1.0 and self._frame == reveal.OPEN:
            return
        self._anim.stop()
        self._frame_from = self._frame
        self._anim.setDuration(reveal.IN_MS if target == 1.0 else reveal.OUT_MS)
        self._anim.setStartValue(1.0 - target)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim_step(self, _value) -> None:
        if self._anim.state() != QVariantAnimation.Running:
            return  # setStartValue/setEndValue тоже шлют valueChanged
        if self._styled:
            self._p = float(_value)
            self.update()
            return
        self._apply_frame(reveal.frame_at(
            self._anim.endValue() == 1.0, self._anim.currentTime(), self._frame_from))

    def _apply_frame(self, frame: reveal.Frame) -> None:
        self._frame = frame
        for effect, kind in self._effects:
            value = getattr(frame, kind)
            effect.setOpacity(value)
            effect.setEnabled(value < 1.0)  # в покое без лишнего буфера
        self.update()

    def _on_fade_done(self) -> None:
        if self._styled:
            if self._anim.endValue() == 0.0:
                self._p = 0.0
                self._orb_timer.stop()
                self.transcript_text = ""
                self.hide()
            else:
                self._p = 1.0
                self.update()
            return
        # состояние idle бывает и во время linger — скрываем только после затухания
        if self._anim.endValue() == 0.0:
            self._apply_frame(reveal.CLOSED)
            self._orb_timer.stop()
            self.hide()
        else:
            self._apply_frame(reveal.OPEN)

    def _reposition(self) -> None:
        if self._anchor is None:
            self._anchor = QCursor.pos()  # один раз за появление: панель не скачет за мышью
        pos = self._anchor
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        max_x = geo.x() + geo.width() - self.width()
        max_y = geo.y() + geo.height() - self.height()
        if self._styled:
            if self._position_mode == "cursor":  # тело растёт вверх от точки чуть выше курсора
                x = min(max(geo.x(), pos.x() - self.width() // 2), max_x)
                y = min(max(geo.y(), pos.y() - self.height()), max_y)
            else:
                x = geo.x() + (geo.width() - self.width()) // 2
                y = max_y - _MARGIN
        elif self._position_mode == "cursor":
            x = min(max(geo.x(), pos.x() + 20), max_x)
            y = min(max(geo.y(), pos.y() + 24), max_y)
        else:
            x = geo.x() + (geo.width() - self.width()) // 2
            y = max_y - _MARGIN
        self.move(x, y)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Переход на монитор с другим масштабом: Windows сама растягивает окно уже после move
        if self._target_size is not None and self.size() != self._target_size:
            QTimer.singleShot(0, self._restore_size)

    def _restore_size(self) -> None:
        if self.size() != self._target_size:
            self.resize(self._target_size)
            self._reposition()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._styled:
            self._paint_styled()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = min(38.0, rect.height() / 2.0)
        frame = self._frame
        orb_x = rect.left() + 10.0 + self._orb.width() / 2.0
        if frame == reveal.OPEN:
            self._paint_glass(p, rect, radius)
            return
        if frame.fill > 0.001:  # стекло проступает следом за нитью, с мягким краем
            center = QPointF(orb_x, rect.center().y())
            alpha = min(1.0, frame.fill * 1.5)
            for extra, strength in ((0.07, 0.3), (0.035, 0.45), (0.0, 1.0)):
                reach = frame.fill + extra
                p.save()
                if reach < 1.0:
                    p.setClipPath(reveal.fill_clip(rect, radius, center, reach))
                p.setOpacity(alpha * strength)
                self._paint_glass(p, rect, radius)
                p.restore()
        reveal.paint_thread(p, rect, radius, orb_x, frame, QColor.fromRgbF(*self._accent))

    # ---- стили morph_island / cinema_edge ---------------------------------
    def set_style(self, style: str) -> None:
        """Сменить стиль окна на лету (config_changed): morph_island | cinema_edge | classic."""
        style = normalize_style(style)
        if style == self.style:
            return
        self.style = style
        self._renderer = make_renderer(style)
        self._styled = self._renderer is not None
        self._layer = None
        self._anim.stop()
        self._dirty_prev = QRectF()
        self._target_size = None
        if not self._styled:
            self._style_timer.stop()
            self.setMinimumWidth(164)
            self.setMaximumWidth(_MAX_WIDTH)
            for w in (self._icon, self._title, self._body, self._hint):
                w.setVisible(True)
        if self.isVisible():
            if self._styled:
                self._p = 1.0
                self._model.vis = 1.0
                self._style_timer.start()
            else:
                self._apply_frame(reveal.OPEN)
            self._render()
            self._reposition()
            self.update()
        else:
            self._frame = reveal.CLOSED
            self._p = 0.0

    def _render_styled(self) -> None:
        for w in (self._orb, self._icon, self._title, self._body, self._hint):
            w.hide()
        self._orb_timer.stop()
        self._accent = PALETTE.get(self.state, PALETTE["idle"])[1]
        size = QSize(STYLE_W, STYLE_H)
        if self._target_size != size:
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self._target_size = size
            self.setFixedSize(size)
        self._sync_model()
        if self.isVisible():
            self._reposition()

    def _vis_state(self) -> str:
        """Состояние для рисования: во время linger (idle с ответом) и затухания остаётся последнее."""
        if self.state in _STYLE_STATES:
            self._last_vis = self.state
            return self.state
        if self.reply_text:
            return "speaking"
        return getattr(self, "_last_vis", "listening")

    def _sync_model(self) -> None:
        m = self._model
        vs = self._vis_state()
        if vs != m.state:
            m.state = vs
            m.state_t = 0.0
        m.show_transcript = self._show_transcript
        m.transcript_text = self.transcript_text
        m.transcript_final = True
        if self.reply_text or self.state != "idle":
            m.reply_text = self.reply_text
        m.success_label = self.success_label
        m.pending_to = self.pending_contact or "Telegram"
        m.pending_text = self.pending_text
        m.pending_total = self.pending_total
        m.alarm_label = "Звонит таймер"
        m.pending_remaining = max(0.0, self.pending_deadline - time.time())

    def _style_advance(self, dt: float) -> None:
        """Шаг модели кадра (без отрисовки): время, уровни голоса, потоковый ответ, success, отсчёт."""
        m = self._model
        dt = min(max(dt, 0.0), 0.1)
        self._sync_model()
        m.t += dt
        m.dt = dt
        m.state_t += dt
        m.vis = self._p
        if self.state == "success" and self._success_el is not None:
            self._success_el += dt
            m.success_t = min(1.0, self._success_el / SUCCESS_S)
            if self._success_el >= SUCCESS_S:
                self._success_el = None
                self._set("idle")
        elif self.state != "success":
            m.success_t = 0.0 if self.state != "idle" else m.success_t
        raw = 0.0
        try:
            if m.state == "listening":
                g = max(0.0, float(self._listen_level()) - _NOISE_GATE)
                raw = min(1.0, 0.18 + 0.82 * ((g * 12.0) ** 0.55)) if g > 0 else 0.0
            elif m.state == "speaking" and self.state == "speaking":
                raw = _shape_speak_level(self._speak_level())
        except Exception:
            raw = 0.0
        tau = 0.03 if raw > m.level else 0.11
        m.level += (raw - m.level) * (1 - math.exp(-dt / tau))
        m.slow += (m.level - m.slow) * (1 - math.exp(-dt / 0.4))
        # потоковое проявление: растущий ответ продолжает с того же места
        text = m.reply_text
        if text != self._reply_prev:
            if not (self._reply_prev and text.startswith(self._reply_prev)):
                m.reply_shown = 0.0
            self._reply_prev = text
        m.reply_shown = min(float(len(text)), m.reply_shown + _REPLY_CPS * dt)
        m.reply_streaming = m.reply_shown < len(text)
        k = 1 - math.exp(-dt / 0.15)
        self._luma_s += (self._bg.luma - self._luma_s) * k
        m.bg_luma = self._luma_s
        m.bg_rgb = self._bg.rgb

    def _style_tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        try:  # яркость фона: не чаще раза в 250 мс, любые сбои — прежнее значение
            self._bg.sample_outside(self.geometry(), now)
        except Exception:
            pass
        self._style_advance(dt)
        pad = getattr(self._renderer, "BOX_PAD", 100)
        rect = self._bounds.adjusted(-pad, -pad, pad, pad)
        union = rect if self._dirty_prev.isNull() else rect.united(self._dirty_prev)
        self._dirty_prev = rect
        self.update(union.toAlignedRect().intersected(self.rect()))

    def _bg_before_show(self) -> None:
        """Снимок фона под будущими субтитрами, пока окно ещё скрыто (см. bg_sampler)."""
        try:
            from PySide6.QtCore import QRect
            geo = self.geometry()
            self._bg.sample_before_show(QRect(geo.x() + 80, geo.y() + 190, STYLE_W - 160, 230))
            self._luma_s = self._bg.luma
        except Exception:
            pass

    def _fade_styled(self, target: float) -> None:
        running = self._anim.state() == QVariantAnimation.Running
        if running and self._anim.endValue() == target:
            return
        if not running and abs(self._p - target) < 1e-3:
            return
        self._anim.stop()
        self._dir_in = target == 1.0
        base = _optical.IN_MS if self._dir_in else _optical.OUT_MS
        if not self._dir_in and self._model.state == "success":
            base = int(base * 0.65)  # после success окно уходит быстрее
        start = self._p
        self._anim.setDuration(max(60, int(base * max(0.25, abs(target - start)))))
        self._anim.setStartValue(start)
        self._anim.setEndValue(target)
        self._anim.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._styled:
            self._last_tick = time.monotonic()
            self._style_timer.start()  # анимации идут только пока окно видно

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._style_timer.stop()

    def _ensure_layer(self, dpr: float) -> QImage:
        lay = self._layer
        if lay is None or lay.devicePixelRatio() != dpr:
            lay = QImage(int(STYLE_W * dpr), int(STYLE_H * dpr), QImage.Format_ARGB32_Premultiplied)
            lay.setDevicePixelRatio(dpr)
            self._layer = lay
        return lay

    def _paint_styled(self) -> None:
        p = QPainter(self)
        m = self._model
        m.dpr = self.devicePixelRatioF()
        m.vis = self._p
        try:
            if self._p >= 0.999 and self._anim.state() != QVariantAnimation.Running:
                self._bounds = self._renderer.draw(p, m)
            else:
                layer = self._ensure_layer(m.dpr)
                layer.fill(Qt.transparent)
                lp = QPainter(layer)
                try:
                    self._bounds = self._renderer.draw(lp, m)
                finally:
                    lp.end()
                pv = self._p if self._dir_in else 1.0 - self._p
                self._optical.compose(p, layer, self._bounds, pv, "in" if self._dir_in else "out")
        except Exception:  # ошибка в стиле не должна ронять приложение: откат на классику
            log.exception("overlay style %s failed, fallback to classic", self.style)
            QTimer.singleShot(0, lambda: self.set_style("classic"))
        finally:
            p.end()

    # ---- success (быстрая команда) ------------------------------------
    def note_fast_done(self, text: str) -> None:
        """fast_router выполнил команду: следующий reply с тем же текстом — это success."""
        self._fast_text = (text or "").strip()
        self._fast_at = time.monotonic()

    def show_transcript(self, text: str) -> None:
        self.transcript_text = (text or "").strip()

    def _is_fast_confirmation(self, text: str) -> bool:
        t = text.strip()
        ok = (bool(t) and t == self._fast_text and time.monotonic() - self._fast_at < _FAST_WINDOW_S
              and len(t) <= SUCCESS_MAX_CHARS and self.state != "alarm" and not self._pending_active())
        if ok or t == self._fast_text:
            self._fast_text = ""
        return ok

    def _start_success(self, text: str) -> None:
        self._linger_timer.stop()
        self.reply_text = ""
        self._reply_fresh = False
        label = text.strip().rstrip(".!…").strip() or text.strip()
        self.success_label = label
        self._success_el = 0.0
        self._model.success_t = 0.0
        self._set("success")

    def _end_success(self) -> None:
        self._success_el = None

    def _paint_glass(self, p: QPainter, rect: QRectF, radius: float) -> None:
        # Глубокий тёмный стеклянный фон (единая бесшовная капсула)
        bg = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        bg.setColorAt(0.0, QColor(20, 23, 35, 234))
        bg.setColorAt(1.0, QColor(12, 14, 22, 242))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, radius, radius)

        # Мягкий акцентный свет ровно за орбом в цвет состояния
        border_col = QColor(255, 255, 255, 36)
        if self.state in PALETTE:
            _, col_rgb, _ = PALETTE[self.state]
            cx = rect.left() + 10.0 + self._orb.width() / 2.0
            cy = rect.center().y()
            glow = QRadialGradient(cx, cy, max(68.0, rect.height() * 1.1))
            c_in = QColor.fromRgbF(*col_rgb)
            c_in.setAlpha(44)
            c_out = QColor.fromRgbF(*col_rgb)
            c_out.setAlpha(0)
            glow.setColorAt(0.0, c_in)
            glow.setColorAt(1.0, c_out)
            p.setBrush(glow)
            p.drawRoundedRect(rect, radius, radius)

            border_col = QColor.fromRgbF(*col_rgb)
            border_col.setAlpha(72)

        # Тонкая рамка стекла с лёгким оттенком состояния
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(border_col, 1.0))
        p.drawRoundedRect(rect, radius, radius)
