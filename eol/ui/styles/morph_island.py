"""«Morph Island»: одна чёрная форма-остров, пружинящая между состояниями (порт c4 из дизайн-студии).

Суперэллипс (w/h/r/N на независимых пружинах), индикатор из 7 столбиков морфирует в точки/радар/
кольцо/колокол, кромка 1px + комета/волны по периметру, цветная аура снаружи. Тело непрозрачно —
контраст не зависит от фона. Всё рисуется QPainter'ом, GL не нужен; тени и ауры — кэшированные
9-slice спрайты (common.draw_glow), без QGraphicsDropShadowEffect."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from eol.ui.styles.common import (
    TAU, Model, Spring, TextFont, clamp, draw_glow, draw_icon, draw_shadow, ease_in_out_cubic,
    ease_out_cubic, lerp, mix, mix_lin, qcol, reveal_lines, smooth, wrap,
)

ACC = {
    "listening": (45, 212, 191), "thinking": (167, 139, 250), "searching": (56, 189, 248),
    "speaking": (255, 154, 98), "success": (52, 211, 153), "pending_send": (42, 171, 238),
    "alarm": (255, 90, 60),
}
STATES = tuple(ACC)
C_TEXT = QColor("#F5F5F7")
C_SEC = QColor("#A1A1A8")
C_TR = QColor("#8E8E96")
C_LST = QColor("#D9D9DE")
BODY = QColor("#050507")
PT = 15  # точек на угол суперэллипса
NP = PT * 4 + 2


def _ev(x: float) -> float:
    return ease_out_cubic(clamp(x, 0.0, 1.0))


class MorphIsland:
    """Рисует остров в слое 760x440; низ тела на y = H-24, центр x = W/2. draw() -> bounds."""

    name = "morph_island"
    BOX_PAD = 110  # запас под ауру/тень вокруг bounds (для dirty-rect)

    def __init__(self) -> None:
        sp = lambda k, d, v: Spring(v, k, d)  # noqa: E731
        self.sW, self.sH, self.sR, self.sN = sp(260, 24, 148), sp(320, 28, 44), sp(420, 36, 22), sp(200, 26, 2.7)
        self.sIX, self.sIY = sp(300, 30, 0), sp(300, 30, -22)
        self.bars = [{"x": sp(260, 26, 0), "w": sp(260, 26, 3), "h": sp(260, 26, 3), "a": sp(260, 26, 0)}
                     for _ in range(7)]
        self.hist = [0.0] * 7
        self.hist_acc = 0.0
        self.sAura = sp(200, 26, 1)
        self.sa = {s: 0.0 for s in STATES}
        self.inited = False
        self.last_state = ""
        self.lst_w, self.lst_wt, self.lst_shown, self.lst_prev = 148, -9.0, 0.0, ""
        self.acc_from = [45.0, 212.0, 191.0]
        self.acc_to = [45.0, 212.0, 191.0]
        self.acc = [45.0, 212.0, 191.0]
        self.acc_t = 1.0
        self.onset = 0.0
        self.last_lv = 0.0
        self.slow_l = 0.0
        self.px = [0.0] * NP
        self.py = [0.0] * NP
        self.cum = [0.0] * NP
        self.np = 0
        self.perim = 1.0
        self.hc = [0.0, 0.0, 0.0]
        self.lc = [0.0, 0.0, 0.0]
        # данные контента (снапшоты, чтобы уходящий блок дорисовался)
        self.d_lst = {"text": "", "tw": 0.0, "final": False}
        self.d_spk = {"lines": [], "lw": [], "mw": 0.0, "nvis": 1, "src": "", "tr": "", "has_tr": False}
        self.d_suc = {"label": "", "sub": "", "lw": 0.0, "sw": 0.0}
        self.d_pen = {"to": "", "lines": [], "num": 0, "src": None}
        self.d_alm = {"label": "", "lw": 0.0}
        self.d_sea = {"lw": 0.0}
        self.f_reply = TextFont(18, 500, spacing=-0.2)
        self.f_tr = TextFont(13, 400)
        self.f_lst = TextFont(14, 500)
        self.f_lab = TextFont(13, 500)
        self.f_suc = TextFont(15, 600)
        self.f_msg = TextFont(16, 500)
        self.f_hint = TextFont(13, 400)
        self.f_hintb = TextFont(13, 600)
        self.f_num = TextFont(15, 600)

    # ---------------------------------------------------------- геометрия
    def _build_poly(self, cx, bottom, w, h, r, n_exp) -> QPainterPath:
        r = max(1.0, min(r, w / 2, h / 2))
        x0, x1, y1, y0 = cx - w / 2, cx + w / 2, bottom, bottom - h
        e = 2.0 / n_exp
        px, py = self.px, self.py
        k = 0
        px[k], py[k] = cx, y1
        k += 1

        def corner(ccx, ccy, sx, sy, rev):
            nonlocal k
            for i in range(PT):
                th = ((PT - 1 - i) if rev else i) / (PT - 1) * math.pi / 2
                px[k] = ccx + sx * r * math.cos(th) ** e
                py[k] = ccy + sy * r * math.sin(th) ** e
                k += 1

        corner(x0 + r, y1 - r, -1, 1, True)
        corner(x0 + r, y0 + r, -1, -1, False)
        corner(x1 - r, y0 + r, 1, -1, True)
        corner(x1 - r, y1 - r, 1, 1, False)
        px[k], py[k] = cx, y1
        k += 1
        self.np = k
        cum = self.cum
        cum[0] = 0.0
        for i in range(1, k):
            cum[i] = cum[i - 1] + math.hypot(px[i] - px[i - 1], py[i] - py[i - 1])
        self.perim = cum[k - 1]
        path = QPainterPath(QPointF(px[0], py[0]))
        for i in range(1, k - 1):
            path.lineTo(px[i], py[i])
        path.closeSubpath()
        return path

    def _seg_at(self, s: float) -> int:
        i = 0
        cum = self.cum
        while i < self.np - 2 and cum[i + 1] < s:
            i += 1
        return i

    def _range_pts(self, poly: QPolygonF, a: float, b: float) -> None:
        px, py, cum, n = self.px, self.py, self.cum, self.np
        i = self._seg_at(a)
        f = (a - cum[i]) / max(1e-6, cum[i + 1] - cum[i])
        poly.append(QPointF(px[i] + (px[i + 1] - px[i]) * f, py[i] + (py[i + 1] - py[i]) * f))
        i += 1
        while i < n - 1 and cum[i] < b:
            poly.append(QPointF(px[i], py[i]))
            i += 1
        j = i - 1
        ff = (b - cum[j]) / max(1e-6, cum[j + 1] - cum[j])
        poly.append(QPointF(px[j] + (px[j + 1] - px[j]) * ff, py[j] + (py[j + 1] - py[j]) * ff))

    def _stroke_seg(self, p: QPainter, a: float, b: float) -> None:
        if b - a < 1e-3:
            return
        perim = self.perim
        if b <= 0:
            a += perim
            b += perim
        poly = QPolygonF()
        if a >= 0 and b <= perim:
            self._range_pts(poly, a, b)
            p.drawPolyline(poly)
            return
        if a < 0:
            self._range_pts(poly, 0.0, max(b, 1e-3))
            p.drawPolyline(poly)
            poly = QPolygonF()
            self._range_pts(poly, perim + a, perim)
        else:
            self._range_pts(poly, a, perim)
            p.drawPolyline(poly)
            poly = QPolygonF()
            self._range_pts(poly, 0.0, b - perim)
        p.drawPolyline(poly)

    def _set_bar(self, i, x, w, h, a) -> None:
        b = self.bars[i]
        b["x"].target, b["w"].target, b["h"].target, b["a"].target = x, w, h, a

    # -------------------------------------------------------------- кадр
    def draw(self, p: QPainter, m: Model) -> QRectF:  # noqa: C901 (порт покадровой хореографии)
        dt = clamp(m.dt or 1 / 60, 0.001, 0.033)
        t, state = m.t, m.state
        W, H = m.W, m.H
        cx, bottom = W / 2.0, H - 24.0
        luma = m.bg_luma
        kW = smooth(0.35, 0.75, luma)
        snap = (not self.inited) or m.vis < 0.02
        lv = clamp(m.level, 0.0, 1.0)
        sT = m.success_t
        acc = self.acc
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        # смена состояния / акцент
        if state != self.last_state:
            if self.last_state and not snap:
                self.acc_from[:] = acc
                self.acc_t = 0.0
            else:
                self.acc_t = 1.0
            self.acc_to[:] = ACC.get(state, ACC["listening"])
            self.last_state = state
        if self.acc_t < 1:
            self.acc_t = min(1.0, self.acc_t + dt / 0.24)
            mix_lin(self.acc_from, self.acc_to, ease_out_cubic(self.acc_t), acc)
        else:
            acc[:] = self.acc_to

        # история уровня, onset
        self.hist_acc += dt
        while self.hist_acc >= 0.045:
            self.hist_acc -= 0.045
            self.hist.pop(0)
            self.hist.append(lv)
        if lv - self.last_lv > 0.04 and lv > 0.3:
            self.onset = 1.0
        self.onset = max(0.0, self.onset - dt / 0.16)
        self.last_lv = lv
        self.slow_l += (lv - self.slow_l) * (1 - math.exp(-dt / 0.12))

        # данные контента
        dl, ds, dsu, dp, da, dse = self.d_lst, self.d_spk, self.d_suc, self.d_pen, self.d_alm, self.d_sea
        tr_text = m.transcript_text if (m.show_transcript and m.transcript_text) else ""
        if state == "listening":
            dl["text"] = tr_text
            dl["tw"] = self.f_lst.w(tr_text) if tr_text else 0.0
            dl["final"] = m.transcript_final
        elif state == "searching":
            dse["lw"] = self.f_lab.w("Ищу в сети")
        elif state == "success":
            dsu["label"], dsu["sub"] = m.success_label, m.success_sub
            dsu["lw"] = self.f_suc.w(dsu["label"])
            dsu["sw"] = self.f_lab.w(dsu["sub"]) if dsu["sub"] else 0.0
        elif state == "alarm":
            da["label"] = m.alarm_label
            da["lw"] = self.f_suc.w(da["label"])
        elif state == "pending_send":
            dp["to"] = m.pending_to
            dp["num"] = max(0, int(math.ceil(m.pending_remaining - 1e-6)))
            if dp["src"] != m.pending_text:
                dp["src"] = m.pending_text
                dp["lines"] = wrap(self.f_msg, m.pending_text, 346, 2)
        elif state == "speaking":
            rt = m.reply_text or ""
            if rt:
                if ds["src"] != rt:
                    ds["src"] = rt
                    ls = wrap(self.f_reply, rt, 508, 4)
                    n0 = len(ls)
                    if n0 > 1:
                        w2 = 492
                        while w2 > 508 * 0.55:
                            t2 = wrap(self.f_reply, rt, w2, 4)
                            if len(t2) != n0 or t2[-1].endswith("…"):
                                break
                            ls = t2
                            w2 -= 12
                    ds["lines"] = ls
                    ds["lw"] = [self.f_reply.w(x) for x in ls]
                sh = m.reply_shown
                st0 = sh if m.reply_streaming else 1e9
                acc2, nv, mw = 0.0, 0, 0.0
                for i, ln in enumerate(ds["lines"]):
                    if acc2 <= st0 + 2 or i == 0:
                        nv = i + 1
                        mw = max(mw, ds["lw"][i])
                    acc2 += len(ln) + 1
                ds["nvis"], ds["mw"] = nv, mw
            ds["has_tr"] = bool(tr_text)
            if tr_text:
                ln = wrap(self.f_tr, "«" + tr_text + "»", max(260.0, ds["mw"]), 1)
                ds["tr"] = ln[0] if ln else ""

        # цели геометрии
        tw, th, tr_, tn, kmul = 148, 44, 22, 2.7, 1.0
        if state == "listening":
            if dl["text"]:
                raw = int(clamp(math.ceil(dl["tw"] + 92), 148, 520))
                if abs(raw - self.lst_w) > 6 and m.t - self.lst_wt > 0.09:
                    self.lst_w, self.lst_wt = raw, m.t
                tw = self.lst_w
            else:
                self.lst_w = tw = 148
        elif state == "thinking":
            tw, th, tr_, tn = 108, 36, 18, 2.6
        elif state == "searching":
            tw, th, tr_ = 300, 40, 20
        elif state == "speaking":
            n = max(1, ds["nvis"] or len(ds["lines"]))
            tw = int(clamp(math.ceil(ds["mw"] + 98), 320, 606))
            th = 36 + max(n * 26, 28) + (26 if ds["has_tr"] else 0)
            tr_, tn = min(th / 2, 28), 3.4
        elif state == "success":
            tw = int(clamp(math.ceil(dsu["lw"] + (dsu["sw"] + 10 if dsu["sw"] else 0) + 86), 176, 360))
            kmul = 1.4
            if sT >= 0.82:
                tw, th, tr_, kmul = 56, 36, 18, 1.6
        elif state == "pending_send":
            tw, th, tr_, tn = 440, (126 if len(dp["lines"]) > 1 else 104), 28, 3.4
        elif state == "alarm":
            tw, tn, kmul = 212, 2.6, 1.5
        tw += tw & 1
        self.sW.target, self.sH.target, self.sR.target, self.sN.target = tw, th, tr_, tn
        sq = math.sqrt(kmul)
        self.sW.k, self.sH.k, self.sR.k, self.sN.k = 260 * kmul, 320 * kmul, 420 * kmul, 200 * kmul
        self.sW.d, self.sH.d, self.sR.d, self.sN.d = 24 * sq, 28 * sq, 36 * sq, 26 * sq

        # цели индикатора
        ix_t, iy_t = 0.0, -th / 2
        has_lst = state == "listening" and bool(dl["text"])
        if state == "listening":
            ix_t = -tw / 2 + 18 + 22.5 if has_lst else 0
        elif state == "searching":
            ix_t = -(14 + 10 + dse["lw"]) / 2 + 7
        elif state == "speaking":
            ix_t = -tw / 2 + 36
            iy_t = -(th - (18 + (26 if ds["has_tr"] else 0) + 13))
        elif state == "success":
            ix_t = -tw / 2 + 33
        elif state == "pending_send":
            ix_t, iy_t = -tw / 2 + 40, -(th - 36)
        elif state == "alarm":
            ix_t = -(18 + 10 + da["lw"]) / 2 + 9
        self.sIX.target, self.sIY.target = ix_t, iy_t

        for i in range(7):
            self._set_bar(i, 0, 3, 3, 0)
        if state == "listening":
            for i in range(7):
                self._set_bar(i, (i - 3) * 7, 3, 3 + 17 * self.hist[i] ** 0.7, 0.95)
        elif state == "thinking":
            for i in (2, 3, 4):
                self._set_bar(i, (i - 3) * 10, 6, 6, 1)
        elif state == "searching":
            self._set_bar(3, 0, 4, 4, 1)
        elif state == "speaking":
            ph, fr, mu = (0, 1.3, 2.6), (1.3, 1.7, 2.1), (0.8, 1, 0.65)
            for j in range(3):
                li = clamp(lv * mu[j] + 0.12 * math.sin(TAU * fr[j] * t + ph[j]) * (0.4 + lv), 0.0, 1.0)
                self._set_bar(2 + j, (j - 1) * 7, 4, 4 + 20 * li ** 0.65, 1)
        elif state == "success":
            self._set_bar(3, 0, 6, 6, 1 if sT < 0.22 else 0)

        # шаг пружин
        if snap:
            for s_, v in ((self.sW, tw), (self.sH, th), (self.sR, tr_), (self.sN, tn), (self.sIX, ix_t),
                          (self.sIY, iy_t), (self.sAura, 1)):
                s_.snap(v)
            for b in self.bars:
                for key in "xwha":
                    b[key].snap(b[key].target)
            for s in STATES:
                self.sa[s] = 1.0 if s == state else 0.0
            self.inited = True
        for s_ in (self.sW, self.sH, self.sR, self.sN, self.sIX, self.sIY):
            s_.step(dt)
        for b in self.bars:
            for key in "xwha":
                b[key].step(dt)
        sa = self.sa
        for s in STATES:
            if s == state and m.state_t > 0.07:
                sa[s] = min(1.0, sa[s] + dt / 0.15)
            else:
                sa[s] = max(0.0, sa[s] - dt / 0.09)
        A = lambda s: ease_out_cubic(sa[s])  # noqa: E731

        # итоговая геометрия + «сохранение объёма»
        w, h = self.sW.pos, self.sH.pos
        dw = (w - tw) / tw
        if abs(dw) < 0.12:
            h *= 1 - 0.12 * dw
        w_sea, w_thk, w_lst, w_al = A("searching"), A("thinking"), A("listening"), A("alarm")
        w *= 1 + 0.02 * math.sin(TAU * 0.42 * t) * w_sea
        w, h = max(8.0, w), max(8.0, h)
        r = min(self.sR.pos, w / 2, h / 2)
        sc = 1 + w_lst * (0.018 * math.sin(TAU * 0.7 * t) + 0.05 * lv) - w_thk * 0.035 * (0.5 + 0.5 * math.sin(TAU * 1.1 * t))
        if state == "success" and 0.52 < sT < 0.72:
            sc += 0.02 * math.sin(math.pi * (sT - 0.52) / 0.2)
        shake = rot = 0.0
        tc = t % 1.8
        if w_al > 0 and tc < 0.9:
            env = smooth(0, 0.1, tc) * (1 - smooth(0.7, 0.9, tc)) * w_al
            shake = 1.6 * math.sin(TAU * 24 * tc) * env
            rot = math.degrees(0.7 * math.pi / 180 * math.sin(TAU * 24 * tc + 1) * env)

        path = self._build_poly(cx, bottom, w, h, r, self.sN.pos)
        x0, y0 = cx - w / 2, bottom - h

        # аура-множитель
        aura_f = 1.0
        if state == "listening":
            aura_f = 1 + 0.15 * self.onset + 0.3 * lv
        elif state == "thinking":
            aura_f = 0.9 + 0.25 * (0.5 + 0.5 * math.sin(TAU * 1.1 * t))
        elif state == "searching":
            aura_f = 1.1
        elif state == "speaking":
            aura_f = 0.8 + 0.6 * self.slow_l
        elif state == "success":
            u = (sT - 0.2) / 0.5
            if 0 < u < 1:
                aura_f = 1 + 0.9 * (math.sin(u / 0.44 * math.pi / 2) if u < 0.44 else (1 - (u - 0.44) / 0.56) ** 2)
            if sT > 0.82:
                aura_f *= 1 - smooth(0.82, 1, sT)
        elif state == "pending_send":
            aura_f = 0.9
        elif state == "alarm":
            aura_f = (0.18 + 0.24 * (0.5 + 0.5 * math.sin(TAU * 1.8 * t))) / 0.22
        self.sAura.target = aura_f
        self.sAura.step(dt)
        aura_mul = lerp(1.3, 0.55, kW) * max(0.0, self.sAura.pos)

        # слои: тень, аура
        op0 = p.opacity()
        p.setOpacity(op0 * (1 - kW))
        draw_shadow(p, x0, y0, w, h, 12, 32, 0.62)
        p.setOpacity(op0 * kW)
        draw_shadow(p, x0, y0, w, h, 14, 40, 0.5)
        p.setOpacity(op0)
        draw_glow(p, x0, y0, w, h, 28, acc, 0.22 * aura_mul)
        draw_glow(p, x0, y0, w, h, 64, acc, 0.10 * aura_mul)

        # тело
        p.save()
        p.translate(cx + shake, bottom)
        if rot:
            p.rotate(rot)
        p.scale(sc, sc)
        p.translate(-cx, -bottom)
        p.setPen(Qt.NoPen)
        p.setBrush(BODY)
        p.drawPath(path)

        # кромка 1px (inset 0.5): штрих 2px под клипом тела
        pulse = 0.5 + 0.5 * math.sin(TAU * 1.1 * t)
        rim_t = lerp(0.14, 0.10, kW) + (0.02 if luma < 0.06 else 0) + w_thk * 0.08 * pulse
        rim_b = lerp(0.07, 0.06, kW) + w_thk * 0.04 * pulse
        p.save()
        p.setClipPath(path)
        rg = QLinearGradient(0, y0, 0, bottom)
        rg.setColorAt(0, QColor(255, 255, 255, int(clamp(rim_t, 0, 1) * 255)))
        rg.setColorAt(1, QColor(255, 255, 255, int(clamp(rim_b, 0, 1) * 255)))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QBrush(rg), 2.0))
        p.drawPath(path)
        p.restore()

        # свет по кромке: комета (searching)
        light_plus = luma <= 0.55
        lc, hc = self.lc, self.hc
        if light_plus:
            lc[:] = acc
        else:
            lc[0], lc[1], lc[2] = acc[0] * 0.8, acc[1] * 0.8, acc[2] * 0.8
        mode_prev = p.compositionMode()
        if w_sea > 0.01:
            perim = self.perim
            head, ln_, ns = ((t * 0.42) % 1) * perim, perim * 0.26, 24
            p.setCompositionMode(QPainter.CompositionMode_Plus if light_plus else QPainter.CompositionMode_SourceOver)
            mix(lc, (255, 255, 255), 0.35 if light_plus else 0.0, hc)
            for pas in range(2):
                for j in range(ns):
                    s0, s1 = j / ns, (j + 1) / ns
                    sm = (s0 + s1) / 2
                    pen = QPen(qcol(hc if j > ns - 5 else lc, sm * sm * w_sea * (0.2 if pas else 1.0)),
                               3.6 if pas else 1.6)
                    pen.setCapStyle(Qt.FlatCap)
                    p.setPen(pen)
                    self._stroke_seg(p, head - ln_ * (1 - s0), head - ln_ * (1 - s1))
            p.setCompositionMode(mode_prev)
        # волны успеха: из центра низа в обе стороны, сходятся вверху
        if state == "success":
            u = clamp((sT - 0.20) / 0.42, 0.0, 1.0)
            if 0 < u < 1:
                perim = self.perim
                hd = perim / 2 * ease_in_out_cubic(u)
                wl = perim * 0.18
                env = smooth(0, 0.12, u) * (1 - smooth(0.78, 1, u))
                p.setCompositionMode(QPainter.CompositionMode_Plus if light_plus else QPainter.CompositionMode_SourceOver)
                for side in range(2):
                    for j in range(16):
                        f0, f1 = j / 16, (j + 1) / 16
                        fm = (f0 + f1) / 2
                        a_ = 0.9 * fm ** 1.6 * env
                        a0 = max(hd - wl * (1 - f0), 0.0)
                        a1 = max(hd - wl * (1 - f1), 0.0)
                        if a1 - a0 < 0.01:
                            continue
                        pen = QPen(qcol(lc, a_), 2.4)
                        pen.setCapStyle(Qt.FlatCap)
                        p.setPen(pen)
                        if side:
                            self._stroke_seg(p, perim - a1, perim - a0)
                        else:
                            self._stroke_seg(p, a0, a1)
                p.setCompositionMode(mode_prev)

        # контент (клип по телу)
        p.save()
        p.setClipPath(path)
        ix, iy = cx + self.sIX.pos, bottom + self.sIY.pos
        p.setPen(Qt.NoPen)
        # индикатор-столбики (общие, переезжающие)
        for i in range(7):
            b = self.bars[i]
            a = clamp(b["a"].pos, 0.0, 1.0)
            if a < 0.01:
                continue
            bw, bh = max(0.0, b["w"].pos), max(0.5, b["h"].pos)
            if w_thk > 0.01 and 2 <= i <= 4:
                s = 1 + 0.35 * math.sin(TAU * 1.1 * t - (i - 2) * 0.7) * w_thk
                bw *= s
                bh *= s
            p.setBrush(qcol(acc, a * 0.95))
            rad = min(bw, bh) / 2
            p.drawRoundedRect(QRectF(ix + b["x"].pos - bw / 2, iy - bh / 2, bw, bh), rad, rad)

        # listening: текст
        if sa["listening"] > 0.01 and dl["text"]:
            al = A("listening")
            rl, rr = x0 + 77, x0 + w - 15
            if dl["text"] != self.lst_prev:
                if not dl["text"].startswith(self.lst_prev[:3]):
                    self.lst_shown = 0.0
                self.lst_prev = dl["text"]
            self.lst_shown = min(len(dl["text"]) + 8, self.lst_shown + 70 * dt)
            over = dl["tw"] > 428
            tx = rr - dl["tw"] if over else rl
            reveal_lines(p, self.f_lst, [dl["text"]], tx, bottom - h / 2 + 4.8, 20, self.lst_shown,
                         C_TEXT if dl["final"] else C_LST, al, fade=5, dy=2)
            if over:
                fg = QLinearGradient(rl, 0, rl + 16, 0)
                fg.setColorAt(0, BODY)
                fg.setColorAt(1, QColor(5, 5, 7, 0))
                p.fillRect(QRectF(rl - 2, bottom - h, 18, h), QBrush(fg))
        # searching
        if sa["searching"] > 0.01:
            al = A("searching")
            op = p.opacity()
            p.setOpacity(op * al)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(qcol(acc, 0.4), 1.6))
            p.drawEllipse(QPointF(ix, iy), 7, 7)
            ang = TAU * 1.2 * t
            pen = QPen(qcol(acc, 1), 1.6)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            # Qt: углы в 1/16 градуса, против часовой, Y вверх -> переводим из canvas (по часовой)
            p.drawArc(QRectF(ix - 7, iy - 7, 14, 14), int(-math.degrees(ang) * 16), int(-math.degrees(1.75) * 16))
            p.setFont(self.f_lab.qf)
            p.setPen(C_SEC)
            p.drawText(QPointF(ix + 17, iy + 4.6), "Ищу в сети")
            p.setOpacity(op)
        # speaking
        if sa["speaking"] > 0.01 and ds["lines"]:
            al = A("speaking")
            tx = x0 + 64
            top = y0 + 18 + (26 if ds["has_tr"] else 0)
            op = p.opacity()
            if ds["has_tr"]:
                p.setOpacity(op * al)
                p.setFont(self.f_tr.qf)
                p.setPen(C_TR)
                p.drawText(QPointF(tx, y0 + 18 + 12.5), ds["tr"])
                p.setOpacity(op)
            streaming = state == "speaking" and m.reply_shown < len(m.reply_text or "") - 1e-6
            reveal_lines(p, self.f_reply, ds["lines"], tx, top + 19, 26, m.reply_shown if streaming else 1e4,
                         C_TEXT, al, fade=6, dy=2.5)
        # success
        if sa["success"] > 0.01:
            fin = 1 - smooth(0.82, 0.88, sT)
            al = A("success") * fin
            ring_p = _ev((sT - 0.10) / 0.20)
            R = lerp(3, 11, ring_p)
            clap = 1.0
            if 0.52 < sT < 0.72:
                u = (sT - 0.52) / 0.2
                clap = 1 + 0.12 * math.sin(math.pi * u) * math.exp(-1.2 * u)
            op = p.opacity()
            p.save()
            p.setOpacity(op * al)
            p.translate(ix, iy)
            p.scale(clap, clap)
            if sT > 0.10:
                if sT > 0.52:
                    p.setPen(Qt.NoPen)
                    p.setBrush(qcol(acc, 0.18 * smooth(0.52, 0.6, sT)))
                    p.drawEllipse(QPointF(0, 0), R, R)
                pen = QPen(qcol(acc, 1), 2.0)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                sweep = max(0.001, ring_p)
                p.drawArc(QRectF(-R, -R, 2 * R, 2 * R), 90 * 16, int(-360 * sweep * 16))
                cp = _ev((sT - 0.24) / 0.28)
                if cp > 0:
                    draw_icon(p, "check", -6.5, -6.5, 13, acc, 2, cp)
            p.restore()
            le = _ev((sT - 0.28) / 0.22)
            la = le * al
            lx = ix + 25 + 6 * (1 - le)
            if la > 0.005:
                p.setOpacity(op * la)
                p.setFont(self.f_suc.qf)
                p.setPen(C_TEXT)
                p.drawText(QPointF(lx, iy + 5.2), dsu["label"])
                if dsu["sub"]:
                    p.setFont(self.f_lab.qf)
                    p.setPen(C_SEC)
                    p.drawText(QPointF(lx + dsu["lw"] + 10, iy + 4.8), dsu["sub"])
                p.setOpacity(op)
        # pending_send
        if sa["pending_send"] > 0.01:
            al = A("pending_send")
            rem = m.pending_remaining
            frac = clamp(rem / max(0.001, m.pending_total), 0.0, 1.0)
            close = rem <= 0.25
            last = rem <= 1 and not close
            col = ACC["success"] if close else acc
            lw = lerp(3, 4.5, smooth(0, 0.3, 1 - rem)) if last else 3.0
            pa = 0.8 + 0.2 * math.sin(TAU * t) if last else 1.0
            op = p.opacity()
            p.save()
            p.setOpacity(op * al)
            p.translate(ix, iy)
            if close:
                p.scale(0.9, 0.9)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 31), 3))
            p.drawEllipse(QPointF(0, 0), 16.5, 16.5)
            if frac > 0.002:
                p.setOpacity(op * al * pa)
                pen = QPen(qcol(col, 1), lw)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.drawArc(QRectF(-16.5, -16.5, 33, 33), 90 * 16, int(-360 * frac * 16))
                p.setOpacity(op * al)
            p.setFont(self.f_num.qf)
            p.setPen(C_TEXT)
            ds_ = str(dp["num"])
            for i, chd in enumerate(ds_):  # табличная цифра: ячейка 9.2px
                gx = (i - (len(ds_) - 1) / 2) * 9.2
                p.drawText(QPointF(gx - self.f_num.w(chd) / 2, 5.4), chd)
            p.restore()
            tx = x0 + 72
            p.setOpacity(op * al)
            p.setFont(self.f_lab.qf)
            p.setPen(C_SEC)
            p.drawText(QPointF(tx, y0 + 33.5), dp["to"])
            nw = self.f_lab.w(dp["to"])
            draw_icon(p, "send", tx + nw + 8, y0 + 22, 14, ACC["pending_send"], 1.7)
            p.setFont(self.f_msg.qf)
            p.setPen(C_TEXT)
            for i, ln in enumerate(dp["lines"]):
                p.drawText(QPointF(tx, y0 + 60 + 22 * i), ln)
            hy = bottom - 17
            hx = tx
            for font, col2, s_ in ((self.f_hint, C_TR, "Два "), (self.f_hintb, C_TEXT, "Alt"),
                                   (self.f_hint, C_TR, " — отправить, удержать и сказать «отмена»")):
                p.setFont(font.qf)
                p.setPen(col2)
                p.drawText(QPointF(hx, hy), s_)
                hx += font.w(s_)
            p.setOpacity(op)
        # alarm
        if sa["alarm"] > 0.01:
            al = A("alarm")
            ang = 0.0
            if tc >= 0.9:
                tp = tc - 0.9
                ang = math.degrees(12 * math.pi / 180 * math.sin(TAU * 3 * tp) * math.exp(-tp * 3.5))
            op = p.opacity()
            p.save()
            p.setOpacity(op * al)
            p.translate(ix, iy - 9)
            p.rotate(ang)
            draw_icon(p, "bell", -9, 0, 18, acc, 1.7)
            p.restore()
            p.setOpacity(op * al)
            p.setFont(self.f_suc.qf)
            p.setPen(C_TEXT)
            p.drawText(QPointF(ix + 19, iy + 5.2), da["label"])
            p.setOpacity(op)
        p.restore()  # клип контента
        p.restore()  # трансформ тела
        bw_, bh_ = w * sc, h * sc
        return QRectF(cx - bw_ / 2, bottom - bh_, bw_, bh_)
