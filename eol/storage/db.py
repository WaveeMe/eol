"""SQLite-хранилище Эола. Другие модули создают свои таблицы через get_conn()."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from eol.core.config import ROOT, cfg

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_path_override: str | None = None


class _LockedConn:
    """Обёртка: все вызовы сериализуются глобальным RLock (одно общее соединение)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def execute(self, *a, **k):
        with _lock:
            return self._c.execute(*a, **k)

    def executemany(self, *a, **k):
        with _lock:
            return self._c.executemany(*a, **k)

    def executescript(self, *a, **k):
        with _lock:
            return self._c.executescript(*a, **k)

    def commit(self):
        with _lock:
            return self._c.commit()

    def rollback(self):
        with _lock:
            return self._c.rollback()

    def close(self):
        # Общее singleton-соединение: обычный conn.close() у вызывающего кода не должен его закрывать.
        return None

    def __enter__(self):
        _lock.acquire()
        self._c.__enter__()
        return self

    def __exit__(self, *exc):
        try:
            return self._c.__exit__(*exc)
        finally:
            _lock.release()

    def __getattr__(self, name):
        return getattr(self._c, name)


def _resolve_path() -> str:
    p = _path_override or cfg.get_path("paths.db", "eol.db")
    if p == ":memory:":
        return p
    path = Path(p)
    if not path.is_absolute():
        path = ROOT / path
    return str(path)


def set_db_path(path: str | None) -> None:
    """Переопределить путь БД (для тестов); закрывает текущее соединение."""
    global _conn, _path_override
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
        _path_override = str(path) if path is not None else None


def close() -> None:
    set_db_path(_path_override)


def close_db() -> None:
    """Явное закрытие singleton-соединения при завершении приложения."""
    close()


def reset() -> None:
    """Сброс singleton-соединения (для тестов)."""
    close()


def get_conn() -> _LockedConn:
    global _conn
    with _lock:
        if _conn is None:
            path = _resolve_path()
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(path, check_same_thread=False)
            c.row_factory = sqlite3.Row
            if path != ":memory:":
                c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            _conn = c
        return _LockedConn(_conn)


def init_core_tables() -> None:
    with get_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS facts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            created_at REAL NOT NULL)""")


def add_fact(text: str) -> int:
    init_core_tables()
    with get_conn() as c:
        cur = c.execute("INSERT INTO facts(text, created_at) VALUES(?, ?)",
                        (text.strip(), time.time()))
        return cur.lastrowid


def list_facts() -> list[dict]:
    init_core_tables()
    with _lock:
        rows = get_conn().execute("SELECT id, text, created_at FROM facts ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def _tokens(s: str) -> list[str]:
    return [t for t in s.lower().replace("ё", "е").split() if len(t) > 2]


def delete_fact_like(query: str) -> int:
    """Удаляет факты, подходящие под запрос (подстрока или совпадение по словам с общим
    префиксом >=4 символов, чтобы ловить падежи). Возвращает число удалённых."""
    init_core_tables()
    q = query.lower().replace("ё", "е").strip()
    if not q:
        return 0
    qt = _tokens(q)
    ids = []
    for f in list_facts():
        t = f["text"].lower().replace("ё", "е")
        if q in t:
            ids.append(f["id"])
            continue
        ft = _tokens(t)
        if qt and all(any(a[:4] == b[:4] for b in ft) if len(a) >= 4 else a in ft for a in qt):
            ids.append(f["id"])
    if not ids:
        return 0
    with get_conn() as c:
        c.executemany("DELETE FROM facts WHERE id=?", [(i,) for i in ids])
    return len(ids)
