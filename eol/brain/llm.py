"""Клиент Ollama: потоковый чат, tool-calls, нарезка на предложения."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any, Iterator

import requests

from eol.core import profiler

from . import phrases
from .prompts import build_search_messages, build_system_prompt

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 3

# --------------------------------------------------------------------------
# Чистка текста
# --------------------------------------------------------------------------
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF"
    "\U0000FE0F\U0000200D\U00002190-\U000021FF\U00002300-\U000023FF]+"
)


_CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+")
_STRAY_TAGS = re.compile(r"<[^>\n]{1,64}>")


def clean_text(s: str) -> str:
    """Убрать <think>, <tool_call>, CJK, markdown и эмодзи из готового текста."""
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S)
    s = re.sub(r"^.*?</think>", "", s, flags=re.S)
    s = re.sub(r"</?think>", "", s)
    s = re.sub(r"<tool_call>.*?</tool_call>", "", s, flags=re.S)
    s = re.sub(r"</?tool_call>", "", s)
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = _STRAY_TAGS.sub("", s)
    s = _CJK.sub("", s)
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"^\s{0,3}#{1,6}\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", s, flags=re.M)
    s = re.sub(r"(\*\*|__)(.*?)\1", r"\2", s, flags=re.S)
    s = re.sub(r"(?<!\w)[*_]([^*_\n]+)[*_](?!\w)", r"\1", s)
    s = s.replace("`", "").replace("*", "").replace("#", "")
    s = _EMOJI.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def _extract_text_tool_calls(text: str, tool_names: set[str]) -> tuple[list[dict], str]:
    """Извлекает tool-calls, если модель напечатала их текстом (web_search {...} / {"name":...})."""
    if not text or not tool_names:
        return [], text
    calls: list[dict] = []
    spans: list[tuple[int, int]] = []
    decoder = json.JSONDecoder()
    pos = 0
    while True:
        i = text.find("{", pos)
        if i < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, i)
        except ValueError:
            pos = i + 1
            continue
        pos = end
        if not isinstance(obj, dict):
            continue
        start = i
        name, args = obj.get("name"), obj.get("arguments", obj.get("parameters"))
        if not (isinstance(name, str) and name in tool_names):
            m = re.search(r"([a-zA-Z_]\w*)\s*[(:]?\s*$", text[:i])
            if not (m and m.group(1) in tool_names):
                continue
            name, args, start = m.group(1), obj, m.start()
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        calls.append({"function": {"name": name, "arguments": args if isinstance(args, dict) else {}}})
        spans.append((start, end))
    if not spans:
        return [], text
    pieces, cur = [], 0
    for a, b in spans:
        pieces.append(text[cur:a])
        cur = b
    pieces.append(text[cur:])
    return calls, _scrub(" ".join(p.strip() for p in pieces if p.strip()), tool_names)


def _scrub(text: str, tool_names: set[str]) -> str:
    """Последний рубеж: никакого JSON и имён инструментов в озвучке."""
    s = re.sub(r"<tool_call>.*?(?:</tool_call>|$)", " ", text, flags=re.S)
    s = re.sub(r"```.*?(?:```|$)", " ", s, flags=re.S)
    for name in tool_names:
        if "_" in name:
            s = re.sub(rf"\b{name}\b(?:\s*\([^)]*\))?", " ", s)
    while True:
        s, n = re.subn(r"\{[^{}]*\}", " ", s)
        if not n:
            break
    s = re.sub(r"\{.*$", " ", s, flags=re.S)  # оборванный JSON
    s = s.replace("}", " ").replace("</tool_call>", " ")
    return s if re.search(r"\w", s) else ""


class SpeechGate:
    """Пропускает поток модели в озвучку, придерживая всё, что похоже на вызов инструмента."""

    def __init__(self, splitter: "SentenceSplitter", tool_names: set[str], can_call: bool) -> None:
        self.split = splitter
        self.names = tool_names
        self.can_call = can_call
        self.held = ""
        self.holding = False
        self.started = False
        markers = [r"\{", "<tool", "```"] + [rf"\b{re.escape(n)}\b" for n in tool_names if "_" in n]
        self._marker = re.compile("|".join(markers))

    def feed(self, text: str) -> list[str]:
        if self.holding:
            self.held += text
            return []
        if not self.started:
            head = (self.split.buf + text).lstrip()
            if not head:
                return []
            self.started = True
            # ответ с латиницы/скобки при доступных инструментах — возможно, вызов текстом
            if self.can_call and (head[0] in "{<[`" or "a" <= head[0].lower() <= "z"):
                self.holding = True
                self.held = text
                return []
        whole = self.split.buf + text
        m = self._marker.search(whole)
        if not m:
            return self.split.feed(text)
        self.split.buf = ""
        out = self.split.feed(whole[:m.start()])
        self.holding, self.held = True, whole[m.start():]
        return out

    def finish(self) -> tuple[list[dict], list[str]]:
        calls: list[dict] = []
        out: list[str] = []
        if self.held:
            rest = self.held
            if self.can_call:
                calls, rest = _extract_text_tool_calls(rest, self.names)
            out = self.split.feed(_scrub(rest, self.names))
            self.held = ""
        return calls, out + self.split.flush()


_NUMBER = re.compile(r"\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?")


def _numbers(text: str) -> list[str]:
    return [re.sub(r"[ \u00a0]", "", n).replace(",", ".") for n in _NUMBER.findall(text)]


def _invented_number(sentence: str, source: str) -> bool:
    """В пересказе есть число, которого не было в найденном."""
    known = " ".join(_numbers(source))
    return any(len(n.replace(".", "")) >= 2 and n not in known for n in _numbers(sentence))


class ThinkStripper:
    """Потоковое удаление <think>…</think> (теги могут рваться между чанками)."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self.buf = ""
        self.inside = False

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = []
        while True:
            if self.inside:
                i = self.buf.find(self.CLOSE)
                if i < 0:
                    self.buf = self.buf[-(len(self.CLOSE) - 1):]
                    break
                self.buf = self.buf[i + len(self.CLOSE):]
                self.inside = False
            else:
                i_open = self.buf.find(self.OPEN)
                i_close = self.buf.find(self.CLOSE)
                if i_close >= 0 and (i_open < 0 or i_close < i_open):
                    out.clear()
                    self.buf = self.buf[i_close + len(self.CLOSE):]
                    continue
                if i_open >= 0:
                    out.append(self.buf[:i_open])
                    self.buf = self.buf[i_open + len(self.OPEN):]
                    self.inside = True
                    continue
                keep = 0  # удерживаем возможное начало <think> или </think>
                for tag in (self.OPEN, self.CLOSE):
                    for k in range(min(len(tag) - 1, len(self.buf)), 0, -1):
                        if tag.startswith(self.buf[-k:]):
                            keep = max(keep, k)
                            break
                out.append(self.buf[:len(self.buf) - keep])
                self.buf = self.buf[len(self.buf) - keep:]
                break
        return "".join(out)

    def flush(self) -> str:
        rest = "" if self.inside else self.buf
        self.buf = ""
        self.inside = False
        return rest


# --------------------------------------------------------------------------
# Нарезка на предложения
# --------------------------------------------------------------------------
_NEVER_BREAK = re.compile(
    r"(?:(?<!\w)т\.е|(?<!\w)т\.к|(?<!\w)т\.н|(?<!\w)и\.о|(?<!\w)н\.э|"
    r"(?<!\w)г|(?<!\w)гг|(?<!\w)ул|(?<!\w)им|(?<!\w)рис|(?<!\w)стр|(?<!\w)см|(?<!\w)тыс|"
    r"(?<!\w)млн|(?<!\w)млрд|(?<!\w)руб|(?<!\w)коп|(?<!\w)проф|(?<!\w)акад|(?<!\w)тел|"
    r"(?<!\w)ок|(?<!\w)мр|(?<!\w)мис|(?<!\w)д-р)$"
)
_MAYBE_END = re.compile(r"(?:(?<!\w)т\.д|(?<!\w)т\.п|(?<!\w)др|(?<!\w)пр)$")
_CLOSERS = "\"'»”)]"


class SentenceSplitter:
    """feed(text) -> список готовых предложений; flush() -> остаток."""

    def __init__(self, early_min: int = 0) -> None:
        """early_min > 0: первую фразу можно отдать на озвучку раньше конца предложения —
        по запятой/точке с запятой/двоеточию/тире, если в ней уже >= early_min символов
        (первый звук раньше на целое предложение; дальше — обычная нарезка)."""
        self.buf = ""
        self.early_min = early_min
        self._first = True

    def _early_end(self) -> int | None:
        if not (self.early_min and self._first):
            return None
        for m in re.finditer(r"[,;:—–]\s", self.buf):
            if m.start() >= self.early_min and not re.search(r"\d$", self.buf[:m.start()]):
                return m.end()
        return None

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out: list[str] = []
        while True:
            end = self._find_end()
            if end is None:
                end = self._early_end()
            if end is None:
                break
            self._first = False
            sent, self.buf = self.buf[:end], self.buf[end:]
            sent = clean_text(sent)
            if re.search(r"\w", sent):
                out.append(sent)
        return out

    def flush(self) -> list[str]:
        self._first = False
        sent = clean_text(self.buf)
        self.buf = ""
        return [sent] if re.search(r"\w", sent) else []

    def _find_end(self) -> int | None:
        b = self.buf
        n = len(b)
        i = 0
        while i < n:
            c = b[i]
            if c == "\n":
                if b[:i].strip():
                    return i + 1
                i += 1
                continue
            if c in ".!?…":
                j = i + 1
                while j < n and b[j] in ".!?…":
                    j += 1
                while j < n and b[j] in _CLOSERS:
                    j += 1
                if j >= n:
                    return None  # нужен следующий символ
                if c == "…" or b[j - 1] == "…" or c in "!?" or b[i:j].count(".") >= 2:
                    # «...» / «…» / «?!» — конец, если дальше пробел или конец
                    if b[j].isspace():
                        return j
                    i = j
                    continue
                # одиночная точка
                if not b[j].isspace():
                    i = j  # 3.5, т.д, site.ru
                    continue
                before = b[:i].lower()
                sent_start = b[:i]
                if re.fullmatch(r"\s*\d+", sent_start):
                    i = j  # «1. пункт»
                    continue
                if re.search(r"(?<!\w)[А-ЯЁA-Z]$", b[:i]):
                    i = j  # инициал «А.»
                    continue
                if _NEVER_BREAK.search(before):
                    i = j
                    continue
                if _MAYBE_END.search(before):
                    k = j
                    while k < n and b[k].isspace():
                        k += 1
                    if k >= n:
                        return None
                    if not b[k].isupper():
                        i = j
                        continue
                return j
            i += 1
        return None


# --------------------------------------------------------------------------
# Конфиг
# --------------------------------------------------------------------------
def _cfg_get(cfg: Any, path: str, default: Any) -> Any:
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _default_cfg() -> Any:
    try:
        from eol.core.config import cfg
        return cfg
    except Exception:
        return {}


def _registry() -> Any:
    try:
        from eol.tools import registry
        return registry
    except Exception:
        return None


def _tool_list(reg: Any) -> list:
    if reg is None:
        return []
    tools = reg.get_all()
    if isinstance(tools, dict):
        tools = list(tools.values())
    return list(tools)


def ollama_tools(reg: Any) -> list[dict]:
    return [
        {"type": "function", "function": {
            "name": t.name,
            "description": t.description,
            "parameters": t.params_schema or {"type": "object", "properties": {}},
        }}
        for t in _tool_list(reg)
    ]


_FORCED_THINK_CACHE: dict[tuple[str, str], bool] = {}


# --------------------------------------------------------------------------
class LLM:
    def __init__(self, cfg: Any = None, http: Any = None, registry: Any = None) -> None:
        cfg = cfg if cfg is not None else _default_cfg()
        host = str(_cfg_get(cfg, "llm.host", "http://127.0.0.1:11434")).rstrip("/")
        if host.startswith("http://localhost:") or host == "http://localhost":
            host = host.replace("http://localhost", "http://127.0.0.1", 1)
        self.host = host
        self.model = _cfg_get(cfg, "llm.model", "qwen3:4b")
        self.keep_alive = _cfg_get(cfg, "llm.keep_alive", "1m")
        self.num_ctx = _cfg_get(cfg, "llm.num_ctx", 4096)
        self.temperature = _cfg_get(cfg, "llm.temperature", 0.6)
        self.num_predict = _cfg_get(cfg, "llm.num_predict", 256)
        self.think = _cfg_get(cfg, "llm.think", "auto")
        self.early_min = int(_cfg_get(cfg, "llm.first_chunk_min_chars", 40))
        self.http = http or requests
        self._registry = registry
        self.connect_timeout = 3
        self.read_timeout = 60
        self._last_used: float | None = None
        self._warmup_cooldown = 45.0

    def _reg(self) -> Any:
        return self._registry if self._registry is not None else _registry()

    def _model_forces_thinking(self) -> bool:
        """Проверяет /api/show: вставляет ли шаблон <think> безусловно (без .Think)."""
        key = (self.host, self.model)
        if key in _FORCED_THINK_CACHE:
            return _FORCED_THINK_CACHE[key]
        if self.http is not requests:
            return False
        forced = False
        try:
            r = self.http.post(
                f"{self.host}/api/show",
                json={"model": self.model},
                timeout=(self.connect_timeout, 3),
            )
            r.raise_for_status()
            tpl = (r.json() or {}).get("template") or ""
            if "<think>" in tpl and not re.search(r"\.Think\b", tpl):
                forced = True
        except Exception as e:
            log.debug("api/show check failed for %s: %s", self.model, e)
            return False
        _FORCED_THINK_CACHE[key] = forced
        return forced

    def _effective_think(self) -> bool:
        if isinstance(self.think, bool):
            return self.think
        if isinstance(self.think, str):
            val = self.think.strip().lower()
            if val in ("true", "1", "yes", "on"):
                return True
            if val in ("false", "0", "no", "off"):
                return False
        return self._model_forces_thinking()

    def _effective_num_predict(self, think: bool) -> int | None:
        np = int(self.num_predict) if self.num_predict else 0
        if think:
            return max(np, 1536)
        return np or None

    def _options(self, think: bool | None = None, **extra) -> dict:
        o = {"num_ctx": self.num_ctx, "temperature": self.temperature}
        eff_think = self._effective_think() if think is None else think
        np = self._effective_num_predict(eff_think)
        if np:
            o["num_predict"] = np
        o.update(extra)
        return o

    # ---- прогрев ----
    def warmup(self) -> threading.Thread:
        """Грузит модель в VRAM и прогревает KV-кэш префикса (системный промпт + схемы
        инструментов) пустым запросом на 1 токен. Те же num_ctx/tools, что и в бою, иначе Ollama
        перезагрузит модель. Пропускает прогрев, если модель использовалась недавно (< 45 с)."""
        if self._last_used is not None and (time.monotonic() - self._last_used) < self._warmup_cooldown:
            th = threading.Thread(target=lambda: None, name="llm-warmup-skip", daemon=True)
            th.start()
            return th

        def run() -> None:
            try:
                facts: list[str] = []
                try:
                    from eol.tools import memory_tools
                    facts = [l[2:] for l in memory_tools.get_facts_for_prompt().splitlines() if l.startswith("- ")]
                except Exception:
                    pass
                think = self._effective_think()
                payload: dict = {
                    "model": self.model, "stream": False, "think": think,
                    "keep_alive": self.keep_alive,
                    "messages": [{"role": "system", "content": build_system_prompt(facts)},
                                 {"role": "user", "content": "."}],
                    "options": self._options(think=think, num_predict=1),
                }
                tools = ollama_tools(self._reg())
                if tools:
                    payload["tools"] = tools
                self.http.post(f"{self.host}/api/chat", json=payload,
                               timeout=(self.connect_timeout, 30))
                self._last_used = time.monotonic()
            except Exception as e:  # прогрев не критичен
                log.debug("warmup failed: %s", e)

        th = threading.Thread(target=run, name="llm-warmup", daemon=True)
        th.start()
        return th

    # ---- низкий уровень ----
    def _chat_stream(self, messages: list[dict], tools: list[dict] | None,
                     options: dict | None = None) -> Iterator[dict]:
        think = self._effective_think()
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": think,
            "keep_alive": self.keep_alive,
            "options": self._options(think=think, **(options or {})),
        }
        if tools:
            payload["tools"] = tools
        resp = self.http.post(f"{self.host}/api/chat", json=payload, stream=True,
                              timeout=(self.connect_timeout, self.read_timeout))
        try:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                if isinstance(line, bytes):
                    line = line.decode("utf-8", "replace")
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    log.debug("bad NDJSON line: %r", line)
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()

    def _error_phrase(self, exc: Exception) -> str:
        # обрыв чтения посреди потока requests заворачивает в ConnectionError
        if isinstance(exc, requests.exceptions.ConnectionError) and "Read timed out" not in str(exc):
            return f"{phrases.pick('error')} {phrases.pick('ollama_down')}"
        if isinstance(exc, requests.exceptions.Timeout) or "Read timed out" in str(exc):
            return f"{phrases.pick('error')} {phrases.pick('timeout')}"
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 404:
            return phrases.pick("model_missing", model=self.model)
        return phrases.pick("error")

    # ---- основной цикл ----
    def respond(self, user_text: str, context: Any, facts: list[str] | None = None) -> Iterator[str]:
        """Генератор готовых предложений для TTS. Обновляет context (user + assistant)."""
        reg = self._reg()
        tools = ollama_tools(reg)
        history = context.messages() if context is not None else []
        messages: list[dict] = [{"role": "system", "content": build_system_prompt(facts or [])}]
        messages += history
        messages.append({"role": "user", "content": user_text})

        spoken: list[str] = []
        failed = False
        self_failed: list[bool] = []

        def emit(s: str) -> str:
            profiler.mark("first_sentence")
            spoken.append(s)
            return s

        tool_names = {t.get("function", {}).get("name", "") for t in tools} - {""}
        try:
            # явный запрос фактов/цен/новостей ищем сразу: 3b-модель не всегда догадывается сама
            query = self._presearch_query(user_text, history) if "web_search" in tool_names else None
            if query:
                question = user_text if self._presearch_query(user_text, []) else query
                result = self._run_tool(reg, "web_search", {"query": query}, user_text)
                # «не нашёл» в историю не пишем: маленькая модель начинает это повторять
                self_failed.append(not result.ok)
                for s in self._speak_results(question, [("web_search", result)]):
                    yield emit(s)
            else:
                for s in self._tool_loop(reg, tools, tool_names, messages, user_text):
                    yield emit(s)
            if not spoken:
                yield emit(phrases.pick("not_understood"))
        except Exception as e:
            failed = True
            log.warning("LLM failure: %s", e)
            yield emit(self._error_phrase(e))
        finally:
            self._last_used = time.monotonic()
            # пара пишется целиком: прерванный или упавший ответ не ломает чередование ролей
            if context is not None and spoken and not failed and not any(self_failed) \
                    and not spoken[0].startswith("Точн"):
                context.add("user", user_text)
                context.add("assistant", " ".join(spoken))

    def _tool_loop(self, reg: Any, tools: list[dict], tool_names: set[str],
                   messages: list[dict], user_text: str) -> Iterator[str]:
        said = False
        for rnd in range(MAX_TOOL_ROUNDS + 1):
            use_tools = tools if rnd < MAX_TOOL_ROUNDS else None
            strip = ThinkStripper()
            gate = SpeechGate(SentenceSplitter(self.early_min), tool_names, bool(use_tools))
            content_parts: list[str] = []
            tool_calls: list[dict] = []
            for chunk in self._chat_stream(messages, use_tools):
                if chunk.get("error"):
                    raise RuntimeError(str(chunk["error"]))
                msg = chunk.get("message") or {}
                piece = msg.get("content") or ""
                if piece:
                    profiler.mark("llm_first_token")
                    text = strip.feed(piece)
                    if text:
                        content_parts.append(text)
                        for s in gate.feed(text):
                            said = True
                            yield s
                if msg.get("tool_calls"):
                    tool_calls.extend(msg["tool_calls"])
            tail = strip.flush()
            if tail:
                content_parts.append(tail)
                for s in gate.feed(tail):
                    said = True
                    yield s
            recovered, rest = gate.finish()
            for s in rest:
                said = True
                yield s
            if not tool_calls:
                tool_calls = recovered

            if not tool_calls:
                return

            messages.append({"role": "assistant", "content": "".join(content_parts),
                             "tool_calls": tool_calls})
            results: list[tuple[str, Any]] = []
            for tc in tool_calls:
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                result = self._run_tool(reg, name, args if isinstance(args, dict) else {}, user_text)
                results.append((name, result))
                messages.append({"role": "tool", "name": name, "content": json.dumps(
                    {"ok": result.ok, "speech": result.speech, "data": result.data},
                    ensure_ascii=False, default=str)})
            if any(r.speech or self._search_hits(n, r) for n, r in results):
                yield from self._speak_results(user_text, results)
                return
        if not said:
            log.debug("tool rounds exhausted without speech")

    @staticmethod
    def _presearch_query(user_text: str, history: list[dict]) -> str | None:
        try:
            from eol.tools.web import followup_search, needs_search
            query = needs_search(user_text)
            if query:
                return query
            previous = next((m["content"] for m in reversed(history) if m.get("role") == "user"), "")
            return followup_search(user_text, previous)
        except Exception:
            log.debug("needs_search failed", exc_info=True)
            return None

    def _run_tool(self, reg: Any, name: str, args: dict, user_text: str) -> Any:
        args = dict(args)
        args.pop("name", None)  # конфликт с позиционным аргументом registry.call
        if name == "web_search":
            low = user_text.lower()
            # модель не должна сама открывать вкладки
            if not re.search(r"открой|открыть|браузер|покажи", low):
                args.pop("open_browser", None)
            if not re.search(r"ютуб|youtube|видео|ролик", low):
                args.pop("engine", None)
            args.setdefault("query", user_text)
            try:
                from eol.core.events import bus
                bus.emit("state_changed", {"state": "searching"})
            except Exception:
                log.debug("state emit failed", exc_info=True)
        return self._call_tool(reg, name, args)

    @staticmethod
    def _search_hits(name: str, result: Any) -> list[dict]:
        if name != "web_search" or not result.ok or result.speech:
            return []
        return (result.data or {}).get("results") or []

    def _speak_results(self, question: str, results: list[tuple[str, Any]]) -> Iterator[str]:
        """Готовые фразы инструментов как есть, найденное в сети — коротким пересказом."""
        hits: list[dict] = []
        for name, result in results:
            if result.speech:
                text = clean_text(result.speech)
                if text:
                    yield text
            else:
                hits.extend(self._search_hits(name, result))
        if hits:
            yield from self._summarize(question, hits[:4])
        elif not any(r.speech for _, r in results):
            yield phrases.pick("error")

    def _summarize(self, question: str, hits: list[dict]) -> Iterator[str]:
        messages = build_search_messages(question, hits)
        source = messages[-1]["content"]
        strip, split = ThinkStripper(), SentenceSplitter()  # без ранней нарезки: ответы короткие
        gate = SpeechGate(split, {"web_search"}, False)
        count, cut = 0, False

        def stream() -> Iterator[str]:
            nonlocal cut
            options = {"temperature": 0.1, "num_predict": max(int(self.num_predict or 0), 160)}
            for chunk in self._chat_stream(messages, None, options):
                if chunk.get("error"):
                    raise RuntimeError(str(chunk["error"]))
                cut = cut or chunk.get("done_reason") == "length"
                piece = (chunk.get("message") or {}).get("content") or ""
                if piece:
                    profiler.mark("llm_first_token")
                    yield from gate.feed(strip.feed(piece))
            yield from gate.feed(strip.flush())
            # оборванный по лимиту хвост не озвучиваем, если что-то уже сказано
            if not (cut and count):
                yield from gate.finish()[1]

        sentences = stream()
        try:
            for s in sentences:
                if _invented_number(s, source):
                    log.warning("search answer has a number absent from sources: %s", s)
                    yield "Точную цифру не нашёл."
                    return
                count += 1
                yield s
                if count >= 2:  # голосом — не больше двух предложений
                    break
        finally:
            sentences.close()
        if not count:
            yield "Точного ответа не нашёл."

    def _call_tool(self, reg: Any, name: str, args: dict) -> Any:
        try:
            from eol.core.contracts import ToolResult
        except Exception:  # pragma: no cover
            ToolResult = None  # type: ignore
        try:
            if reg is None:
                raise RuntimeError("registry unavailable")
            return reg.call(name, **args)
        except Exception as e:
            log.exception("tool %s failed", name)
            if ToolResult is None:
                raise
            return ToolResult(ok=False, data={"error": str(e)})

    # ---- модель ----
    def ensure_model(self) -> Iterator[dict]:
        return ensure_model(self.host, self.model, self.http)


def ensure_model(host: str = "http://localhost:11434", model: str = "qwen3:4b",
                 http: Any = None) -> Iterator[dict]:
    """Генератор прогресса: {"status", "percent", "completed", "total"}; в конце status ready/error."""
    http = http or requests
    host = host.rstrip("/")
    try:
        r = http.get(f"{host}/api/tags", timeout=5)
        r.raise_for_status()
        names = {m.get("name", "") for m in (r.json().get("models") or [])}
        base = model if ":" in model else model + ":latest"
        if model in names or base in names:
            yield {"status": "ready", "percent": 100}
            return
        yield {"status": "pulling", "percent": 0}
        resp = http.post(f"{host}/api/pull", json={"model": model, "stream": True},
                         stream=True, timeout=(3, 600))
        try:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                if isinstance(line, bytes):
                    line = line.decode("utf-8", "replace")
                d = json.loads(line)
                if d.get("error"):
                    yield {"status": "error", "error": str(d["error"]), "percent": 0}
                    return
                total, done = d.get("total"), d.get("completed")
                pct = int(done * 100 / total) if total and done is not None else None
                yield {"status": d.get("status", ""), "percent": pct, "completed": done, "total": total}
            yield {"status": "ready", "percent": 100}
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()
    except requests.exceptions.ConnectionError:
        yield {"status": "error", "error": "Ollama не запущена", "percent": 0}
    except Exception as e:
        yield {"status": "error", "error": str(e), "percent": 0}


def complete(prompt: str, system: str | None = None, timeout: int = 60) -> str:
    """Одноразовый запрос без инструментов и контекста (перефраз, пересказ). Возвращает чистый текст."""
    llm = LLM()
    llm.read_timeout = timeout
    if llm.num_predict:  # голосовой лимит обрезал бы перефраз и пересказ на полуслове
        llm.num_predict = max(int(llm.num_predict), 256)
    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt + " /no_think"}]
    out = []
    strip = ThinkStripper()
    try:
        for chunk in llm._chat_stream(messages, None):
            msg = chunk.get("message") or {}
            piece = msg.get("content") or ""
            if piece:
                text = strip.feed(piece)
                if text:
                    out.append(text)
        tail = strip.flush()
        if tail:
            out.append(tail)
    except Exception as e:
        log.warning("complete failed: %s", e)
        return ""
    return clean_text("".join(out))


def ThinkStripper_all(s: str) -> str:
    import re
    return re.sub(r"<think>.*?</think>", "", s, flags=re.S)
