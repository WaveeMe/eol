"""Яркость фона под окном (для адаптации чернил Cinema Edge на светлых сайтах).

Проблема: прозрачное окно оверлея само попадает в QScreen.grabWindow(0, ...). Решение:
  1) ДО первого показа окна (оно ещё скрыто) снимаем ровно ту область, куда лягут субтитры —
     это точный образец без влияния оверлея;
  2) пока окно видно, раз в >=250 мс снимаем только полосы СНАРУЖИ прямоугольника окна (слева и
     справа на высоте текстовой зоны, плюс полоса над окном) — оверлей туда не рисует, поэтому
     самозасветки нет; берём медиану яркости полос;
  3) любая ошибка/пустой кадр (игры в exclusive fullscreen часто не отдают кадр) — остаётся прошлое
     значение, а если его не было — «тёмный фон» (luma 0.1).
Сэмпл — усреднение 8x4 пикселей, яркость по Rec.709 в sRGB-пространстве (как в студии)."""
from __future__ import annotations

import time

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage

DARK_LUMA = 0.1
DARK_RGB = (20, 20, 24)
MIN_INTERVAL = 0.25


def image_luma(img: QImage) -> tuple[float, tuple[int, int, int]] | None:
    """Средняя яркость 0..1 и средний цвет изображения (None — пусто/ошибка)."""
    if img is None or img.isNull() or img.width() < 1 or img.height() < 1:
        return None
    small = img.scaled(8, 4, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
    r = g = b = 0
    n = small.width() * small.height()
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixel(x, y)
            r += (c >> 16) & 255
            g += (c >> 8) & 255
            b += c & 255
    r, g, b = r / n, g / n, b / n
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0, (int(r), int(g), int(b))


class BackdropSampler:
    """luma/rgb — последнее известное значение; sample_*() вызывает Overlay."""

    def __init__(self, grab_fn=None) -> None:
        self._grab = grab_fn  # (x, y, w, h) -> QImage | QPixmap | None; для тестов
        self.luma = DARK_LUMA
        self.rgb = DARK_RGB
        self.ok = False  # хоть раз получили кадр
        self.last_t = -1e9
        self.forced = False  # предпросмотр/тесты фиксируют значение вручную

    def force(self, luma: float, rgb=None) -> None:
        self.luma, self.forced = float(luma), True
        if rgb is not None:
            self.rgb = tuple(rgb)

    def _grab_rect(self, rect: QRect) -> QImage | None:
        try:
            if self._grab is not None:
                res = self._grab(rect.x(), rect.y(), rect.width(), rect.height())
            else:
                screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
                if screen is None:
                    return None
                geo = screen.geometry()
                rect = rect.intersected(geo)
                if rect.width() < 2 or rect.height() < 2:
                    return None
                res = screen.grabWindow(0, rect.x() - geo.x(), rect.y() - geo.y(), rect.width(), rect.height())
            if hasattr(res, "toImage"):
                res = res.toImage()
            return res
        except Exception:
            return None

    def _apply(self, vals: list) -> None:
        vals = [v for v in vals if v is not None]
        if not vals:
            return  # кадра нет: остаёмся на прошлом значении (или «тёмном»)
        vals.sort(key=lambda v: v[0])
        mid = vals[len(vals) // 2]
        self.luma, self.rgb, self.ok = mid[0], mid[1], True

    def sample_before_show(self, content_rect: QRect) -> None:
        """Точный снимок области под будущими субтитрами (окно ещё скрыто)."""
        if self.forced:
            return
        self.last_t = time.monotonic()
        self._apply([image_luma(self._grab_rect(content_rect))])

    def sample_outside(self, win: QRect, now: float | None = None) -> bool:
        """Снимок полос вокруг видимого окна, не чаще MIN_INTERVAL. True — сэмпл выполнен."""
        if self.forced:
            return False
        now = time.monotonic() if now is None else now
        if now - self.last_t < MIN_INTERVAL:
            return False
        self.last_t = now
        band_y = win.y() + int(win.height() * 0.45)
        band_h = int(win.height() * 0.45)
        rects = (
            QRect(win.x() - 72, band_y, 48, band_h),            # слева от окна
            QRect(win.right() + 24, band_y, 48, band_h),        # справа от окна
            QRect(win.x() + win.width() // 4, win.y() - 56, win.width() // 2, 36),  # над окном
        )
        self._apply([image_luma(self._grab_rect(r)) for r in rects])
        return True
