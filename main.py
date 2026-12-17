"""Точка входа Эола: клавиша -> запись -> STT -> быстрый роутер / LLM -> TTS."""
from __future__ import annotations
import ctypes
import logging
import sys
import threading
import time

from eol.core.config import cfg
from eol.core import profiler
from eol.core.events import bus

log = logging.getLogger("eol")


def set_console_visible(visible: bool) -> None:
    """Показывает/скрывает окно консоли на Windows (при pythonw.exe при включении создаёт консоль)."""
    if not sys.platform.startswith("win"):
        return
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        hwnd = kernel32.GetConsoleWindow()
        if visible:
            if not hwnd:
                if kernel32.AllocConsole():
                    con_out = open("CONOUT$", "w", encoding="utf-8", buffering=1)
                    sys.stdout = con_out
                    sys.stderr = con_out
                    for h in logging.getLogger().handlers:
                        if isinstance(h, logging.StreamHandler):
                            h.setStream(con_out)
                hwnd = kernel32.GetConsoleWindow()
            if hwnd:
                user32.ShowWindow(hwnd, 5)  # SW_SHOW
        elif hwnd:
            user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        log.debug("set_console_visible(%s) failed", visible, exc_info=True)


class Core:
    def __init__(self) -> None:
        from eol.audio import tts
        from eol.audio.recorder import Recorder
        from eol.audio.stt import STT
        from eol.brain.context import Context
        from eol.brain.llm import LLM
        from eol.input.hotkey import HotkeyListener, HotkeyStateMachine
        from eol.storage import db

        self.tts, self.db = tts, db
        self.rec = Recorder()  # автостоп ведёт state machine (60 с)
        self.stt = STT()
        self.llm = LLM()
        self.ctx = Context()
        self.sm = HotkeyStateMachine(
            mode=cfg.get_path("hotkey.mode", "hybrid"),
            on_record_start=self._on_record_start,
            on_record_stop=self._on_record_stop,
            on_interrupt_speech=tts.stop,
            on_warmup=self._on_warmup,
        )
        self.listener = HotkeyListener(self.sm)
        self._epoch = 0  # номер записи: устаревшая обработка не должна гасить новую (idle поверх listening)
        bus.on("config_changed", self._on_config_changed)
        self._autostart = bool(cfg.get("autostart", False))
        # Модели выгружаются после простоя (RAM/VRAM под игру); на нажатие клавиши возвращаются
        # параллельно с записью — к концу фразы уже готовы.
        from eol.core.idle import IdleUnloader
        after = float(cfg.get_path("power.unload_after_s", 300))
        self._idle_unloader = IdleUnloader(self._unload_models, after,
                                           busy=lambda: tts.is_speaking() or self.rec.recording)
        tts.set_activity_hook(self._idle_unloader.touch)
        self._keep_mic = bool(cfg.get_path("audio.keep_mic_open", True))
        self._load_lock = threading.Lock()
        self._last_llm_ts: float = 0.0

    # --- прогрев / выгрузка ---
    def _on_warmup(self) -> None:
        """Нажатие клавиши: LLM в VRAM (если давно не звали), STT/TTS в ОЗУ — всё в фоне."""
        now = time.monotonic()
        if now - self._last_llm_ts > 45.0:
            self._last_llm_ts = now
            self.llm.warmup()
        self._idle_unloader.touch()
        if not (self.stt.loaded and self.tts.loaded()):
            threading.Thread(target=self._ensure_models, name="models-reload", daemon=True).start()

    def _ensure_models(self) -> None:
        with self._load_lock:
            ts = []
            if not self.stt.loaded:
                ts.append(threading.Thread(target=self.stt.load, daemon=True))
            if not self.tts.loaded():
                ts.append(threading.Thread(target=self.tts.load, daemon=True))
            for t in ts:
                t.start()
            for t in ts:
                t.join()

    def _unload_models(self) -> None:
        log.info("простой: выгружаю STT/TTS")
        self.stt.unload()
        self.tts.unload()

    # --- применение настроек на лету ---
    def _on_config_changed(self, _p: dict) -> None:
        """Настройки сохранены: переустановить хук клавиши, микрофон, автозапуск, LLM, простой."""
        try:
            hk = cfg.get("hotkey", {}) or {}
            key = hk.get("key", "both alt") if isinstance(hk, dict) else str(hk)
            if key != self.listener.key:
                self.listener.rebind(key)
                log.info("hotkey rebound -> %s", key)
            if isinstance(hk, dict):
                self.sm.hold_s = hk.get("hold_threshold_ms", 300) / 1000.0
                mode = str(hk.get("mode", "hybrid")).lower()
                if mode in ("hold", "toggle", "hybrid"):
                    self.sm.mode = mode
        except Exception:
            log.exception("hotkey rebind failed")
        try:
            model = cfg.get_path("llm.model", None)
            if model and model != self.llm.model:
                self.llm.model = model
                log.info("llm model -> %s", model)
        except Exception:
            log.exception("llm model reload failed")
        try:
            after = float(cfg.get_path("power.unload_after_s", 300))
            if after != self._idle_unloader.after_s:
                self._idle_unloader.after_s = after
                if after <= 0:
                    self._idle_unloader.cancel()
                else:
                    self._idle_unloader.touch()
                log.info("idle unload_after_s -> %s", after)
        except Exception:
            log.exception("idle unload_after_s reload failed")
        try:
            dev = cfg.get_path("audio.input_device", None)
            if dev != self.rec.device:
                self.rec.device = dev
                self.rec.close()  # следующий start() откроет поток уже на новом устройстве
        except Exception:
            log.exception("mic switch failed")
        try:
            want = bool(cfg.get("autostart", False))
            if want != self._autostart:
                from eol.tools import system
                (system.enable_autostart if want else system.disable_autostart)()
                self._autostart = want
        except Exception:
            log.exception("autostart toggle failed (нужны права администратора?)")
        try:
            set_console_visible(bool(cfg.get_path("debug.show_console", False)))
        except Exception:
            log.exception("console toggle failed")

    # --- запуск ---
    def start(self) -> None:
        self.db.init_core_tables()
        threading.Thread(target=self._load_models, daemon=True).start()
        self.listener.start()

    def _load_models(self) -> None:
        try:
            try:
                if self._keep_mic:
                    self.rec.open()  # pre-open: иначе первое нажатие открывает поток прямо в хуке
            except Exception:
                log.exception("mic pre-open failed")
            self._ensure_models()  # STT и TTS грузятся параллельно
            try:
                from eol.audio import sounds
                sounds.ensure_sounds()
            except Exception:
                log.debug("sounds pre-cache failed", exc_info=True)
            self._idle_unloader.touch()
            bus.emit("state_changed", {"state": "idle"})
            self.tts.say("На связи.")
        except Exception:
            log.exception("model load failed")
            bus.emit("state_changed", {"state": "idle"})
        try:  # таймеры и будильники восстанавливаются, даже если модели не загрузились
            from eol.tools import timers
            timers.load_pending()
        except Exception:
            log.exception("timers restore failed")

    def shutdown(self) -> None:
        def _safe(name: str, fn) -> None:
            try:
                fn()
            except Exception:
                log.exception("shutdown %s", name)

        _safe("idle_unloader", self._idle_unloader.cancel)
        _safe("listener", self.listener.stop)
        _safe("rec", self.rec.close)
        _safe("tts", self.tts.stop)

        def _stop_tg() -> None:
            import eol.telegram as tg
            tg.stop()

        _safe("telegram", _stop_tg)

    # --- обработка ---
    def _on_record_start(self) -> bool:
        # любая ошибка (нет микрофона) не должна ронять хук; возвращаем False для отката state machine
        self._epoch += 1
        try:
            self.tts.stop()  # мгновенное прерывание речи при повторном нажатии (barge-in)
        except Exception:
            log.debug("tts stop on barge-in", exc_info=True)
        try:
            self.rec.start()
        except Exception:
            log.exception("record start failed")
            bus.emit("state_changed", {"state": "idle"})
            return False
        try:
            from eol.audio import sounds
            threading.Thread(target=sounds.play_start, name="sound-start", daemon=True).start()
        except Exception:
            log.debug("start sound", exc_info=True)
        return True

    def _on_record_stop(self) -> None:
        audio = self.rec.stop()
        profiler.begin()
        if not self._keep_mic:
            threading.Thread(target=self.rec.close, name="mic-close", daemon=True).start()
        threading.Thread(target=self._process, args=(audio, self._epoch), daemon=True).start()
        try:
            from eol.audio import sounds
            threading.Thread(target=sounds.play_end, name="sound-end", daemon=True).start()
        except Exception:
            log.debug("end sound", exc_info=True)

    def _idle(self, epoch: int) -> None:
        if epoch == self._epoch:
            bus.emit("state_changed", {"state": "idle"})

    def _process(self, audio, epoch: int = 0) -> None:
        try:
            text = self.stt.transcribe(audio).strip()
            profiler.mark("stt")
            if epoch != self._epoch:
                return
            if not text:
                self._idle(epoch)
                return
            bus.emit("transcript", {"text": text})
            from eol.brain import fast_router
            res = fast_router.route(text)
            profiler.mark("route")
            if epoch != self._epoch:
                return
            if res is not None:
                if res.speech:
                    if res.ok:  # оверлей покажет короткое подтверждение как «success»
                        bus.emit("fast_done", {"text": res.speech})
                    bus.emit("reply", {"text": res.speech})
                    self.tts.say(res.speech)
            else:
                from eol.tools import memory_tools
                facts = [l[2:] for l in memory_tools.get_facts_for_prompt().splitlines() if l.startswith("- ")]
                self._last_llm_ts = time.monotonic()
                sentences = self.llm.respond(text, self.ctx, facts)
                parts: list[str] = []

                def gen():
                    for s in sentences:
                        if epoch != self._epoch:
                            close = getattr(sentences, "close", None)
                            if close:
                                close()  # barge-in: сразу закрыть поток Ollama
                            break
                        parts.append(s)
                        bus.emit("reply", {"text": " ".join(parts)})
                        yield s
                self.tts.say_sentences(gen())
                self._last_llm_ts = time.monotonic()
            self._after_speech(epoch)
            profiler.end()
        except Exception:
            log.exception("process failed")
            self._idle(epoch)

    def _after_speech(self, epoch: int = 0) -> None:
        self.tts.wait()
        if epoch != self._epoch:  # пользователь уже начал новую запись
            return
        try:
            from eol.tools import system
            system.execute_pending_power()
        except Exception:
            log.exception("pending power")
        from eol.telegram.tools import pending as tg_pending
        msg = tg_pending.current
        if msg and msg.deadline > time.time():
            # tts шлёт idle после речи — возвращаем оверлею отсчёт отправки
            bus.emit("state_changed", {"state": "pending_send"})
        else:
            self._idle(epoch)


def already_running() -> bool:
    """Второй экземпляр (автозапуск + run.bat) дал бы два хоткея и двойные ответы."""
    if sys.platform != "win32":
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW(None, False, "Local\\EolAssistant")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def main() -> int:
    if already_running():
        return 0
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    set_console_visible(bool(cfg.get_path("debug.show_console", False)))
    core = Core()
    # регистрация инструментов
    import eol.tools.apps, eol.tools.web, eol.tools.system, eol.tools.media  # noqa: F401
    import eol.tools.weather, eol.tools.timers, eol.tools.memory_tools, eol.tools.obs, eol.tools.windows  # noqa: F401
    import eol.telegram.tools  # noqa: F401
    import eol.telegram as tg
    tg.start()
    core.start()
    if "--no-ui" in sys.argv:
        stop_evt = threading.Event()
        try:
            while not stop_evt.is_set():
                stop_evt.wait(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            core.shutdown()
        return 0
    from eol.ui.tray import run_ui
    code = run_ui(core)
    core.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
