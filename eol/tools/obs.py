"""Управление записью экрана в OBS Studio (WebSocket v5, хоткеи SendInput, автозапуск)."""
from __future__ import annotations

import base64
import configparser
import ctypes
import hashlib
import json
import logging
import os
import shutil
import socket
import struct
import subprocess
import uuid
from pathlib import Path
from typing import Any

from eol.tools.registry import tool

try:
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import ToolResult  # type: ignore

log = logging.getLogger(__name__)

OBS_EXE_CANDIDATES = (
    Path(r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
    Path(r"C:\Program Files (x86)\obs-studio\bin\64bit\obs64.exe"),
)

OBS_PROCESS_NAMES = {"obs64.exe", "obs32.exe", "obs.exe"}

# Маппинг OBS_KEY_* -> Windows Virtual-Key (VK_*)
_OBS_KEY_MAP: dict[str, int] = {
    "OBS_KEY_BACKSPACE": 0x08,
    "OBS_KEY_TAB": 0x09,
    "OBS_KEY_RETURN": 0x0D,
    "OBS_KEY_ENTER": 0x0D,
    "OBS_KEY_PAUSE": 0x13,
    "OBS_KEY_CAPSLOCK": 0x14,
    "OBS_KEY_ESCAPE": 0x1B,
    "OBS_KEY_SPACE": 0x20,
    "OBS_KEY_PAGEUP": 0x21,
    "OBS_KEY_PAGEDOWN": 0x22,
    "OBS_KEY_END": 0x23,
    "OBS_KEY_HOME": 0x24,
    "OBS_KEY_LEFT": 0x25,
    "OBS_KEY_UP": 0x26,
    "OBS_KEY_RIGHT": 0x27,
    "OBS_KEY_DOWN": 0x28,
    "OBS_KEY_PRINT": 0x2C,
    "OBS_KEY_INSERT": 0x2D,
    "OBS_KEY_DELETE": 0x2E,
    "OBS_KEY_NUMASTERISK": 0x6A,
    "OBS_KEY_NUMPLUS": 0x6B,
    "OBS_KEY_NUMMINUS": 0x6D,
    "OBS_KEY_NUMPERIOD": 0x6E,
    "OBS_KEY_NUMSLASH": 0x6F,
    "OBS_KEY_NUMLOCK": 0x90,
    "OBS_KEY_SCROLLLOCK": 0x91,
    "OBS_KEY_SEMICOLON": 0xBA,
    "OBS_KEY_EQUAL": 0xBB,
    "OBS_KEY_COMMA": 0xBC,
    "OBS_KEY_MINUS": 0xBD,
    "OBS_KEY_PERIOD": 0xBE,
    "OBS_KEY_SLASH": 0xBF,
    "OBS_KEY_ASCIITILDE": 0xC0,
    "OBS_KEY_GRAVE": 0xC0,
    "OBS_KEY_DEAD_GRAVE": 0xC0,
    "OBS_KEY_BRACKETLEFT": 0xDB,
    "OBS_KEY_BACKSLASH": 0xDC,
    "OBS_KEY_BRACKETRIGHT": 0xDD,
    "OBS_KEY_APOSTROPHE": 0xDE,
}
for _c in range(ord("A"), ord("Z") + 1):
    _OBS_KEY_MAP[f"OBS_KEY_{chr(_c)}"] = _c
for _d in range(10):
    _OBS_KEY_MAP[f"OBS_KEY_{_d}"] = 0x30 + _d
    _OBS_KEY_MAP[f"OBS_KEY_NUM{_d}"] = 0x60 + _d
for _fn in range(1, 25):
    _OBS_KEY_MAP[f"OBS_KEY_F{_fn}"] = 0x6F + _fn

_EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
    0x2D, 0x2E, 0x6F, 0x90, 0x5B, 0x5C,
}

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B


def _obs_appdata_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "obs-studio"
    return Path.home() / "AppData" / "Roaming" / "obs-studio"


def _load_ws_config(obs_dir: Path | None = None) -> dict[str, Any]:
    root = obs_dir or _obs_appdata_dir()
    cfg_path = root / "plugin_config" / "obs-websocket" / "config.json"
    cfg: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 4455,
        "password": "",
        "auth_required": False,
        "server_enabled": True,
    }
    if not cfg_path.is_file():
        return cfg
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["port"] = int(raw.get("server_port", 4455))
        cfg["password"] = str(raw.get("server_password") or "")
        cfg["auth_required"] = bool(raw.get("auth_required", False))
        cfg["server_enabled"] = bool(raw.get("server_enabled", True))
    except Exception as e:
        log.debug("failed to read obs-websocket config: %s", e)
    return cfg


def _compute_obs_auth(password: str, salt: str, challenge: str) -> str:
    secret_hash = hashlib.sha256((password + salt).encode("utf-8")).digest()
    secret = base64.b64encode(secret_hash).decode("ascii")
    auth_hash = hashlib.sha256((secret + challenge).encode("utf-8")).digest()
    return base64.b64encode(auth_hash).decode("ascii")


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket connection closed")
        buf.extend(chunk)
    return bytes(buf)


def _ws_send_frame(sock: socket.socket, payload: bytes, opcode: int = 0x1) -> None:
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def _ws_recv_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Читает один WebSocket-фрейм (включая фрагментированные и >125 байт)."""
    fragments: list[bytes] = []
    msg_opcode: int | None = None
    while True:
        b1, b2 = _recv_exact(sock, 2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        mask_key = _recv_exact(sock, 4) if masked else b""
        payload = _recv_exact(sock, length) if length else b""
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        if opcode == 0x9:  # Ping -> Pong (может прийти между фрагментами)
            _ws_send_frame(sock, payload, opcode=0xA)
            continue
        if opcode == 0xA:  # Unsolicited Pong
            continue
        if opcode == 0x8:  # Close
            return opcode, payload
        if opcode != 0x0:
            msg_opcode = opcode
        fragments.append(payload)
        if fin:
            return (msg_opcode if msg_opcode is not None else opcode), b"".join(fragments)


def _ws_recv_json(sock: socket.socket) -> dict[str, Any]:
    opcode, payload = _ws_recv_frame(sock)
    if opcode == 0x8:
        code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 0
        reason = payload[2:].decode("utf-8", errors="replace") if len(payload) > 2 else ""
        if code == 4009:  # AuthenticationFailed
            raise PermissionError("OBS WebSocket authentication failed")
        raise ConnectionError(f"WebSocket closed ({code}): {reason}")
    return json.loads(payload.decode("utf-8"))


def _ws_handshake(sock: socket.socket, host: str, port: int) -> None:
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    req = (
        f"GET / HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode("ascii")
    sock.sendall(req)
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        # по байту: OBS шлёт Hello сразу за заголовками, лишнее прочитать нельзя
        chunk = sock.recv(1)
        if not chunk:
            raise ConnectionError("WebSocket handshake failed: EOF")
        buf.extend(chunk)
        if len(buf) > 16384:
            raise ConnectionError("WebSocket handshake response too large")
    head = bytes(buf).split(b"\r\n\r\n", 1)[0].decode("latin-1")
    status_line = head.splitlines()[0] if head else ""
    if "101" not in status_line:
        raise ConnectionError(f"WebSocket handshake rejected: {status_line}")


def _obs_ws_request(
    request_type: str,
    cfg: dict[str, Any] | None = None,
    timeout: float | None = None,
    connect_timeout: float = 1.5,
) -> dict[str, Any]:
    """Выполняет одиночный запрос к OBS WebSocket v5 и возвращает ответ (op=7)."""
    conf = cfg or _load_ws_config()
    host = str(conf.get("host", "127.0.0.1"))
    port = int(conf.get("port", 4455))
    password = str(conf.get("password", ""))
    read_timeout = timeout if timeout is not None else (10.0 if request_type == "StopRecord" else 3.0)

    sock = socket.create_connection((host, port), timeout=connect_timeout)
    try:
        sock.settimeout(read_timeout)
        _ws_handshake(sock, host, port)

        hello = _ws_recv_json(sock)
        if hello.get("op") != 0:
            raise RuntimeError(f"Expected Hello (op=0), got op={hello.get('op')}")

        identify_d: dict[str, Any] = {
            "rpcVersion": int(hello.get("d", {}).get("rpcVersion", 1)) or 1,
            "eventSubscriptions": 0,
        }
        auth_info = hello.get("d", {}).get("authentication")
        if isinstance(auth_info, dict) and auth_info.get("challenge"):
            if not password:
                raise PermissionError("OBS WebSocket password required")
            identify_d["authentication"] = _compute_obs_auth(
                password,
                str(auth_info.get("salt", "")),
                str(auth_info["challenge"]),
            )

        _ws_send_frame(sock, json.dumps({"op": 1, "d": identify_d}).encode("utf-8"))
        identified = _ws_recv_json(sock)
        if identified.get("op") != 2:
            raise RuntimeError(f"Expected Identified (op=2), got op={identified.get('op')}")

        req_id = uuid.uuid4().hex
        req_msg = {
            "op": 6,
            "d": {"requestType": request_type, "requestId": req_id},
        }
        _ws_send_frame(sock, json.dumps(req_msg).encode("utf-8"))

        while True:
            msg = _ws_recv_json(sock)
            if msg.get("op") == 7 and msg.get("d", {}).get("requestId") == req_id:
                try:
                    _ws_send_frame(sock, b"", opcode=0x8)
                except Exception:
                    pass
                return msg["d"]
    finally:
        try:
            sock.close()
        except Exception:
            pass


def _is_obs_running() -> bool:
    try:
        import psutil
        for proc in psutil.process_iter(["name"]):
            name = (proc.info.get("name") or "").lower()
            if name in OBS_PROCESS_NAMES:
                return True
        return False
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"],
            text=True,
            errors="ignore",
            timeout=2.0,
        )
        return "obs64.exe" in out.lower()
    except Exception:
        return False


def _find_obs_exe() -> Path | None:
    for p in OBS_EXE_CANDIDATES:
        if p.is_file():
            return p
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        p = Path(local_app) / "Programs" / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        if p.is_file():
            return p
    which = shutil.which("obs64.exe")
    if which:
        return Path(which)
    return None


def _parse_hotkey_binding(obs_dir: Path | None, hotkey_name: str) -> dict[str, Any] | None:
    """Ищет первый непустой биндинг `hotkey_name` в basic.ini профилей OBS."""
    root = obs_dir or _obs_appdata_dir()
    profiles_dir = root / "basic" / "profiles"
    if not profiles_dir.is_dir():
        return None

    ini_files = sorted(profiles_dir.glob("*/basic.ini"))
    for ini_path in ini_files:
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str  # сохраняем регистр ключей OBSBasic.*
        try:
            cp.read(ini_path, encoding="utf-8-sig")
        except Exception:
            continue
        if not cp.has_section("Hotkeys"):
            continue
        raw = cp.get("Hotkeys", hotkey_name, fallback="")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        bindings = data.get("bindings") if isinstance(data, dict) else None
        if not isinstance(bindings, list):
            continue
        for b in bindings:
            if isinstance(b, dict) and b.get("key") in _OBS_KEY_MAP:
                return b
    return None


def _send_hotkey_binding(binding: dict[str, Any]) -> None:
    """Отправляет комбинацию клавиш через Win32 SendInput (без смены фокуса)."""
    main_vk = _OBS_KEY_MAP[binding["key"]]
    mods: list[int] = []
    if binding.get("control"):
        mods.append(VK_CONTROL)
    if binding.get("alt"):
        mods.append(VK_MENU)
    if binding.get("shift"):
        mods.append(VK_SHIFT)
    if binding.get("command"):
        mods.append(VK_LWIN)

    sequence: list[tuple[int, bool]] = [(vk, False) for vk in mods]
    sequence.append((main_vk, False))
    sequence.append((main_vk, True))
    sequence.extend((vk, True) for vk in reversed(mods))

    user32 = ctypes.windll.user32
    ulong_ptr = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ulong_ptr),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_ubyte * 32)]  # размер MOUSEINPUT

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]

    arr = (INPUT * len(sequence))()
    for idx, (vk, is_up) in enumerate(sequence):
        flags = 0x0002 if is_up else 0x0000  # KEYEVENTF_KEYUP
        if vk in _EXTENDED_VKS:
            flags |= 0x0001  # KEYEVENTF_EXTENDEDKEY
        scan = user32.MapVirtualKeyW(vk, 0)
        arr[idx].type = 1  # INPUT_KEYBOARD
        arr[idx].union.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)

    sent = user32.SendInput(len(sequence), arr, ctypes.sizeof(INPUT))
    if sent != len(sequence):
        raise OSError(f"SendInput sent {sent}/{len(sequence)} events")


def _launch_obs_recording(exe: Path) -> None:
    subprocess.Popen([str(exe), "--startrecording"], cwd=str(exe.parent))


def _control_obs(
    request_type: str,
    hotkey_names: tuple[str, ...],
    success_speech: str,
    allow_launch: bool = False,
) -> ToolResult:
    cfg = _load_ws_config()
    # 1. Пробуем OBS WebSocket v5 (нулевая потеря фокуса, работает на 2-м мониторе)
    try:
        resp = _obs_ws_request(request_type, cfg=cfg)
        status = resp.get("requestStatus", {})
        if status.get("result"):
            resp_data = resp.get("responseData") or {}
            if request_type == "GetRecordStatus" and resp_data.get("outputActive") is False:
                return ToolResult(False, "Запись не идёт.", {"method": "websocket", "response": resp})
            speech = success_speech
            if request_type == "ToggleRecordPause":
                paused = resp_data.get("outputPaused")
                if paused is False:
                    speech = "Запись продолжена."
            return ToolResult(True, speech, {"method": "websocket", "response": resp})
        code = status.get("code")
        if code == 500:  # OutputRunning
            return ToolResult(True, "Уже записывает.", {"method": "websocket", "code": code})
        if code == 501:  # OutputNotRunning
            return ToolResult(False, "Запись не идёт.", {"method": "websocket", "code": code})
        return ToolResult(False, "Не вышло.", {"method": "websocket", "status": status})
    except PermissionError:
        return ToolResult(False, "Неверный пароль WebSocket в OBS.", {"error": "ws_auth_failed"})
    except (OSError, ConnectionError, RuntimeError) as e:
        log.debug("OBS WebSocket unavailable (%s): %s", request_type, e)

    # 2. Fallback 1: OBS запущен -> хоткей из basic.ini через SendInput
    if _is_obs_running():
        obs_dir = _obs_appdata_dir()
        for hk in hotkey_names:
            binding = _parse_hotkey_binding(obs_dir, hk)
            if binding is not None:
                try:
                    _send_hotkey_binding(binding)
                    return ToolResult(True, success_speech, {"method": "hotkey", "hotkey": hk})
                except Exception as e:
                    log.warning("SendInput hotkey %s failed: %s", hk, e)
                    return ToolResult(False, "Не вышло.", {"error": str(e)})
        return ToolResult(False, "Включи WebSocket в OBS.", {"error": "no_control_channel"})

    # 3. Fallback 2: OBS не запущен -> запускаем obs64.exe --startrecording
    if allow_launch:
        exe = _find_obs_exe()
        if exe is None:
            return ToolResult(False, "OBS не найден.", {"error": "obs_not_found"})
        try:
            _launch_obs_recording(exe)
            return ToolResult(True, "Запускаю OBS.", {"method": "launch", "exe": str(exe)})
        except Exception as e:
            return ToolResult(False, "Не вышло.", {"error": str(e)})

    return ToolResult(False, "OBS не запущен.", {"error": "obs_not_running"})


@tool(
    "obs_start_recording",
    "Начать запись экрана в OBS Studio.",
    fast_patterns=[r"^(?:пожалуйста\s+)?(начни|запусти|включи|старт)\s+запис\w*"],
)
def obs_start_recording() -> ToolResult:
    return _control_obs(
        "StartRecord",
        ("OBSBasic.StartRecording",),
        "Запись пошла.",
        allow_launch=True,
    )


@tool(
    "obs_stop_recording",
    "Остановить запись экрана в OBS Studio.",
    fast_patterns=[
        r"^(?:пожалуйста\s+)?(останов\w*|стоп\w*|выключ\w*|отключ\w*|законч\w*|заверш\w*|прекрат\w*|закрой\w*)\s+(?:мне\s+)?(?:эту\s+)?запис\w*"
    ],
)
def obs_stop_recording() -> ToolResult:
    return _control_obs(
        "StopRecord",
        ("OBSBasic.StopRecording",),
        "Запись остановлена.",
        allow_launch=False,
    )


@tool(
    "obs_pause_recording",
    "Поставить запись OBS на паузу или возобновить.",
    fast_patterns=[r"^(?:пожалуйста\s+)?(пауз\w*|приостанови|продолжи)\s+запис\w*"],
)
def obs_pause_recording() -> ToolResult:
    return _control_obs(
        "ToggleRecordPause",
        ("OBSBasic.PauseRecording", "OBSBasic.UnpauseRecording"),
        "Пауза.",
        allow_launch=False,
    )
