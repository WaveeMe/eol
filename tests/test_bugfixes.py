"""Регрессии на найденные баги. Никаких реальных побочных эффектов."""
import ctypes
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import eol
from eol.audio import recorder, sounds, tts
from eol.brain import fast_router as fr
from eol.core.events import bus
from eol.telegram.desktop_automation import TelegramDesktop, TelegramFocusError
from eol.telegram.inbox import Inbox
from eol.telegram.notifications import NotificationBuffer
from eol.tools import apps, obs, system, timers, windows


def intent(text):
    return fr._builtin_intent(fr.normalize(text))


@pytest.mark.parametrize("text", [
    "перезагрузи страницу", "как перезагрузить роутер", "выключи компрессор",
    "выключи компьютер через час", "не надо перезагружать компьютер",
    "заблокируй пользователя в игре",
])
def test_power_needs_whole_phrase(text):
    got = intent(text)
    assert got is None or got[0] not in ("shutdown", "restart", "lock")


@pytest.mark.parametrize("text,want", [
    ("перезагрузи комп", "restart"), ("выключи мой компьютер пожалуйста", "shutdown"),
    ("заблокируй экран", "lock"),
])
def test_power_still_routes(text, want):
    assert intent(text)[0] == want


@pytest.mark.parametrize("text", [
    "ответь коротко сколько будет два плюс два", "ответь подробнее про это",
    "скажи что в тг нового", "скажи мне в телеграме есть что нибудь",
    "напиши мне в тг привет",
])
def test_no_accidental_telegram_send(text):
    got = intent(text)
    assert got is None or got[0] != "tg_send"


def test_volume_relative_phrases():
    assert intent("сделай звук в два раза тише")[0] != "volume_set"
    assert intent("сделай громче на двадцать пять") == ("volume_up", {"delta": 25})
    assert intent("громкость на 10 процентов больше") == ("volume_up", {"delta": 10})


def test_removing_timer_does_not_create_one():
    assert intent("удали таймер на 5 минут")[0] == "cancel_timer"
    assert intent("выключи таймер")[0] == "cancel_timer"
    assert intent("отмени все таймеры") == ("cancel_timer", {"all": True})


def test_at_one_oclock():
    assert time.localtime(timers.parse_clock("в час дня")).tm_hour == 13


class Wins:
    def __init__(self, *titles):
        self.items = [windows.WindowInfo(i + 1, t, "app.exe") for i, t in enumerate(titles)]
        self.closed = []

    def list_windows(self):
        return self.items

    def close(self, hwnd):
        self.closed.append(hwnd)
        return True


@pytest.mark.parametrize("target", ["все", "ее", "вкладку"])
def test_window_close_is_strict(monkeypatch, target):
    backend = Wins("Все документы - редактор", "Моя вкладка о природе")
    monkeypatch.setattr(windows, "_backend", backend)
    windows.window_close(target)
    assert backend.closed == []


def test_close_app_does_not_kill_by_partial_name(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(apps, "_run", lambda c: ran.append(c) or 0)
    monkeypatch.setattr(apps, "_index_cache", {"steam support center": "x.lnk"})
    apps.set_db_path(str(tmp_path / "a.db"))
    try:
        apps.close_app("support")
    finally:
        apps.set_db_path(None)
    assert ran == []


def test_new_recording_cancels_pending_power(monkeypatch):
    ran = []
    monkeypatch.setattr(system, "_run_power", ran.append)
    system.power("shutdown")
    bus.emit("state_changed", {"state": "speaking"})
    assert system.has_pending_power()
    bus.emit("state_changed", {"state": "listening"})
    assert system.execute_pending_power() is None and ran == []


@pytest.mark.skipif(sys.platform != "win32", reason="winsound")
def test_sound_flags_are_supported(monkeypatch, tmp_path):
    import winsound
    calls = []
    monkeypatch.setattr(winsound, "PlaySound", lambda s, f: calls.append((s, f)))
    sounds._play_file(tmp_path / "a.wav")
    _, flags = calls[0]
    assert flags & winsound.SND_ASYNC and not flags & winsound.SND_MEMORY


@pytest.mark.skipif(sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8, reason="x64 SendInput")
def test_obs_sendinput_struct_size(monkeypatch):
    sizes = []
    fake = SimpleNamespace(MapVirtualKeyW=lambda vk, t: 0,
                           SendInput=lambda n, arr, size: sizes.append(size) or n)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=fake))
    obs._send_hotkey_binding({"key": "OBS_KEY_F9"})
    assert sizes == [40]  # sizeof(INPUT) в Win64


def test_ws_handshake_keeps_following_frame():
    data = bytearray(b"HTTP/1.1 101 Switching Protocols\r\n\r\nHELLO")

    class Sock:
        def sendall(self, b):
            pass

        def recv(self, n):
            out = bytes(data[:n])
            data[:n] = b""
            return out

    obs._ws_handshake(Sock(), "h", 1)
    assert bytes(data) == b"HELLO"


def test_player_stop_does_not_close_stream_under_writer(monkeypatch):
    writer, closer = [], []
    started = threading.Event()

    class Stream:
        active = True

        def __init__(self, **kw):
            pass

        def start(self):
            pass

        def write(self, b):
            writer.append(threading.get_ident())
            started.set()
            time.sleep(0.01)

        def abort(self):
            closer.append(threading.get_ident())

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(OutputStream=Stream, stop=lambda: None))
    player = tts._SDPlayer()
    t = threading.Thread(target=player.play, args=(np.zeros(24000, dtype="float32"), 24000))
    t.start()
    assert started.wait(2)
    player.stop()
    t.join(2)
    assert closer == [writer[0]]
    # stop() между arm() и play() не теряется
    writer.clear()
    player.arm()
    player.stop()
    player.play(np.zeros(2400, dtype="float32"), 24000)
    assert writer == []


def test_dead_mic_stream_is_reopened(monkeypatch):
    made = []

    class Stream:
        def __init__(self, **kw):
            self.active = True
            made.append(self)

        def start(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(recorder, "_get_sd", lambda: SimpleNamespace(InputStream=Stream))
    rec = recorder.Recorder(sample_rate=16000)
    rec.open()
    rec.open()
    made[0].active = False
    rec.open()
    assert len(made) == 2


def test_contact_is_not_guessed_wrong():
    buf = NotificationBuffer()
    buf.add("Даша", "привет")
    assert Inbox(buf).resolve_contact("Саша") is None


def test_nothing_typed_without_focus():
    typed = []
    backend = SimpleNamespace(
        foreground_window=lambda: "GAME", find_telegram_window=lambda: "TG",
        show_and_focus=lambda h: False, minimize=lambda h: None, restore_focus=lambda h: None,
        sleep=lambda s: None, hotkey=lambda *k: typed.append(k), paste_text=typed.append)
    with pytest.raises(TelegramFocusError):
        TelegramDesktop(backend).send_message("Саша", "секрет")
    assert typed == []


def test_pythonw_streams_go_to_log(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(eol.faulthandler, "enable", lambda f: None)
    stream = eol._redirect_missing_streams(tmp_path)
    sys.stderr.write("ошибка\n")
    stream.close()
    assert "ошибка" in (tmp_path / "eol.log").read_text(encoding="utf-8")


def test_wizard_rerun_keeps_settings(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from eol.ui import wizard as w
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(w, "load_config", lambda: {
        "hotkey": {"key": "f9", "mode": "toggle"}, "tts": {"speaker": "eugene"},
        "llm": {"model": "qwen2.5:3b"}, "autostart": True})
    monkeypatch.setattr(w, "say", lambda *a, **k: None)
    monkeypatch.setattr(w.Checks, "audio_devices", staticmethod(lambda: []))
    monkeypatch.setattr(w.Checks, "overlay_preview", staticmethod(lambda *a: (True, "")))
    wiz = w.Wizard()
    got = {}
    for page in wiz.pages:
        if not isinstance(page, w.AutostartPage):
            got.update(page.collect())
    assert (got["voice"], got["hotkey"], got["hotkey_mode"]) == ("eugene", "f9", "toggle")
    assert next(p for p in wiz.pages if isinstance(p, w.AutostartPage)).check.isChecked()
    assert next(p for p in wiz.pages if isinstance(p, w.ModelsPage)).MODEL == "qwen2.5:3b"
    wiz.wait_threads()
