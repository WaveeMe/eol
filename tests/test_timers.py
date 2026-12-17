import sqlite3
from datetime import datetime

import pytest
from eol.tools import timers, wake
from eol.core.contracts import hotkey_interceptors

T0 = datetime(2026, 12, 8, 12, 0, 0).timestamp()


class FakeSched:
    def __init__(self):
        self.jobs = {}

    def add_job(self, func, trigger, run_date=None, args=None, id=None, **kw):
        self.jobs[id] = (func, run_date, args)

    def remove_job(self, id):
        self.jobs.pop(id)


class Clock:
    t = T0


@pytest.fixture(autouse=True)
def env(monkeypatch):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    monkeypatch.setattr(timers, "_conn", lambda: (conn.execute(timers._SCHEMA), conn)[1])
    sched = FakeSched()
    monkeypatch.setattr(timers, "_get_scheduler", lambda: sched)
    Clock.t = T0
    monkeypatch.setattr(timers, "_now", lambda: Clock.t)
    said = []
    monkeypatch.setattr(timers, "_say", said.append)
    events = []
    monkeypatch.setattr(timers.bus, "emit", lambda e, p=None: events.append((e, p)))
    monkeypatch.setattr(timers, "_play_wav_blocking", lambda d: Clock.__dict__.get("x") or __import__("time").sleep(0.01))
    monkeypatch.setattr(timers, "_raise_volume", lambda: None)
    monkeypatch.setattr(timers, "_restore_volume", lambda: None)
    wakes = []
    monkeypatch.setattr(wake, "_is_windows", lambda: True)
    monkeypatch.setattr(wake, "_run", lambda c: wakes.append(c) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    yield type("E", (), {"sched": sched, "said": said, "events": events, "wakes": wakes})
    timers.stop_ring()


@pytest.mark.parametrize("text,sec", [
    ("10 минут", 600), ("через час", 3600), ("полтора часа", 5400), ("полчаса", 1800),
    ("пять минут", 300), ("двадцать три минуты", 1380), ("1 час 20 минут", 4800),
    ("два с половиной часа", 9000), ("30 секунд", 30), ("через двадцать пять минут", 1500),
])
def test_duration(text, sec):
    assert timers.parse_duration(text) == sec


def test_duration_none():
    assert timers.parse_duration("привет") is None


@pytest.mark.parametrize("text,h,m,dayoff", [
    ("в 7:30", 7, 30, 1), ("в семь тридцать", 7, 30, 1), ("в 8 вечера", 20, 0, 0),
    ("в 14:15", 14, 15, 0), ("в полдень", 12, 0, 1), ("завтра в 6 утра", 6, 0, 1),
    ("в 7 часов 15 минут", 7, 15, 1),
])
def test_clock(text, h, m, dayoff):
    r = datetime.fromtimestamp(timers.parse_clock(text, T0))
    assert (r.hour, r.minute) == (h, m)
    assert (r.date() - datetime.fromtimestamp(T0).date()).days == dayoff


def test_parse_when():
    assert timers.parse_when("через час", T0) == T0 + 3600
    assert timers.parse_when("абракадабра", T0) is None


def test_set_timer_and_fire(env):
    r = timers.set_timer("10 минут")
    assert r.ok and "10 минут" in r.speech
    tid = r.data["id"]
    assert f"eol_timer_{tid}" in env.sched.jobs
    Clock.t += 600
    timers._fire(tid)
    assert timers.is_ringing()
    assert env.events[0][0] == "alarm_ring" and env.events[0][1]["kind"] == "timer"
    assert timers.list_timers().data["items"] == []


def test_interceptor_stops(env):
    tid = timers.set_timer("1 минута").data["id"]
    timers._fire(tid)
    assert timers.ring_interceptor in hotkey_interceptors
    assert timers.ring_interceptor("short") is True
    assert not timers.is_ringing()
    assert ("alarm_stop", {}) in env.events
    assert timers.ring_interceptor("short") is False


def test_reminder_voice_only(env):
    tid = timers.set_reminder("позвонить Саше", "через час").data["id"]
    timers._fire(tid)
    assert env.said == ["Напоминание: позвонить Саше."]
    assert not timers.is_ringing()
    assert not any(e[0] == "alarm_ring" for e in env.events)


def test_alarm_wake_task(env):
    r = timers.set_alarm("в 7:30")
    assert r.ok and r.data["wake_task"]
    assert env.wakes and env.wakes[0][1] == "/create"
    timers.cancel_alarm()
    assert any(c[1] == "/delete" for c in env.wakes)


def test_alarm_hint_when_disabled(env, monkeypatch):
    monkeypatch.setattr(wake, "check_wake_timers_enabled", lambda: False)
    r = timers.set_alarm("в 7:30")
    assert "таймеры пробуждения" in r.speech


def test_list_cancel(env):
    a = timers.set_timer("5 минут", label="чай").data["id"]
    b = timers.set_timer("20 минут").data["id"]
    assert len(timers.list_timers().data["items"]) == 2
    assert timers.cancel_timer().data["error"] == "ambiguous"
    assert timers.cancel_timer(label="чай").ok
    assert f"eol_timer_{a}" not in env.sched.jobs
    assert timers.cancel_timer(id=999).data["error"] == "not_found"
    assert timers.cancel_timer().ok
    assert timers.list_timers().data["items"] == []
    assert timers.cancel_timer().data["error"] == "none"


def test_time_left(env):
    assert "Ничего" in timers.time_left().speech
    timers.set_timer("10 минут")
    Clock.t += 90
    r = timers.time_left()
    assert "8 минут" in r.speech and r.data["seconds_left"] == 510


def test_load_pending(env):
    fut = timers.set_timer("1 час").data["id"]
    rem = timers.set_reminder("выключить плиту", "через 5 минут").data["id"]
    late_t = timers.set_timer("5 минут").data["id"]
    old_t = timers.set_timer("1 минута").data["id"]
    env.sched.jobs.clear()
    Clock.t += 400  # напоминание и таймер на 5 минут просрочены, 1 мин — тоже (400 с > 300)
    # сделаем «очень старый» таймер
    Clock.t += 1000
    assert timers.load_pending() == 4
    assert any("выключить плиту" in s for s in env.said)
    assert f"eol_timer_{fut}" in env.sched.jobs          # будущий пересоздан
    assert timers._get(rem)[4] == "done"
    assert timers._get(old_t)[4] == "missed"             # давно просрочен — не звоним
    assert not timers.is_ringing()


def test_load_pending_recent_rings(env):
    t = timers.set_timer("1 минута").data["id"]
    Clock.t += 120
    timers.load_pending()
    assert timers.is_ringing()


def test_melody_wav_ramps():
    import wave, io
    quiet, loud = timers.build_melody_wav(0.1), timers.build_melody_wav(1.0)
    def peak(b):
        w = wave.open(io.BytesIO(b)); d = w.readframes(w.getnframes())
        import numpy as np
        return int(np.abs(np.frombuffer(d, dtype="<i2")).max())
    assert peak(loud) > peak(quiet) * 5


def test_registered():
    from eol.tools import registry
    names = registry.get_all()
    for n in ("set_reminder", "set_timer", "set_alarm", "list_reminders", "list_timers",
              "list_alarms", "cancel_reminder", "cancel_timer", "cancel_alarm", "time_left"):
        assert n in names


def test_ring_stop_event_not_reused(env):
    timers.start_ring(1, "timer", "первый")
    ev1 = timers._ring_stop
    assert ev1 is not None and not ev1.is_set()
    assert timers.stop_ring(join=False) is True
    assert ev1.is_set()
    timers.start_ring(2, "timer", "второй")
    ev2 = timers._ring_stop
    assert ev2 is not None and ev2 is not ev1
    assert ev1.is_set() and not ev2.is_set()
