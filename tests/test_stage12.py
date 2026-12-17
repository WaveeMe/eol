"""Этап 12: нормализация конфига, звуки «ветра», перебинд клавиши, автозапуск."""
import sys
import types
import wave

import numpy as np

from eol.audio import sounds
from eol.core import config as C
from eol.core.events import bus


def test_normalize_flat_ui_keys():
    d = C.normalize({"hotkey": "f9", "hotkey_mode": "toggle", "voice": "eugene",
                     "microphone": "Mic", "audio": {"sample_rate": 16000}})
    assert d["hotkey"] == {"key": "f9", "mode": "toggle"}
    assert d["tts"]["speaker"] == "eugene" and d["audio"] == {"sample_rate": 16000, "input_device": "Mic"}
    assert "voice" not in d and C.flat_view(d)["hotkey"] == "f9"


def test_save_config_keeps_hotkey_options_and_emits(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CONFIG_PATH", tmp_path / "c.yaml")
    old = dict(C.cfg)
    try:
        C.cfg.clear()
        C.cfg.update({"hotkey": {"key": "right alt", "hold_threshold_ms": 250}})
        got = []
        bus.on("config_changed", got.append)
        C.save_config({"hotkey": "ctrl+f9", "voice": "aidar"})
        assert C.cfg["hotkey"] == {"key": "ctrl+f9", "hold_threshold_ms": 250}
        assert C.cfg["tts"]["speaker"] == "aidar" and got
        assert C.load_config(tmp_path / "c.yaml")["hotkey"]["key"] == "ctrl+f9"
        bus.off("config_changed", got.append)
    finally:
        C.cfg.clear()
        C.cfg.update(old)


def test_sounds_generated_and_valid(tmp_path):
    d = sounds.ensure_sounds(tmp_path)
    for n in sounds.NAMES:
        with wave.open(str(d / f"{n}.wav")) as w:
            assert w.getnchannels() == 1 and 0.2 < w.getnframes() / w.getframerate() < 0.5
    a = sounds.make_wind(True)
    assert a.dtype == np.float32 and abs(a[0]) < 0.05 and abs(a[-1]) < 0.05 and np.max(np.abs(a)) <= 0.71


def test_sounds_switch_and_play(monkeypatch, tmp_path):
    played = []
    monkeypatch.setattr(sounds, "_play_file", played.append)
    monkeypatch.setattr(sounds, "sounds_dir", lambda: tmp_path)
    monkeypatch.setattr(sounds, "enabled", lambda: False)
    assert sounds.play_start() is False and not played
    monkeypatch.setattr(sounds, "enabled", lambda: True)
    sounds._path_cache.clear()
    assert sounds.play_end() is True and played[0].name == "wind_end.wav"
    assert (tmp_path, "wind_end") in sounds._path_cache


def test_listener_rebind(monkeypatch):
    from eol.input.hotkey import HotkeyListener, HotkeyStateMachine
    hooks, unhooks = [], []
    kb = types.SimpleNamespace(hook_key=lambda k, cb, suppress: hooks.append(k) or k,
                               unhook=unhooks.append)
    lst = HotkeyListener(HotkeyStateMachine(subscribe=False), key="f9")
    lst._kb = kb
    lst._bind()
    lst.rebind("ctrl+f10")
    assert unhooks == ["f9"] and hooks[-1] == "f10" and lst.key == "ctrl+f10"


def test_save_config_deep_merge_and_unload_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CONFIG_PATH", tmp_path / "c.yaml")
    old = dict(C.cfg)
    try:
        C.cfg.clear()
        C.cfg.update({"stt": {"threads": 4}, "user_name": "сэр"})
        C.save_config({"unload_timeout_min": 5, "user_name": "Алекс"})
        assert C.cfg["stt"] == {"threads": 4}
        assert C.cfg["power"]["unload_after_s"] == 300
        assert "unload_timeout_min" not in C.cfg
        assert C.cfg["user_name"] == "Алекс"
    finally:
        C.cfg.clear()
        C.cfg.update(old)


def test_autostart_cmd_and_errors(monkeypatch):
    from eol.tools import system
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Eol\Eol.exe")
    assert system._autostart_cmd() == r'"C:\Eol\Eol.exe"'
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=1, stderr="Отказано в доступе", stdout="")

    monkeypatch.setattr(system.subprocess, "run", fake_run)
    monkeypatch.setattr(system, "is_admin", lambda: False)
    try:
        system.enable_autostart()
        assert False
    except RuntimeError as e:
        assert "администратора" in str(e)
    assert "/RL" in calls[0] and "HIGHEST" in calls[0] and r'"C:\Eol\Eol.exe"' in calls[0]


def test_key_capture_signal(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import time
    from PySide6.QtWidgets import QApplication
    from eol.ui._compat import KeyCapture
    app = QApplication.instance() or QApplication([])
    got = []
    kc = KeyCapture(capture_fn=lambda t: "right alt")
    kc.captured.connect(got.append)
    assert kc.capture()
    for _ in range(50):
        app.processEvents()
        if got:
            break
        time.sleep(0.02)
    assert got == ["right alt"]


def test_normalize_and_flat_view_linger_and_console():
    d = C.normalize({"overlay_linger_s": 15, "show_console": True})
    assert d["ui"]["overlay_linger_s"] == 15
    assert d["debug"]["show_console"] is True
    fv = C.flat_view(d)
    assert fv["overlay_linger_s"] == 15
    assert fv["show_console"] is True
