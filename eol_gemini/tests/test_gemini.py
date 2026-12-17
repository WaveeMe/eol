"""Тесты Gemini-мозга на фейковом клиенте (без сети и ключа)."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

genai_types = pytest.importorskip("google.genai.types")

from eol.brain import gemini as G  # noqa: E402
from eol.brain.context import Context  # noqa: E402
from eol.core.contracts import ToolResult  # noqa: E402


def _chunk(*parts):
    return NS(candidates=[NS(content=NS(parts=list(parts)))])


def text(t, **kw):
    return genai_types.Part(text=t, **kw)


def call(name, args, id_="c1", sig=None):
    return genai_types.Part(function_call=genai_types.FunctionCall(name=name, args=args, id=id_),
                            thought_signature=sig)


class FakeModels:
    def __init__(self, scripts, errors=None):
        self.scripts = list(scripts)
        self.errors = list(errors or [])
        self.requests = []

    def generate_content_stream(self, model, contents, config):
        self.requests.append(NS(model=model, contents=list(contents), config=config))
        if self.errors:
            err = self.errors.pop(0)
            if err is not None:
                raise err
        return iter(self.scripts.pop(0))

    def get(self, model):
        return NS(name=model)


class FakeReg:
    def __init__(self, results=None):
        self.results = results or {}
        self.calls = []
        self.specs = {
            "set_timer": NS(name="set_timer", description="Таймер",
                            params_schema={"type": "object",
                                           "properties": {"minutes": {"type": "integer"}}}),
            "get_weather": NS(name="get_weather", description="Погода", params_schema=None),
            "web_search": NS(name="web_search", description="Поиск", params_schema=None),
            "mcp:odd name": NS(name="mcp:odd name", description="MCP", params_schema=None),
        }

    def get_all(self):
        return self.specs

    def call(self, name, /, **kw):
        self.calls.append((name, kw))
        return self.results.get(name, ToolResult(ok=True, data={"x": 1}))


def make(scripts, cfg=None, reg=None, errors=None):
    models = FakeModels(scripts, errors)
    client = NS(models=models)
    cfg = cfg if cfg is not None else {"llm": {"model": "gemini-3.6-flash", "first_chunk_min_chars": 0}}
    llm = G.GeminiLLM(cfg=cfg, client=client, registry=reg or FakeReg(), types_mod=genai_types)
    return llm, models


def test_streams_sentences_and_updates_context():
    llm, models = make([[_chunk(text("Добрый день, сэр. Чем ")), _chunk(text("могу помочь?"))]])
    ctx = Context()
    out = list(llm.respond("привет", ctx))
    assert out == ["Добрый день, сэр.", "Чем могу помочь?"]
    assert [m["role"] for m in ctx.messages()] == ["user", "assistant"]
    cfg = models.requests[0].config
    assert cfg.thinking_config.thinking_level == genai_types.ThinkingLevel.MINIMAL
    assert cfg.automatic_function_calling.disable is True
    assert "/no_think" not in cfg.system_instruction
    assert cfg.tools[0].google_search is not None
    assert cfg.tool_config.include_server_side_tool_invocations is True


def test_history_maps_assistant_to_model():
    llm, models = make([[_chunk(text("Да."))]])
    ctx = Context()
    ctx.add("user", "раз")
    ctx.add("assistant", "два")
    list(llm.respond("три", ctx))
    roles = [c.role for c in models.requests[0].contents]
    assert roles == ["user", "model", "user"]


def test_tool_with_speech_is_spoken_without_second_request():
    reg = FakeReg({"set_timer": ToolResult(ok=True, speech="Пять минут, сэр.")})
    llm, models = make([[_chunk(call("set_timer", {"minutes": 5}, sig=b"s1"))]], reg=reg)
    out = list(llm.respond("таймер на пять минут", Context()))
    assert out == ["Пять минут, сэр."]
    assert reg.calls == [("set_timer", {"minutes": 5})]
    assert len(models.requests) == 1


def test_tool_data_goes_back_with_signature_and_id():
    reg = FakeReg({"get_weather": ToolResult(ok=True, data={"t": -3})})
    llm, models = make([
        [_chunk(call("get_weather", {}, id_="abc", sig=b"sig")), _chunk(text("", thought_signature=b"tail"))],
        [_chunk(text("Минус три, сэр."))],
    ], reg=reg)
    out = list(llm.respond("какая погода", Context()))
    assert out == ["Минус три, сэр."]
    second = models.requests[1].contents
    model_turn, resp_turn = second[-2], second[-1]
    assert model_turn.role == "model"
    assert model_turn.parts[0].thought_signature == b"sig"
    assert model_turn.parts[1].thought_signature == b"tail"  # пустой текст с подписью не теряем
    fr = resp_turn.parts[0].function_response
    assert fr.id == "abc" and fr.name == "get_weather" and fr.response["data"] == {"t": -3}


def test_odd_tool_names_are_sanitized_and_mapped_back():
    reg = FakeReg()
    llm, models = make([[_chunk(call("mcp_odd_name", {}))], [_chunk(text("Готово."))]], reg=reg)
    list(llm.respond("сделай", Context()))
    names = [d.name for d in models.requests[0].config.tools[0].function_declarations]
    assert "mcp_odd_name" in names
    assert reg.calls[0][0] == "mcp:odd name"


def test_web_search_drops_browser_args_unless_asked():
    reg = FakeReg({"web_search": ToolResult(ok=True, speech="Открыл.")})
    llm, _ = make([[_chunk(call("web_search", {"query": "x", "open_browser": True, "engine": "youtube"}))]],
                  reg=reg)
    list(llm.respond("что такое x", Context()))
    assert reg.calls == [("web_search", {"query": "x"})]


def test_thoughts_are_not_spoken():
    llm, _ = make([[_chunk(text("думаю…", thought=True), text("Готово, сэр."))]])
    assert list(llm.respond("сделай", Context())) == ["Готово, сэр."]


def test_missing_key_says_so_and_keeps_context_clean(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    llm = G.GeminiLLM(cfg={"llm": {}}, registry=FakeReg(), types_mod=genai_types)
    ctx = Context()
    assert list(llm.respond("привет", ctx)) == [G.SAY["no_key"]]
    assert ctx.messages() == []


def test_env_key_wins_over_config(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    llm = G.GeminiLLM(cfg={"llm": {"gemini_api_key": "cfg-key"}})
    assert llm.api_key() == "env-key"
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert llm.api_key() == "cfg-key"


def test_old_qwen_model_falls_back_to_default():
    llm = G.GeminiLLM(cfg={"llm": {"model": "qwen2.5:3b"}})
    assert llm.model == G.DEFAULT_MODEL
    llm.model = "gemini-3.5-flash-lite"
    assert llm.model == "gemini-3.5-flash-lite"


class E400(Exception):
    code = 400


def test_retries_without_search_when_combo_rejected():
    llm, models = make([[_chunk(text("Ок."))]],
                       errors=[E400("google_search tool cannot be combined with function"), None])
    assert list(llm.respond("привет", Context())) == ["Ок."]
    assert models.requests[1].config.tools[0].google_search is None
    assert llm.use_search is False


@pytest.mark.parametrize("code,key", [(401, "bad_key"), (403, "bad_key"), (429, "quota"), (500, "error")])
def test_error_phrases(code, key):
    E = type("E", (Exception,), {"code": code})
    llm, _ = make([], errors=[E("boom")])
    ctx = Context()
    assert list(llm.respond("привет", ctx)) == [G.SAY[key]]
    assert ctx.messages() == []


def test_safe_err_hides_key():
    s = G._safe_err(RuntimeError("GET https://x/?key=AIzaSyABCDEF123 failed"))
    assert "ABCDEF" not in s


def test_generator_close_closes_stream():
    closed = []

    class S:
        def __iter__(self):
            yield _chunk(text("Первое предложение. Второе предложение. "))
            yield _chunk(text("Третье."))

        def close(self):
            closed.append(True)

    llm, models = make([])
    models.generate_content_stream = lambda **kw: S()
    gen = llm.respond("расскажи", Context())
    assert next(gen) == "Первое предложение."
    gen.close()
    assert closed == [True]


def test_create_llm_provider_switch():
    assert isinstance(G.create_llm({"llm": {}}), G.GeminiLLM)
    from eol.brain.llm import LLM
    assert isinstance(G.create_llm({"llm": {"provider": "ollama"}}), LLM)


def test_search_off_removes_google_search_and_combo_flag():
    llm, models = make([[_chunk(text("Да."))]],
                       cfg={"llm": {"google_search": False, "thinking": "low"}})
    list(llm.respond("привет", Context()))
    c = models.requests[0].config
    assert c.tools[0].google_search is None
    assert c.tool_config is None
    assert c.thinking_config.thinking_level == genai_types.ThinkingLevel.LOW
