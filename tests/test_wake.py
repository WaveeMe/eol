import subprocess
from datetime import datetime
from eol.tools import wake


class R:
    def __init__(self, rc=0, out=""):
        self.returncode, self.stdout, self.stderr = rc, out, ""


def test_non_windows(monkeypatch):
    monkeypatch.setattr(wake, "_is_windows", lambda: False)
    assert wake.create_wake_task(1, datetime.now()) is False
    assert wake.check_wake_timers_enabled() is None


def test_xml_wake_to_run():
    x = wake.build_task_xml(datetime(2026, 12, 9, 7, 30))
    assert "<WakeToRun>true</WakeToRun>" in x and "2026-12-09T07:30:00" in x


def test_create_delete(monkeypatch):
    calls = []
    monkeypatch.setattr(wake, "_is_windows", lambda: True)
    monkeypatch.setattr(wake, "_run", lambda c: calls.append(c) or R())
    assert wake.create_wake_task(5, datetime(2026, 12, 9, 7, 30))
    assert calls[0][:4] == ["schtasks", "/create", "/tn", "EolWake_5"]
    assert wake.delete_wake_task(5)
    assert calls[1][:2] == ["schtasks", "/delete"]


def test_create_fail(monkeypatch):
    monkeypatch.setattr(wake, "_is_windows", lambda: True)
    monkeypatch.setattr(wake, "_run", lambda c: R(1))
    assert wake.create_wake_task(5, datetime.now()) is False


def _out(ac, dc):
    return (f"  Possible Setting Index: 000\n  Current AC Power Setting Index: 0x{ac:08x}\n"
            f"  Current DC Power Setting Index: 0x{dc:08x}\n")


def test_check(monkeypatch):
    monkeypatch.setattr(wake, "_is_windows", lambda: True)
    monkeypatch.setattr(wake, "_run", lambda c: R(0, _out(0, 0)))
    assert wake.check_wake_timers_enabled() is False
    monkeypatch.setattr(wake, "_run", lambda c: R(0, _out(1, 0)))
    assert wake.check_wake_timers_enabled() is True
    monkeypatch.setattr(wake, "_run", lambda c: R(0, "nothing"))
    assert wake.check_wake_timers_enabled() is None
    monkeypatch.setattr(wake, "_run", lambda c: R(1, ""))
    assert wake.check_wake_timers_enabled() is None


def test_enable(monkeypatch):
    calls = []
    monkeypatch.setattr(wake, "_is_windows", lambda: True)
    monkeypatch.setattr(wake, "_run", lambda c: calls.append(c) or R())
    assert wake.enable_wake_timers()
    assert len(calls) == 3 and "RTCWAKE" in calls[0]


def test_hint():
    assert "таймеры пробуждения" in wake.wake_hint()
