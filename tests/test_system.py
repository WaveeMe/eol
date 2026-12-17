import datetime as dt
import pytest
from eol.tools import system as s


class FakeEP:
    def __init__(self, vol=0.3, mute=False):
        self.vol, self.mute = vol, mute

    def GetMasterVolumeLevelScalar(self): return self.vol
    def SetMasterVolumeLevelScalar(self, v, ctx): self.vol = v
    def GetMute(self): return int(self.mute)
    def SetMute(self, f, ctx): self.mute = bool(f)


@pytest.fixture
def ep(monkeypatch):
    e = FakeEP()
    monkeypatch.setattr(s, "_endpoint", lambda: e)
    return e


def test_set_volume_clamp_unmutes(ep):
    ep.mute = True
    r = s.set_volume(150)
    assert r.data["volume"] == 100 and ep.vol == 1.0 and not ep.mute


def test_change_volume(ep):
    assert s.change_volume(-50).data["volume"] == 0
    assert s.change_volume(20).data["volume"] == 20


def test_mute_toggle(ep):
    assert s.mute().data["mute"] is True
    assert s.mute(False).data["mute"] is False


def test_alarm_save_restore(ep):
    ep.vol, ep.mute = 0.1, True
    st = s.raise_volume_for_alarm(70)
    assert ep.vol == 0.7 and not ep.mute
    s.restore_volume_state(st)
    assert abs(ep.vol - 0.1) < 1e-9 and ep.mute


def test_power_deferred(monkeypatch):
    ran = []
    monkeypatch.setattr(s, "_run_power", ran.append)
    r = s.power("shutdown")
    assert r.speech == "Выключаю." and ran == []
    assert s.has_pending_power()
    assert s.execute_pending_power() == "shutdown" and ran == ["shutdown"]
    assert s.execute_pending_power() is None and ran == ["shutdown"]


def test_power_bad():
    assert not s.power("explode").ok


def test_run_power_commands(monkeypatch):
    import subprocess
    cmds = []
    monkeypatch.setattr(subprocess, "Popen", lambda c: cmds.append(c))
    s._run_power("restart")
    s._run_power("sleep")
    assert cmds[0] == ["shutdown", "/r", "/t", "0"] and "powrprof.dll" in cmds[1][1]


@pytest.mark.parametrize("h,m,exp", [
    (20, 45, "Без четверти девять вечера."),
    (4, 45, "Без четверти пять утра."),
    (11, 45, "Без четверти двенадцать дня."),
    (17, 45, "Без четверти шесть вечера."),
    (23, 45, "Без четверти двенадцать ночи."),
    (9, 15, "Четверть десятого утра."),
    (11, 30, "Половина двенадцатого утра."),
    (21, 0, "Ровно девять вечера."),
    (0, 0, "Полночь."),
    (12, 0, "Полдень."),
    (15, 7, "Три часа семь минут дня."),
    (1, 21, "Один час двадцать одна минута ночи."),
    (18, 12, "Шесть часов двенадцать минут вечера."),
])
def test_time_phrase(h, m, exp):
    assert s.time_phrase(dt.datetime(2026, 1, 1, h, m)) == exp


def test_date_phrase():
    assert s.date_phrase(dt.date(2026, 12, 8)) == "Сегодня вторник, восьмое декабря."


def test_get_time_tool(monkeypatch):
    monkeypatch.setattr(s, "_now", lambda: dt.datetime(2026, 1, 1, 20, 45))
    assert s.get_time().speech.startswith("Без четверти")


def test_gpu_temp_tool(monkeypatch):
    monkeypatch.setattr(s, "_query_nvidia_smi", lambda: (54, 12, 1458, 8188))
    r = s.gpu_temp()
    assert r.ok and r.speech == "54 градуса." and r.data["temp_c"] == 54

    monkeypatch.setattr(s, "_query_nvidia_smi", lambda: None)
    r2 = s.gpu_temp()
    assert not r2.ok and "недоступен" in r2.speech.lower()


def test_gpu_load_memory_and_cpu_load(monkeypatch):
    monkeypatch.setattr(s, "_query_nvidia_smi", lambda: (62, 14, 2150, 8192))
    rl = s.gpu_load()
    assert rl.ok and rl.speech == "14 процентов." and rl.data["util_pct"] == 14
    rm = s.gpu_memory()
    assert rm.ok and rm.speech == "2.1 из 8 гигабайт." and rm.data["mem_used_mb"] == 2150

    monkeypatch.setattr(s, "_query_nvidia_smi", lambda: None)
    assert not s.gpu_load().ok
    assert not s.gpu_memory().ok

    monkeypatch.setattr(s, "_query_cpu_ram", lambda: (18, 54))
    rc = s.cpu_load()
    assert rc.ok and rc.speech == "Процессор 18 процентов, память 54." and rc.data == {"cpu_pct": 18, "ram_pct": 54}

    monkeypatch.setattr(s, "_query_cpu_ram", lambda: None)
    assert not s.cpu_load().ok


def test_endpoint_supports_new_pycaw_audio_device(monkeypatch):
    import sys
    from types import SimpleNamespace
    fake_ep = SimpleNamespace(GetMasterVolumeLevelScalar=lambda: 0.42)
    fake_pycaw = SimpleNamespace(
        AudioUtilities=SimpleNamespace(GetSpeakers=lambda: SimpleNamespace(EndpointVolume=fake_ep)),
        IAudioEndpointVolume=SimpleNamespace(_iid_="iid"),
    )
    fake_comtypes = SimpleNamespace(CoInitialize=lambda: None, CLSCTX_ALL=1)
    monkeypatch.setitem(sys.modules, "comtypes", fake_comtypes)
    monkeypatch.setitem(sys.modules, "pycaw", SimpleNamespace(pycaw=fake_pycaw))
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", fake_pycaw)
    assert s._endpoint() is fake_ep
