"""Быстрый роутер: простые команды без LLM.

route(text) -> ToolResult | None. None — команда не распознана (идём в LLM)
либо нужный инструмент не зарегистрирован.
"""
from __future__ import annotations

from functools import lru_cache
import logging
import re
from typing import Any

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Реестр (ленивый импорт; в тестах подменяется через set_registry)
# --------------------------------------------------------------------------
_registry: Any = None


def set_registry(reg: Any) -> None:
    global _registry
    _registry = reg


def _get_registry() -> Any:
    if _registry is not None:
        return _registry
    try:
        from eol.tools import registry
        return registry
    except Exception:  # реестра ещё нет
        return None


def _tools_list(reg: Any) -> list:
    tools = reg.get_all()
    if isinstance(tools, dict):
        tools = list(tools.values())
    return list(tools)


# --------------------------------------------------------------------------
# Числительные
# --------------------------------------------------------------------------
_UNITS = {
    "ноль": 0, "ноля": 0, "нуль": 0,
    "один": 1, "одна": 1, "одну": 1, "одной": 1, "одно": 1, "раз": 1,
    "два": 2, "две": 2, "двух": 2, "три": 3, "трех": 3, "четыре": 4, "четырех": 4,
    "пять": 5, "пяти": 5, "шесть": 6, "шести": 6, "семь": 7, "семи": 7,
    "восемь": 8, "восьми": 8, "девять": 9, "девяти": 9,
    "десять": 10, "десяти": 10, "одиннадцать": 11, "двенадцать": 12,
    "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
    "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60,
    "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
    "сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500,
    "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
}
_THOUSAND = {"тысяча", "тысячу", "тысячи", "тысяч"}
_HALF_AND = {"полтора": 1.5, "полторы": 1.5}


def _is_num_token(tok: str) -> bool:
    return tok.isdigit() or tok in _UNITS or tok in _THOUSAND


def _fold(tok: str) -> str:
    return tok.replace("ё", "е")


def parse_ru_number(text: str) -> int | None:
    """Первое число в тексте: цифрами или словами («двадцать пять» -> 25)."""
    toks = [_fold(t) for t in re.findall(r"[\w]+", text.lower())]
    total = cur = 0
    started = False
    for t in toks:
        if not _is_num_token(t):
            if started:
                break
            continue
        started = True
        if t.isdigit():
            cur += int(t)
        elif t in _THOUSAND:
            total += (cur or 1) * 1000
            cur = 0
        else:
            cur += _UNITS[t]
    return total + cur if started else None


_UNIT_SECONDS = (
    (("секунда", "секунду", "секунды", "секунд", "сек"), 1),
    (("минута", "минуту", "минуты", "минут", "мин"), 60),
    (("час", "часа", "часов", "ч"), 3600),
)


def _unit_seconds(tok: str) -> int | None:
    for forms, mult in _UNIT_SECONDS:
        if tok in forms:
            return mult
    return None


def parse_duration(text: str) -> int | None:
    """«десять минут», «1 час 30 минут», «полчаса», «полторы минуты» -> секунды."""
    toks = [_fold(t) for t in re.findall(r"[\w]+", text.lower())]
    total = 0.0
    found = False
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("полчаса", "полчасика"):
            total += 1800
            found = True
            i += 1
            continue
        if t == "полминуты":
            total += 30
            found = True
            i += 1
            continue
        if t in _HALF_AND:
            if i + 1 < len(toks) and (m := _unit_seconds(toks[i + 1])):
                total += 1.5 * m
                found = True
                i += 2
                continue
        if _is_num_token(t):
            j = i
            while j < len(toks) and _is_num_token(toks[j]):
                j += 1
            n = parse_ru_number(" ".join(toks[i:j]))
            if j < len(toks) and (m := _unit_seconds(toks[j])) and n is not None:
                total += n * m
                found = True
                i = j + 1
                continue
            i = j
            continue
        if (m := _unit_seconds(t)) and t not in ("сек", "мин", "ч"):
            # «час», «минуту» без числа = 1
            prev_is_num = i > 0 and _is_num_token(toks[i - 1])
            if not prev_is_num:
                total += m
                found = True
        i += 1
    return int(total) if found and total > 0 else None


# --------------------------------------------------------------------------
# Нормализация
# --------------------------------------------------------------------------
_WAKE = re.compile(r"\bэол\w*\b")
_PUNCT = re.compile(r"[^\w\s+\-]", re.UNICODE)


def normalize(text: str) -> str:
    t = (text or "").lower().replace("ё", "е")
    t = _WAKE.sub(" ", t)
    t = _PUNCT.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" -+")
    return t


# --------------------------------------------------------------------------
# Приведение типов по params_schema
# --------------------------------------------------------------------------
def _coerce(value: Any, spec: dict) -> Any:
    t = spec.get("type")
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
    if t in ("integer", "number"):
        if isinstance(value, (int, float)):
            n: Any = value
        else:
            s = str(value).replace(",", ".")
            try:
                n = float(s)
            except ValueError:
                n = parse_ru_number(s)
                if n is None:
                    return None
        return int(n) if t == "integer" else float(n)
    if t == "boolean":
        return str(value).lower() in ("1", "true", "да", "включи", "on")
    return value


def _kwargs_from_match(m: re.Match, schema: dict) -> dict:
    props = (schema or {}).get("properties", {}) or {}
    out = {}
    for k, v in m.groupdict().items():
        if v is None:
            continue
        c = _coerce(v, props.get(k, {}))
        if c is not None:
            out[k] = c
    return out


# --------------------------------------------------------------------------
# Встроенные шаблоны
# Каждый: (regex, intent, extractor(match, text) -> kwargs | None)
# intent -> список вариантов (имя инструмента, kwargs по умолчанию)
# --------------------------------------------------------------------------
INTENT_TOOLS: dict[str, list[tuple[str, dict]]] = {
    "open": [("open_target", {}), ("open_app", {})],
    "close": [("close_app", {})],
    "volume_up": [("change_volume", {"delta": 10}), ("volume_up", {}), ("volume", {"action": "up"})],
    "volume_down": [("change_volume", {"delta": -10}), ("volume_down", {}), ("volume", {"action": "down"})],
    "mute": [("mute", {"on": True}), ("volume", {"action": "mute"})],
    "unmute": [("mute", {"on": False}), ("volume", {"action": "unmute"})],
    "volume_set": [("set_volume", {}), ("volume", {"action": "set"})],
    "music": [("play_music", {})],
    "media_pause": [("media", {"action": "pause"}), ("media_pause", {})],
    "media_play": [("media", {"action": "pause"}), ("media_play", {})],  # pause у media — переключатель
    "media_next": [("media", {"action": "next"}), ("media_next", {})],
    "media_prev": [("media", {"action": "prev"}), ("media_prev", {})],
    "time": [("get_time", {})],
    "date": [("get_date", {})],
    "gpu_temp": [("gpu_temp", {}), ("hardware_temp", {})],
    "gpu_load": [("gpu_load", {})],
    "gpu_memory": [("gpu_memory", {})],
    "cpu_load": [("cpu_load", {})],
    "obs_start_recording": [("obs_start_recording", {})],
    "obs_stop_recording": [("obs_stop_recording", {})],
    "obs_pause_recording": [("obs_pause_recording", {})],
    "window_minimize": [("window_minimize", {})],
    "window_focus": [("window_focus", {})],
    "window_close": [("window_close", {})],
    "weather": [("get_weather", {})],
    "timer": [("set_timer", {})],
    "time_left": [("time_left", {})],
    "cancel_timer": [("cancel_timer", {})],
    "tg_send": [("tg_send", {})],
    "tg_read": [("tg_read", {})],
    "shutdown": [("power", {"action": "shutdown"}), ("shutdown", {})],
    "restart": [("power", {"action": "restart"}), ("restart", {})],
    "sleep": [("power", {"action": "sleep"}), ("sleep", {})],
    "lock": [("power", {"action": "lock"}), ("lock", {})],
}

_OPEN = re.compile(r"^(?:пожалуйста )?(?:открой|открыть|запусти|запустить|открывай|зайди в|зайди на)\s+(?P<name>.+)$")
_CLOSE = re.compile(r"^(?:пожалуйста )?(?:закрой|закрыть)\s+(?P<name>.+)$")
_TG_CONTACT_IN = re.compile(
    r"^(?:пожалуйста\s+)?(?:ответь|напиши|скажи)\s+(?P<contact>\S+)\s+в\s+(?:телеграм\w*|телеге|тг)\s+(?P<text>.+)$"
)
_TG_IN_CONTACT = re.compile(
    r"^(?:пожалуйста\s+)?(?:ответь|напиши|скажи)\s+в\s+(?:телеграм\w*|телеге|тг)\s+(?P<contact>\S+)\s+(?P<text>.+)$"
)
_TG_IN_PLAIN = re.compile(
    r"^(?:пожалуйста\s+)?(?:ответь|напиши|скажи)\s+в\s+(?:телеграм\w*|телеге|тг)\s+(?P<text>.+)$"
)
_TG_REPLY = re.compile(
    r"^(?:пожалуйста\s+)?ответь\s+(?P<contact>\S+)\s+(?P<text>.+)$"
)
_TG_PRONOUNS = {"ему", "ей", "им", "туда"}
_TG_SKIP_CONTACTS = {"мне", "на", "пожалуйста", "вопрос"}
_ACKS = {
    "привет": "Привет.",
    "здравствуй": "Привет.",
    "здравствуйте": "Привет.",
    "спасибо": "Пожалуйста.",
    "благодарю": "Пожалуйста.",
    "пока": "До связи.",
}
_PC = r"(?:компьютер\w*|пк|комп|ноутбук\w*|систему|windows|виндоус)"

BUILTIN: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:выключи|отключи|выруби)\s+(?:звук|громкость)\b|\bбез звука\b|\bзаглуши\b|\bмьют\b|\bmute\b"), "mute"),
    (re.compile(r"\b(?:включи|верни|включить)\s+звук\b|\bразмьють\b|\bunmute\b"), "unmute"),
    (re.compile(r"\bгромкост\w*\b.*?\b(?:на|до|в)?\s*(?P<n>\d+|[а-я ]+?)\s*(?:процент\w*|%)|"
                r"\b(?:поставь|установи|сделай)\s+(?:громкость|звук)\s+(?:на\s+)?(?P<n2>\d+|[а-я ]+)$|"
                r"\b(?:громкость|звук)\s+(?:на\s+)?(?P<n3>\d+)\b"), "volume_set"),
    (re.compile(r"\bпогромче\b|\bгромче\b|\bприбавь\b|\bувеличь (?:громкость|звук)\b|\bподними (?:громкость|звук)\b|"
                r"\bдобавь (?:громкость|звук)\b|\bповысь (?:громкость|звук)\b|\bзвук погромче\b|"
                r"\b(?:громкость|звук)\s+(?:выше|больше)\b|\b(?:выше|больше)\s+(?:громкость|звук)\b"), "volume_up"),
    (re.compile(r"\bпотише\b|\bтише\b|\bубавь\b|\bуменьши (?:громкость|звук)\b|\bпонизь (?:громкость|звук)\b|"
                r"\bубери (?:громкость|звук)\b|\bопусти (?:громкость|звук)\b|\bсбавь (?:громкость|звук)\b|"
                r"\b(?:громкость|звук)\s+(?:ниже|меньше)\b|\b(?:ниже|меньше)\s+(?:громкость|звук)\b"), "volume_down"),
    (re.compile(r"\b(?:поставь )?(?:на )?паузу?\b|\bпауза\b|\bостанови (?:музыку|трек|воспроизведение|видео)\b|"
                r"\bприостанови\b"), "media_pause"),
    (re.compile(r"^(?:продолжи|продолжай|играй|возобнови|сними с паузы)(?: музыку| воспроизведение)?$"), "media_play"),
    (re.compile(r"\b(?:следующ\w+|дальше|далее|переключи|пропусти)\b(?: трек| песн\w+| композици\w+)?$"), "media_next"),
    (re.compile(r"\b(?:предыдущ\w+|прошлый|прошлую|назад)\b(?: трек| песн\w+| композици\w+)?$"), "media_prev"),
    (re.compile(r"\bкоторый час\b|\bсколько (?:сейчас )?времени\b|\bскажи (?:мне )?время\b|^время$|\bкакое (?:сейчас )?время\b"), "time"),
    (re.compile(r"\bкакое (?:сегодня )?число\b|\bкакой (?:сегодня )?день\b|\bкакая (?:сегодня )?дата\b|"
                r"\bкакое сегодня\b|\bскажи (?:мне )?дату\b|\bсегодняшн\w+ дат\w+\b"), "date"),
    (re.compile(r"\bтемператур\w*\s+(?:видеокарт\w*|гпу|gpu|процессор\w*|цпу|cpu|проц\w*|комп\w*|пк|ноут\w*|диск\w*|ssd)\b|"
                r"\b(?:видеокарт\w*|гпу|gpu|процессор\w*|цпу|cpu)\s+температур\w*\b"), "gpu_temp"),
    (re.compile(r"\b(?:нагрузк\w*|загрузк\w*)\s+(?:на\s+)?(?:видеокарт\w*|видюх\w*|гпу|gpu)\b|"
                r"\b(?:видеокарт\w*|видюх\w*|гпу|gpu)\s+(?:нагрузк\w*|загрузк\w*)\b"), "gpu_load"),
    (re.compile(r"\b(?:память\s+(?:видеокарт\w*|видюх\w*|гпу|gpu)|видеопамят\w*|сколько\s+(?:свободно\s+)?(?:врам|vram))\b"), "gpu_memory"),
    (re.compile(r"\b(?:нагрузк\w*|загрузк\w*)\s+(?:на\s+)?(?:процессор\w*|проц\w*|цпу|cpu)\b|"
                r"\bоперативк\w*\b|\bсколько\s+(?:занято\s+|свободно\s+)?(?:озу|ram)\b"), "cpu_load"),
    (re.compile(r"^(?!.*\b(?:в|во)\s+\w+)(?!.*\b(?:видеокарт\w*|гпу|gpu|процессор\w*|цпу|cpu|проц\w*|комп\w*|пк|ноут\w*|диск\w*|ssd)\b)"
                r".*(?:\bпогод\w*\b|\bкакая\s+(?:сейчас\s+)?температура\b)"), "weather"),
    (re.compile(r"\bсколько осталось\b"), "time_left"),
    (re.compile(r"\b(?:отмени|удали|убери|выключи|останови|сбрось)\w*\s+(?:все\s+)?таймер\w*"), "cancel_timer"),
    (re.compile(r"\b(?:прочитай|покажи|какие|есть|что)\b.*\b(?:телеграм\w*|телеге|тг)\b|"
                r"\b(?:есть|какие)\s+(?:новые\s+)?сообщени\w*\b"), "tg_read"),
    (re.compile(r"\bтаймер\b"), "timer"),
    # питание — только вся фраза целиком: «перезагрузи страницу», «выключи компьютер через час» сюда не попадают
    (re.compile(r"^(?:пожалуйста )?(?:(?:перезагрузи(?:ть)?|перезагрузка|перезагружай)(?: (?:мой )?" + _PC + r")?|"
                r"перезапусти(?:ть)? (?:мой )?" + _PC + r")(?: пожалуйста)?$"), "restart"),
    (re.compile(r"^(?:пожалуйста )?(?:(?:выключи(?:ть)?|выруби|отключи|заверши работу|завершить работу) (?:мой )?"
                + _PC + r"|(?:выключи|выруби) все|завершение работы|выключение)(?: пожалуйста)?$"), "shutdown"),
    (re.compile(r"^(?:сон|в сон|спящий режим|режим сна|усыпи (?:" + _PC + r")|(?:ложись|иди) спать|"
                r"переведи (?:" + _PC + r") в (?:сон|спящий режим))$"), "sleep"),
    (re.compile(r"^(?:пожалуйста )?(?:заблокируй|заблокировать|блокировка)(?: (?:мой )?(?:экран|" + _PC + r"))?"
                r"(?: пожалуйста)?$"), "lock"),
]


def _clean_tg_text(text: str) -> str:
    return re.sub(r"^что\s+", "", text.strip())


_TG_QUESTION = re.compile(r"^(?:пожалуйста\s+)?скажи\s+(?:(?:мне\s+)?что\s+в\s+(?:телеграм\w*|телеге|тг)\b|"
                          r"(?:мне\s+)?в\s+(?:телеграм\w*|телеге|тг)\s+(?:есть|кто|сколько|какие|что нового)\b|"
                          r"(?:мне|что|есть)\b)")
_TG_NOT_NAMES = {"подробнее", "короче", "лучше", "проще", "еще", "уже", "точнее", "быстрее", "четче", "громче",
                 "тише", "вкратце", "честно", "если", "или", "все", "прежде", "по", "обязательно", "позже"}


def _looks_like_recipient(word: str) -> bool:
    """«ответь саше …» — имя в дательном падеже; «ответь коротко …» — нет."""
    return word in _TG_PRONOUNS or (word.endswith(("е", "у", "ю", "и")) and word not in _TG_NOT_NAMES)


def _tg_send_intent(norm: str) -> tuple[str, dict] | None:
    if _TG_QUESTION.match(norm):
        return None
    for rx in (_TG_CONTACT_IN, _TG_IN_CONTACT):
        m = rx.match(norm)
        if m:
            contact = m.group("contact").strip()
            text = m.group("text").strip()
            if contact in _TG_SKIP_CONTACTS:
                return None
            if contact == "что":
                return "tg_send", {"text": text}
            if contact in _TG_PRONOUNS:
                return "tg_send", {"text": _clean_tg_text(text)}
            return "tg_send", {"contact": contact, "text": _clean_tg_text(text)}
    m = _TG_IN_PLAIN.match(norm)
    if m:
        return "tg_send", {"text": _clean_tg_text(m.group("text"))}
    m = _TG_REPLY.match(norm)
    if m:
        contact = m.group("contact").strip()
        if contact not in _TG_SKIP_CONTACTS and _looks_like_recipient(contact):
            text = _clean_tg_text(m.group("text"))
            if contact in _TG_PRONOUNS:
                return "tg_send", {"text": text}
            return "tg_send", {"contact": contact, "text": text}
    return None


_OBS_SUFFIX = r"(?:\s+(?:экрана|видео))?(?:\s+(?:в\s+)?(?:обс\s+студи\w*|obs\s+studio|обс|obs))?"
_OBS_START = re.compile(
    r"^(?:пожалуйста\s+)?(?:начни|запусти|включи|старт)\s+запис[ьи]" + _OBS_SUFFIX + r"$"
)
_OBS_STOP = re.compile(
    r"^(?:пожалуйста\s+)?(?:(?:останови|стоп|выключи|отключи|закончи|заверши|прекрати|закрой|хватит)\s+"
    r"(?:мне\s+)?(?:эту\s+)?запис\w*" + _OBS_SUFFIX + r"|запись\s+стоп)$"
)
_OBS_PAUSE = re.compile(
    r"^(?:пожалуйста\s+)?(?:пауз\w*\s+запис\w*|поставь\s+запись\s+на\s+паузу|продолжи\s+запись)" + _OBS_SUFFIX + r"$"
)

_WIN_MIN_ALL = re.compile(r"^(?:пожалуйста\s+)?(?:сверни\s+(?:все\s+окна|все|всё)|покажи\s+рабочий\s+стол)$")
_WIN_MIN_CUR = re.compile(r"^(?:пожалуйста\s+)?сверни(?:\s+(?:это\s+|текущее\s+)?окно)?$")
_WIN_MIN_NAME = re.compile(r"^(?:пожалуйста\s+)?сверни\s+(?P<target>.+)$")
_WIN_MAX_CUR = re.compile(
    r"^(?:пожалуйста\s+)?(?:разверни(?:\s+(?:это\s+|текущее\s+)?окно|\s+на\s+весь\s+экран)?|на\s+весь\s+экран)$"
)
_WIN_MAX_NAME = re.compile(r"^(?:пожалуйста\s+)?разверни\s+(?P<target>.+)$")
_WIN_FOCUS_NAME = re.compile(
    r"^(?:пожалуйста\s+)?(?:переключись?\s+на|переключи\s+на|покажи\s+окно|верни\s+окно|открой\s+окно)\s+(?P<target>.+)$"
)
_WIN_CLOSE_CUR = re.compile(r"^(?:пожалуйста\s+)?закрой\s+(?:это\s+|текущее\s+)?окно$")
_WIN_CLOSE_NAME = re.compile(r"^(?:пожалуйста\s+)?закрой\s+окно\s+(?P<target>.+)$")


def _window_intent(norm: str) -> tuple[str, dict] | None:
    if _WIN_MIN_ALL.match(norm):
        return "window_minimize", {"target": "all"}
    if _WIN_MIN_CUR.match(norm):
        return "window_minimize", {"target": ""}
    if m := _WIN_MIN_NAME.match(norm):
        return "window_minimize", {"target": m.group("target").strip()}
    if _WIN_MAX_CUR.match(norm):
        return "window_focus", {"target": "", "maximize": True}
    if m := _WIN_MAX_NAME.match(norm):
        return "window_focus", {"target": m.group("target").strip(), "maximize": True}
    if m := _WIN_FOCUS_NAME.match(norm):
        return "window_focus", {"target": m.group("target").strip(), "maximize": False}
    if _WIN_CLOSE_CUR.match(norm):
        return "window_close", {"target": ""}
    if m := _WIN_CLOSE_NAME.match(norm):
        return "window_close", {"target": m.group("target").strip()}
    return None


_NUM = r"(?:\d+|[а-я]+(?:\s+(?:один|одну|два|две|три|четыре|пять|шесть|семь|восемь|девять)\b)?)"
_PCT = r"(?:\s+процент\w*)?"
_VOL_DELTA_UP = re.compile(
    rf"(?:\b(?:громкост\w*|звук)\s*(?:\+\s*|плюс\s+)(?P<n1>{_NUM})\b|"
    rf"\b(?:прибавь|увеличь|подними|добавь|повысь)\s+(?:громкост\w*|звук)\s+на\s+(?P<n2>{_NUM})\b|"
    rf"\b(?:громкост\w*|звук)\s+на\s+(?P<n3>{_NUM}){_PCT}\s+(?:больше|выше|громче)\b|"
    rf"\b(?:громкост\w*|звук)\s+(?:выше|больше)\s+на\s+(?P<n4>{_NUM})\b|"
    rf"\b(?:по)?громче\s+на\s+(?P<n5>{_NUM})\b)"
)
_VOL_DELTA_DOWN = re.compile(
    rf"(?:\b(?:громкост\w*|звук)\s*(?:-\s*|минус\s+)(?P<n1>{_NUM})\b|"
    rf"\b(?:убавь|уменьши|понизь|опусти|сбавь)\s+(?:громкост\w*|звук)\s+на\s+(?P<n2>{_NUM})\b|"
    rf"\b(?:громкост\w*|звук)\s+на\s+(?P<n3>{_NUM}){_PCT}\s+(?:меньше|ниже|тише)\b|"
    rf"\b(?:громкост\w*|звук)\s+(?:ниже|меньше)\s+на\s+(?P<n4>{_NUM})\b|"
    rf"\b(?:по)?тише\s+на\s+(?P<n5>{_NUM})\b)"
)
_VOL_RELATIVE = re.compile(r"\b(?:раза?|(?:по)?тише|(?:по)?громче|больше|меньше|выше|ниже)\b")


def _volume_delta_intent(norm: str) -> tuple[str, dict] | None:
    for rx, sign in ((_VOL_DELTA_UP, 1), (_VOL_DELTA_DOWN, -1)):
        m = rx.search(norm)
        if not m:
            continue
        raw = next((v for v in m.groupdict().values() if v), "")
        n = parse_ru_number(raw)
        if n is not None and 1 <= n <= 100:
            return ("volume_up" if sign > 0 else "volume_down"), {"delta": sign * n}
    return None


# только вся фраза: «поставь музыку на паузу», «включи музыку кино» сюда не попадают
_MUSIC = re.compile(r"^(?:пожалуйста )?(?:(?:включи|включить|включай|вруби|запусти|поставь)(?: мне)? )?"
                    r"(?:музон\w*|музыку|музыка)(?: пожалуйста)?$")


def _builtin_intent(norm: str) -> tuple[str, dict] | None:
    tg = _tg_send_intent(norm)
    if tg is not None:
        return tg
    if _OBS_START.match(norm):
        return "obs_start_recording", {}
    if _OBS_STOP.match(norm):
        return "obs_stop_recording", {}
    if _OBS_PAUSE.match(norm):
        return "obs_pause_recording", {}
    if _MUSIC.match(norm):
        return "music", {}
    win = _window_intent(norm)
    if win is not None:
        return win
    vd = _volume_delta_intent(norm)
    if vd is not None:
        return vd
    m = _OPEN.match(norm)
    if m:
        name = m.group("name").strip()
        name = re.sub(r"^(?:мне |пожалуйста )", "", name)
        return "open", {"name": name}
    m = _CLOSE.match(norm)
    if m:
        name = m.group("name").strip()
        name = re.sub(r"^(?:мне |пожалуйста )", "", name)
        return "close", {"name": name}
    for rx, intent in BUILTIN:
        mm = rx.search(norm)
        if not mm:
            continue
        if intent == "cancel_timer" and re.search(r"\bвсе\b", norm):
            return intent, {"all": True}
        if intent == "volume_set":
            if _VOL_RELATIVE.search(norm):  # «в два раза тише» — это не «громкость 2»
                continue
            gd = mm.groupdict()
            raw = gd.get("n") or gd.get("n2") or gd.get("n3") or ""
            n = parse_ru_number(raw)
            if n is None:
                n = parse_ru_number(norm)
            if n is None or not 0 <= n <= 100:
                continue
            return intent, {"level": n}
        if intent == "timer":
            sec = parse_duration(norm)
            if sec is None:
                continue
            from .phrases import human_duration
            return intent, {"seconds": sec, "minutes": sec / 60, "duration": human_duration(sec)}
        return intent, {}
    return None


_ALIASES = {  # синонимы имён аргументов при подгонке под schema
    "level": ["level", "value", "percent", "percents", "volume"],
    "seconds": ["seconds", "secs", "duration_s"],
    "minutes": ["minutes", "mins"],
    "name": ["query", "target", "app"],
}


def _adapt_kwargs(kwargs: dict, schema: dict) -> dict:
    props = (schema or {}).get("properties", {}) or {}
    if not props:
        return {}
    out: dict = {}
    for k, v in kwargs.items():
        if k in props:
            key = k
        else:
            key = next((a for a in _ALIASES.get(k, []) if a in props), None)
            if key is None:
                continue
        if key in out and key == k:
            continue
        out[key] = _coerce(v, props[key]) if props[key].get("type") in ("integer", "number") else v
    # не передаём одновременно seconds и minutes
    if "duration" in out:
        out.pop("seconds", None)
        out.pop("minutes", None)
    if "seconds" in out and "minutes" in out:
        del out["minutes"]
    return out


def _find_tool(tools: list, intent: str) -> tuple[Any, dict] | None:
    by_name = {t.name: t for t in tools}
    for name, defaults in INTENT_TOOLS.get(intent, []):
        if name in by_name:
            return by_name[name], defaults
    return None


def route(text: str):
    """Попробовать выполнить команду без LLM. None — не распознано."""
    reg = _get_registry()
    if reg is None:
        return None
    try:
        tools = _tools_list(reg)
    except Exception:
        log.exception("registry.get_all failed")
        return None
    norm = normalize(text)
    if not norm:
        return None
    if norm in _ACKS:
        from eol.core.contracts import ToolResult
        return ToolResult(ok=True, speech=_ACKS[norm], data={})

    # 1. встроенные шаблоны (приоритет: «включи звук» не должно стать «включи {query}»)
    hit = _builtin_intent(norm)
    if hit is not None:
        intent, kwargs = hit
        found = _find_tool(tools, intent)
        if found is not None:
            tool, defaults = found
            call_kwargs = dict(defaults)
            call_kwargs.update(_adapt_kwargs(kwargs, getattr(tool, "params_schema", {})))
            return _safe_call(reg, tool.name, call_kwargs)

    # 2. fast_patterns зарегистрированных инструментов
    nwords = len(norm.split())
    for t in tools:
        schema = getattr(t, "params_schema", None) or {}
        required = schema.get("required") or []
        for pat in getattr(t, "fast_patterns", None) or []:
            rx = _compile_pattern(pat)
            if rx is None:
                log.warning("bad fast_pattern in %s: %s", t.name, pat)
                continue
            m = rx.search(norm)
            if not m:
                continue
            kwargs = _kwargs_from_match(m, schema)
            if any(r not in kwargs for r in required):
                continue  # шаблон без аргументов — пусть решает LLM
            if not m.groupdict() and nwords > 10:
                continue  # слишком длинная фраза для «голого» шаблона
            return _safe_call(reg, t.name, kwargs)
    return None


def _safe_call(reg: Any, name: str, kwargs: dict):
    kwargs.pop("name", None)  # конфликт с позиционным аргументом registry.call
    return reg.call(name, **kwargs)


_PLACEHOLDER = re.compile(r"\{(\w+)\}")


@lru_cache(maxsize=128)
def _compile_pattern(pat: str):
    """regex как есть; шаблон вида «открой {query}» превращается в regex с именованной группой."""
    try:
        if _PLACEHOLDER.search(pat):
            parts = _PLACEHOLDER.split(pat)
            rx = "^(?:пожалуйста )?"
            for i, part in enumerate(parts):
                if i % 2:
                    rx += f"(?P<{part}>.+)"
                else:
                    words = r"\s+".join(re.escape(w) for w in part.split())
                    rx += (r"\s+" if part[:1].isspace() and i else "") + words + (
                        r"\s+" if part[-1:].isspace() and words else "")
            return re.compile(rx + "$", re.IGNORECASE)
        return re.compile(pat, re.IGNORECASE)
    except re.error:
        return None
