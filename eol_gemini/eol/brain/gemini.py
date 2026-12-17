"""Мозг Эола на Gemini API: потоковый ответ, родной function calling, поиск Google.

Интерфейс тот же, что у старого Ollama-клиента (eol.brain.llm.LLM):
    llm = GeminiLLM(); llm.warmup(); for sentence in llm.respond(text, ctx, facts): ...

Ключ берётся из переменной окружения GEMINI_API_KEY (или GOOGLE_API_KEY), иначе из
config.yaml -> llm.gemini_api_key. Ключ никогда не пишется в лог.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Iterator

from .llm import SentenceSplitter, clean_text
from .prompts import build_system_prompt

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.6-flash"
# Модели для выпадающего списка в настройках (быстрые — первыми).
MODEL_CHOICES = ("gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash")
THINKING_LEVELS = ("minimal", "low", "medium", "high")
MAX_TOOL_ROUNDS = 4
_NAME_OK = re.compile(r"[^a-zA-Z0-9_.\-]")

GEMINI_RULES = (
    "Дополнительно:\n"
    "- {now}\n"
    "- Для свежих фактов, цен, курсов, новостей, спорта, расписаний и всего, в чём не уверен, "
    "пользуйся встроенным поиском Google, а не памятью. Числа и имена бери из найденного точно.\n"
    "- Инструмент web_search вызывай только если пользователь прямо просит открыть поиск "
    "в браузере или на YouTube.\n"
    "- Ответ озвучивается: 1–2 коротких предложения, без ссылок, списков и markdown."
)
GEMINI_RULES_NO_SEARCH = (
    "Дополнительно:\n"
    "- {now}\n"
    "- Ответ озвучивается: 1–2 коротких предложения, без ссылок, списков и markdown."
)

_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря"]

SAY = {
    "no_key": "Нужен ключ Gemini, сэр. Укажите его в настройках.",
    "bad_key": "Ключ Gemini не подошёл, сэр.",
    "quota": "Лимит запросов Gemini исчерпан, сэр. Попробуйте чуть позже.",
    "offline": "Нет связи с сервером, сэр.",
    "timeout": "Сервер не ответил вовремя, сэр.",
    "error": "Не получилось, сэр.",
    "empty": "Прошу прощения, не расслышал.",
    "no_sdk": "Не установлен пакет google-genai, сэр.",
}


# --------------------------------------------------------------------------
def _default_cfg() -> Any:
    try:
        from eol.core.config import cfg
        return cfg
    except Exception:
        return {}


def _cfg_get(cfg: Any, path: str, default: Any) -> Any:
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _registry() -> Any:
    try:
        from eol.tools import registry
        return registry
    except Exception:
        return None


def _mark(name: str) -> None:
    try:
        from eol.core import profiler
        profiler.mark(name)
    except Exception:
        pass


def _emit_state(state: str) -> None:
    try:
        from eol.core.events import bus
        bus.emit("state_changed", {"state": state})
    except Exception:
        log.debug("state emit failed", exc_info=True)


def _now_line() -> str:
    n = datetime.now()
    return (f"Сейчас {n.day} {_MONTHS[n.month - 1]} {n.year} года, {_WEEKDAYS[n.weekday()]}, "
            f"{n.hour:02d}:{n.minute:02d} (местное время пользователя).")


def mask_key(key: str) -> str:
    """Для UI/логов: только хвост ключа."""
    key = (key or "").strip()
    return f"…{key[-4:]}" if len(key) > 8 else ("задан" if key else "")


# --------------------------------------------------------------------------
class GeminiLLM:
    provider = "gemini"

    def __init__(self, cfg: Any = None, client: Any = None, registry: Any = None,
                 types_mod: Any = None) -> None:
        self._cfg = cfg
        self._client = client          # тесты подсовывают фейк
        self._client_key: str | None = None
        self._types = types_mod
        self._registry = registry
        self._model_override: str | None = None
        self._search_ok = True         # False, если API отверг поиск вместе с функциями
        self._last_used: float | None = None
        self._warmup_cooldown = 45.0
        self._lock = threading.Lock()

    # ---- настройки (читаются на каждый запрос: правки в окне настроек — сразу) ----
    def _c(self) -> Any:
        return self._cfg if self._cfg is not None else _default_cfg()

    def _get(self, key: str, default: Any) -> Any:
        return _cfg_get(self._c(), f"llm.{key}", default)

    @property
    def model(self) -> str:
        m = self._model_override or str(self._get("model", "") or "")
        return m if m.startswith("gemini") else DEFAULT_MODEL  # старое «qwen2.5:3b» игнорируем

    @model.setter
    def model(self, value: str) -> None:  # main.py ставит llm.model после сохранения настроек
        self._model_override = str(value) if value and str(value).startswith("gemini") else None

    def api_key(self) -> str:
        env = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        return (env or str(self._get("gemini_api_key", "") or "")).strip()

    @property
    def thinking_level(self) -> str:
        lvl = str(self._get("thinking", "minimal") or "minimal").lower()
        return lvl if lvl in THINKING_LEVELS else "minimal"

    @property
    def use_search(self) -> bool:
        return bool(self._get("google_search", True)) and self._search_ok

    @property
    def early_min(self) -> int:
        return int(self._get("first_chunk_min_chars", 18) or 0)

    @property
    def max_output_tokens(self) -> int:
        return int(self._get("max_output_tokens", 512) or 512)

    # ---- SDK ----
    def _t(self) -> Any:
        if self._types is None:
            from google.genai import types
            self._types = types
        return self._types

    def client(self) -> Any:
        if self._client is not None and self._client_key is None:
            return self._client  # внешний (тестовый) клиент
        key = self.api_key()
        if not key:
            raise MissingKey()
        with self._lock:
            if self._client is None or self._client_key != key:
                from google import genai
                self._client = genai.Client(
                    api_key=key,
                    http_options=self._t().HttpOptions(timeout=30_000),
                )
                self._client_key = key
            return self._client

    # ---- прогрев: только TLS-соединение, никакой нагрузки на ПК ----
    def warmup(self) -> threading.Thread:
        def run() -> None:
            try:
                if self._client is None and not self.api_key():
                    return
                self.client().models.get(model=self.model)
                self._last_used = time.monotonic()
            except Exception as e:
                log.debug("gemini warmup failed: %s", type(e).__name__)

        fresh = self._last_used is not None and time.monotonic() - self._last_used < self._warmup_cooldown
        th = threading.Thread(target=(lambda: None) if fresh else run, name="gemini-warmup", daemon=True)
        th.start()
        return th

    # ---- инструменты ----
    def _tool_specs(self) -> list:
        reg = self._registry if self._registry is not None else _registry()
        if reg is None:
            return []
        tools = reg.get_all()
        return list(tools.values()) if isinstance(tools, dict) else list(tools)

    def _declarations(self, specs: list) -> tuple[list, dict[str, str]]:
        types = self._t()
        decls, names = [], {}
        for t in specs:
            gname = _NAME_OK.sub("_", t.name)[:64]
            if not re.match(r"[a-zA-Z_]", gname):
                gname = "t_" + gname[:62]
            names[gname] = t.name
            desc = t.description or t.name
            if t.name == "web_search" and self.use_search:
                desc = ("Открыть поиск в браузере или на YouTube. Только по прямой просьбе "
                        "«найди/открой в браузере/на ютубе». Для ответов на вопросы не нужен.")
            schema = t.params_schema or {"type": "object", "properties": {}}
            decls.append(types.FunctionDeclaration(name=gname, description=desc,
                                                   parameters_json_schema=schema))
        return decls, names

    def _config(self, facts: list[str] | None, decls: list) -> Any:
        types = self._t()
        search = self.use_search
        system = build_system_prompt(facts or []).replace("/no_think", "").strip()
        system += "\n\n" + (GEMINI_RULES if search else GEMINI_RULES_NO_SEARCH).format(now=_now_line())
        tool_kw: dict = {}
        if decls:
            tool_kw["function_declarations"] = decls
        if search:
            tool_kw["google_search"] = types.GoogleSearch()
        kw: dict = dict(
            system_instruction=system,
            max_output_tokens=self.max_output_tokens,
            thinking_config=types.ThinkingConfig(thinking_level=self.thinking_level),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        if tool_kw:
            kw["tools"] = [types.Tool(**tool_kw)]
        if search and decls:
            kw["tool_config"] = types.ToolConfig(include_server_side_tool_invocations=True)
        return types.GenerateContentConfig(**kw)

    def _contents(self, history: list[dict], user_text: str) -> list:
        types = self._t()
        out = []
        for m in history:
            role = {"user": "user", "assistant": "model"}.get(m.get("role", ""))
            text = str(m.get("content") or "").strip()
            if role and text:
                out.append(types.Content(role=role, parts=[types.Part(text=text)]))
        out.append(types.Content(role="user", parts=[types.Part(text=user_text)]))
        return out

    # ---- основной цикл ----
    def respond(self, user_text: str, context: Any, facts: list[str] | None = None) -> Iterator[str]:
        """Генератор готовых предложений для TTS. Обновляет context (user + assistant)."""
        spoken: list[str] = []
        failed = False

        def emit(s: str) -> str:
            _mark("first_sentence")
            spoken.append(s)
            return s

        try:
            history = context.messages() if context is not None else []
            for attempt in (0, 1):
                try:
                    for s in self._turn(user_text, history, facts):
                        yield emit(s)
                    break
                except Exception as e:
                    # API отверг поиск Google вместе с функциями — повторяем без поиска
                    if attempt == 0 and not spoken and self._search_ok and _is_tool_combo_error(e):
                        log.warning("gemini: google_search + functions rejected, retrying without search")
                        self._search_ok = False
                        continue
                    raise
            if not spoken:
                yield emit(SAY["empty"])
        except MissingKey:
            failed = True
            yield emit(SAY["no_key"])
        except Exception as e:
            failed = True
            log.warning("Gemini failure: %s", _safe_err(e))
            yield emit(error_phrase(e))
        finally:
            self._last_used = time.monotonic()
            if context is not None and spoken and not failed:
                context.add("user", user_text)
                context.add("assistant", " ".join(spoken))

    def _turn(self, user_text: str, history: list[dict], facts: list[str] | None) -> Iterator[str]:
        types = self._t()
        client = self.client()
        specs = self._tool_specs()
        decls, names = self._declarations(specs)
        contents = self._contents(history, user_text)
        for rnd in range(MAX_TOOL_ROUNDS + 1):
            last = rnd == MAX_TOOL_ROUNDS
            config = self._config(facts, [] if last else decls)
            split = SentenceSplitter(self.early_min if rnd == 0 else 0)
            model_parts: list = []
            calls: list = []
            stream = client.models.generate_content_stream(model=self.model, contents=contents,
                                                           config=config)
            try:
                for chunk in stream:
                    for part in _parts(chunk):
                        model_parts.append(part)  # всё как есть: thought_signature обязателен
                        if getattr(part, "function_call", None) is not None:
                            calls.append(part.function_call)
                            continue
                        if getattr(part, "thought", None):
                            continue
                        text = getattr(part, "text", None)
                        if text:
                            _mark("llm_first_token")
                            yield from split.feed(text)
            finally:
                close = getattr(stream, "close", None)
                if close:
                    close()
            yield from split.flush()
            if not calls:
                return

            contents.append(types.Content(role="model", parts=model_parts))
            results = []
            for fc in calls:
                real = names.get(fc.name or "", fc.name or "")
                results.append((fc, real, self._run_tool(real, dict(fc.args or {}), user_text)))
            # инструмент сам сказал готовую фразу — озвучиваем без второго запроса (быстрее)
            if all(r.speech for _, _, r in results):
                for _, _, r in results:
                    text = clean_text(r.speech)
                    if text:
                        yield text
                return
            contents.append(types.Content(role="user", parts=[
                types.Part(function_response=types.FunctionResponse(
                    id=getattr(fc, "id", None), name=fc.name,
                    response=_result_payload(r)))
                for fc, _, r in results
            ]))

    def _run_tool(self, name: str, args: dict, user_text: str) -> Any:
        args.pop("name", None)  # конфликт с позиционным аргументом registry.call
        if name == "web_search":
            low = user_text.lower()
            if not re.search(r"открой|открыть|браузер|покажи", low):
                args.pop("open_browser", None)
            if not re.search(r"ютуб|youtube|видео|ролик", low):
                args.pop("engine", None)
            args.setdefault("query", user_text)
            _emit_state("searching")
        try:
            from eol.core.contracts import ToolResult
        except Exception:  # pragma: no cover
            ToolResult = None  # type: ignore
        reg = self._registry if self._registry is not None else _registry()
        try:
            if reg is None:
                raise RuntimeError("registry unavailable")
            return reg.call(name, **args)
        except Exception as e:
            log.exception("tool %s failed", name)
            if ToolResult is None:
                raise
            return ToolResult(ok=False, data={"error": str(e)})


# --------------------------------------------------------------------------
class MissingKey(RuntimeError):
    pass


def _parts(chunk: Any) -> list:
    cands = getattr(chunk, "candidates", None) or []
    if not cands:
        return []
    content = getattr(cands[0], "content", None)
    return list(getattr(content, "parts", None) or [])


def _result_payload(r: Any) -> dict:
    data = json.loads(json.dumps(r.data or {}, ensure_ascii=False, default=str))
    out: dict = {"ok": bool(r.ok)}
    if r.speech:
        out["speech"] = r.speech
    if data:
        out["data"] = data
    return out


def _status(e: Exception) -> int | None:
    for attr in ("code", "status_code"):
        v = getattr(e, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(e, "response", None)
    v = getattr(resp, "status_code", None)
    return v if isinstance(v, int) else None


def _is_tool_combo_error(e: Exception) -> bool:
    if _status(e) != 400:
        return False
    msg = str(e).lower()
    return any(w in msg for w in ("search", "tool", "server_side", "function"))


def _safe_err(e: Exception) -> str:
    """Текст ошибки без ключа (на случай, если SDK вставит URL с ?key=)."""
    return re.sub(r"(key=|AIza)[A-Za-z0-9_\-]+", r"\1***", f"{type(e).__name__}: {e}")[:300]


def error_phrase(e: Exception) -> str:
    status = _status(e)
    name = type(e).__name__.lower()
    if isinstance(e, ImportError):
        return SAY["no_sdk"]
    if status in (401, 403) or (status == 400 and "api key" in str(e).lower()):
        return SAY["bad_key"]
    if status == 429:
        return SAY["quota"]
    if "timeout" in name or "timed out" in str(e).lower():
        return SAY["timeout"]
    if "connect" in name or "network" in name:
        return SAY["offline"]
    return SAY["error"]


def create_llm(cfg: Any = None) -> Any:
    """Фабрика для main.py: llm.provider = gemini (по умолчанию) | ollama (старый путь)."""
    cfg = cfg if cfg is not None else _default_cfg()
    provider = str(_cfg_get(cfg, "llm.provider", "gemini") or "gemini").lower()
    if provider == "ollama":
        from .llm import LLM
        return LLM(cfg)
    return GeminiLLM(cfg)
