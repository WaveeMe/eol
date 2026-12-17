"""Приложения, папки, сайты: open_target, close_app, add_shortcut + резолвер."""
from __future__ import annotations

import json
import logging
import os
import random
import sqlite3
import subprocess
import webbrowser
from pathlib import Path

from rapidfuzz import fuzz, process

from eol.tools.registry import tool

try:
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import ToolResult  # type: ignore

log = logging.getLogger(__name__)

THRESHOLD = 80
SHORTCUT_TYPES = ("program", "site", "folder")

BUILTIN_ALIASES: dict[str, list[str]] = {
    "Telegram": ["тг", "тэге", "тегэ", "телега", "телеграм", "телеграмм",
                 "тегешка", "тегешечка"],
    "Steam": ["стим"],
    "Discord": ["дс", "дээс", "деэс", "дискорд", "дискордик"],
    "OBS Studio": ["обс", "обс студия", "обс студио", "obs", "obs studio"],
}
# имя процесса для close_app
BUILTIN_EXE = {
    "Telegram": "Telegram.exe",
    "Steam": "steam.exe",
    "Discord": "Discord.exe",
    "OBS Studio": "obs64.exe",
}

STD_FOLDERS: dict[str, tuple[str, str]] = {
    # алиас -> (подпапка профиля, ...)
    "загрузки": ("Downloads", ""), "загрузка": ("Downloads", ""),
    "документы": ("Documents", ""), "рабочий стол": ("Desktop", ""),
    "музыка": ("Music", ""), "изображения": ("Pictures", ""),
    "картинки": ("Pictures", ""), "видео": ("Videos", ""),
}

_PREFIXES = ("открой", "запусти", "включи", "закрой", "открыть", "запустить")

_index_cache: dict[str, str] | None = None
_DB_PATH: str | None = None  # переопределение для тестов


# ---------- вспомогательное ----------
def normalize(text: str) -> str:
    t = (text or "").lower().replace("ё", "е").strip()
    words = t.split()
    while words and words[0] in _PREFIXES:
        words.pop(0)
    return " ".join(words).strip(" .,!?\"'«»")


def _conn() -> sqlite3.Connection:
    if _DB_PATH:
        conn = sqlite3.connect(_DB_PATH)
    else:
        try:
            from eol.storage.db import get_conn
            conn = get_conn()
        except Exception:
            try:
                from eol.core.config import load_config
                path = load_config().get_path("paths.db", "eol.db")
            except Exception:
                path = "eol.db"
            conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS shortcuts ("
                 "id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, "
                 "target TEXT NOT NULL, aliases TEXT NOT NULL DEFAULT '[]')")
    conn.commit()
    return conn


def set_db_path(path: str | None) -> None:
    global _DB_PATH
    _DB_PATH = path


def _startfile(path: str) -> None:
    sf = getattr(os, "startfile", None)
    if sf is None:
        raise OSError("os.startfile доступен только в Windows")
    sf(path)


def _open_url(url: str) -> None:
    webbrowser.open(url)


def _run(cmd: list[str]) -> int:
    return subprocess.run(cmd, capture_output=True).returncode


# ---------- индекс меню «Пуск» ----------
def default_start_menu_dirs() -> list[str]:
    dirs = []
    for env, sub in (("PROGRAMDATA", "Microsoft/Windows/Start Menu/Programs"),
                     ("APPDATA", "Microsoft/Windows/Start Menu/Programs")):
        base = os.environ.get(env)
        if base:
            dirs.append(str(Path(base) / sub))
    return dirs


def build_start_index(paths: list[str] | None = None) -> dict[str, str]:
    """Обходит папки, собирает .lnk: нормализованное имя -> путь."""
    idx: dict[str, str] = {}
    for base in (paths if paths is not None else default_start_menu_dirs()):
        for root, _dirs, files in os.walk(base):
            for f in files:
                if f.lower().endswith(".lnk"):
                    idx.setdefault(normalize(os.path.splitext(f)[0]),
                                   os.path.join(root, f))
    return idx


def refresh_index(paths: list[str] | None = None) -> dict[str, str]:
    global _index_cache
    _index_cache = build_start_index(paths)
    return _index_cache


def _get_index() -> dict[str, str]:
    return _index_cache if _index_cache is not None else refresh_index()


def std_folders() -> dict[str, str]:
    home = Path(os.path.expanduser("~"))
    return {k: str(home / v[0]) for k, v in STD_FOLDERS.items()}


# ---- CRUD ярлыков ----
def list_shortcuts() -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT id,type,target,aliases FROM shortcuts ORDER BY id").fetchall()
    return [{"id": r[0], "type": r[1], "target": r[2], "aliases": json.loads(r[3])}
            for r in rows]


def save_shortcut(type: str, target: str, aliases: list[str], id: int | None = None) -> int:
    if type not in SHORTCUT_TYPES:
        raise ValueError(f"type must be one of {SHORTCUT_TYPES}")
    if not target:
        raise ValueError("empty target")
    al = json.dumps([a.strip() for a in aliases if a and a.strip()], ensure_ascii=False)
    conn = _conn()
    try:
        with conn:
            if id is None:
                return conn.execute("INSERT INTO shortcuts(type,target,aliases) VALUES(?,?,?)",
                                    (type, target, al)).lastrowid
            conn.execute("UPDATE shortcuts SET type=?,target=?,aliases=? WHERE id=?",
                         (type, target, al, id))
            return id
    finally:
        if _DB_PATH is not None:
            conn.close()


def delete_shortcut(id: int) -> bool:
    conn = _conn()
    try:
        with conn:
            return conn.execute("DELETE FROM shortcuts WHERE id=?", (id,)).rowcount > 0
    finally:
        if _DB_PATH is not None:
            conn.close()


# ---------- резолв ----------
def _candidates() -> list[tuple[str, dict]]:
    """(нормализованный ключ, цель) в порядке приоритета."""
    out: list[tuple[str, dict]] = []
    for s in list_shortcuts():
        for a in s["aliases"]:
            out.append((normalize(a), {"type": s["type"], "target": s["target"],
                                       "name": a, "id": s["id"], "source": "user"}))
    for app, als in BUILTIN_ALIASES.items():
        for a in als + [app]:
            out.append((normalize(a), {"type": "program", "target": app, "name": app,
                                       "source": "builtin"}))
    for k, p in std_folders().items():
        out.append((k, {"type": "folder", "target": p, "name": k, "source": "folder"}))
    for k, p in _get_index().items():
        out.append((k, {"type": "program", "target": p, "name": k, "source": "start"}))
    return out


def resolve(query: str, strict: bool = False) -> dict | None:
    """strict=True — для закрытия: только почти точное совпадение, без поиска по части слова."""
    q = normalize(query)
    if not q:
        return None
    cands = _candidates()
    for key, tgt in cands:  # точное совпадение
        if key == q:
            return tgt
    if len(q) < 3:
        return None
    keys = [k for k, _ in cands]
    best = process.extractOne(q, keys, scorer=fuzz.ratio if strict else fuzz.WRatio,
                              score_cutoff=THRESHOLD)
    if best:
        return cands[best[2]][1]
    return None


# ---------- запуск ----------
def _launch(t: dict) -> None:
    typ, target = t["type"], t["target"]
    if typ == "site":
        url = target if "://" in target else "https://" + target
        _open_url(url)
    elif typ == "folder":
        _startfile(target)
    else:
        if t.get("source") == "builtin":  # имя приложения -> ярлык из «Пуска», иначе имя
            hit = None
            idx = _get_index()
            nk = normalize(target)
            if nk in idx:
                hit = idx[nk]
            else:
                m = process.extractOne(nk, list(idx), scorer=fuzz.WRatio,
                                       score_cutoff=THRESHOLD) if idx else None
                hit = idx[m[0]] if m else None
            target = hit or target
        _startfile(target)


def _exe_for(t: dict) -> str:
    if t["type"] != "program":
        raise ValueError("не программа")
    tg = t["target"]
    if tg in BUILTIN_EXE:
        return BUILTIN_EXE[tg]
    base = os.path.basename(tg.replace("\\", "/"))
    stem, ext = os.path.splitext(base)
    if ext.lower() == ".exe":
        return base
    return stem + ".exe"


_OPEN_OK = ["Открываю {n}.", "Запускаю {n}."]
_OPEN_FAIL = ["Не нашёл {q}.", "Неизвестно: {q}."]
_CLOSE_OK = ["Закрыл {n}.", "{n} закрыт."]
_CLOSE_FAIL = ["Не закрылось.", "Не вышло."]


@tool("open_target", "Открыть приложение, папку или сайт",
      {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
      fast_patterns=["открой {query}", "запусти {query}", "включи {query}"])
def open_target(query: str) -> ToolResult:
    t = resolve(query)
    if not t:
        return ToolResult(False, random.choice(_OPEN_FAIL).format(q=query),
                          {"error": "not_found"})
    try:
        _launch(t)
    except Exception as e:
        log.warning("open failed: %s", e)
        return ToolResult(False, "Не вышло.", {"error": str(e), "target": t})
    return ToolResult(True, random.choice(_OPEN_OK).format(n=t["name"].capitalize()
                                                          if t["source"] != "builtin" else t["name"]),
                      {"target": t})


def _close_window(query: str) -> ToolResult | None:
    try:
        from eol.tools import windows
        res = windows.window_close(query)
        return res if res.ok else None
    except Exception:
        log.debug("window_close fallback failed", exc_info=True)
        return None


@tool("close_app", "Закрыть приложение",
      {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
      fast_patterns=["закрой {query}"])
def close_app(query: str) -> ToolResult:
    t = resolve(query, strict=True)
    if not t or t["type"] != "program":
        wres = _close_window(query)
        if wres is not None:
            return wres
        return ToolResult(False, "Не нашёл.", {"error": "not_found"})
    exe = _exe_for(t)
    try:
        code = _run(["taskkill", "/IM", exe, "/F"])
    except Exception as e:
        return ToolResult(False, random.choice(_CLOSE_FAIL), {"error": str(e)})
    if code != 0:
        wres = _close_window(query)  # имя exe могло не угадаться по ярлыку
        if wres is not None:
            return wres
        return ToolResult(False, random.choice(_CLOSE_FAIL), {"error": f"taskkill {code}", "exe": exe})
    return ToolResult(True, random.choice(_CLOSE_OK).format(n=t["name"]), {"exe": exe})


@tool("add_shortcut", "Добавить ярлык (программа, сайт, папка)",
      {"type": "object", "properties": {
          "type": {"type": "string", "enum": list(SHORTCUT_TYPES)},
          "target": {"type": "string"},
          "aliases": {"type": "array", "items": {"type": "string"}}},
       "required": ["type", "target", "aliases"]})
def add_shortcut(type: str, target: str, aliases: list[str]) -> ToolResult:
    try:
        sid = save_shortcut(type, target, aliases)
    except ValueError as e:
        return ToolResult(False, "Неверный ярлык.", {"error": str(e)})
    return ToolResult(True, random.choice(["Сохранил.", "Записал."]), {"id": sid})
