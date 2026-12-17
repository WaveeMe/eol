"""Рендер кадров оверлея (стили morph_island / cinema_edge) в PNG на offscreen-Qt.

    QT_QPA_PLATFORM=offscreen python tools/render_overlay_previews.py OUT_DIR [--bg-dir DIR] [--ref-dir DIR]

Для каждого стиля x состояния x фона (game/dark/white) кладёт <style>_<state>_<bg>.png.
--bg-dir: папка с _bg_<bg>.png (подложка сцены студии 1104x859; оверлей встаёт в (172,371)),
иначе подложка — однотонная. --ref-dir: эталоны студии (c4_/c5_<state>_<bg>.png) — рядом пишется
cmp_<style>_<state>_<bg>.png (слева эталон, справа порт)."""
from __future__ import annotations

import math
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from eol.ui.overlay import Overlay  # noqa: E402

STATES = ["listening", "thinking", "searching", "speaking", "success", "pending_send", "alarm"]
BGS = {"game": (0.10, (18, 20, 32)), "dark": (0.12, (22, 28, 44)), "white": (0.96, (250, 250, 250))}
REF = {"morph_island": "c4", "cinema_edge": "c5"}
TRANSCRIPT = "Сколько будет двенадцать умножить на семнадцать"
REPLY = "Двести четыре. Если нужно, могу записать это в заметки."
OFFSET = (172, 371)  # положение слоя 760x440 в кадре студии 1104x859


def to_pil(img: QImage):
    from PIL import Image
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return Image.frombuffer("RGBA", (img.width(), img.height()), bytes(img.constBits()), "raw", "RGBA", 0, 1)


def run_state(ov: Overlay, state: str, level: list[float]) -> None:
    def adv(sec: float) -> None:
        for _ in range(int(sec * 60)):
            level[0] = 0.5 + 0.35 * math.sin(ov._model.t * 7.3) * math.sin(ov._model.t * 2.1 + 1)
            ov._style_advance(1 / 60)
            ov.grab()  # состояние стиля двигается внутри paintEvent — рисуем каждый кадр

    ov.transcript_text = "" if state == "listening" else TRANSCRIPT
    if state in ("listening", "thinking", "searching"):
        ov.set_state(state)
    elif state == "speaking":
        ov.set_state("thinking")
        ov.show_reply(REPLY)
        ov.set_state("speaking")
    elif state == "success":
        ov.note_fast_done("Громкость 60.")
        ov.show_reply("Громкость 60.")
    elif state == "pending_send":
        ov.show_pending("Мама", "Буду через десять минут, не жди с ужином", time.time() + 5.0)
    elif state == "alarm":
        ov.alarm_ring()
    ov._anim.stop()
    ov._p = 1.0
    adv(1.7 if state != "success" else 1.1)  # success: ~0.65 длительности — галочка уже нарисована


def render_reveal(out: Path, bg_dir: Path | None) -> None:
    """Кадры «оптики вправо»: вход и выход (p=0.15..0.85) для каждого стиля, лента из 5 кадров."""
    from PIL import Image
    for style in ("morph_island", "cinema_edge"):
        for direction in ("in", "out"):
            frames = []
            for pv in (0.15, 0.35, 0.55, 0.75, 0.9):
                ov = Overlay(position_mode="bottom_center", style=style)
                ov.pending_alive = lambda: None
                level = [0.0]
                ov.set_level_sources(speak=lambda: level[0])
                ov._bg.force(0.1)
                run_state(ov, "speaking", level)
                ov._dir_in = direction == "in"
                ov._p = pv if direction == "in" else 1.0 - pv
                shot = to_pil(ov.grab().toImage())
                base = Image.new("RGBA", shot.size, (18, 20, 32, 255))
                base.alpha_composite(shot)
                frames.append(base.crop((60, 190, 700, 440)).convert("RGB"))
                ov.hide()
                ov.deleteLater()
            strip = Image.new("RGB", (640 * 5, 250))
            for i, f in enumerate(frames):
                strip.paste(f, (640 * i, 0))
            strip.resize((640 * 5 // 2, 125)).save(out / f"reveal_{style}_{direction}.png")


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    opts = dict(zip(sys.argv[2::2], sys.argv[3::2]))
    bg_dir = Path(opts["--bg-dir"]) if "--bg-dir" in opts else None
    ref_dir = Path(opts["--ref-dir"]) if "--ref-dir" in opts else None
    from PIL import Image
    app = QApplication.instance() or QApplication([])
    n = 0
    for style in ("morph_island", "cinema_edge"):
        for bg, (luma, rgb) in BGS.items():
            for state in STATES:
                ov = Overlay(position_mode="bottom_center", style=style)
                ov.pending_alive = lambda: None
                level = [0.0]
                ov.set_level_sources(listen=lambda: level[0] * 0.1, speak=lambda: level[0])
                ov._bg.force(luma, rgb)
                ov._luma_s = luma
                run_state(ov, state, level)
                shot = to_pil(ov.grab().toImage())
                if bg_dir and (bg_dir / f"_bg_{bg}.png").exists():
                    base = Image.open(bg_dir / f"_bg_{bg}.png").convert("RGBA")
                    comp = base.copy()
                    comp.alpha_composite(shot, OFFSET)
                    comp = comp.crop((OFFSET[0], OFFSET[1], OFFSET[0] + 760, OFFSET[1] + 440 + 48))
                else:
                    comp = Image.new("RGBA", shot.size, rgb + (255,))
                    comp.alpha_composite(shot)
                comp.convert("RGB").save(out / f"{style}_{state}_{bg}.png")
                if ref_dir:
                    ref = ref_dir / f"{REF[style]}_{state}_{bg if bg != 'dark' else 'game'}.png"
                    if ref.exists() and bg != "dark":
                        r = Image.open(ref).convert("RGB").crop((OFFSET[0], OFFSET[1], OFFSET[0] + 760, OFFSET[1] + 488))
                        sheet = Image.new("RGB", (comp.width * 2, comp.height), (0, 0, 0))
                        sheet.paste(r, (0, 0))
                        sheet.paste(comp.convert("RGB"), (comp.width, 0))
                        sheet.save(out / f"cmp_{style}_{state}_{bg}.png")
                ov.hide()
                ov.deleteLater()
                n += 1
    render_reveal(out, bg_dir)
    print(f"{n} frames -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
