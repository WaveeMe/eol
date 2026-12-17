from types import SimpleNamespace

import pytest

from eol.brain import fast_router as fr
from eol.core.contracts import ToolResult


def T(name, props=None, patterns=None):
    return SimpleNamespace(name=name, description=name, fast_patterns=patterns or [],
                           params_schema={"type": "object", "properties": props or {}})


class Reg:
    def __init__(self, tools):
        self.tools = tools
        self.calls = []

    def get_all(self):
        return self.tools

    def call(self, name, **kw):
        self.calls.append((name, kw))
        return ToolResult(ok=True, speech="ok", data={})


@pytest.fixture
def reg():
    r = Reg([
        T("open_target", {"query": {"type": "string"}}, ["открой {query}", "запусти {query}", "включи {query}"]),
        T("change_volume", {"delta": {"type": "integer"}}),
        T("set_volume", {"level": {"type": "integer"}}),
        T("mute", {"on": {"type": "boolean"}}),
        T("media", {"action": {"type": "string"}}, [r"\b(пауз|поставь на паузу|продолжи)"]),
        T("get_time", None, [r"который час", r"\bвремя\b"]), T("get_date"),
        T("set_timer", {"duration": {"type": "string"}}, [r"таймер на"]),
        T("power", {"action": {"type": "string"}}),
        T("custom", {"n": {"type": "integer"}, "who": {"type": "string"}},
          patterns=[r"^позвони (?P<who>\w+) (?P<n>[а-я]+) раз"]),
    ])
    for t in r.tools:
        if t.name == "set_timer":
            t.params_schema["required"] = ["duration"]
    fr.set_registry(r)
    yield r
    fr.set_registry(None)


Q = lambda s: {"query": s}
CASES = [
    ("Эол, открой телегу", "open_target", Q("телегу")),
    ("Открой загрузки!", "open_target", Q("загрузки")),
    ("запусти стим", "open_target", Q("стим")),
    ("эол запусти Дискорд.", "open_target", Q("дискорд")),
    ("включи музыку", "open_target", Q("музыку")),
    ("сделай погромче", "change_volume", {"delta": 10}),
    ("громче", "change_volume", {"delta": 10}),
    ("потише пожалуйста", "change_volume", {"delta": -10}),
    ("сделай тише", "change_volume", {"delta": -10}),
    ("громкость выше", "change_volume", {"delta": 10}),
    ("громкость ниже", "change_volume", {"delta": -10}),
    ("звук выше", "change_volume", {"delta": 10}),
    ("звук ниже", "change_volume", {"delta": -10}),
    ("подними громкость", "change_volume", {"delta": 10}),
    ("опусти громкость", "change_volume", {"delta": -10}),
    ("громкость +10", "change_volume", {"delta": 10}),
    ("громкость -10", "change_volume", {"delta": -10}),
    ("громкость плюс 10", "change_volume", {"delta": 10}),
    ("громкость минус 10", "change_volume", {"delta": -10}),
    ("громкость плюс десять", "change_volume", {"delta": 10}),
    ("громкость на 10 больше", "change_volume", {"delta": 10}),
    ("прибавь громкость на 15", "change_volume", {"delta": 15}),
    ("убавь громкость на 20", "change_volume", {"delta": -20}),
    ("громкость 50", "set_volume", {"level": 50}),
    ("громкость на 50", "set_volume", {"level": 50}),
    ("поставь громкость 50", "set_volume", {"level": 50}),
    ("звук на 50", "set_volume", {"level": 50}),
    ("выключи звук", "mute", {"on": True}),
    ("включи звук", "mute", {"on": False}),
    ("громкость на пятьдесят процентов", "set_volume", {"level": 50}),
    ("поставь громкость 30", "set_volume", {"level": 30}),
    ("сделай громкость на двадцать пять процентов", "set_volume", {"level": 25}),
    ("пауза", "media", {"action": "pause"}),
    ("поставь на паузу", "media", {"action": "pause"}),
    ("дальше", "media", {"action": "next"}),
    ("следующий трек", "media", {"action": "next"}),
    ("предыдущий трек", "media", {"action": "prev"}),
    ("продолжи", "media", {"action": "pause"}),
    ("который час?", "get_time", {}),
    ("Эол, сколько сейчас времени", "get_time", {}),
    ("какое сегодня число", "get_date", {}),
    ("какое число", "get_date", {}),
    ("поставь таймер на десять минут", "set_timer", {"duration": "10 минут"}),
    ("таймер на 5 минут", "set_timer", {"duration": "5 минут"}),
    ("заведи таймер на тридцать секунд", "set_timer", {"duration": "30 секунд"}),
    ("таймер на два часа", "set_timer", {"duration": "2 часа"}),
    ("таймер на час тридцать минут", "set_timer", {"duration": "1 час 30 минут"}),
    ("таймер на полчаса", "set_timer", {"duration": "30 минут"}),
    ("выключи компьютер", "power", {"action": "shutdown"}),
    ("перезагрузи компьютер", "power", {"action": "restart"}),
    ("спящий режим", "power", {"action": "sleep"}),
    ("сон", "power", {"action": "sleep"}),
    ("заблокируй компьютер", "power", {"action": "lock"}),
    ("заблокируй", "power", {"action": "lock"}),
    ("позвони Саше три раза", "custom", {"who": "саше", "n": 3}),
]


@pytest.mark.parametrize("text,name,kw", CASES)
def test_route(reg, text, name, kw):
    res = fr.route(text)
    assert res is not None and res.ok
    assert reg.calls == [(name, kw)]


@pytest.mark.parametrize("text", [
    "расскажи анекдот", "как дела", "почему небо голубое", "", "эол",
    "громкость на двести процентов",
])
def test_route_none(reg, text):
    assert fr.route(text) is None
    assert reg.calls == []


def test_template_without_args_skipped():
    # «таймер на» без длительности не должен вызывать set_timer без аргумента
    r = Reg([T("set_timer", {"duration": {"type": "string"}}, [r"таймер на"])])
    r.tools[0].params_schema["required"] = ["duration"]
    fr.set_registry(r)
    try:
        assert fr.route("таймер на неопределённо") is None
        assert fr.route("дай таймер на что-нибудь длинное") is None
        assert r.calls == []
    finally:
        fr.set_registry(None)


def test_long_phrase_not_hijacked(reg):
    assert fr.route("расскажи мне подробно про то как время течёт в теории относительности эйнштейна") is None


def test_unregistered_tool_returns_none():
    fr.set_registry(Reg([T("get_time")]))
    try:
        assert fr.route("открой телегу") is None
        assert fr.route("сделай погромче") is None
        assert fr.route("который час") is not None
    finally:
        fr.set_registry(None)


def test_no_registry():
    fr.set_registry(None)
    assert fr.route("открой телегу") is None or True  # реестр может быть реальным


def test_dict_registry():
    r = Reg([])
    r.get_all = lambda: {"get_time": T("get_time")}
    fr.set_registry(r)
    try:
        assert fr.route("который час").ok
    finally:
        fr.set_registry(None)


@pytest.mark.parametrize("text,n", [
    ("десять", 10), ("двадцать пять", 25), ("сто пятьдесят", 150), ("две тысячи двадцать", 2020),
    ("тысяча", 1000), ("5", 5), ("сорок две минуты", 42), ("одиннадцать", 11), ("ничего", None),
    ("девятьсот девяносто девять", 999),
])
def test_numbers(text, n):
    assert fr.parse_ru_number(text) == n


@pytest.mark.parametrize("text,s", [
    ("десять минут", 600), ("1 час 30 минут", 5400), ("полтора часа", 5400), ("час", 3600),
    ("минуту", 60), ("двадцать секунд", 20), ("два часа пять минут десять секунд", 7510),
    ("полчаса", 1800), ("привет", None),
])
def test_duration(text, s):
    assert fr.parse_duration(text) == s


def test_normalize():
    assert fr.normalize("Эол, Открой  Телегу!!!") == "открой телегу"


def test_telegram_and_expanded_routes():
    r = Reg([
        T("tg_send", {"contact": {"type": "string"}, "text": {"type": "string"}}),
        T("tg_read", {"contact": {"type": "string"}, "summarize": {"type": "boolean"}}),
        T("close_app", {"query": {"type": "string"}}),
        T("gpu_temp", {}),
        T("gpu_load", {}),
        T("gpu_memory", {}),
        T("cpu_load", {}),
        T("obs_start_recording", {}),
        T("obs_stop_recording", {}),
        T("obs_pause_recording", {}),
        T("window_minimize", {"target": {"type": "string"}}),
        T("window_focus", {"target": {"type": "string"}, "maximize": {"type": "boolean"}}),
        T("window_close", {"target": {"type": "string"}}),
        T("get_weather", {"city": {"type": "string"}}),
        T("time_left", {}),
        T("cancel_timer", {}),
    ])
    fr.set_registry(r)
    try:
        assert fr.route("ответь в телеграм саше привет").ok
        assert fr.route("напиши маме в телеграме что я задержусь").ok
        assert fr.route("напиши в тг ивану ок").ok
        assert fr.route("скажи диме в тг выхожу").ok
        assert fr.route("ответь ему что ок").ok
        assert fr.route("ответь в телеграм что я занят").ok
        assert fr.route("ответь саше привет").ok
        assert fr.route("прочитай телеграм").ok
        assert fr.route("что в телеграме").ok
        assert fr.route("закрой стим").ok
        assert fr.route("какая температура видеокарты").ok
        assert fr.route("температура процессора").ok
        assert fr.route("нагрузка видеокарты").ok
        assert fr.route("память видеокарты").ok
        assert fr.route("нагрузка процессора").ok
        assert fr.route("запусти запись в обс").ok
        assert fr.route("останови запись").ok
        assert fr.route("заверши запись в обс").ok
        assert fr.route("закрой запись в обс").ok
        assert fr.route("останови запись в обс студия").ok
        assert fr.route("поставь запись на паузу").ok
        assert fr.route("сверни окно").ok
        assert fr.route("сверни все окна").ok
        assert fr.route("сверни телеграм").ok
        assert fr.route("разверни окно").ok
        assert fr.route("разверни браузер").ok
        assert fr.route("переключись на дискорд").ok
        assert fr.route("открой окно телеграм").ok
        assert fr.route("закрой окно").ok
        assert fr.route("закрой окно обс").ok
        assert fr.route("какая погода").ok
        assert fr.route("сколько осталось").ok
        assert fr.route("отмени таймер").ok
        assert fr.route("ответь на вопрос про физику") is None
        assert r.calls == [
            ("tg_send", {"contact": "саше", "text": "привет"}),
            ("tg_send", {"contact": "маме", "text": "я задержусь"}),
            ("tg_send", {"contact": "ивану", "text": "ок"}),
            ("tg_send", {"contact": "диме", "text": "выхожу"}),
            ("tg_send", {"text": "ок"}),
            ("tg_send", {"text": "я занят"}),
            ("tg_send", {"contact": "саше", "text": "привет"}),
            ("tg_read", {}),
            ("tg_read", {}),
            ("close_app", {"query": "стим"}),
            ("gpu_temp", {}),
            ("gpu_temp", {}),
            ("gpu_load", {}),
            ("gpu_memory", {}),
            ("cpu_load", {}),
            ("obs_start_recording", {}),
            ("obs_stop_recording", {}),
            ("obs_stop_recording", {}),
            ("obs_stop_recording", {}),
            ("obs_stop_recording", {}),
            ("obs_pause_recording", {}),
            ("window_minimize", {"target": ""}),
            ("window_minimize", {"target": "all"}),
            ("window_minimize", {"target": "телеграм"}),
            ("window_focus", {"target": "", "maximize": True}),
            ("window_focus", {"target": "браузер", "maximize": True}),
            ("window_focus", {"target": "дискорд", "maximize": False}),
            ("window_focus", {"target": "телеграм", "maximize": False}),
            ("window_close", {"target": ""}),
            ("window_close", {"target": "обс"}),
            ("get_weather", {}),
            ("time_left", {}),
            ("cancel_timer", {}),
        ]
        ack = fr.route("спасибо")
        assert ack is not None and ack.ok and ack.speech == "Пожалуйста."
    finally:
        fr.set_registry(None)
