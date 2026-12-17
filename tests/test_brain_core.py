import json
from datetime import datetime
from types import SimpleNamespace

import pytest
import requests

from eol.brain import phrases
from eol.brain.context import Context
from eol.brain.llm import LLM, SentenceSplitter, ThinkStripper, clean_text, ensure_model
from eol.brain.prompts import build_system_prompt
from eol.core.contracts import ToolResult


# ---------- context ----------
def test_context_basic_and_limit():
    t = [0.0]
    c = Context(clock=lambda: t[0])
    for i in range(15):
        c.add("user", str(i))
    m = c.messages()
    assert len(m) == 6 and m[-1] == {"role": "user", "content": "14"}


def test_context_idle_timeout():
    t = [0.0]
    c = Context(clock=lambda: t[0])
    c.add("user", "привет")
    t[0] = 599
    assert len(c.messages()) == 1
    t[0] = 599 + 601
    assert c.messages() == []
    c.add("user", "ещё")
    assert len(c.messages()) == 1
    c.reset()
    assert c.messages() == []


# ---------- prompts ----------
def test_prompt():
    p = build_system_prompt(["Пользователя зовут Саша"])
    assert "сэр" not in p.lower() and "/no_think" in p and "Саша" in p and "markdown" in p
    assert "Факты о пользователе" not in build_system_prompt([])


def test_prompt_user_name(monkeypatch):
    from eol.core.config import cfg
    monkeypatch.setitem(cfg, "user_name", "Николай")
    p = build_system_prompt([])
    assert "Николай" in p
    monkeypatch.setitem(cfg, "user_name", "")
    assert "сэр" not in build_system_prompt([]).lower()


# ---------- phrases ----------
def test_pick():
    assert "Telegram" in phrases.pick("opening_app", name="Telegram")
    assert phrases.pick("shutdown_goodbye") == "Выключаю."
    assert phrases.pick("ready") in phrases.PHRASES["ready"]
    for k in ("opening_app", "time_is", "volume_up", "volume_down", "muted", "sent_ok", "shutdown_goodbye",
              "not_understood", "error", "ready", "timer_set", "alarm_set", "cancelled"):
        assert k in phrases.PHRASES
    assert "сэр" not in phrases.pick("time_is", time_text="девять").lower()


@pytest.mark.parametrize("h,m,exp", [
    (20, 45, "без четверти девять вечера"),
    (9, 0, "ровно девять утра"),
    (12, 0, "полдень"),
    (0, 0, "полночь"),
    (21, 15, "четверть десятого вечера"),
    (14, 30, "половина третьего дня"),
    (7, 5, "семь ноль пять утра"),
    (15, 42, "три сорок два дня"),
    (1, 0, "час ночи"),
])
def test_human_time(h, m, exp):
    assert phrases.human_time(datetime(2026, 1, 1, h, m)) == exp


def test_duration_plural():
    assert phrases.human_duration(90) == "1 минута 30 секунд"
    assert phrases.human_duration(7200) == "2 часа"
    assert phrases.plural(11, "а", "б", "в") == "в"


# ---------- clean / think ----------
def test_clean_text():
    assert clean_text("**Привет**, сэр 😀!") == "Привет, сэр !"
    assert clean_text("# Заголовок\n- пункт один\n- пункт два") == "Заголовок\nпункт один\nпункт два"
    assert clean_text("<think>секрет</think>Ответ") == "Ответ"
    assert clean_text("мысли\nещё мысли</think>Ответ") == "Ответ"
    assert clean_text("префикс</think>Да<think>хм</think>") == "Да"
    assert clean_text("см. [сайт](http://x.ru)") == "см. сайт"
    assert clean_text("Погода в Глазго: <工具已用尽>, ясно.") == "Погода в Глазго: , ясно."
    assert clean_text("Ответ: 工具已用尽 Готово.") == "Ответ: Готово."
    assert clean_text("<tool_call>{\"name\":\"x\"}</tool_call>Готово.") == "Готово."


def test_think_stripper_split_tags():
    s = ThinkStripper()
    out = "".join(s.feed(x) for x in ["Да<thi", "nk>рассужд", "аю</thi", "nk>, сэр", " <"])
    out += s.flush()
    assert out == "Да, сэр <"


def test_think_stripper_unmatched_close():
    s = ThinkStripper()
    assert s.feed("мысли</think>Ответ") + s.feed(" готов.") + s.flush() == "Ответ готов."
    s2 = ThinkStripper()
    assert s2.feed("</thi") + s2.feed("nk>Видно") + s2.flush() == "Видно"


# ---------- sentence splitter ----------
def split_all(chunks):
    sp = SentenceSplitter()
    out = []
    for c in chunks:
        out += sp.feed(c)
    return out + sp.flush()


def test_split_basic():
    assert split_all(["Привет, сэр. Как ", "дела? Отлично! Ну", " вот"]) == [
        "Привет, сэр.", "Как дела?", "Отлично!", "Ну вот"]


def test_split_no_cut_numbers_abbrev():
    assert split_all(["Курс 3.5 рубля, в 2020 г. было иначе. Конец."]) == [
        "Курс 3.5 рубля, в 2020 г. было иначе.", "Конец."]
    assert split_all(["Яблоки, груши и т.д. закончились. Ладно."]) == [
        "Яблоки, груши и т.д. закончились.", "Ладно."]
    assert split_all(["Яблоки, груши и т.д. Дальше."]) == ["Яблоки, груши и т.д.", "Дальше."]
    assert split_all(["Написал А. С. Пушкин. Да."]) == ["Написал А. С. Пушкин.", "Да."]


def test_split_ellipsis_newline():
    assert split_all(["Ну… ладно\nхорошо... итак."]) == ["Ну…", "ладно", "хорошо...", "итак."]


def test_split_char_by_char():
    txt = "Первое. Второе, 2.5 раза! Третье?"
    assert split_all(list(txt)) == ["Первое.", "Второе, 2.5 раза!", "Третье?"]


# ---------- fake http / registry ----------
class FakeResp:
    def __init__(self, lines, status=200):
        self.lines, self.status_code = lines, status

    def raise_for_status(self):
        if self.status_code >= 400:
            e = requests.exceptions.HTTPError("err")
            e.response = self
            raise e

    def iter_lines(self):
        return iter(json.dumps(l, ensure_ascii=False).encode() for l in self.lines)

    def json(self):
        return self.lines

    def close(self):
        pass


def chunks(*texts, tool_calls=None):
    out = [{"message": {"role": "assistant", "content": t}, "done": False} for t in texts]
    if tool_calls:
        out.append({"message": {"role": "assistant", "content": "", "tool_calls": tool_calls}, "done": False})
    out.append({"done": True})
    return out


class FakeHttp:
    def __init__(self, responses=None, exc=None):
        self.responses = list(responses or [])
        self.exc = exc
        self.calls = []

    def post(self, url, json=None, **kw):
        self.calls.append((url, json, kw))
        if self.exc:
            raise self.exc
        return self.responses.pop(0)

    def get(self, url, **kw):
        self.calls.append((url, None, kw))
        return self.responses.pop(0)


class FakeReg:
    def __init__(self, speech=None):
        self.speech = speech
        self.called = []
        self.t = SimpleNamespace(name="get_time", description="время",
                                 params_schema={"type": "object", "properties": {"tz": {"type": "string"}}},
                                 fast_patterns=[])

    def get_all(self):
        return [self.t]

    def call(self, name, **kw):
        self.called.append((name, kw))
        return ToolResult(ok=True, speech=self.speech, data={"time": "21:00"})


def mk(responses=None, reg=None, exc=None):
    http = FakeHttp(responses, exc)
    return LLM(cfg={}, http=http, registry=reg or FakeReg()), http


# ---------- LLM ----------
def test_respond_streams_sentences_and_updates_context():
    llm, http = mk([FakeResp(chunks("<think>хм</think>**Добрый", " вечер**, сэр. Чем ", "могу помочь? 😀"))])
    ctx = Context()
    out = list(llm.respond("привет", ctx, ["факт"]))
    assert out == ["Добрый вечер, сэр.", "Чем могу помочь?"]
    payload = http.calls[0][1]
    assert payload["stream"] is True and payload["think"] is False
    assert payload["options"]["num_ctx"] == 4096 and payload["keep_alive"] == "1m"
    assert payload["model"] == "qwen3:4b"
    assert payload["tools"][0]["function"]["name"] == "get_time"
    assert "факт" in payload["messages"][0]["content"]
    assert [m["role"] for m in ctx.messages()] == ["user", "assistant"]


def test_tool_call_loop():
    tc = [{"function": {"name": "get_time", "arguments": {"tz": "msk"}}}]
    llm, http = mk([FakeResp(chunks(tool_calls=tc)), FakeResp(chunks("Девять вечера, сэр."))])
    reg = llm._registry
    out = list(llm.respond("сколько?", Context(), []))
    assert out == ["Девять вечера, сэр."]
    assert reg.called == [("get_time", {"tz": "msk"})]
    second = http.calls[1][1]["messages"]
    assert second[-1]["role"] == "tool" and "21:00" in second[-1]["content"]
    assert second[-2]["tool_calls"] == tc


def test_tool_speech_ends():
    tc = [{"function": {"name": "get_time", "arguments": "{}"}}]
    reg = FakeReg(speech="Ровно девять, сэр.")
    llm, http = mk([FakeResp(chunks(tool_calls=tc))], reg=reg)
    assert list(llm.respond("время", Context(), [])) == ["Ровно девять, сэр."]
    assert len(http.calls) == 1


def test_tool_rounds_capped():
    tc = [{"function": {"name": "get_time", "arguments": {}}}]
    resp = [FakeResp(chunks(tool_calls=tc)) for _ in range(3)] + [FakeResp(chunks("Готово."))]
    llm, http = mk(resp)
    assert list(llm.respond("x", Context(), [])) == ["Готово."]
    assert len(http.calls) == 4
    assert "tools" not in http.calls[3][1]


def test_ollama_down():
    llm, _ = mk(exc=requests.exceptions.ConnectionError("x"))
    out = list(llm.respond("привет", Context(), []))
    assert len(out) == 1 and "Ollama не запущена" in out[0]


def test_ollama_timeout():
    llm, _ = mk(exc=requests.exceptions.ReadTimeout("x"))
    assert "вовремя" in "".join(llm.respond("привет", Context(), []))


def test_warmup_nonblocking():
    llm, http = mk([FakeResp([])])
    llm.warmup().join(2)
    url, payload, _ = http.calls[0]
    assert url.endswith("/api/chat") and payload["options"]["num_predict"] == 1 and payload["keep_alive"] == "1m"
    assert payload["messages"][0]["role"] == "system" and payload["stream"] is False
    llm2, _ = mk(exc=requests.exceptions.ConnectionError("x"))
    llm2.warmup().join(2)  # не бросает


def test_ensure_model_present():
    http = FakeHttp([FakeResp({"models": [{"name": "qwen3:4b"}]})])
    assert list(ensure_model("http://h", "qwen3:4b", http)) == [{"status": "ready", "percent": 100}]


def test_ensure_model_pull():
    http = FakeHttp([FakeResp({"models": []}),
                     FakeResp([{"status": "pulling", "total": 100, "completed": 50}, {"status": "success"}])])
    out = list(ensure_model("http://h", "qwen3:4b", http))
    assert any(o["percent"] == 50 for o in out) and out[-1]["status"] == "ready"


def test_ensure_model_no_server():
    class H:
        def get(self, *a, **k):
            raise requests.exceptions.ConnectionError()
    out = list(ensure_model("http://h", "m", H()))
    assert out[-1]["status"] == "error"


def test_ensure_model_closes_pull_resp():
    closed = []

    class PullResp(FakeResp):
        def close(self):
            closed.append(True)

    http = FakeHttp([FakeResp({"models": []}), PullResp([{"error": "boom"}])])
    out = list(ensure_model("http://h", "qwen3:4b", http))
    assert out[-1]["status"] == "error"
    assert closed == [True]


def test_model_forces_thinking_and_auto_think(monkeypatch):
    from eol.brain import llm as llm_mod
    llm_mod._FORCED_THINK_CACHE.clear()
    calls = []

    def fake_post(url, json=None, timeout=None, **kw):
        calls.append(url)
        if json["model"] == "forced:4b":
            return FakeResp({"template": "<|im_start|>assistant\n<think>\n"})
        if json["model"] == "qwen3-real:4b":
            return FakeResp({
                "template": "{{ if (and $.IsThinkSet (and .Thinking $last)) -}}<think>{{ .Thinking }}</think>{{ end -}}"
                            "{{- if and (ne .Role \"assistant\") $last }}<|im_start|>assistant\n<think>\n{{ end }}"
            })
        if json["model"] == "guarded:4b":
            return FakeResp({"template": "{{ if .Think }}<think>{{ end }}"})
        raise requests.exceptions.ConnectionError("down")

    monkeypatch.setattr(requests, "post", fake_post)
    assert LLM(cfg={"llm": {"host": "http://t1", "model": "forced:4b"}})._model_forces_thinking() is True
    assert LLM(cfg={"llm": {"host": "http://t1", "model": "forced:4b"}})._model_forces_thinking() is True
    assert len(calls) == 1  # cached
    assert LLM(cfg={"llm": {"host": "http://t1", "model": "qwen3-real:4b"}})._model_forces_thinking() is True
    assert LLM(cfg={"llm": {"host": "http://t1", "model": "guarded:4b"}})._model_forces_thinking() is False
    assert LLM(cfg={"llm": {"host": "http://t1", "model": "err:4b"}})._model_forces_thinking() is False

    # think=True bumps num_predict to >= 1536 in respond and keeps num_predict=1 in warmup
    http = FakeHttp([FakeResp(chunks("Ответ.")), FakeResp([])])
    l = LLM(cfg={"llm": {"think": True, "num_predict": 256}}, http=http, registry=FakeReg())
    assert list(l.respond("привет", Context(), [])) == ["Ответ."]
    assert http.calls[0][1]["think"] is True
    assert http.calls[0][1]["options"]["num_predict"] == 1536
    # warmup right after respond is skipped; after cooldown it runs
    l.warmup().join(2)
    assert len(http.calls) == 1
    l._last_used = None
    l.warmup().join(2)
    assert http.calls[1][1]["think"] is True
    assert http.calls[1][1]["options"]["num_predict"] == 1

    # explicit think=False skips /api/show and keeps num_predict=64
    calls.clear()
    http2 = FakeHttp([FakeResp(chunks("Ок."))])
    l2 = LLM(cfg={"llm": {"think": False, "num_predict": 64, "model": "forced:4b"}}, http=http2, registry=FakeReg())
    assert list(l2.respond("привет", Context(), [])) == ["Ок."]
    assert calls == []
    assert http2.calls[0][1]["think"] is False
    assert http2.calls[0][1]["options"]["num_predict"] == 64


def test_complete_applies_timeout_and_strips_think(monkeypatch):
    from eol.brain import llm as llm_mod
    seen = {}

    def fake_post(url, json=None, stream=False, timeout=None, **kw):
        if url.endswith("/api/show"):
            return FakeResp({"template": ""})
        seen["timeout"] = timeout
        return FakeResp(chunks("рассуждение</think>Готово, сэр."))

    llm_mod._FORCED_THINK_CACHE.clear()
    monkeypatch.setattr(requests, "post", fake_post)
    res = llm_mod.complete("привет", timeout=17)
    assert res == "Готово, сэр."
    assert seen["timeout"][1] == 17


def test_text_tool_call_recovery_and_empty_fallback():
    from eol.core.events import bus
    states = []
    cb = lambda d: states.append(d.get("state"))
    bus.on("state_changed", cb)
    try:
        reg = FakeReg(speech="Открыл поиск.")
        ws_spec = SimpleNamespace(
            name="web_search", description="search",
            params_schema={"type": "object", "properties": {"query": {"type": "string"}}},
            fast_patterns=[],
        )
        reg.get_all = lambda: [ws_spec]
        llm, _ = mk([FakeResp(chunks('web_search {"query": "test"}'))], reg=reg)
        out = list(llm.respond("найди тест", Context(), []))
        assert out == ["Открыл поиск."]
        assert reg.called == [("web_search", {"query": "test"})]
        assert "searching" in states
    finally:
        bus.off("state_changed", cb)

    llm_empty, _ = mk([FakeResp(chunks("<工具已用尽>"))])
    out_empty = list(llm_empty.respond("привет", Context(), []))
    assert out_empty and out_empty[0] in phrases.PHRASES["not_understood"]


# ---------- поиск ----------
class SearchReg(FakeReg):
    def __init__(self, result=None):
        super().__init__()
        self.result = result or ToolResult(True, None, {"results": [
            {"title": "Эверест", "snippet": "Высота 8848 м."}]})
        self.t = SimpleNamespace(name="web_search", description="search",
                                 params_schema={"type": "object", "properties": {}}, fast_patterns=[])

    def call(self, name, **kw):
        self.called.append((name, kw))
        return self.result


def test_presearch_summarizes_without_tools():
    reg = SearchReg()
    llm, http = mk([FakeResp(chunks("Высота Эвереста 8848 метров."))], reg=reg)
    ctx = Context()
    assert list(llm.respond("какая высота Эвереста", ctx)) == ["Высота Эвереста 8848 метров."]
    assert reg.called == [("web_search", {"query": "какая высота эвереста"})]
    assert len(http.calls) == 1 and "tools" not in http.calls[0][1]
    assert "8848" in http.calls[0][1]["messages"][-1]["content"]
    assert [m["role"] for m in ctx.messages()] == ["user", "assistant"]


def test_invented_number_is_not_spoken():
    llm, _ = mk([FakeResp(chunks("Высота 9999 метров."))], reg=SearchReg())
    assert list(llm.respond("какая высота Эвереста", Context())) == ["Точную цифру не нашёл."]


def test_search_failure_spoken_and_not_remembered():
    reg = SearchReg(ToolResult(False, "Не нашёл в интернете.", {}))
    llm, http = mk(reg=reg)
    ctx = Context()
    assert list(llm.respond("что такое абырвалг", ctx)) == ["Не нашёл в интернете."]
    assert not http.calls and ctx.messages() == []


def test_model_cannot_open_browser_by_itself():
    reg = SearchReg()
    tc = [{"function": {"name": "web_search",
                        "arguments": {"query": "x", "open_browser": True, "engine": "youtube", "name": "z"}}}]
    llm, _ = mk([FakeResp(chunks(tool_calls=tc)), FakeResp(chunks("Ответ."))], reg=reg)
    assert list(llm.respond("а что там", Context())) == ["Ответ."]
    assert reg.called == [("web_search", {"query": "x"})]


@pytest.mark.parametrize("pieces", [
    ["Сейчас поищу. ", 'web_', 'search {"query": "x"}'],
    ['Сейчас поищу. {"name": "web_search", ', '"arguments": {"query": "x"}}'],
    ['Сейчас поищу. <tool_call>{"name": "web_search", "arguments": {"query": "x"}}</tool_call>'],
])
def test_text_tool_call_after_prose_does_not_leak(pieces):
    reg = SearchReg(ToolResult(True, "Нашёл.", {}))
    llm, _ = mk([FakeResp(chunks(*pieces))], reg=reg)
    assert list(llm.respond("а ну", Context())) == ["Сейчас поищу.", "Нашёл."]
    assert reg.called == [("web_search", {"query": "x"})]


def test_broken_json_is_not_spoken():
    llm, _ = mk([FakeResp(chunks('Минуту. web_search {"query": '))], reg=SearchReg())
    assert list(llm.respond("а ну", Context())) == ["Минуту."]


def test_error_not_stored_in_history():
    llm, _ = mk(exc=requests.exceptions.ConnectionError("x"))
    ctx = Context()
    list(llm.respond("привет", ctx))
    assert ctx.messages() == []
