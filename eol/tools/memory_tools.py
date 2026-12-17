"""Долговременная память: remember / recall / forget (SQLite, таблица facts)."""
from __future__ import annotations

import random
import sqlite3
import time

try:
    from eol.tools.registry import tool
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import tool, ToolResult  # type: ignore

FORGET_THRESHOLD = 60
DEFAULT_DB = "eol.db"


def _get_conn() -> sqlite3.Connection:
    try:
        from eol.storage.db import get_conn
        return get_conn()
    except Exception:
        path = DEFAULT_DB
        try:
            from eol.core.config import load_config
            path = load_config().get_path("paths.db", DEFAULT_DB)
        except Exception:
            pass
        return sqlite3.connect(path)


def _conn() -> sqlite3.Connection:
    conn = _get_conn()
    conn.execute("CREATE TABLE IF NOT EXISTS facts ("
                 "id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created_at REAL NOT NULL)")
    conn.commit()
    return conn


def _close_if_owned(conn: sqlite3.Connection) -> None:
    try:
        from eol.storage.db import get_conn
        if conn is get_conn():
            return
    except Exception:
        pass
    conn.close()


def _all_facts() -> list[tuple[int, str]]:
    conn = _conn()
    try:
        return [(r[0], r[1]) for r in conn.execute("SELECT id, text FROM facts ORDER BY id")]
    finally:
        _close_if_owned(conn)


def get_facts_for_prompt() -> str:
    """Факты для подмешивания в системный промпт ('' если пусто)."""
    try:
        facts = _all_facts()
    except Exception:
        return ""
    if not facts:
        return ""
    return "Известные факты о пользователе:\n" + "\n".join(f"- {t}" for _, t in facts)


@tool("remember", "Запомнить факт о пользователе.",
      {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
def remember(text: str) -> ToolResult:
    t = (text or "").strip().rstrip(".")
    if not t:
        return ToolResult(False, "Что запомнить?", {"error": "empty"})
    for _, existing in _all_facts():
        if existing.strip().lower() == t.lower():
            return ToolResult(True, "Уже помню.", {"duplicate": True})
    conn = _conn()
    try:
        cur = conn.execute("INSERT INTO facts(text, created_at) VALUES (?, ?)", (t, time.time()))
        conn.commit()
        fid = cur.lastrowid
    finally:
        _close_if_owned(conn)
    return ToolResult(True, random.choice(["Запомнил.", "Записал."]), {"id": fid, "text": t})


@tool("recall", "Вспомнить факты о пользователе.",
      {"type": "object", "properties": {"query": {"type": "string"}}})
def recall(query: str | None = None) -> ToolResult:
    facts = [t for _, t in _all_facts()]
    if query:
        from rapidfuzz import fuzz
        scored = [(fuzz.partial_ratio(query.lower(), f.lower()), f) for f in facts]
        facts = [f for s, f in sorted(scored, reverse=True) if s >= FORGET_THRESHOLD]
    if not facts:
        return ToolResult(True, "Ничего не записано.", {"facts": []})
    return ToolResult(True, "; ".join(facts) + ".", {"facts": facts})


@tool("forget", "Забыть факт о пользователе.",
      {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
def forget(text: str) -> ToolResult:
    from rapidfuzz import fuzz
    q = (text or "").strip().lower()
    facts = _all_facts()
    if not q or not facts:
        return ToolResult(False, "Не помню такого.", {"error": "not_found"})
    best_id, best_text, best = None, None, 0.0
    for fid, ft in facts:
        s = max(fuzz.partial_ratio(q, ft.lower()), fuzz.token_set_ratio(q, ft.lower()))
        if s > best:
            best_id, best_text, best = fid, ft, s
    if best < FORGET_THRESHOLD:
        return ToolResult(False, "Не помню такого.", {"error": "not_found"})
    conn = _conn()
    try:
        conn.execute("DELETE FROM facts WHERE id=?", (best_id,))
        conn.commit()
    finally:
        _close_if_owned(conn)
    return ToolResult(True, random.choice(["Забыл.", "Удалил."]),
                      {"id": best_id, "text": best_text})
