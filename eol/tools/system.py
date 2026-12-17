"""Системные инструменты: громкость, питание, время/дата."""
from __future__ import annotations

import datetime as _dt
import random
import subprocess
import threading

from eol.core.events import bus

try:
    from eol.tools.registry import tool
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import tool, ToolResult  # type: ignore

# ---------------------------------------------------------------- громкость

def _endpoint():
    """IAudioEndpointVolume через pycaw (лениво, только Windows)."""
    from ctypes import POINTER, cast
    import comtypes
    from comtypes import CLSCTX_ALL
    try:
        # COM инициализируется на импорте только в главном потоке; громкость зовут
        # из потоков обработки, планировщика и будильника
        comtypes.CoInitialize()
    except Exception:
        pass
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):
        return dev.EndpointVolume
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _clamp(v: float) -> int:
    return max(0, min(100, int(round(v))))


def get_volume() -> int:
    return _clamp(_endpoint().GetMasterVolumeLevelScalar() * 100)


def _apply_volume(level: int) -> None:
    _endpoint().SetMasterVolumeLevelScalar(_clamp(level) / 100.0, None)


def get_mute() -> bool:
    return bool(_endpoint().GetMute())


def _apply_mute(flag: bool) -> None:
    _endpoint().SetMute(1 if flag else 0, None)


def save_volume_state() -> dict:
    """Запомнить громкость и mute (для будильника)."""
    ep = _endpoint()
    return {"volume": _clamp(ep.GetMasterVolumeLevelScalar() * 100), "mute": bool(ep.GetMute())}


def restore_volume_state(state: dict | None) -> None:
    if not state:
        return
    _apply_volume(state["volume"])
    _apply_mute(state["mute"])


def raise_volume_for_alarm(level: int = 70) -> dict:
    """Сохранить состояние, снять mute, поднять громкость не ниже level. Вернуть сохранённое."""
    state = save_volume_state()
    _apply_mute(False)
    if state["volume"] < level:
        _apply_volume(level)
    return state


@tool("set_volume", "Установить громкость 0-100.",
      {"type": "object", "properties": {"level": {"type": "integer"}}, "required": ["level"]})
def set_volume(level: int) -> ToolResult:
    lv = _clamp(level)
    _apply_volume(lv)
    if lv > 0 and get_mute():
        _apply_mute(False)
    return ToolResult(True, f"Громкость {lv}.", {"volume": lv})


@tool("change_volume", "Изменить громкость на delta (+/-).",
      {"type": "object", "properties": {"delta": {"type": "integer"}}, "required": ["delta"]})
def change_volume(delta: int) -> ToolResult:
    lv = _clamp(get_volume() + int(delta))
    _apply_volume(lv)
    if int(delta) > 0 and get_mute():
        _apply_mute(False)
    return ToolResult(True, random.choice(["Готово.", f"Теперь {lv}."]),
                      {"volume": lv})


@tool("mute", "Выключить или включить звук.",
      {"type": "object", "properties": {"on": {"type": "boolean"}}})
def mute(on: bool | None = None) -> ToolResult:
    new = (not get_mute()) if on is None else bool(on)
    _apply_mute(new)
    return ToolResult(True, "Без звука." if new else "Звук включён.", {"mute": new})

# ---------------------------------------------------------------- питание

FAREWELL = "Выключаю."
POWER_ACTIONS = ("shutdown", "restart", "sleep", "lock")
_pending_power: str | None = None
_pending_lock = threading.Lock()


def _run_power(action: str) -> None:
    if action == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "0"])
    elif action == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "0"])
    elif action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    elif action == "lock":
        import ctypes
        ctypes.windll.user32.LockWorkStation()


@tool("power", "Питание: shutdown, restart, sleep, lock.",
      {"type": "object", "properties": {"action": {"type": "string", "enum": list(POWER_ACTIONS)}},
       "required": ["action"]})
def power(action: str) -> ToolResult:
    global _pending_power
    if action not in POWER_ACTIONS:
        return ToolResult(False, "Не понял.", {"error": "bad_action"})
    with _pending_lock:
        _pending_power = action
    return ToolResult(True, FAREWELL, {"pending_power": action})


def cancel_pending_power(payload: dict | None = None) -> None:
    """Новая запись (пользователь перебил прощальную фразу) отменяет отложенное выключение."""
    global _pending_power
    if payload is not None and payload.get("state") != "listening":
        return
    with _pending_lock:
        _pending_power = None


bus.on("state_changed", cancel_pending_power)


def has_pending_power() -> bool:
    return _pending_power is not None


def execute_pending_power() -> str | None:
    """Вызывается ядром после озвучки. Возвращает выполненное действие или None."""
    global _pending_power
    with _pending_lock:
        action, _pending_power = _pending_power, None
    if action:
        _run_power(action)
    return action

# ---------------------------------------------------------------- время/дата

_HOURS = ["двенадцать", "час", "два", "три", "четыре", "пять", "шесть", "семь", "восемь",
          "девять", "десять", "одиннадцать"]
_HOURS_GEN = ["двенадцатого", "первого", "второго", "третьего", "четвёртого", "пятого", "шестого",
              "седьмого", "восьмого", "девятого", "десятого", "одиннадцатого"]
_UNITS_F = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять",
            "десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
            "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_TENS = {2: "двадцать", 3: "тридцать", 4: "сорок", 5: "пятьдесят"}


def _minutes_words(m: int) -> str:
    if m < 20:
        return _UNITS_F[m]
    t, u = divmod(m, 10)
    return _TENS[t] + (" " + _UNITS_F[u] if u else "")


def _minutes_noun(m: int) -> str:
    if 11 <= m % 100 <= 14:
        return "минут"
    return {1: "минута", 2: "минуты", 3: "минуты", 4: "минуты"}.get(m % 10, "минут")


def _day_part(h: int) -> str:
    if h < 5:
        return "ночи"
    if h < 12:
        return "утра"
    if h < 18:
        return "дня"
    return "вечера"


def time_phrase(now: _dt.datetime) -> str:
    h, m = now.hour, now.minute
    if m == 0 and h == 0:
        return "Полночь."
    if m == 0 and h == 12:
        return "Полдень."
    if m == 0:
        hw = _HOURS[h % 12]
        if hw == "час":
            return f"Ровно час {_day_part(h)}."
        return f"Ровно {hw} {_day_part(h)}."
    if m == 15:
        return f"Четверть {_HOURS_GEN[(h + 1) % 12]} {_day_part(h)}."
    if m == 30:
        return f"Половина {_HOURS_GEN[(h + 1) % 12]} {_day_part(h)}."
    if m == 45:
        nxt = (h + 1) % 24
        hw = _HOURS[nxt % 12]
        part = _day_part(nxt)
        return f"Без четверти {hw} {part}."
    hw = _HOURS[h % 12]
    hour_word = "час" if hw == "час" else ("часов" if h % 12 in (0, 5, 6, 7, 8, 9, 10, 11) else "часа")
    hour_txt = "один час" if hw == "час" else f"{hw} {hour_word}"
    return f"{hour_txt.capitalize()} {_minutes_words(m)} {_minutes_noun(m)} {_day_part(h)}."


_MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
               "сентября", "октября", "ноября", "декабря"]
_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
_DAYS_ORD = ["", "первое", "второе", "третье", "четвёртое", "пятое", "шестое", "седьмое", "восьмое",
             "девятое", "десятое", "одиннадцатое", "двенадцатое", "тринадцатое", "четырнадцатое",
             "пятнадцатое", "шестнадцатое", "семнадцатое", "восемнадцатое", "девятнадцатое",
             "двадцатое", "двадцать первое", "двадцать второе", "двадцать третье",
             "двадцать четвёртое", "двадцать пятое", "двадцать шестое", "двадцать седьмое",
             "двадцать восьмое", "двадцать девятое", "тридцатое", "тридцать первое"]


def date_phrase(d: _dt.date) -> str:
    return f"Сегодня {_WEEKDAYS[d.weekday()]}, {_DAYS_ORD[d.day]} {_MONTHS_GEN[d.month - 1]}."


def _now() -> _dt.datetime:
    return _dt.datetime.now()


@tool("get_time", "Сказать текущее время.", fast_patterns=[r"который час", r"сколько времени", r"^время$"])
def get_time() -> ToolResult:
    now = _now()
    return ToolResult(True, time_phrase(now), {"time": now.strftime("%H:%M")})


@tool("get_date", "Сказать текущую дату.", fast_patterns=[r"какое сегодня число", r"какая сегодня дата", r"^дата$"])
def get_date() -> ToolResult:
    now = _now()
    return ToolResult(True, date_phrase(now.date()), {"date": now.date().isoformat()})


def _query_nvidia_smi() -> tuple[int, int | None, int | None, int | None] | None:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None
        line = r.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        temp = int(float(parts[0]))
        util = int(float(parts[1])) if len(parts) > 1 and parts[1].replace(".", "", 1).isdigit() else None
        mem_used = int(float(parts[2])) if len(parts) > 2 and parts[2].replace(".", "", 1).isdigit() else None
        mem_total = int(float(parts[3])) if len(parts) > 3 and parts[3].replace(".", "", 1).isdigit() else None
        return temp, util, mem_used, mem_total
    except Exception:
        return None


def _deg_word(n: int) -> str:
    a = abs(int(n))
    if a % 10 == 1 and a % 100 != 11:
        return "градус"
    if a % 10 in (2, 3, 4) and a % 100 not in (12, 13, 14):
        return "градуса"
    return "градусов"


def _pct_word(n: int) -> str:
    a = abs(int(n))
    if a % 10 == 1 and a % 100 != 11:
        return "процент"
    if a % 10 in (2, 3, 4) and a % 100 not in (12, 13, 14):
        return "процента"
    return "процентов"


@tool("gpu_temp", "Температура видеокарты (GPU) в градусах.",
      {"type": "object", "properties": {}},
      fast_patterns=[
          r"(?:температур\w*|греет\w*|нагрев\w*|градус\w*)\s+.*?(?:видеокарт|гпу|gpu|видюх)",
          r"(?:видеокарт|гпу|gpu|видюх)\s+.*?(?:температур|греет|нагрев|градус)",
      ])
def gpu_temp() -> ToolResult:
    info = _query_nvidia_smi()
    if info is None:
        return ToolResult(False, "Датчик GPU недоступен.", {"error": "nvidia_smi_unavailable"})
    temp, util, mem_used, mem_total = info
    return ToolResult(
        True,
        f"{temp} {_deg_word(temp)}.",
        {"temp_c": temp, "util_pct": util, "mem_used_mb": mem_used, "mem_total_mb": mem_total},
    )


@tool("gpu_load", "Загрузка видеокарты (GPU) в процентах.",
      {"type": "object", "properties": {}},
      fast_patterns=[
          r"(?:нагрузк\w*|загрузк\w*)\s+.*?(?:видеокарт|гпу|gpu|видюх)",
          r"(?:видеокарт|гпу|gpu|видюх)\s+.*?(?:нагрузк|загрузк)",
      ])
def gpu_load() -> ToolResult:
    info = _query_nvidia_smi()
    if info is None or info[1] is None:
        return ToolResult(False, "Датчик GPU недоступен.", {"error": "nvidia_smi_unavailable"})
    temp, util, mem_used, mem_total = info
    return ToolResult(
        True,
        f"{util} {_pct_word(util)}.",
        {"util_pct": util, "temp_c": temp, "mem_used_mb": mem_used, "mem_total_mb": mem_total},
    )


@tool("gpu_memory", "Занятая видеопамять (VRAM) видеокарты.",
      {"type": "object", "properties": {}},
      fast_patterns=[
          r"(?:видеопамят\w*|врам|vram)\b",
          r"(?:памят\w*)\s+.*?(?:видеокарт|гпу|gpu|видюх)",
      ])
def gpu_memory() -> ToolResult:
    info = _query_nvidia_smi()
    if info is None or info[2] is None or not info[3]:
        return ToolResult(False, "Датчик GPU недоступен.", {"error": "nvidia_smi_unavailable"})
    temp, util, mem_used, mem_total = info
    used_gb = round(mem_used / 1024.0, 1)
    total_gb = round(mem_total / 1024.0, 1)
    total_str = str(int(total_gb)) if total_gb == int(total_gb) else f"{total_gb:.1f}"
    return ToolResult(
        True,
        f"{used_gb:.1f} из {total_str} гигабайт.",
        {"mem_used_mb": mem_used, "mem_total_mb": mem_total, "temp_c": temp, "util_pct": util},
    )


def _query_cpu_ram() -> tuple[int, int] | None:
    try:
        import psutil
        cpu = int(round(psutil.cpu_percent(interval=0.1)))
        ram = int(round(psutil.virtual_memory().percent))
        return cpu, ram
    except Exception:
        return None


@tool("cpu_load", "Загрузка процессора (CPU) и оперативной памяти (RAM).",
      {"type": "object", "properties": {}},
      fast_patterns=[
          r"(?:нагрузк\w*|загрузк\w*)\s+.*?(?:процессор|цпу|cpu|проц)",
          r"\b(?:оперативк\w*|озу|ram)\b",
      ])
def cpu_load() -> ToolResult:
    info = _query_cpu_ram()
    if info is None:
        return ToolResult(False, "Датчики CPU недоступны.", {"error": "cpu_stats_unavailable"})
    cpu, ram = info
    return ToolResult(
        True,
        f"Процессор {cpu} {_pct_word(cpu)}, память {ram}.",
        {"cpu_pct": cpu, "ram_pct": ram},
    )


AUTOSTART_TASK = "Eol"


def _autostart_cmd() -> str:
    """Команда для задачи планировщика. Рабочая папка не нужна: все пути в Эоле считаются
    от ROOT (папка exe в сборке / корень проекта), а не от cwd (у задачи cwd = System32)."""
    import sys
    from pathlib import Path
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    # из исходников: pythonw без консоли, если есть
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    interp = pyw if pyw.exists() else exe
    main = Path(__file__).resolve().parents[2] / "main.py"
    return f'"{interp}" "{main}"'


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception:
        return False


def enable_autostart() -> None:
    """Задача планировщика: при входе, с наивысшими правами (без UAC). Нужны права администратора."""
    r = subprocess.run(["schtasks", "/Create", "/F", "/TN", AUTOSTART_TASK, "/SC", "ONLOGON",
                        "/DELAY", "0000:15", "/RL", "HIGHEST", "/TR", _autostart_cmd()],
                       capture_output=True, text=True)
    if r.returncode != 0:
        hint = "" if is_admin() else " (запустите Эол от имени администратора)"
        raise RuntimeError(f"schtasks: {(r.stderr or r.stdout).strip()}{hint}")


def disable_autostart() -> None:
    subprocess.run(["schtasks", "/Delete", "/F", "/TN", AUTOSTART_TASK], capture_output=True)


def autostart_enabled() -> bool:
    try:
        return subprocess.run(["schtasks", "/Query", "/TN", AUTOSTART_TASK],
                              capture_output=True).returncode == 0
    except Exception:
        return False
