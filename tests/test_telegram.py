import sys
import time
import types

import pytest

from eol.telegram import game_detect, tools
from eol.telegram.desktop_automation import TelegramDesktop, TelegramNotFound
from eol.telegram.inbox import Inbox, normalize_contact_name
from eol.telegram.notifications import NotificationBuffer, parse_toast_texts
from eol.telegram.pending import PendingSend, dative


# ---------- buffer / inbox ----------
def test_buffer_limit_and_unread():
    b = NotificationBuffer(maxlen=50)
    for i in range(60):
        b.add("Саша", f"m{i}")
    assert len(b.all()) == 50
    assert b.all()[0].text == "m10"
    b.mark_read(b.all())
    assert b.unread() == []


def test_parse_toast():
    assert parse_toast_texts(["Саша", "привет", "как дела"]) == ("Саша", "привет как дела")
    assert parse_toast_texts(["Telegram Desktop", "Мама", "позвони"]) == ("Мама", "позвони")
    assert parse_toast_texts([]) is None


def test_normalize_contact_name():
    assert normalize_contact_name("Саше") == "Саша"
    assert normalize_contact_name("Маме") == "Мама"
    assert normalize_contact_name("Папе") == "Папа"
    assert normalize_contact_name("Диме") == "Дима"
    assert normalize_contact_name("Коле") == "Коля"
    assert normalize_contact_name("Ване") == "Ваня"
    assert normalize_contact_name("Ивану") == "Иван"
    assert normalize_contact_name("Максиму") == "Максим"
    assert normalize_contact_name("Антону") == "Антон"
    assert normalize_contact_name("Сергею") == "Сергей"
    assert normalize_contact_name("Андрею") == "Андрей"
    assert normalize_contact_name("Марии") == "Мария"
    assert normalize_contact_name("Саша") == "Саша"


def test_inbox_resolve_and_last():
    b = NotificationBuffer()
    b.add("Саша Иванов", "привет")
    b.add("Мама", "позвони")
    ib = Inbox(b)
    assert ib.last_sender() == "Мама"
    assert ib.resolve_contact("саша") == "Саша Иванов"
    assert ib.resolve_contact("Саше") == "Саша Иванов"
    assert ib.resolve_contact("zzzz") is None
    assert [n.text for n in ib.unread("мама")] == ["позвони"]


def test_dative():
    assert dative("Саша") == "Саше"
    assert dative("Антон") == "Антону"
    assert dative("Сергей") == "Сергею"
    assert dative("Мария") == "Марии"
    assert dative("Саше") == "Саше"


# ---------- game detect ----------
def test_game_detect():
    # QUNS_BUSY (2) часто возвращается Windows в обычном режиме (Focus Assist / DND) — не игра
    assert not game_detect.is_game_running(lambda: 2, lambda: False)
    assert game_detect.is_game_running(lambda: 3, lambda: False)
    assert not game_detect.is_game_running(lambda: 5, lambda: False)
    assert game_detect.is_game_running(lambda: 5, lambda: True)
    assert not game_detect.is_game_running(lambda: None, lambda: False)

    def boom():
        raise OSError

    assert not game_detect.is_game_running(boom, boom)


# ---------- desktop automation ----------
class FakeBackend:
    def __init__(self, found=True, appears_after_launch=False):
        self.log = []
        self.found = found
        self.appears = appears_after_launch

    def foreground_window(self): return "GAME"
    def find_telegram_window(self):
        return "TG" if self.found else None
    def launch_telegram(self):
        self.log.append("launch")
        self.found = self.appears
    def show_and_focus(self, h): self.log.append(("focus", h))
    def minimize(self, h): self.log.append(("min", h))
    def restore_focus(self, h): self.log.append(("restore", h))
    def hotkey(self, *k): self.log.append(("key", "+".join(k)))
    def paste_text(self, t): self.log.append(("paste", t))
    def sleep(self, s): pass


def test_send_sequence():
    fb = FakeBackend()
    TelegramDesktop(fb).send_message("Саша", "привет")
    assert fb.log == [
        ("focus", "TG"),
        ("key", "esc"), ("key", "esc"), ("key", "esc"),
        ("key", "ctrl+f"), ("key", "ctrl+a"), ("key", "backspace"),
        ("paste", "Саша"), ("key", "down"), ("key", "enter"),
        ("paste", "привет"), ("key", "enter"), ("min", "TG"), ("restore", "GAME"),
    ]


def test_send_restores_focus_on_error():
    fb = FakeBackend()
    fb.hotkey = lambda *k: (_ for _ in ()).throw(RuntimeError("x"))
    with pytest.raises(RuntimeError):
        TelegramDesktop(fb).send_message("Саша", "hi")
    assert ("min", "TG") in fb.log and ("restore", "GAME") in fb.log


def test_send_minimizes_even_if_tg_was_foreground():
    fb = FakeBackend()
    fb.foreground_window = lambda: "TG"
    TelegramDesktop(fb).send_message("Саша", "привет")
    assert ("min", "TG") in fb.log
    assert ("restore", "TG") not in fb.log


def test_launch_when_missing():
    fb = FakeBackend(found=False, appears_after_launch=True)
    TelegramDesktop(fb).send_message(None, "hi")
    assert fb.log[0] == "launch"
    with pytest.raises(TelegramNotFound):
        TelegramDesktop(FakeBackend(found=False), launch_timeout=1).send_message("a", "b")


# ---------- pending ----------
def make_pending(timeout=300.0):
    sent, said, events = [], [], []
    p = PendingSend(lambda c, t: sent.append((c, t)), said.append,
                    lambda e, pl: events.append((e, pl)), timeout_s=timeout)
    return p, sent, said, events


def wait(cond, t=2.0):
    end = time.time() + t
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


def test_pending_short_sends_hold_passes():
    p, sent, said, events = make_pending()
    p.start("Саша", "буду в восемь")
    assert events[0][0] == "pending_send" and events[0][1]["contact"] == "Саша"
    assert p.interceptor("hold") is False and p.current is not None
    assert p.interceptor("short") is True
    assert wait(lambda: sent == [("Саша", "буду в восемь")])
    assert p.current is None
    assert p.interceptor("short") is False


def test_pending_timeout_cancels_with_phrase():
    p, sent, said, _ = make_pending(timeout=0.05)
    p.start("Саша", "x")
    assert wait(lambda: said)
    assert said == ["Сообщение Саше отменено."]
    assert sent == [] and p.current is None


def test_pending_cancel_and_replace():
    p, sent, said, _ = make_pending()
    p.start("Саша", "a")
    p.start("Маша", "b")
    assert p.current.contact == "Маша"
    assert p.cancel() is True
    assert said == ["Сообщение Маше отменено."]
    assert p.cancel() is False


# ---------- tools ----------
@pytest.fixture
def env(monkeypatch):
    b = NotificationBuffer()
    monkeypatch.setattr(tools, "inbox", Inbox(b))
    sent = []
    monkeypatch.setattr(tools, "_do_send", lambda c, t: sent.append((c, t)))
    monkeypatch.setattr(tools, "is_game_running", lambda: False)
    p, psent, said, _ = make_pending()
    monkeypatch.setattr(tools, "pending", p)
    monkeypatch.setattr(tools, "_llm", lambda prompt: "Увы, не смогу прийти.")
    return types.SimpleNamespace(buf=b, sent=sent, pending=p, said=said)


def test_tg_send_last_sender(env):
    env.buf.add("Саша", "привет")
    r = tools.tg_send(text="занят")
    assert r.ok and r.speech == "Отправил Саше."
    assert env.sent == [("Саша", "занят")]


def test_tg_send_no_contact(env):
    r = tools.tg_send(text="привет")
    assert not r.ok and env.sent == []


def test_tg_send_rephrase(env):
    r = tools.tg_send(text="не смогу прийти", contact="Саше", rephrase=True)
    assert env.sent == [("Саша", "Увы, не смогу прийти.")]


def test_tg_send_game_pending_and_immediate(env, monkeypatch):
    monkeypatch.setattr(tools, "is_game_running", lambda: True)
    r = tools.tg_send(text="буду", contact="Саша")
    assert r.speech == "Нажмите клавишу для отправки." and env.sent == [] and env.pending.current
    env.pending.cancel(speak=False)
    r = tools.tg_send(text="буду", contact="Саша", immediately=True)
    assert env.sent == [("Саша", "буду")]


def test_tg_read(env):
    assert tools.tg_read().speech == "Нет сообщений."
    env.buf.add("Саша", "ты где")
    r = tools.tg_read()
    assert "Саша: ты где" in r.speech
    assert tools.tg_read().data["messages"] == []  # прочитано
    env.buf.add("Мама", "обед")
    assert tools.tg_read(summarize=True).speech == "Увы, не смогу прийти."


def test_registered():
    from eol.tools import registry
    assert {"tg_send", "tg_read", "tg_cancel"} <= set(registry.get_all())


def test_telegram_start_stop_resets_listener(monkeypatch):
    import eol.telegram as tg
    import eol.telegram.notifications as notif

    events = []

    class FakeListener:
        def __init__(self):
            events.append("init")

        def start(self):
            events.append("start")

        def stop(self):
            events.append("stop")

    monkeypatch.setattr(notif, "NotificationListener", FakeListener)
    tg._listener = None
    tg.start()
    assert tg._listener is not None
    tg.start()
    assert events == ["init", "start", "stop", "init", "start"]
    tg.stop()
    assert tg._listener is None
    assert events[-1] == "stop"


def test_launch_telegram_missing_raises(monkeypatch):
    import os
    from eol.telegram.desktop_automation import WindowsBackend
    monkeypatch.setattr(os, "startfile", lambda *a: (_ for _ in ()).throw(FileNotFoundError("no tg")), raising=False)
    with pytest.raises(TelegramNotFound):
        WindowsBackend().launch_telegram()


def test_win32_ctypes_argtypes_configured():
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    from eol.telegram.desktop_automation import _user32 as da_u32
    from eol.telegram.game_detect import _user32 as gd_u32

    u = gd_u32()
    assert u.GetForegroundWindow.restype is wintypes.HWND
    assert u.MonitorFromWindow.restype is wintypes.HMONITOR
    u2 = da_u32()
    assert u2.ShowWindow.argtypes == [wintypes.HWND, ctypes.c_int]
    assert u2.IsIconic.restype is wintypes.BOOL
    assert u2.SetForegroundWindow.restype is wintypes.BOOL
    assert u2.SetFocus.restype is wintypes.HWND
    assert u2.IsWindowVisible.restype is wintypes.BOOL
    assert u2.SendInput.restype is wintypes.UINT
