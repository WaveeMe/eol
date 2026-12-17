"""Тесты для eol.tools.obs (WebSocket v5, basic.ini хоткеи, автозапуск obs64.exe)."""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import threading
from pathlib import Path

import pytest

from eol.tools import obs, registry


def _ws_server_send(conn: socket.socket, payload: dict) -> None:
    data = json.dumps(payload).encode("utf-8")
    header = bytearray([0x81])
    if len(data) < 126:
        header.append(len(data))
    else:
        header.append(126)
        header.extend(struct.pack("!H", len(data)))
    conn.sendall(bytes(header) + data)


def _ws_server_recv(conn: socket.socket) -> tuple[int, bytes]:
    b1, b2 = obs._recv_exact(conn, 2)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", obs._recv_exact(conn, 2))[0]
    mask = obs._recv_exact(conn, 4) if masked else b""
    payload = obs._recv_exact(conn, length) if length else b""
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload


def _run_mock_obs_ws_server(
    password: str,
    response_status: dict,
    response_data: dict | None = None,
    send_ping: bool = False,
    pre_events: list[dict] | None = None,
    fragment_response: bool = False,
):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    received: dict = {}

    def _worker():
        conn, _ = srv.accept()
        try:
            buf = b""
            while b"\r\n\r\n" not in buf:
                buf += conn.recv(4096)
            headers = buf.decode("latin-1")
            key_line = [l for l in headers.splitlines() if l.lower().startswith("sec-websocket-key:")][0]
            ws_key = key_line.split(":", 1)[1].strip()
            accept = base64.b64encode(
                hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode("ascii")
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )

            salt = "testsalt123"
            challenge = "testchallenge456"
            hello: dict = {"obsWebSocketVersion": "5.4.2", "rpcVersion": 1}
            if password:
                hello["authentication"] = {"salt": salt, "challenge": challenge}
            _ws_server_send(conn, {"op": 0, "d": hello})

            op, payload = _ws_server_recv(conn)
            assert op == 1
            ident = json.loads(payload.decode("utf-8"))
            received["identify"] = ident
            if password:
                expected_auth = obs._compute_obs_auth(password, salt, challenge)
                assert ident["d"]["authentication"] == expected_auth

            _ws_server_send(conn, {"op": 2, "d": {"negotiatedRpcVersion": 1}})

            op, payload = _ws_server_recv(conn)
            assert op == 1
            req = json.loads(payload.decode("utf-8"))
            received["request"] = req

            if send_ping:
                conn.sendall(bytes([0x89, 0x04]) + b"ping")
                pong_op, pong_payload = _ws_server_recv(conn)
                assert pong_op == 0xA
                assert pong_payload == b"ping"

            for ev in (pre_events or []):
                _ws_server_send(conn, ev)

            req_d = req["d"]
            resp_obj = {
                "op": 7,
                "d": {
                    "requestType": req_d["requestType"],
                    "requestId": req_d["requestId"],
                    "requestStatus": response_status,
                    "responseData": response_data or {},
                },
            }
            if fragment_response:
                raw = json.dumps(resp_obj).encode("utf-8")
                mid = len(raw) // 2
                for idx, chunk in enumerate((raw[:mid], raw[mid:])):
                    b0 = 0x01 if idx == 0 else 0x80
                    hdr = bytearray([b0])
                    if len(chunk) < 126:
                        hdr.append(len(chunk))
                    else:
                        hdr.append(126)
                        hdr.extend(struct.pack("!H", len(chunk)))
                    conn.sendall(bytes(hdr) + chunk)
            else:
                _ws_server_send(conn, resp_obj)
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return port, t, received


def test_tools_registered():
    tools = registry.get_all()
    assert "obs_start_recording" in tools
    assert "obs_stop_recording" in tools
    assert "obs_pause_recording" in tools


def test_load_ws_config(tmp_path: Path):
    ws_dir = tmp_path / "plugin_config" / "obs-websocket"
    ws_dir.mkdir(parents=True)
    (ws_dir / "config.json").write_text(
        json.dumps(
            {
                "server_enabled": True,
                "server_port": 4466,
                "auth_required": True,
                "server_password": "secret",
            }
        ),
        encoding="utf-8",
    )
    cfg = obs._load_ws_config(tmp_path)
    assert cfg["port"] == 4466
    assert cfg["password"] == "secret"
    assert cfg["auth_required"] is True
    assert cfg["server_enabled"] is True


def test_ws_v5_handshake_auth_and_start_record(monkeypatch):
    port, t, received = _run_mock_obs_ws_server(
        password="my_obs_password",
        response_status={"result": True, "code": 100},
        send_ping=True,
    )
    monkeypatch.setattr(
        obs,
        "_load_ws_config",
        lambda: {"host": "127.0.0.1", "port": port, "password": "my_obs_password"},
    )
    res = obs.obs_start_recording()
    t.join(timeout=2.0)
    assert res.ok is True
    assert res.speech == "Запись пошла."
    assert res.data["method"] == "websocket"
    assert received["request"]["d"]["requestType"] == "StartRecord"


def test_ws_v5_pause_resume_and_not_running(monkeypatch):
    port, t, _ = _run_mock_obs_ws_server(
        password="",
        response_status={"result": True, "code": 100},
        response_data={"outputPaused": False},
    )
    monkeypatch.setattr(
        obs,
        "_load_ws_config",
        lambda: {"host": "127.0.0.1", "port": port, "password": ""},
    )
    res = obs.obs_pause_recording()
    t.join(timeout=2.0)
    assert res.ok is True
    assert res.speech == "Запись продолжена."

    port2, t2, _ = _run_mock_obs_ws_server(
        password="",
        response_status={"result": False, "code": 501},
    )
    monkeypatch.setattr(
        obs,
        "_load_ws_config",
        lambda: {"host": "127.0.0.1", "port": port2, "password": ""},
    )
    res2 = obs.obs_stop_recording()
    t2.join(timeout=2.0)
    assert res2.ok is False
    assert res2.speech == "Запись не идёт."


def test_parse_hotkey_binding_handles_percent_interpolation(tmp_path: Path):
    prof = tmp_path / "basic" / "profiles" / "Безымянный"
    prof.mkdir(parents=True)
    (prof / "basic.ini").write_text(
        "[Output]\n"
        "FilenameFormatting=%CCYY-%MM-%DD %hh-%mm-%ss\n\n"
        "[Hotkeys]\n"
        'OBSBasic.SaveReplayBuffer={"bindings":[]}\n'
        'OBSBasic.StartRecording={"bindings":[{"key":"OBS_KEY_F9","control":true,"shift":true}]}\n',
        encoding="utf-8",
    )
    b = obs._parse_hotkey_binding(tmp_path, "OBSBasic.StartRecording")
    assert b == {"key": "OBS_KEY_F9", "control": True, "shift": True}
    assert obs._parse_hotkey_binding(tmp_path, "OBSBasic.SaveReplayBuffer") is None


def test_hotkey_fallback_when_ws_down_and_obs_running(monkeypatch, tmp_path: Path):
    prof = tmp_path / "basic" / "profiles" / "Main"
    prof.mkdir(parents=True)
    (prof / "basic.ini").write_text(
        '[Hotkeys]\nOBSBasic.StopRecording={"bindings":[{"key":"OBS_KEY_F10","alt":true}]}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(obs, "_obs_appdata_dir", lambda: tmp_path)
    monkeypatch.setattr(obs, "_obs_ws_request", lambda *a, **kw: (_ for _ in ()).throw(ConnectionRefusedError()))
    monkeypatch.setattr(obs, "_is_obs_running", lambda: True)

    sent = []
    monkeypatch.setattr(obs, "_send_hotkey_binding", lambda b: sent.append(b))

    res = obs.obs_stop_recording()
    assert res.ok is True
    assert res.speech == "Запись остановлена."
    assert res.data["method"] == "hotkey"
    assert sent == [{"key": "OBS_KEY_F10", "alt": True}]


def test_send_hotkey_binding_uses_send_input(monkeypatch):
    import ctypes
    import types

    calls = []

    class FakeUser32:
        def MapVirtualKeyW(self, vk, map_type):
            return vk

        def SendInput(self, n, arr, size):
            for i in range(n):
                ki = arr[i].union.ki
                calls.append((ki.wVk, ki.dwFlags))
            return n

    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=FakeUser32()), raising=False)
    obs._send_hotkey_binding({"key": "OBS_KEY_F9", "control": True})
    assert calls == [
        (obs.VK_CONTROL, 0),
        (0x78, 0),
        (0x78, 2),
        (obs.VK_CONTROL, 2),
    ]


def test_launch_fallback_when_obs_not_running(monkeypatch, tmp_path: Path):
    fake_exe = tmp_path / "bin" / "64bit" / "obs64.exe"
    fake_exe.parent.mkdir(parents=True)
    fake_exe.write_bytes(b"")

    monkeypatch.setattr(obs, "_obs_ws_request", lambda *a, **kw: (_ for _ in ()).throw(ConnectionRefusedError()))
    monkeypatch.setattr(obs, "_is_obs_running", lambda: False)
    monkeypatch.setattr(obs, "_find_obs_exe", lambda: fake_exe)

    launched = []
    monkeypatch.setattr(obs.subprocess, "Popen", lambda cmd, cwd=None: launched.append((cmd, cwd)))

    res = obs.obs_start_recording()
    assert res.ok is True
    assert res.speech == "Запускаю OBS."
    assert launched == [([str(fake_exe), "--startrecording"], str(fake_exe.parent))]

    res_stop = obs.obs_stop_recording()
    assert res_stop.ok is False
    assert res_stop.speech == "OBS не запущен."


def test_hint_when_obs_running_no_ws_no_hotkey(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(obs, "_obs_appdata_dir", lambda: tmp_path)
    monkeypatch.setattr(obs, "_obs_ws_request", lambda *a, **kw: (_ for _ in ()).throw(ConnectionRefusedError()))
    monkeypatch.setattr(obs, "_is_obs_running", lambda: True)

    res = obs.obs_start_recording()
    assert res.ok is False
    assert res.speech == "Включи WebSocket в OBS."


def test_ws_v5_stop_record_with_interleaved_events_extended_and_fragmented(monkeypatch):
    long_path = "D:/Videos/" + ("a" * 180) + ".mp4"
    events = [
        {
            "op": 5,
            "d": {
                "eventType": "RecordStateChanged",
                "eventData": {"outputActive": False, "outputState": "OBS_WEBSOCKET_OUTPUT_STOPPING", "pad": "x" * 160},
            },
        },
        {
            "op": 5,
            "d": {
                "eventType": "RecordStateChanged",
                "eventData": {"outputActive": False, "outputState": "OBS_WEBSOCKET_OUTPUT_STOPPED"},
            },
        },
    ]
    port, t, received = _run_mock_obs_ws_server(
        password="",
        response_status={"result": True, "code": 100},
        response_data={"outputPath": long_path},
        pre_events=events,
        fragment_response=True,
    )
    monkeypatch.setattr(
        obs,
        "_load_ws_config",
        lambda: {"host": "127.0.0.1", "port": port, "password": ""},
    )
    res = obs.obs_stop_recording()
    t.join(timeout=2.0)
    assert res.ok is True
    assert res.speech == "Запись остановлена."
    assert received["request"]["d"]["requestType"] == "StopRecord"
    assert res.data["response"]["responseData"]["outputPath"] == long_path


def test_ws_v5_get_record_status_inactive_and_stop_timeout(monkeypatch):
    port, t, _ = _run_mock_obs_ws_server(
        password="",
        response_status={"result": True, "code": 100},
        response_data={"outputActive": False},
    )
    monkeypatch.setattr(
        obs,
        "_load_ws_config",
        lambda: {"host": "127.0.0.1", "port": port, "password": ""},
    )
    res = obs._control_obs("GetRecordStatus", (), "Идёт запись.")
    t.join(timeout=2.0)
    assert res.ok is False
    assert res.speech == "Запись не идёт."

    # Проверяем, что StopRecord ставит таймаут >= 10.0s
    timeouts = []
    real_create = obs.socket.create_connection

    class _FakeSock:
        def settimeout(self, val):
            timeouts.append(val)

        def sendall(self, data):
            pass

        def recv(self, n):
            raise ConnectionError("stop")

        def close(self):
            pass

    monkeypatch.setattr(obs.socket, "create_connection", lambda *a, **kw: _FakeSock())
    with pytest.raises(ConnectionError):
        obs._obs_ws_request("StopRecord", cfg={"host": "127.0.0.1", "port": 4455, "password": ""})
    assert timeouts and timeouts[0] >= 10.0
    monkeypatch.setattr(obs.socket, "create_connection", real_create)


def test_obs_stop_fast_patterns():
    import re
    patterns = registry.get_all()["obs_stop_recording"].fast_patterns
    for phrase in ("заверши запись", "закрой запись", "останови запись", "закончи запись", "отключи запись"):
        assert any(re.search(p, phrase) for p in patterns), phrase
