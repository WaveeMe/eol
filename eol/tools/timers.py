"""Напоминания, таймеры, будильники. APScheduler + SQLite, переживает перезапуск."""
from __future__ import annotations

import io
import logging
import math
import random
import re
import sqlite3
import struct
import threading
import time
import wave
from datetime import datetime, timedelta

try:
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import ToolResult  # type: ignore
from eol.tools.registry import tool

try:
    from eol.core.events import bus
except Exception:  # pragma: no cover
    class _NullBus:
        def emit(self, event, payload=None): ...
        def on(self, event, handler): ...
    bus = _NullBus()  # type: ignore

try:
    from eol.core.contracts import hotkey_interceptors
except Exception:  # pragma: no cover
    hotkey_interceptors: list = []  # type: ignore

log = logging.getLogger(__name__)

KINDS = ("reminder", "timer", "alarm")
KIND_RU = {"reminder": "напоминание", "timer": "таймер", "alarm": "будильник"}
OVERDUE_RING_GRACE_S = 600       # просроченный таймер/будильник звонит, если опоздали не более
WAKE_LEAD_S = 45                 # будим ПК чуть раньше будильника

# ------------------------------------------------------------------ время / окружение (мокается)

def _now() -> float:
    return time.time()


def _say(text: str) -> None:
    try:
        from eol.audio.tts import say
        say(text)
    except Exception:
        log.warning("tts недоступен, фраза: %s", text)


# ------------------------------------------------------------------ БД

_db_lock = threading.RLock()
_fallback_conn: sqlite3.Connection | None = None
_SCHEMA = """CREATE TABLE IF NOT EXISTS eol_timers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
    fire_at REAL NOT NULL, created_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending')"""


def _conn() -> sqlite3.Connection:
    global _fallback_conn
    try:
        from eol.storage.db import get_conn
        c = get_conn()
    except Exception:
        if _fallback_conn is None:
            path = "eol.db"
            try:
                from eol.core.config import load_config
                path = load_config().get_path("paths.db", path)
            except Exception:
                pass
            _fallback_conn = sqlite3.connect(path, check_same_thread=False)
        c = _fallback_conn
    c.execute(_SCHEMA)
    c.commit()
    return c


def _q(sql: str, args: tuple = ()) -> list[tuple]:
    with _db_lock:
        c = _conn()
        cur = c.execute(sql, args)
        rows = cur.fetchall()
        c.commit()
        return rows


def _insert(kind: str, label: str, fire_at: float) -> int:
    with _db_lock:
        c = _conn()
        cur = c.execute("INSERT INTO eol_timers(kind,label,fire_at,created_at) VALUES (?,?,?,?)",
                        (kind, label, fire_at, _now()))
        c.commit()
        return int(cur.lastrowid)


def _get(tid: int) -> tuple | None:
    rows = _q("SELECT id,kind,label,fire_at,status FROM eol_timers WHERE id=?", (tid,))
    return rows[0] if rows else None


def _set_status(tid: int, status: str) -> None:
    _q("UPDATE eol_timers SET status=? WHERE id=?", (status, tid))


def _pending(kind: str | None = None) -> list[tuple]:
    if kind:
        return _q("SELECT id,kind,label,fire_at,status FROM eol_timers "
                  "WHERE status='pending' AND kind=? ORDER BY fire_at", (kind,))
    return _q("SELECT id,kind,label,fire_at,status FROM eol_timers "
              "WHERE status='pending' ORDER BY fire_at")


# ------------------------------------------------------------------ планировщик

_scheduler = None
_sched_lock = threading.Lock()


def _get_scheduler():
    global _scheduler
    with _sched_lock:
        if _scheduler is None:
            from apscheduler.schedulers.background import BackgroundScheduler
            _scheduler = BackgroundScheduler()
            _scheduler.start()
        return _scheduler


def _job_id(tid: int) -> str:
    return f"eol_timer_{tid}"


def _schedule(tid: int, fire_at: float) -> None:
    _get_scheduler().add_job(_fire, "date", run_date=datetime.fromtimestamp(fire_at),
                             args=[tid], id=_job_id(tid), replace_existing=True,
                             misfire_grace_time=3600)


def _unschedule(tid: int) -> None:
    try:
        _get_scheduler().remove_job(_job_id(tid))
    except Exception:
        pass


# ------------------------------------------------------------------ парсинг по-русски

_UNITS = {"ноль": 0, "один": 1, "одна": 1, "одну": 1, "два": 2, "две": 2, "три": 3, "четыре": 4,
          "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
          "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
          "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18,
          "девятнадцать": 19}
_TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60,
         "семьдесят": 70, "восемьдесят": 80, "девяносто": 90}
_HUNDREDS = {"сто": 100, "двести": 200, "триста": 300}


def _norm(text: str) -> str:
    t = text.lower().replace("ё", "е")
    t = re.sub(r"[,!?;]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def words_to_digits(text: str) -> str:
    """«двадцать три минуты» -> «23 минуты»; «семь тридцать» -> «7 30»."""
    toks = _norm(text).split(" ")
    out: list[str] = []
    i = 0
    while i < len(toks):
        w = toks[i]
        if w in _HUNDREDS or w in _TENS or w in _UNITS:
            total = 0
            if w in _HUNDREDS:
                total += _HUNDREDS[w]
                i += 1
                w = toks[i] if i < len(toks) else ""
            if w in _TENS:
                total += _TENS[w]
                i += 1
                if i < len(toks) and toks[i] in _UNITS and 1 <= _UNITS[toks[i]] <= 9:
                    total += _UNITS[toks[i]]
                    i += 1
            elif w in _UNITS:
                total += _UNITS[w]
                i += 1
            out.append(str(total))
        else:
            out.append(w)
            i += 1
    return " ".join(out)


_UNIT_SECONDS = (("сек", 1), ("мин", 60), ("час", 3600), ("ден", 86400), ("дня", 86400),
                 ("дне", 86400), ("сут", 86400))


def _unit(tok: str) -> int | None:
    for stem, s in _UNIT_SECONDS:
        if tok.startswith(stem):
            return s
    if tok in ("дни", "день"):
        return 86400
    return None


def parse_duration(text: str) -> int | None:
    """«10 минут», «через час», «полтора часа», «1 час 20 минут», «два с половиной часа» -> секунды."""
    t = _norm(text)
    t = re.sub(r"\bпол\s*часа\b|\bполчаса\b", "0.5 часа", t)
    t = re.sub(r"\bполминуты\b", "0.5 минуты", t)
    t = re.sub(r"\bполторы\b|\bполтора\b", "1.5", t)
    t = words_to_digits(t)
    t = re.sub(r"(\d+)\s+с половиной", lambda m: f"{int(m.group(1)) + 0.5}", t)
    toks = t.split(" ")
    total = 0.0
    found = False
    num: float | None = None
    for tok in toks:
        if re.fullmatch(r"\d+(?:\.\d+)?", tok):
            num = float(tok)
            continue
        u = _unit(tok)
        if u is not None:
            total += (1.0 if num is None else num) * u
            found = True
            num = None
    return int(round(total)) if found and total > 0 else None


_PERIOD = r"(утра|дня|вечера|ночи)"


def parse_clock(text: str, now: float | None = None) -> float | None:
    """«в 7:30», «в семь тридцать», «в 8 вечера», «завтра в 6» -> epoch ближайшего такого момента."""
    now = _now() if now is None else now
    t = re.sub(r"\bв час (дня|ночи)\b", r"в 1 \1", words_to_digits(text))
    day_shift = 1 if "завтра" in t and "послезавтра" not in t else 2 if "послезавтра" in t else 0
    h = m = None
    period = None
    if re.search(r"\bполдень\b", t):
        h, m = 12, 0
    elif re.search(r"\bполночь\b", t):
        h, m = 0, 0
    else:
        mt = re.search(rf"(\d{{1,2}})[:.](\d{{2}})(?:\s*{_PERIOD})?", t)
        if mt:
            h, m, period = int(mt.group(1)), int(mt.group(2)), mt.group(3)
        else:
            mt = re.search(rf"\bв\s+(\d{{1,2}})(?:\s+(\d{{1,2}})(?!\d))?(?:\s*час\w*)?"
                           rf"(?:\s*(\d{{1,2}})\s*мин\w*)?(?:\s*{_PERIOD})?", t)
            if mt:
                h = int(mt.group(1))
                m = int(mt.group(2) or mt.group(3) or 0)
                period = mt.group(4)
        if h is None:
            return None
        if period in ("вечера", "дня") and h < 12:
            h += 12
        elif period == "ночи" and h == 12:
            h = 0
    if not (0 <= h < 24 and 0 <= m < 60):
        return None
    base = datetime.fromtimestamp(now)
    target = base.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=day_shift)
    if target.timestamp() <= now:
        target += timedelta(days=1)
    return target.timestamp()


def parse_when(text: str, now: float | None = None) -> float | None:
    """Универсально: «через час» / «в 7:30» -> epoch."""
    now = _now() if now is None else now
    t = _norm(text)
    if re.search(r"\bчерез\b", t):
        d = parse_duration(t)
        return now + d if d else None
    c = parse_clock(t, now)
    if c is not None:
        return c
    d = parse_duration(t)
    return now + d if d else None


# ------------------------------------------------------------------ форматирование

def _plural(n: int, forms: tuple[str, str, str]) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return forms[1]
    return forms[2]


def fmt_duration(sec: float) -> str:
    sec = max(0, int(round(sec)))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    parts = []
    if d:
        parts.append(f"{d} {_plural(d, ('день', 'дня', 'дней'))}")
    if h:
        parts.append(f"{h} {_plural(h, ('час', 'часа', 'часов'))}")
    if m:
        parts.append(f"{m} {_plural(m, ('минута', 'минуты', 'минут'))}")
    if s and not d and not h:
        parts.append(f"{s} {_plural(s, ('секунда', 'секунды', 'секунд'))}")
    return " ".join(parts) or "меньше секунды"


def fmt_clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


# ------------------------------------------------------------------ звонок

_ring_lock = threading.Lock()
_ring_stop: threading.Event | None = None
_ring_thread: threading.Thread | None = None
_ring_info: dict | None = None
_saved_volume = None
_SR = 22050
_NOTES = (523.25, 659.25, 783.99, 1046.5, 783.99, 659.25)  # до-ми-соль-до-соль-ми


def build_melody_wav(volume: float) -> bytes:
    """Один проход мелодии (синус с плавной огибающей) как WAV в памяти; volume 0..1."""
    import numpy as np
    parts = []
    for f in _NOTES:
        n = int(_SR * 0.22)
        t = np.arange(n) / _SR
        env = np.minimum(1.0, np.minimum(t / 0.02, (n / _SR - t) / 0.05))
        parts.append(np.sin(2 * math.pi * f * t) * env)
    parts.append(np.zeros(int(_SR * 0.5)))
    sig = np.concatenate(parts) * max(0.0, min(1.0, volume)) * 0.9
    pcm = (sig * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_SR)
        w.writeframes(pcm)
    return buf.getvalue()


def _play_wav_blocking(data: bytes) -> None:
    """Проиграть WAV из памяти (Windows). Мокается в тестах."""
    import winsound  # только Windows
    winsound.PlaySound(data, winsound.SND_MEMORY)


def _stop_playback() -> None:
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass


def _raise_volume() -> None:
    global _saved_volume
    try:
        from eol.tools import system
    except Exception:
        return
    try:
        _saved_volume = system.save_volume_state()
        for name in ("raise_volume_for_alarm", "set_max_volume"):
            fn = getattr(system, name, None)
            if callable(fn):
                try:
                    fn(80)
                except TypeError:
                    fn()
                break
    except Exception:
        log.exception("volume raise failed")


def _restore_volume() -> None:
    global _saved_volume
    try:
        from eol.tools import system
        if _saved_volume is not None:
            system.restore_volume_state(_saved_volume)
    except Exception:
        log.exception("volume restore failed")
    _saved_volume = None


RAMP_STEPS = 8


def _ring_loop(stop: threading.Event, info: dict) -> None:
    step = 0
    spoken = False
    while not stop.is_set():
        vol = min(1.0, 0.1 + 0.9 * step / (RAMP_STEPS - 1))
        try:
            _play_wav_blocking(build_melody_wav(vol))
        except Exception:
            log.debug("не удалось проиграть мелодию", exc_info=True)
            stop.wait(1.0)
        step += 1
        if not spoken and not stop.is_set():
            spoken = True
            label = info.get("label")
            _say(f"{KIND_RU[info['kind']].capitalize()}: {label}." if label else f"{KIND_RU[info['kind']].capitalize()}.")
    _stop_playback()


def is_ringing() -> bool:
    return _ring_info is not None


def start_ring(tid: int, kind: str, label: str) -> None:
    global _ring_thread, _ring_info, _ring_stop
    with _ring_lock:
        if _ring_info is not None:
            return
        _ring_info = {"id": tid, "kind": kind, "label": label}
        stop = threading.Event()
        _ring_stop = stop
        _raise_volume()
        if ring_interceptor not in hotkey_interceptors:
            hotkey_interceptors.insert(0, ring_interceptor)
        bus.emit("alarm_ring", {"id": tid, "kind": kind, "label": label})
        _ring_thread = threading.Thread(target=_ring_loop, args=(stop, _ring_info),
                                        daemon=True, name="eol-alarm")
        _ring_thread.start()


def stop_ring(join: bool = True) -> bool:
    global _ring_info, _ring_thread, _ring_stop
    with _ring_lock:
        if _ring_info is None:
            return False
        info, th, stop = _ring_info, _ring_thread, _ring_stop
        _ring_info, _ring_thread, _ring_stop = None, None, None
        if stop is not None:
            stop.set()
    if join and th is not None and th is not threading.current_thread():
        th.join(timeout=3)
    _restore_volume()
    bus.emit("alarm_stop", {})
    return True


def ring_interceptor(kind: str = "short") -> bool:
    """Перехватчик правого Alt: пока звонит — гасит сигнал и поглощает нажатие."""
    if not is_ringing():
        return False
    stop_ring(join=False)  # хук клавиатуры блокировать нельзя
    return True


if ring_interceptor not in hotkey_interceptors:
    hotkey_interceptors.append(ring_interceptor)


# ------------------------------------------------------------------ срабатывание и восстановление

def _fire(tid: int) -> None:
    row = _get(tid)
    if not row or row[4] != "pending":
        return
    _, kind, label, _, _ = row
    _set_status(tid, "done")
    if kind == "reminder":
        _say(f"Напоминание: {label}." if label else "Напоминание.")
    else:
        start_ring(tid, kind, label)
    if kind == "alarm":
        _wake_delete(tid)


def _wake_create(tid: int, fire_at: float) -> bool:
    try:
        from eol.tools import wake
        return wake.create_wake_task(tid, datetime.fromtimestamp(fire_at - WAKE_LEAD_S))
    except Exception:
        log.debug("wake недоступен", exc_info=True)
        return False


def _wake_delete(tid: int) -> None:
    try:
        from eol.tools import wake
        wake.delete_wake_task(tid)
    except Exception:
        pass


def load_pending() -> int:
    """При старте: пересоздать задания, просроченные напоминания озвучить. Возвращает число обработанных."""
    now = _now()
    n = 0
    for tid, kind, label, fire_at, _ in _pending():
        n += 1
        if fire_at > now:
            _schedule(tid, fire_at)
            continue
        late = now - fire_at
        if kind == "reminder":
            _set_status(tid, "done")
            _say(f"Напоминание: {label}."
                 if label else "Запоздалое напоминание.")
        elif late <= OVERDUE_RING_GRACE_S:
            _fire(tid)
        else:
            _set_status(tid, "missed")
            _say(f"Пропущен {KIND_RU[kind]}"
                 + (f" «{label}»." if label else "."))
    return n


# ------------------------------------------------------------------ инструменты

def _create(kind: str, label: str, fire_at: float) -> int:
    tid = _insert(kind, label, fire_at)
    _schedule(tid, fire_at)
    return tid


@tool("set_reminder", "Поставить напоминание. when: «через час», «в 18:30».",
      {"type": "object", "properties": {"text": {"type": "string"}, "when": {"type": "string"}},
       "required": ["text", "when"]}, fast_patterns=[r"напомни"])
def set_reminder(text: str, when: str) -> ToolResult:
    at = parse_when(when)
    if at is None:
        return ToolResult(False, "Не понял время.", {"error": "bad_time"})
    tid = _create("reminder", text.strip(), at)
    return ToolResult(True, random.choice([
        f"Напомню через {fmt_duration(at - _now())}.",
        f"Напомню в {fmt_clock(at)}."]), {"id": tid, "fire_at": at})


@tool("set_timer", "Поставить таймер. duration: «10 минут».",
      {"type": "object", "properties": {"duration": {"type": "string"}, "label": {"type": "string"}},
       "required": ["duration"]}, fast_patterns=[r"таймер на"])
def set_timer(duration: str, label: str = "") -> ToolResult:
    sec = parse_duration(duration)
    if not sec:
        return ToolResult(False, "Не понял длительность.", {"error": "bad_duration"})
    at = _now() + sec
    tid = _create("timer", label.strip(), at)
    return ToolResult(True, random.choice([
        f"Таймер {fmt_duration(sec)}.",
        f"Засёк {fmt_duration(sec)}."]), {"id": tid, "fire_at": at})


@tool("set_alarm", "Поставить будильник. time: «в 7:30».",
      {"type": "object", "properties": {"time": {"type": "string"}, "label": {"type": "string"}},
       "required": ["time"]}, fast_patterns=[r"разбуди", r"будильник на"])
def set_alarm(time: str, label: str = "") -> ToolResult:  # noqa: A002
    at = parse_when(time)
    if at is None:
        return ToolResult(False, "Не понял время.", {"error": "bad_time"})
    tid = _create("alarm", label.strip(), at)
    speech = f"Будильник на {fmt_clock(at)}."
    woke = _wake_create(tid, at)
    data = {"id": tid, "fire_at": at, "wake_task": woke}
    try:
        from eol.tools import wake
        if wake.check_wake_timers_enabled() is False:
            speech += " " + wake.wake_hint()
            data["wake_timers_disabled"] = True
    except Exception:
        pass
    return ToolResult(True, speech, data)


def _list(kind: str, none_msg: str, title: str) -> ToolResult:
    rows = _pending(kind)
    now = _now()
    if not rows:
        return ToolResult(True, none_msg, {"items": []})
    items = [{"id": r[0], "label": r[2], "fire_at": r[3]} for r in rows]
    bits = []
    for r in rows:
        lab = f" «{r[2]}»" if r[2] else ""
        if kind == "timer":
            bits.append(f"{lab.strip() or 'таймер'}: осталось {fmt_duration(r[3] - now)}")
        else:
            bits.append(f"в {fmt_clock(r[3])}{lab}")
    return ToolResult(True, f"{title}: " + "; ".join(bits) + ".", {"items": items})


@tool("list_reminders", "Список напоминаний.", fast_patterns=[r"какие.*напоминан"])
def list_reminders() -> ToolResult:
    return _list("reminder", "Напоминаний нет.", "Напоминания")


@tool("list_timers", "Список таймеров.", fast_patterns=[r"какие.*таймер"])
def list_timers() -> ToolResult:
    return _list("timer", "Таймеров нет.", "Таймеры")


@tool("list_alarms", "Список будильников.", fast_patterns=[r"какие.*будильник"])
def list_alarms() -> ToolResult:
    return _list("alarm", "Будильников нет.", "Будильники")


def _cancel(kind: str, id: int | None, label: str | None, all_: bool) -> ToolResult:
    rows = _pending(kind)
    name = KIND_RU[kind]
    if not rows:
        return ToolResult(False, "Отменять нечего.", {"error": "none"})
    if id is not None:
        sel = [r for r in rows if r[0] == int(id)]
    elif label:
        lab = label.lower()
        sel = [r for r in rows if lab in (r[2] or "").lower()]
    elif all_ or len(rows) == 1:
        sel = rows
    else:
        return ToolResult(False, "Их несколько, уточни.", {"error": "ambiguous"})
    if not sel:
        return ToolResult(False, "Не нашёл.", {"error": "not_found"})
    for r in sel:
        _set_status(r[0], "cancelled")
        _unschedule(r[0])
        if kind == "alarm":
            _wake_delete(r[0])
    return ToolResult(True, random.choice(["Отменил.", "Отменено."]),
                      {"cancelled": [r[0] for r in sel]})


_CANCEL_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "integer"}, "label": {"type": "string"}, "all": {"type": "boolean"}}}


@tool("cancel_reminder", "Отменить напоминание.", _CANCEL_SCHEMA)
def cancel_reminder(id: int | None = None, label: str | None = None, all: bool = False) -> ToolResult:  # noqa: A002
    return _cancel("reminder", id, label, all)


@tool("cancel_timer", "Отменить таймер.", _CANCEL_SCHEMA, fast_patterns=[r"отмени.*таймер"])
def cancel_timer(id: int | None = None, label: str | None = None, all: bool = False) -> ToolResult:  # noqa: A002
    return _cancel("timer", id, label, all)


@tool("cancel_alarm", "Отменить будильник.", _CANCEL_SCHEMA, fast_patterns=[r"отмени.*будильник"])
def cancel_alarm(id: int | None = None, label: str | None = None, all: bool = False) -> ToolResult:  # noqa: A002
    return _cancel("alarm", id, label, all)


@tool("time_left", "Сколько осталось до таймера/будильника.",
      {"type": "object", "properties": {"kind": {"type": "string", "enum": list(KINDS)}}},
      fast_patterns=[r"сколько осталось"])
def time_left(kind: str | None = None) -> ToolResult:
    rows = _pending(kind) if kind else [r for r in _pending() if r[1] in ("timer", "alarm")]
    if not rows:
        return ToolResult(True, "Ничего нет.", {})
    tid, k, label, at, _ = rows[0]
    left = at - _now()
    lab = f" «{label}»" if label else ""
    return ToolResult(True, f"Осталось {fmt_duration(left)}." if not lab
                      else f"До {KIND_RU[k]}а{lab} осталось {fmt_duration(left)}."
                      if k != "reminder" else f"До напоминания{lab} осталось {fmt_duration(left)}.",
                      {"id": tid, "seconds_left": int(left)})
