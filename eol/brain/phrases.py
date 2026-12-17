"""Заготовленные короткие фразы Эола и человекочитаемое время."""
from __future__ import annotations

import random
from datetime import datetime

_rng = random.Random()

PHRASES: dict[str, list[str]] = {
    "opening_app": [
        "Открываю {name}.",
        "Запускаю {name}.",
    ],
    "app_not_found": [
        "Не нашёл {name}.",
    ],
    "time_is": [
        "{time_cap}.",
        "Сейчас {time_text}.",
    ],
    "date_is": [
        "{date_cap}.",
    ],
    "volume_up": [
        "Громче.",
        "Прибавил.",
    ],
    "volume_down": [
        "Тише.",
        "Убавил.",
    ],
    "volume_set": [
        "Громкость {level}.",
        "Поставил {level}.",
    ],
    "muted": [
        "Без звука.",
        "Выключил.",
    ],
    "unmuted": [
        "Звук включён.",
        "Включил.",
    ],
    "paused": ["Пауза."],
    "resumed": ["Продолжаю."],
    "next_track": ["Дальше."],
    "prev_track": ["Назад."],
    "sent_ok": ["Отправил.", "Готово."],
    "shutdown_goodbye": ["Выключаю."],
    "restart_notice": ["Перезагружаю."],
    "sleep_notice": ["Спящий режим."],
    "lock_notice": ["Заблокировал."],
    "not_understood": [
        "Не понял.",
        "Повтори.",
    ],
    "error": [
        "Ошибка.",
        "Не вышло.",
    ],
    "ready": ["Слушаю.", "На связи."],
    "timer_set": [
        "Засёк {duration}.",
        "Таймер {duration}.",
    ],
    "timer_done": ["Время вышло.", "Таймер готов."],
    "alarm_set": [
        "Поставил на {time_text}.",
    ],
    "reminder_set": ["Напомню.", "Записал."],
    "cancelled": ["Отменил.", "Отменено."],
    "remembered": ["Запомнил.", "Записал."],
    "ollama_down": ["Ollama не запущена."],
    "model_missing": ["Модель {model} не найдена."],
    "timeout": ["Модель не ответила вовремя."],
}


def pick(key: str, **fmt) -> str:
    variants = PHRASES.get(key) or PHRASES["not_understood"]
    extra = {}
    for k, v in fmt.items():
        if isinstance(v, str) and v:
            extra[f"{k}_cap"] = v[0].upper() + v[1:]
    extra.update(fmt)
    template = _rng.choice(variants)
    try:
        return template.format(**extra)
    except (KeyError, IndexError):
        return template


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    if 2 <= n % 10 <= 4:
        return few
    return many


def human_duration(seconds: int) -> str:
    """90 -> '1 минута 30 секунд'."""
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} {plural(h, 'час', 'часа', 'часов')}")
    if m:
        parts.append(f"{m} {plural(m, 'минута', 'минуты', 'минут')}")
    if s or not parts:
        parts.append(f"{s} {plural(s, 'секунда', 'секунды', 'секунд')}")
    return " ".join(parts)


# ---- время словами ----
_CARD = {
    1: "один", 2: "два", 3: "три", 4: "четыре", 5: "пять", 6: "шесть", 7: "семь",
    8: "восемь", 9: "девять", 10: "десять", 11: "одиннадцать", 12: "двенадцать",
    13: "тринадцать", 14: "четырнадцать", 15: "пятнадцать", 16: "шестнадцать",
    17: "семнадцать", 18: "восемнадцать", 19: "девятнадцать",
}
_TENS = {20: "двадцать", 30: "тридцать", 40: "сорок", 50: "пятьдесят"}
_GEN = {  # порядковые в родительном: «четверть десятого»
    1: "первого", 2: "второго", 3: "третьего", 4: "четвёртого", 5: "пятого",
    6: "шестого", 7: "седьмого", 8: "восьмого", 9: "девятого", 10: "десятого",
    11: "одиннадцатого", 12: "двенадцатого",
}


def _num(n: int) -> str:
    if n < 20:
        return _CARD[n]
    t, u = n // 10 * 10, n % 10
    return _TENS[t] + (" " + _CARD[u] if u else "")


def _period(h24: int) -> str:
    if h24 < 5:
        return "ночи"
    if h24 < 12:
        return "утра"
    if h24 < 18:
        return "дня"
    return "вечера"


def _h12(h24: int) -> int:
    return h24 % 12 or 12


def human_time(dt: datetime) -> str:
    h, m = dt.hour, dt.minute
    nxt = (h + 1) % 24
    if m == 0:
        if h == 0:
            return "полночь"
        if h == 12:
            return "полдень"
        n = _h12(h)
        if n == 1:
            return f"час {_period(h)}"
        return f"ровно {_num(n)} {_period(h)}"
    if m == 15:
        return f"четверть {_GEN[_h12(nxt)]} {_period(h)}"
    if m == 30:
        return f"половина {_GEN[_h12(nxt)]} {_period(h)}"
    if m == 45:
        return f"без четверти {_num(_h12(nxt))} {_period(nxt)}"
    mm = ("ноль " + _num(m)) if m < 10 else _num(m)
    return f"{_num(_h12(h))} {mm} {_period(h)}"


_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря"]
_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def human_date(dt: datetime) -> str:
    return f"{_WEEKDAYS[dt.weekday()]}, {dt.day} {_MONTHS[dt.month - 1]}"
