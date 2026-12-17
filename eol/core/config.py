"""Загрузка config.yaml. Доступ: cfg["audio"]["sample_rate"] или cfg.get("a.b", default)."""
from __future__ import annotations
import copy
import os
import sys
from pathlib import Path
from typing import Any

import yaml

def _app_root() -> Path:
    """Рядом с exe (PyInstaller onedir) или корень проекта при запуске из исходников."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_path(rel: str) -> Path:
    """Путь к встроенному ресурсу (звуки и т.п.): в сборке — внутри _internal (sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None)
    return (Path(base) if base else Path(__file__).resolve().parents[2]) / rel


ROOT = _app_root()
CONFIG_PATH = ROOT / "config.yaml"


class Config(dict):
    def get_path(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def save(self, path: Path | None = None) -> None:
        target = Path(path or CONFIG_PATH)
        tmp = target.with_name(target.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(dict(self), f, allow_unicode=True, sort_keys=False)
        os.replace(tmp, target)  # обрыв записи не должен оставить пустой конфиг


# Плоские ключи, которые пишет UI (настройки/мастер) -> вложенный путь в конфиге ядра.
FLAT_TO_NESTED = {
    "hotkey": ("hotkey", "key"),
    "hotkey_mode": ("hotkey", "mode"),
    "overlay_position": ("ui", "overlay_position"),
    "overlay_linger_s": ("ui", "overlay_linger_s"),
    "overlay_style": ("ui", "overlay_style"),  # 'morph_island' | 'cinema_edge' | 'classic'
    "overlay_show_transcript": ("ui", "overlay_show_transcript"),
    "microphone": ("audio", "input_device"),
    "voice": ("tts", "speaker"),
    "llm_model": ("llm", "model"),
    "show_console": ("debug", "show_console"),
}


def normalize(data: dict) -> dict:
    """Переносит плоские ключи UI во вложенную структуру ядра (идемпотентно, меняет data)."""
    hk = data.get("hotkey")
    if isinstance(hk, str):  # старый формат: hotkey: "both alt"
        data["hotkey"] = {"key": hk}
    for flat, (sec, key) in FLAT_TO_NESTED.items():
        if flat == "hotkey" or flat not in data:
            continue
        val = data.pop(flat)
        if not isinstance(data.get(sec), dict):
            data[sec] = {}
        data[sec][key] = val
    if "unload_timeout_min" in data:
        val = data.pop("unload_timeout_min")
        if not isinstance(data.get("power"), dict):
            data["power"] = {}
        data["power"]["unload_after_s"] = int(val) * 60
    return data


def flat_view(data: dict) -> dict:
    """Копия конфига с плоскими ключами для UI (читает и вложенный, и уже плоский вид)."""
    out = dict(data)
    for flat, (sec, key) in FLAT_TO_NESTED.items():
        if flat == "hotkey":
            hk = data.get("hotkey")
            out["hotkey"] = hk.get("key", "both alt") if isinstance(hk, dict) else (hk or "both alt")
            continue
        sect = data.get(sec)
        if isinstance(sect, dict) and key in sect:
            out[flat] = sect[key]
    pwr = data.get("power")
    if isinstance(pwr, dict) and "unload_after_s" in pwr and "unload_timeout_min" not in out:
        out["unload_timeout_min"] = int(pwr["unload_after_s"]) // 60
    return out


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def load_config(path: str | os.PathLike | None = None) -> Config:
    p = Path(path) if path else CONFIG_PATH
    data = {}
    if p.exists():
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    return Config(normalize(data))


cfg = load_config()


def save_config(data: dict | None = None, path: Path | None = None) -> None:
    """Сохранить конфиг (по умолчанию — текущий cfg) и обновить cfg в памяти."""
    if data is not None and data is not cfg:
        incoming = normalize(copy.deepcopy(data))
        _deep_merge(cfg, incoming)
    else:
        normalize(cfg)
    Config(cfg).save(path)
    try:
        from eol.core.events import bus
        bus.emit("config_changed", {})
    except Exception:
        pass
