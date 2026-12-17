"""Эол."""
from __future__ import annotations

import faulthandler
import os
import sys
from pathlib import Path

_MAX_LOG = 2_000_000


def _redirect_missing_streams(log_dir: Path | None = None):
    """Под pythonw.exe stdout/stderr = None: логи пропадают, а tqdm (скачивание моделей) падает.

    Направляем их в logs/eol.log. Возвращает открытый файл или None, если консоль есть.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return None
    if log_dir is None:
        root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
        log_dir = root / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / "eol.log"
        if path.exists() and path.stat().st_size > _MAX_LOG:
            path.replace(log_dir / "eol.log.1")
        stream = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
        try:
            faulthandler.enable(stream)  # падения в нативных библиотеках
        except Exception:
            pass
    return stream


_redirect_missing_streams()
