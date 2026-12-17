"""«Cinema Edge»: крупные центрированные субтитры без коробки + одна световая линия-«кромка»
как единственный индикатор состояния (порт c5 из дизайн-студии).

Читаемость на любом фоне: адаптивные чернила (светлые/тёмные по яркости фона под окном,
гистерезис + пружина), локальный эллиптический скрим (без видимых краёв) и ореол букв.
Линия рисуется в отдельный слой (QImage) режимом Plus, края маскируются градиентом.
Всё на QPainter, GL не нужен; ореол строк и вуаль — кэшированные QImage."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)

from eol.ui.styles.common import (
    TAU, Model, Spring, TextFont, clamp, draw_glow, draw_icon, ease_in_out_cubic, ease_out_cubic,
    lerp, mix, mix_lin, qcol, reveal_lines, smooth, spring_ease,
)

STATES = ("listening", "thinking", "searching", "speaking", "success", "pending_send", "alarm")
ACC_L = {"listening": (45, 212, 191), "thinking": (167, 139, 250), "searching": (56, 189, 248),
         "speaking": (255, 164, 92), "success": (52, 211, 153), "pending_send": (42, 171, 238),
         "alarm": (255, 90, 60)}
ACC_D = {"listening": (14, 159, 142), "thinking": (109, 79, 224), "searching": (10, 127, 194),
         "speaking": (217, 96, 31), "success": (18, 148, 95), "pending_send": (14, 127, 191),
         "alarm": (214, 58, 28)}
PRI = ((255, 255, 255), (11, 12, 16))
SEC = ((201, 204, 214), (58, 61, 74))
TRC = ((174, 179, 194), (86, 90, 107))
WHITE = (255, 255, 255)
CX, YL, RB = 380.0, 388.0, 366.0
LH_, LY0 = 120, 388 - 60
GLUE = {"в", "к", "с", "и", "а", "о", "у", "на", "по", "за", "из", "от", "до", "не", "я"}
VE, VB, VS = 48, 14, 128


def _sm5(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return x * x * x * (x * (x * 6 - 15) + 10)


class CinemaEdge:
    name = "cinema_edge"
    BOX_PAD = 40

    def __init__(self) -> None:
        sp = lambda k, d, v: Spring(v, k, d)  # noqa: E731
        self.sHW, self.sTH, self.sGN, self.sInk = sp(180, 22, 110), sp(400, 34, 2), sp(240, 26, 0.5), sp(120, 22, 0)
        self.sW2, self.sTop, self.sBot = sp(180, 24, 120), sp(220, 26, 370), sp(220, 26, 396)
        self.sa = {s: 0.0 for s in STATES}
        self.acc_l = [45.0, 212.0, 191.0]
        self.acc_d = [14.0, 159.0, 142.0]
        self.f_l, self.f_d = [0.0] * 3, [0.0] * 3
        self.t_l, self.t_d = [45.0, 212.0, 191.0], [14.0, 159.0, 142.0]
        self.acc = [45.0, 212.0, 191.0]
        self.tmp, self.tmp2 = [0.0] * 3, [0.0] * 3
        self.acc_t, self.last_state, self.inited, self.ink_t = 1.0, "", False, 0.0
        self.base_a, self.presence = 1.0, 0.0
        self.osc = [0.0] * 96
        self.osc_acc = 0.0
        self.sparks: list[dict] = []
        self.lv_prev, self.lv_prev_t, self.spark_cool = 0.0, 0.0, 0.0
        self.r_layers: list[dict] = []
        self.T = {"lines": [], "fsT": 24.0, "lh": 32.0, "fs": sp(220, 26, 24), "y": sp(220, 26, 359),
                  "vis": 0.0, "born": False, "age": 0.0, "shown": 0.0, "prev": "", "font": None, "yT": 359.0}
        self.tr_txt, self.was_hidden = "", True
        self.f_r = {30: TextFont(30, 600, spacing=-0.3, display=True), 26: TextFont(26, 600, spacing=-0.26, display=True),
                    23: TextFont(23, 600, spacing=-0.23, display=True)}
        self.f_tr_big = TextFont(24, 500, italic=True, spacing=0.1)
        self.f_tr_small = TextFont(14, 500, italic=True, spacing=0.1)
        self.f_hint = TextFont(13, 400)
        self.f_hint_b = TextFont(13, 600)
        self.f_lab = TextFont(13, 500)
        self.f_p1, self.f_p2 = TextFont(13, 400), TextFont(13, 600, spacing=1.04)
        self.f_n, self.f_h, self.f_hb = TextFont(14, 600), TextFont(13, 400), TextFont(13, 600)
        self.f_sub = TextFont(14, 400)
        self._wcache: dict = {}
        self._halo: dict = {}
        self._layer: QImage | None = None
        self._lg: QPainter | None = None
        self._layer_dpr = 0.0
        self._veil = self._make_veil()
        self.gprof = []
        ng = 9
        for i in range(ng):
            u = (i / (ng - 1)) * 2 - 1
            self.gprof.append((i / (ng - 1), math.exp(-3 * u * u) * (1 - u ** 4)))

    # ------------------------------------------------------------ вуаль
    @staticmethod
    def _make_veil() -> QImage:
        fx = [_sm5(min(i + 0.5, VS - i - 0.5) / VE) for i in range(VS)]
        fy = [_sm5((j + 0.5) / VE) * _sm5((VS - j - 0.5) / VB) for j in range(VS)]
        data = bytearray()
        for j in range(VS):
            data.extend(int(255 * fx[i] * fy[j] + 0.5) for i in range(VS))
        mask = QImage(bytes(data), VS, VS, VS, QImage.Format_Alpha8).copy()
        img = QImage(VS, VS, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(255, 255, 255, 255))
        q = QPainter(img)
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.drawImage(0, 0, mask)
        q.end()
        return img

    def _draw_veil(self, p: QPainter, x, y, w, h, a) -> None:
        if a <= 0.003:
            return
        S, eh, et, eb = VS, VE, VE, VB
        smw, smh = S - 2 * eh, S - et - eb
        w, h = max(w, 2 * eh + 2), max(h, et + eb + 2)
        mw, mh = w - 2 * eh, h - et - eb
        xs, ws = (x, x + eh, x + eh + mw), (eh, mw, eh)
        ys, hs = (y, y + et, y + et + mh), (et, mh, eb)
        sxs, sws = (0, eh, S - eh), (eh, smw, eh)
        sys_, shs = (0, et, S - eb), (et, smh, eb)
        ga = p.opacity()
        p.setOpacity(ga * a)
        for r in range(3):
            for c in range(3):
                p.drawImage(QRectF(xs[c], ys[r], ws[c], hs[r]), self._veil, QRectF(sxs[c], sys_[r], sws[c], shs[r]))
        p.setOpacity(ga)

    # --------------------------------------------------------- перенос текста
    def _wrap_raw(self, font: TextFont, s: str, max_w: float) -> list[str]:
        words = [w for w in str(s).split() if w]
        toks, i = [], 0
        while i < len(words):
            tk = words[i]
            while tk.lower() in GLUE and i + 1 < len(words):
                i += 1
                tk += " " + words[i]
            toks.append(tk)
            i += 1
        lines, cur = [], ""
        for tk in toks:
            cand = f"{cur} {tk}" if cur else tk
            if cur and font.w(cand) > max_w:
                lines.append(cur)
                cur = tk
            else:
                cur = cand
        if cur:
            lines.append(cur)
        return lines

    def _wrap_bal(self, font, s, max_w) -> list[str]:
        lines = self._wrap_raw(font, s, max_w)
        if len(lines) > 1:
            n0 = len(lines)
            mw = max_w - 24
            while mw >= 420:
                if font.w(lines[-1]) >= 0.32 * font.w(lines[0]):
                    break
                l2 = self._wrap_raw(font, s, mw)
                if len(l2) != n0:
                    break
                lines = l2
                mw -= 24
        return lines

    def _wrap_fit(self, font, s, max_w, max_lines) -> list[str]:
        key = (id(font), max_w, max_lines, s)
        hit = self._wcache.get(key)
        if hit is not None:
            return hit
        lines = self._wrap_bal(font, s, max_w)
        if len(lines) > max_lines:
            tail = " ".join(lines[max_lines - 1:])
            while len(tail) > 1 and font.w(tail + "…") > max_w:
                tail = tail[:-1].rstrip(" ,;:-")
            lines = lines[:max_lines - 1] + [tail + "…"]
        if len(self._wcache) > 300:
            self._wcache.clear()
        self._wcache[key] = lines
        return lines

    def _fit_reply(self, s: str):
        opts = ((30, 40, 2), (26, 36, 3), (23, 32, 4))
        for i, (fs, lh, mx) in enumerate(opts):
            font = self.f_r[fs]
            full = self._wrap_bal(font, s, 640)
            if len(full) <= mx or i == 2:
                return self._wrap_fit(font, s, 640, mx), fs, lh
        return [], 23, 32

    # ----------------------------------------------------------- свет-слой
    def _v_bloom(self, c: QPainter, x0, x1, y, h, col, a) -> None:
        if a <= 0.003 or x1 - x0 < 1:
            return
        gr = QLinearGradient(0, y - h / 2, 0, y + h / 2)
        for pos, v in self.gprof:
            gr.setColorAt(pos, qcol(col, a * v))
        c.fillRect(QRectF(x0, y - h / 2, x1 - x0, h), QBrush(gr))

    @staticmethod
    def _blob(c: QPainter, x, y, rx, ry, col, a) -> None:
        if a <= 0.003:
            return
        c.save()
        c.translate(x, y)
        c.scale(rx, ry)
        gr = QRadialGradient(0, 0, 1)
        gr.setColorAt(0, qcol(col, a))
        gr.setColorAt(0.35, qcol(col, a * 0.5))
        gr.setColorAt(0.7, qcol(col, a * 0.12))
        gr.setColorAt(1, qcol(col, 0))
        c.fillRect(QRectF(-1, -1, 2, 2), QBrush(gr))
        c.restore()

    def _ensure_layer(self, dpr: float) -> QImage:
        if self._layer is None or self._layer_dpr != dpr:
            img = QImage(int(760 * dpr), int(LH_ * dpr), QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            self._layer, self._layer_dpr = img, dpr
        return self._layer

    # --------------------------------------------------------------- ореол
    def _halo_img(self, font: TextFont, line: str, ink_b: int, dpr: float):
        key = (id(font), line, ink_b, dpr)
        hit = self._halo.get(key)
        if hit is not None:
            return hit
        pad = 14
        w = font.w(line)
        asc = font.ascent
        hh = font.fm.height()
        img = QImage(int((w + 2 * pad) * dpr + 1), int((hh + 2 * pad) * dpr + 1), QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.transparent)
        q = QPainter(img)
        q.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addText(pad, pad + asc, font.qf, line)
        hc = mix((5, 6, 10), WHITE, ink_b / 4.0, [0.0] * 3)
        for width, al in ((13.0, 0.10), (7.0, 0.16), (3.0, 0.30)):
            pen = QPen(qcol(hc, al), width)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            q.setPen(pen)
            q.setBrush(Qt.NoBrush)
            q.drawPath(path)
        q.end()
        if len(self._halo) > 160:
            self._halo.clear()
        self._halo[key] = (img, pad, asc)
        return self._halo[key]

    # --------------------------------------------------------------- кадр
    def draw(self, p: QPainter, m: Model) -> QRectF:
        try:
            return self._draw(p, m)
        finally:  # исключение посреди кадра не должно оставить активный QPainter на слое
            lg = self._lg
            if lg is not None and lg.isActive():
                lg.end()

    def _draw(self, p: QPainter, m: Model) -> QRectF:  # noqa: C901
        dt = clamp(m.dt or 1 / 60, 0.001, 0.033)
        t, state, dpr = m.t, m.state, m.dpr or 1.0
        H = m.H
        luma, lv = m.bg_luma, clamp(m.level, 0.0, 1.0)
        snap = (not self.inited) or m.vis < 0.02
        sT = m.success_t
        rem = m.pending_remaining
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        tmp, tmp2 = self.tmp, self.tmp2

        # чернила (гистерезис + пружина)
        if luma > 0.60:
            self.ink_t = 1.0
        elif luma < 0.40:
            self.ink_t = 0.0
        self.sInk.target = self.ink_t
        if snap:
            self.sInk.snap(self.ink_t)
        self.sInk.step(dt)
        ink = clamp(self.sInk.pos, 0.0, 1.0)
        pri, sec, trc = mix(PRI[0], PRI[1], ink), mix(SEC[0], SEC[1], ink), mix(TRC[0], TRC[1], ink)

        # акцент (линейный свет, 220 мс)
        if state != self.last_state:
            if self.last_state and not snap:
                self.f_l[:], self.f_d[:] = self.acc_l, self.acc_d
                self.acc_t = 0.0
            else:
                self.acc_t = 1.0
            self.t_l[:] = ACC_L.get(state, ACC_L["listening"])
            self.t_d[:] = ACC_D.get(state, ACC_D["listening"])
            self.last_state = state
        if self.acc_t < 1:
            self.acc_t = min(1.0, self.acc_t + dt / 0.22)
            e = ease_out_cubic(self.acc_t)
            mix_lin(self.f_l, self.t_l, e, self.acc_l)
            mix_lin(self.f_d, self.t_d, e, self.acc_d)
        else:
            self.acc_l[:], self.acc_d[:] = self.t_l, self.t_d
        acc = mix(self.acc_l, self.acc_d, ink, self.acc)

        # фазы (кросс-фейд 180 мс)
        sa = self.sa
        if snap:
            for s in STATES:
                sa[s] = 1.0 if s == state else 0.0
        for s in STATES:
            sa[s] = clamp(sa[s] + (dt if s == state else -dt) / 0.18, 0.0, 1.0)
        A = lambda s: smooth(0, 1, sa[s])  # noqa: E731

        # осциллограф: история голоса (пакет в индекс 0, 16 мс)
        self.osc_acc += dt
        while self.osc_acc >= 0.016:
            self.osc_acc -= 0.016
            self.osc.pop()
            self.osc.insert(0, lv)
        osc = self.osc

        # искры (onset)
        self.spark_cool -= dt
        if t - self.lv_prev_t > 0.08:
            if state == "listening" and lv - self.lv_prev > 0.3 and self.spark_cool <= 0:
                if len(self.sparks) >= 3:
                    self.sparks.pop(0)
                self.sparks.append({"age": 0.0})
                self.spark_cool = 0.14
            self.lv_prev, self.lv_prev_t = lv, t
        for i in range(len(self.sparks) - 1, -1, -1):
            self.sparks[i]["age"] += dt
            if self.sparks[i]["age"] > 1.2:
                del self.sparks[i]

        # контент
        has_tr = bool(m.show_transcript and m.transcript_text)
        want = None
        if state == "speaking" and m.reply_text:
            lines, fs, lh = self._fit_reply(m.reply_text)
            streaming = m.reply_shown < len(m.reply_text) - 1e-6
            want = {"key": "speak", "lines": lines, "fs": fs, "lh": lh, "shown": m.reply_shown if streaming else 1e4}
        elif state == "pending_send":
            ln = self._wrap_fit(self.f_r[26], m.pending_text, 560, 2)
            want = {"key": "pend", "lines": ln, "fs": 26, "lh": 36, "shown": 1e4}
        elif state == "alarm":
            want = {"key": "alarm", "lines": [m.alarm_label], "fs": 30, "lh": 40, "shown": 1e4}
        if snap and not self.was_hidden:
            self.r_layers = []
        self.was_hidden = snap
        act = None
        for l in self.r_layers:
            if not l["dying"] and want and l["key"] == want["key"]:
                act = l
        if want and act is None:
            act = {"key": want["key"], "age": 1.0 if snap else -0.08, "dying": False, "die_age": 0.0}
            self.r_layers.append(act)
        for l in self.r_layers:
            if l is not act and not l["dying"]:
                l["dying"], l["die_age"] = True, 0.0
        if act is not None:
            act.update(lines=want["lines"], fs=want["fs"], lh=want["lh"], shown=want["shown"])
        for i in range(len(self.r_layers) - 1, -1, -1):
            l = self.r_layers[i]
            if l["dying"]:
                l["die_age"] += dt
                if l["die_age"] > 0.16:
                    del self.r_layers[i]
            else:
                l["age"] += dt
        n_r = len(act["lines"]) if act else 0
        lh_r = act["lh"] if act else 36
        reply_top = RB - n_r * lh_r

        big = state in ("listening", "thinking", "searching")
        small = state == "speaking"
        want_tr = has_tr and (big or small)
        T = self.T
        if want_tr:
            raw = m.transcript_text
            fin = m.transcript_final or state != "listening"
            self.tr_txt = "«" + raw + ("»" if fin else "")
            T["fsT"] = 24.0 if big else 14.0
            T["lh"] = 32.0 if big else 20.0
            T["font"] = self.f_tr_big if big else self.f_tr_small
            T["lines"] = self._wrap_fit(T["font"], self.tr_txt, 600, 3 if big else 1)
            T["yT"] = RB - 0.2 * 32 if big else reply_top - 14 - 5
        if snap or not T["born"]:
            T["fs"].snap(T["fsT"])
            T["y"].snap(T["yT"] or 359)
            T["born"] = True
            if snap:
                T["vis"], T["age"] = 0.0, -0.08
        if not want_tr and T["vis"] <= 0.001:
            T["age"] = -0.08
        T["fs"].target, T["y"].target = T["fsT"], T["yT"] or 359
        T["fs"].step(dt)
        T["y"].step(dt)
        if want_tr:
            if T["age"] < 0:
                T["age"] += dt
            T["vis"] = min(1.0, T["vis"] + (dt / 0.2 if T["age"] >= 0 else 0.0))
        else:
            T["vis"] = max(0.0, T["vis"] - dt / 0.12)
        if T["prev"] != self.tr_txt:
            if not self.tr_txt.startswith(T["prev"][:3]) or state != "listening":
                T["shown"] = 0.0 if state == "listening" else 1e4
            T["prev"] = self.tr_txt
        T["shown"] = min(len(self.tr_txt) + 8, T["shown"] + 70 * dt) if state == "listening" else 1e4

        # цели линии
        hw_t, th_t, gn_t, ba_t, k_hw = 110.0, 2.0, 0.5, 1.0, 180.0
        br = 0.5 + 0.5 * math.sin(TAU * t / 2.6)
        if state == "listening":
            hw_t = (110 + 170 * lv ** 0.8) * (1 + 0.04 * math.sin(TAU * 0.5 * t))
            th_t, gn_t, ba_t = 2 + 2 * lv, 0.45 + 0.9 * lv, 1.0
        elif state == "thinking":
            hw_t, th_t, gn_t, ba_t = 130.0, 1.6 + br, 0.6 - 0.25 * br, 0.4
        elif state == "searching":
            hw_t, th_t, gn_t, ba_t = 280.0, 2.0, 0.45, 0.28
        elif state == "speaking":
            hw_t, th_t, gn_t, ba_t = 260.0, 2.0, 0.6 + 0.5 * m.slow, 0.0
        elif state == "pending_send":
            hw_t = 260 * clamp(rem / max(0.001, m.pending_total), 0.0, 1.0)
            th_t = 2 + 1.5 * (0.5 + 0.5 * math.sin(TAU * 2 * t)) if rem < 1 else 2.0
            gn_t, k_hw, ba_t = 0.55, 500.0, 1.0
        elif state == "alarm":
            hw_t, th_t = 320.0, 2.4
            gn_t = 0.6 + 0.6 * (0.5 + 0.5 * math.sin(TAU * 1.7 * t)) ** 2.2
            ba_t = 0.35 + 0.1 * math.sin(TAU * 0.5 * t)
            k_hw = 500.0
        elif state == "success":
            k_hw = 180 * 1.8
            if sT < 0.08:
                hw_t, th_t, gn_t = 280.0, 6.0, 2.2
            elif sT < 0.30:
                u = ease_in_out_cubic((sT - 0.08) / 0.22)
                hw_t, th_t, gn_t = lerp(280, 22, u), lerp(6, 2, u), lerp(2.2, 0.9, u)
            elif sT < 0.84:
                hw_t, th_t, gn_t = 22.0, 2.0, 0.9
                if sT > 0.64:
                    gn_t *= 1 + 0.4 * math.sin(math.pi * clamp((sT - 0.64) / 0.2, 0.0, 1.0))
                if sT > 0.66:
                    gn_t += 0.6 * math.exp(-(sT - 0.66) * 14)
            else:
                u = ease_in_out_cubic((sT - 0.84) / 0.16)
                hw_t, th_t, gn_t = lerp(22, 0, u), lerp(2, 1, u), 0.9 * (1 - u)
        sHW = self.sHW
        sHW.k = k_hw
        sHW.d = 22 * 1.34 if state == "success" else (44 if k_hw > 400 else 22)
        sHW.target, self.sTH.target, self.sGN.target = hw_t, th_t, gn_t
        if snap:
            sHW.snap(hw_t)
            self.sTH.snap(th_t)
            self.sGN.snap(gn_t)
            self.base_a = ba_t
        sHW.step(dt)
        self.sTH.step(dt)
        self.sGN.step(dt)
        self.base_a += (ba_t - self.base_a) * (1 - math.exp(-dt * 12))
        base_a = self.base_a
        hw, th, gain = max(0.0, sHW.pos), max(0.6, self.sTH.pos), max(0.0, self.sGN.pos)

        # скрим
        tx_pres = 0.0
        for l in self.r_layers:
            tx_pres = max(tx_pres, 1 - l["die_age"] / 0.16 if l["dying"] else clamp((l["age"] + 0.1) / 0.3, 0.0, 1.0))
        tx_pres = max(tx_pres, T["vis"])
        if state == "success":
            tx_pres = smooth(0.3, 0.45, sT) * (1 - smooth(0.84, 1, sT))
        self.presence += (tx_pres - self.presence) * (1 - math.exp(-dt * 9))
        presence = self.presence
        mid = smooth(0.3, 0.45, luma) * (1 - smooth(0.55, 0.7, luma))
        Aa = lerp(0.62, 0.82, ink) * (1 + 0.15 * mid)
        a_max = min(0.88, Aa)
        scr = mix((5, 6, 10), WHITE, ink)
        line_amt = clamp(hw / 40, 0.0, 1.0)
        p.save()
        if ink > 0.02:  # вуаль на светлом фоне (по размерам прошлого кадра)
            vw2 = min(380.0, self.sW2.pos + 50)
            vt = max(-40.0, self.sTop.pos - 80)
            self._draw_veil(p, CX - vw2 - 12, vt, 2 * vw2 + 24, H - vt, 0.985 * smooth(0, 0.6, ink))
        p.setPen(Qt.NoPen)
        if presence > 0.01:  # эллипс над текстом
            p.save()
            p.translate(CX, 330)
            p.scale(360, 180)
            gr = QRadialGradient(0, 0, 1)
            for i in range(6):
                r = i / 5
                gr.setColorAt(r, qcol(scr, 0.0 if i == 5 else a_max * (1 - r) ** lerp(2.2, 1.25, ink) * presence))
            p.fillRect(QRectF(-1, -1, 2, 2), QBrush(gr))
            p.restore()
        hp = max(sa["pending_send"], sa["searching"])  # подсказки под линией
        a3 = a_max * 1.1 * hp
        if a3 > 0.01:
            p.save()
            p.translate(CX, 404)
            p.scale(430, 48)
            gr = QRadialGradient(0, 0, 1)
            for i in range(6):
                r = i / 5
                gr.setColorAt(r, qcol(scr, 0.0 if i == 5 else min(0.95, a3) * (1 - smooth(0.45, 1, r))))
            p.fillRect(QRectF(-1, -1, 2, 2), QBrush(gr))
            p.restore()
        p.save()  # эллипс у линии
        p.translate(CX, YL)
        p.scale(300, 40)
        gr = QRadialGradient(0, 0, 1)
        a2 = a_max * lerp(0.5, 1, ink) * (0.5 + 0.5 * presence) * line_amt
        for i in range(6):
            r = i / 5
            gr.setColorAt(r, qcol(scr, 0.0 if i == 5 else a2 * (1 - smooth(0.25, 1, r))))
        p.fillRect(QRectF(-1, -1, 2, 2), QBrush(gr))
        p.restore()
        p.restore()

        # СВЕТ: рисуем в offscreen-слой
        layer = self._ensure_layer(dpr)
        layer.fill(Qt.transparent)
        lg = self._lg = QPainter(layer)
        lg.setRenderHint(QPainter.Antialiasing, True)
        lg.translate(0, -LY0)
        flash = (1 - smooth(0.08, 0.3, sT)) * 0.6 * (1 - ink) if state == "success" else 0.0
        lcol = mix(acc, WHITE, flash, [0.0] * 3)
        gm = lerp(1, 0.85, ink)
        PLUS = QPainter.CompositionMode_Plus
        lg.setCompositionMode(PLUS)
        x0 = x1 = CX
        if hw > 0.5:
            x0, x1 = CX - hw, CX + hw
            b_a = (0.35 + 0.65 * max(base_a, 1.0 if state == "speaking" else 0.0)) * gain * gm
            self._v_bloom(lg, x0, x1, YL, 34, lcol, 0.14 * b_a)
            self._v_bloom(lg, x0, x1, YL, 14, lcol, 0.28 * b_a)
            self._v_bloom(lg, x0, x1, YL, 6, lcol, 0.55 * b_a)
            core_a = base_a * (1 - A("speaking") * 0.95)
            if core_a > 0.01:
                if ink > 0.02:  # «свет на белом»: мягкая тень под ядром
                    lg.setCompositionMode(QPainter.CompositionMode_SourceOver)
                    draw_glow(lg, x0, YL - th / 2 + 2, x1 - x0, th, 6, acc, 0.25 * ink * core_a)
                    lg.setCompositionMode(PLUS)
                lg.fillRect(QRectF(x0, YL - th / 2, x1 - x0, th), qcol(lcol, min(1.0, core_a)))
                inner = mix(lcol, WHITE, 0.55 * (1 - ink), tmp2)
                lg.fillRect(QRectF(x0, YL - th * 0.25, x1 - x0, th * 0.5), qcol(inner, core_a * 0.9))
            if sa["listening"] > 0.01:  # искры (отрезки градиента, не точки)
                for s in self.sparks:
                    x = s["age"] * 420
                    a = math.exp(-3.2 * s["age"]) * A("listening")
                    if a < 0.01:
                        continue
                    wsz = 45
                    c2 = mix(acc, WHITE, 0.6 * (1 - ink), tmp2)
                    for sg in (-1, 1):
                        cxs = CX + sg * x
                        gr = QLinearGradient(cxs - wsz, 0, cxs + wsz, 0)
                        gr.setColorAt(0, qcol(c2, 0))
                        gr.setColorAt(0.5, qcol(c2, a))
                        gr.setColorAt(1, qcol(c2, 0))
                        lg.fillRect(QRectF(cxs - wsz, YL - th * 0.9 - 1, wsz * 2, th * 1.8 + 2), QBrush(gr))
                        self._blob(lg, cxs, YL, wsz * 1.1, 9, acc, a * 0.45)
            if sa["thinking"] > 0.01:  # медленный перелив
                x = 130 * math.sin(TAU * t / 2.6)
                a = A("thinking")
                self._blob(lg, CX + x, YL, 45, 4, mix(acc, WHITE, 0.4 * (1 - ink), tmp2), 0.55 * a)
                self._blob(lg, CX + x, YL, 80, 14, acc, 0.28 * a)
            if sa["searching"] > 0.01:  # скан слева направо
                a = A("searching")
                cyc = 1.25
                ph = t % cyc
                if ph < 0.95:
                    u = ease_in_out_cubic(ph / 0.95)
                    hx, tail = CX - 280 + 560 * u, 150
                    gr = QLinearGradient(hx - tail, 0, hx, 0)
                    for i in range(7):
                        d = (1 - i / 6) * tail
                        gr.setColorAt(i / 6, qcol(acc, 0.9 * math.exp(-d / 60) * a))
                    lg.fillRect(QRectF(hx - tail, YL - 1.2, tail, 2.4), QBrush(gr))
                    self._blob(lg, hx - 30, YL, 70, 6, acc, 0.25 * a)
                    self._blob(lg, hx, YL, 28, 3.2, mix(acc, WHITE, 0.6 * (1 - ink), tmp2), 0.95 * a)
                    self._blob(lg, hx, YL, 120, 16, acc, 0.38 * a)
            if sa["speaking"] > 0.01:  # осциллограф
                a = A("speaking")
                AMP = 14.0
                pk = 0.0
                for i in range(131):
                    u0 = abs(i - 65) / 65
                    pk = max(pk, osc[min(95, int(u0 * 95))])
                path = QPainterPath()
                coarse = QPainterPath()  # широкие мягкие проходы рисуем по каждой 2-й точке (дешевле)
                for i in range(131):
                    x = -260 + 4 * i
                    u = abs(x) / 260
                    s_ = osc[min(95, int(u * 95))]
                    y = YL - AMP * s_ * math.sin(TAU * (u * 6 - t * 1.4)) * (1 - u ** 2.4)
                    if i:
                        path.lineTo(CX + x, y)
                        if not i & 1:
                            coarse.lineTo(CX + x, y)
                    else:
                        path.moveTo(CX + x, y)
                        coarse.moveTo(CX + x, y)
                lg.setBrush(Qt.NoBrush)
                for wd, al_, pth in ((14.0, (0.14 + 0.14 * ink) * a * gm, coarse),
                                     (2.2 + 1.1 * ink, a, path)):
                    pen = QPen(qcol(acc, al_), wd)
                    pen.setCapStyle(Qt.RoundCap if wd < 5 else Qt.FlatCap)
                    pen.setJoinStyle(Qt.RoundJoin if wd < 5 else Qt.BevelJoin)  # широкий мягкий проход — дешёвый
                    lg.setPen(pen)
                    lg.drawPath(pth)
                if pk > 0.5:
                    pen = QPen(qcol(mix(acc, WHITE, 0.5 * (1 - ink) * smooth(0.5, 1, pk), tmp2),
                                    a * smooth(0.5, 0.9, pk) * 0.8), 1.2)
                    pen.setCapStyle(Qt.RoundCap)
                    pen.setJoinStyle(Qt.RoundJoin)
                    lg.setPen(pen)
                    lg.drawPath(path)
                lg.setPen(Qt.NoPen)
            # маска: края — smoothstep (за пределами линии всё стирается, как destination-in в canvas)
            lg.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            mk = QLinearGradient(x0, 0, x1, 0)
            for pos, v in ((0, 0), (0.06, 0.1), (0.14, 0.4), (0.22, 0.8), (0.28, 1), (0.72, 1), (0.78, 0.8),
                           (0.86, 0.4), (0.94, 0.1), (1, 0)):
                mk.setColorAt(pos, QColor(0, 0, 0, int(v * 255)))
            lg.fillRect(QRectF(0, LY0, 760, LH_), QBrush(mk))
            lg.setCompositionMode(PLUS)
        if sa["searching"] > 0.01:  # вспышка у правого края скана
            ph = t % 1.25
            if ph >= 0.95:
                q = (ph - 0.95) / 0.12
                a = max(0.0, 1 - q) * 0.8 * A("searching")
                self._blob(lg, CX + 280, YL, 34, 9, acc, a)
                self._blob(lg, CX + 280, YL, 12, 3, mix(acc, WHITE, 0.6 * (1 - ink), tmp2), a)
        if sa["alarm"] > 0.01:  # колпачки тревоги
            a = A("alarm")
            pz = (0.5 + 0.5 * math.sin(TAU * 1.7 * t)) ** 2.2
            c_in = mix((255, 90, 60), (214, 58, 28), ink, [0.0] * 3)
            c_edge = mix((255, 176, 32), (214, 120, 0), ink, [0.0] * 3)
            for sg in (-1, 1):
                ln = 90 + 60 * pz
                ex = CX + sg * 320
                gr = QLinearGradient(ex, 0, ex - sg * ln, 0)
                gr.setColorAt(0, qcol(c_edge, min(1.0, (0.35 + 0.65 * pz) * a * (1 + 0.6 * ink))))
                gr.setColorAt(0.5, qcol(c_in, min(1.0, (0.25 + 0.5 * pz) * a * (1 + 0.8 * ink))))
                gr.setColorAt(1, qcol(c_in, 0))
                lg.fillRect(QRectF(min(ex, ex - sg * ln), YL - 2 - ink, ln, 4 + 2 * ink), QBrush(gr))
                self._blob(lg, ex - sg * 30, YL, 70, 14, c_edge, 0.5 * pz * a * gm)
        lg.end()

        # композит слоя
        p.save()
        if ink < 0.999:
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setOpacity(1 - ink)
            p.drawImage(QPointF(0, LY0), layer)
        if ink > 0.001:
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setOpacity(ink)
            p.drawImage(QPointF(0, LY0), layer)
            if hw > 1:  # мягкая тень вниз, чтобы линия не плыла на белом
                sg2 = QLinearGradient(0, YL + th / 2, 0, YL + 24)
                sg2.setColorAt(0, qcol(acc, 0.10 * base_a))
                sg2.setColorAt(1, qcol(acc, 0))
                p.setOpacity(ink * min(1.0, hw / 40))
                p.fillRect(QRectF(CX - hw * 0.8, YL + th / 2, hw * 1.6, 24), QBrush(sg2))
        p.restore()

        # текст
        ink_b = int(round(ink * 4))
        top_edge = YL - 30.0
        max_lw = 0.0

        def draw_block(lines, fs_t, fs_cur, lh, last_base, shown, font, color, alpha, shift, l_alpha, ghost):
            nonlocal top_edge, max_lw
            if alpha <= 0.004 or not lines:
                return
            s = fs_cur / fs_t
            n = len(lines)
            first = last_base - (n - 1) * lh
            p.save()
            p.translate(CX, last_base + shift)
            p.scale(s, s)
            p.translate(-CX, -last_base)
            op = p.opacity()
            hal = lerp(0.55, 0.85, ink)
            left = shown
            for i, ln in enumerate(lines):  # ореол (кэш) — только для уже проявленных строк
                if left <= 0:
                    break
                frac = clamp(left / max(1, len(ln)), 0.0, 1.0)
                left -= len(ln)
                la = l_alpha[i] * alpha * frac * min(1.0, hal * 1.4)
                if la > 0.004:
                    img, pad, asc = self._halo_img(font, ln, ink_b, dpr)
                    p.setOpacity(op * la)
                    p.drawImage(QPointF(CX - font.w(ln) / 2 - pad, first + i * lh - asc - pad), img)
            p.setOpacity(op)
            col = qcol(color)
            if ghost > 0.01:
                reveal_lines(p, font, lines, CX + 1, first, lh, shown, col, alpha * 0.35 * ghost, 6, 2.5, "center", l_alpha)
            reveal_lines(p, font, lines, CX, first, lh, shown, col, alpha, 6, 2.5, "center", l_alpha)
            p.restore()
            for ln in lines:
                max_lw = max(max_lw, font.w(ln) * s)
            top_edge = min(top_edge, last_base + shift - (n - 1) * lh * s - lh * 0.8 * s)

        la4 = [1.0, 1.0, 1.0, 1.0]
        for l in self.r_layers:
            font = self.f_r[l["fs"]]
            last_base = RB - 0.2 * l["lh"]
            if l["dying"]:
                q = clamp(l["die_age"] / 0.12, 0.0, 1.0)
                draw_block(l["lines"], l["fs"], l["fs"], l["lh"], last_base, 1e4, font, pri, 1 - q,
                           -6 * ease_out_cubic(q), la4, 0.0)
            else:
                lal = [ease_out_cubic((l["age"] - 0.045 * i) / 0.26) for i in range(4)]
                e0 = lal[0]
                draw_block(l["lines"], l["fs"], l["fs"], l["lh"], last_base, l["shown"], font, pri, 1.0,
                           8 * (1 - e0), lal, 1 - e0)
        if T["vis"] > 0.004 and T["lines"]:  # transcript
            big_w = smooth(14, 24, T["fs"].pos)
            col = mix(trc, pri, big_w * 0.92, [0.0] * 3)
            draw_block(T["lines"], T["fsT"], max(8.0, T["fs"].pos), T["lh"], T["y"].pos, T["shown"], T["font"],
                       col, ease_out_cubic(T["vis"]) * 0.95, 0.0, la4, 0.0)
        # pending: заголовок + подсказка
        if sa["pending_send"] > 0.01:
            a = A("pending_send")
            p.save()
            p.setOpacity(a)
            s1, s2 = "Сообщение: ", str(m.pending_to).upper()
            w1, w2 = self.f_p1.w(s1), self.f_p2.w(s2)
            y = reply_top - 14 - 5
            x = CX - (w1 + w2) / 2
            p.setFont(self.f_p1.qf)
            p.setPen(qcol(sec))
            p.drawText(QPointF(x, y), s1)
            p.setFont(self.f_p2.qf)
            p.drawText(QPointF(x + w1, y), s2)
            num = str(max(0, int(math.ceil(rem - 1e-6))))
            cell = 8.7
            wn, wc, wsep = len(num) * cell, self.f_n.w(" с"), self.f_h.w(" · ")
            pa_, pb_, pc_ = "Два ", "Alt", " — отправить, удержать и сказать «отмена»"
            w_a, w_b, w_c = self.f_h.w(pa_), self.f_hb.w(pb_), self.f_h.w(pc_)
            tot = wn + wc + wsep + w_a + w_b + w_c
            hx, hy = CX - tot / 2, 412.0
            p.setFont(self.f_n.qf)
            p.setPen(qcol(pri))
            for i, chd in enumerate(num):
                p.drawText(QPointF(hx + (i + 0.5) * cell - self.f_n.w(chd) / 2, hy), chd)
            hx += wn
            p.setPen(qcol(sec))
            p.drawText(QPointF(hx, hy), " с")
            hx += wc
            p.setFont(self.f_h.qf)
            p.drawText(QPointF(hx, hy), " · ")
            hx += wsep
            p.drawText(QPointF(hx, hy), pa_)
            hx += w_a
            p.setFont(self.f_hb.qf)
            p.setPen(qcol(pri))
            p.drawText(QPointF(hx, hy), pb_)
            hx += w_b
            p.setFont(self.f_h.qf)
            p.setPen(qcol(sec))
            p.drawText(QPointF(hx, hy), pc_)
            p.restore()
            max_lw = max(max_lw, tot)
        if sa["searching"] > 0.01:  # подпись
            p.save()
            p.setOpacity(A("searching"))
            p.setFont(self.f_lab.qf)
            p.setPen(qcol(sec))
            p.drawText(QPointF(CX - self.f_lab.w("Ищу в сети") / 2, 412), "Ищу в сети")
            p.restore()
        if sa["success"] > 0.01:  # кольцо, галочка, подпись
            fin = 1 - smooth(0.84, 0.96, sT)
            RY = 306.0
            u = clamp((sT - 0.24) / 0.16, 0.0, 1.0)
            if u > 0 and fin > 0.01:
                sc = 0.6 + 0.4 * spring_ease(u, 0.5, 14)
                sweep = ease_out_cubic(u) * 360
                p.save()
                p.setOpacity(fin)
                p.translate(CX, RY)
                p.scale(sc, sc)
                hg = 0.6 * math.exp(-(sT - 0.66) * 14) if sT > 0.66 else 0.0
                p.setBrush(Qt.NoBrush)
                rect = QRectF(-22, -22, 44, 44)
                for wd, al_ in ((9.0, 0.10 * (1 - ink * 0.6) + hg * 0.2), (5.0, 0.22 * (1 - ink * 0.6) + hg * 0.3)):
                    pen = QPen(qcol(acc, al_), wd)
                    pen.setCapStyle(Qt.RoundCap)
                    p.setPen(pen)
                    p.drawArc(rect, 90 * 16, int(-max(0.4, sweep) * 16))
                pen = QPen(qcol(acc, 1), 2.5)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.drawArc(rect, 90 * 16, int(-max(0.4, sweep) * 16))
                cp = ease_out_cubic((sT - 0.38) / 0.28)
                if cp > 0:
                    draw_icon(p, "check", -18, -18, 36, acc, 3, cp)
                p.restore()
                top_edge = min(top_edge, RY - 26)
            le = ease_out_cubic((sT - 0.42) / 0.22)
            if le > 0.005 and fin > 0.01:
                lab = m.success_label or ""
                f26 = self.f_r[26]
                p.save()
                p.setOpacity(le * fin)
                p.translate(0, 8 * (1 - le))
                img, pad, asc = self._halo_img(f26, lab, ink_b, dpr)
                p.setOpacity(le * fin * 0.8)
                p.drawImage(QPointF(CX - f26.w(lab) / 2 - pad, 358 - asc - pad), img)
                p.setOpacity(le * fin)
                p.setFont(f26.qf)
                p.setPen(qcol(pri))
                p.drawText(QPointF(CX - f26.w(lab) / 2, 358), lab)
                if m.success_sub:
                    p.setFont(self.f_sub.qf)
                    p.setPen(qcol(sec))
                    p.drawText(QPointF(CX - self.f_sub.w(m.success_sub) / 2, 379), m.success_sub)
                p.restore()
                max_lw = max(max_lw, f26.w(lab))

        # bounds (плотные вокруг текста + линии)
        has_hint = sa["pending_send"] > 0.01 or sa["searching"] > 0.01
        self.sW2.target = max(hw + 10, max_lw / 2 + 14, 40)
        self.sTop.target = min(YL - 22, top_edge - 6)
        self.sBot.target = 420.0 if has_hint else YL + 12
        if snap:
            self.sW2.snap(self.sW2.target)
            self.sTop.snap(self.sTop.target)
            self.sBot.snap(self.sBot.target)
        self.sW2.step(dt)
        self.sTop.step(dt)
        self.sBot.step(dt)
        self.inited = True
        w2 = min(380.0, max(30.0, self.sW2.pos))
        top = max(0.0, self.sTop.pos)
        bot = min(float(H), self.sBot.pos)
        return QRectF(CX - w2, top, 2 * w2, bot - top)
