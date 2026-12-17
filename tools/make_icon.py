"""Рисует иконку-вихрь в assets/eol.ico (нужен PySide6). Запуск: python tools/make_icon.py"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

from eol.ui.tray import make_vortex_icon  # noqa: E402

app = QApplication.instance() or QApplication([])
out = Path(__file__).resolve().parents[1] / "assets" / "eol.ico"
out.parent.mkdir(exist_ok=True)
# ICO-плагин Qt пишет один размер за раз; 256 px — Windows сама масштабирует.
pm = make_vortex_icon(256).pixmap(256, 256)
print("saved" if pm.save(str(out), "ICO") else "FAILED", out)
