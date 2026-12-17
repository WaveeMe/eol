"""Стили окна разговора Эола: morph_island (по умолчанию), cinema_edge; 'classic' — прежняя капсула."""
from __future__ import annotations

DEFAULT_STYLE = "morph_island"
STYLE_NAMES = ("morph_island", "cinema_edge", "classic")
STYLE_LABELS = {"morph_island": "Morph Island", "cinema_edge": "Cinema Edge", "classic": "Классика"}


def normalize_style(value) -> str:
    """Любое значение конфига -> одно из STYLE_NAMES (неизвестное -> по умолчанию)."""
    v = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return v if v in STYLE_NAMES else DEFAULT_STYLE


def make_renderer(style: str):
    """Рендерер стиля или None для 'classic' (его рисует сам Overlay)."""
    style = normalize_style(style)
    if style == "morph_island":
        from eol.ui.styles.morph_island import MorphIsland
        return MorphIsland()
    if style == "cinema_edge":
        from eol.ui.styles.cinema_edge import CinemaEdge
        return CinemaEdge()
    return None
