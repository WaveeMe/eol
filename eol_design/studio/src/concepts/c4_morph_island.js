/* C4 «Morph Island» — одна абсолютно чёрная форма, которая пружинит между состояниями.
   Суперэллипс (w/h/r/N на независимых пружинах), индикатор из 7 столбиков морфирует в точки/радар/кольцо/колокол,
   кромка 1px + комета/волны по периметру, цветная аура снаружи. Тело непрозрачно: контраст не зависит от фона. */
EolStudio.register({
  id: 'c4', title: 'Morph Island',
  tagline: 'Одна чёрная форма: пружинный суперэллипс, индикатор-морф, свет только по кромке',
  qt: 'QPainterPath из 4×15 точек суперэллипса (lineTo), перестраивается каждый кадр. Тень/аура — 9-slice glow-пиксмапы (QImage ARGB32_Premultiplied, гаусс σ 4/20/56), тонируются CompositionMode_SourceIn и кэшируются по акценту; НЕ QGraphicsDropShadowEffect. Комета по кромке — полилиния периметра + QPen(RoundCap), 24 сегмента, CompositionMode_Plus. Столбики — drawRoundedRect, галочка — обрезка пути по длине. Текст — drawText с setClipPath(тела); готовый блок строк кэшируется в QPixmap на смену lines, последние ~6 глифов проявления рисуются поверх живой альфой. Letter-spacing −0.2 через QFont.setLetterSpacing; цифры таймера — по ячейкам либо setFeature("tnum").',
  cost: 'Canvas2D, GL не нужен. ≈0.4 мс CPU/кадр в QPainter raster; 60 Гц только пока идёт морф/анимация, в покое (listening без звука) 30 Гц. Dirty-rect = bounds + 80px под ауру.',
  size: { w: 440, h: 126 },
  create(env) {
    const L = env.lib, FONT = L.FONT, text = L.text, icons = L.icons;
    const { clamp, lerp, smooth, easeOutCubic, easeInOutCubic, Spring, rgba } = L;
    const TAU = Math.PI * 2, OFF = 4000;

    /* ---------- палитра ---------- */
    const ACC = {
      listening: [45, 212, 191], thinking: [167, 139, 250], searching: [56, 189, 248], speaking: [255, 154, 98],
      success: [52, 211, 153], pending_send: [42, 171, 238], alarm: [255, 90, 60]
    };
    const STATES = ['listening', 'thinking', 'searching', 'speaking', 'success', 'pending_send', 'alarm'];
    const C_TEXT = '#F5F5F7', C_SEC = '#A1A1A8', C_TR = '#8E8E96', BODY = '#050507';
    const lin = v => { v /= 255; return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
    const unlin = v => 255 * (v <= .0031308 ? v * 12.92 : 1.055 * Math.pow(v, 1 / 2.4) - .055);
    const mixLin = (a, b, t, o) => { for (let i = 0; i < 3; i++) o[i] = unlin(lerp(lin(a[i]), lin(b[i]), t)); return o; };

    /* ---------- шрифты ---------- */
    const F_REPLY = '500 18px ' + FONT.ui, F_TR = '400 13px ' + FONT.ui, F_LST = '500 13.5px ' + FONT.ui,
      F_LAB = '500 13px ' + FONT.ui, F_SUC = '600 15px ' + FONT.ui, F_MSG = '500 16px ' + FONT.ui,
      F_HINT = '400 12.5px ' + FONT.ui, F_HINTB = '600 12.5px ' + FONT.ui, F_NUM = '600 15px ' + FONT.ui;

    /* ---------- пружины ---------- */
    const sp = (k, d, v) => new Spring(v, k, d);
    const sW = sp(260, 24, 148), sH = sp(320, 28, 44), sR = sp(420, 36, 22), sN = sp(200, 26, 2.7);
    const sIX = sp(300, 30, 0), sIY = sp(300, 30, -22);
    const bars = [];
    for (let i = 0; i < 7; i++) bars.push({ x: sp(260, 26, 0), w: sp(260, 26, 3), h: sp(260, 26, 3), a: sp(260, 26, 0) });
    const hist = [0, 0, 0, 0, 0, 0, 0]; let histAcc = 0;
    const sAura = sp(200, 26, 1);
    const sa = {}; STATES.forEach(s => sa[s] = 0);
    const D = {                                   // снапшоты данных контента (чтобы уходящий блок дорисовался)
      lst: { text: '', tw: 0, final: false }, spk: { lines: [], lw: [], mw: 0, nVis: 1, src: '', tr: '', hasTr: false }, suc: { label: '', sub: '', lw: 0, sw: 0 },
      pen: { to: '', lines: [], num: 0, src: null }, alm: { label: '', lw: 0 }, sea: { lw: 0 }
    };
    let inited = false, lastState = '', lstW = 148, lstWT = -9, lstShown = 0, lstPrev = '';
    const accFrom = [45, 212, 191], accTo = [45, 212, 191], acc = [45, 212, 191]; let accT = 1;
    let onset = 0, lastLv = 0, slowL = 0;
    const PT = 15, NP = PT * 4 + 2;
    const px = new Float32Array(NP), py = new Float32Array(NP), cum = new Float32Array(NP); let np = 0, perim = 1;
    const hc = [0, 0, 0], lc = [0, 0, 0];

    /* ---------- геометрия: суперэллипс-«сквиркл» ---------- */
    function buildPoly(cx, bottom, w, h, r, N) {
      r = Math.max(1, Math.min(r, w / 2, h / 2));
      const x0 = cx - w / 2, x1 = cx + w / 2, y1 = bottom, y0 = bottom - h, e = 2 / N;
      np = 0; px[np] = cx; py[np++] = y1;
      const corner = (ccx, ccy, sx, sy, rev) => {
        for (let i = 0; i < PT; i++) {
          const th = (rev ? (PT - 1 - i) : i) / (PT - 1) * Math.PI / 2;
          px[np] = ccx + sx * r * Math.pow(Math.cos(th), e); py[np++] = ccy + sy * r * Math.pow(Math.sin(th), e);
        }
      };
      corner(x0 + r, y1 - r, -1, 1, true);   // BL: низ -> лево
      corner(x0 + r, y0 + r, -1, -1, false); // TL: лево -> верх
      corner(x1 - r, y0 + r, 1, -1, true);   // TR: верх -> право
      corner(x1 - r, y1 - r, 1, 1, false);   // BR: право -> низ
      px[np] = cx; py[np++] = y1;
      cum[0] = 0; for (let i = 1; i < np; i++) cum[i] = cum[i - 1] + Math.hypot(px[i] - px[i - 1], py[i] - py[i - 1]);
      perim = cum[np - 1];
      const p = new Path2D(); p.moveTo(px[0], py[0]); for (let i = 1; i < np - 1; i++) p.lineTo(px[i], py[i]); p.closePath();
      return p;
    }
    function segAt(s) { let i = 0; while (i < np - 2 && cum[i + 1] < s) i++; return i; }
    function rangePath(g, a, b) {            // 0<=a<b<=perim
      let i = segAt(a); const f = (a - cum[i]) / Math.max(1e-6, cum[i + 1] - cum[i]);
      g.moveTo(px[i] + (px[i + 1] - px[i]) * f, py[i] + (py[i + 1] - py[i]) * f);
      i++; while (i < np - 1 && cum[i] < b) { g.lineTo(px[i], py[i]); i++; }
      const j = i - 1, ff = (b - cum[j]) / Math.max(1e-6, cum[j + 1] - cum[j]);
      g.lineTo(px[j] + (px[j + 1] - px[j]) * ff, py[j] + (py[j + 1] - py[j]) * ff);
    }
    function strokeSeg(g, a, b) {            // с учётом обёртки через начало периметра
      if (b - a < 1e-3) return;
      if (b <= 0) { a += perim; b += perim; }
      g.beginPath();
      if (a >= 0 && b <= perim) rangePath(g, a, b);
      else if (a < 0) { rangePath(g, 0, Math.max(b, 1e-3)); rangePath(g, perim + a, perim); }
      else { rangePath(g, a, perim); rangePath(g, 0, b - perim); }
      g.stroke();
    }
    function glow(g, path, color, blur, alpha, dpr) {
      if (alpha <= .004) return;
      g.save(); g.shadowColor = rgba(color, alpha); g.shadowBlur = blur * dpr; g.shadowOffsetX = OFF * dpr; g.shadowOffsetY = 0;
      g.translate(-OFF, 0); g.fillStyle = '#000'; g.fill(path); g.restore();
    }
    const ev = (x) => easeOutCubic(clamp(x, 0, 1));
    function setBar(i, x, w, h, a) { const b = bars[i]; b.x.target = x; b.w.target = w; b.h.target = h; b.a.target = a; }

    return {
      draw(g, m) {
        const dt = clamp(m.dt || 1 / 60, .001, .033), t = m.t, state = m.state, dpr = m.dpr || 1;
        const cx = m.W / 2, bottom = m.H - 24;
        const luma = m.bg ? m.bg.luma : .1, kW = smooth(.35, .75, luma);
        const snap = !inited || m.vis < .02;
        const lv = clamp(m.level || 0, 0, 1);
        const sT = m.success ? m.success.t : 0;

        /* ---------- смена состояния / акцент ---------- */
        if (state !== lastState) {
          if (lastState && !snap) { accFrom[0] = acc[0]; accFrom[1] = acc[1]; accFrom[2] = acc[2]; accT = 0; } else accT = 1;
          const a = ACC[state] || ACC.listening; accTo[0] = a[0]; accTo[1] = a[1]; accTo[2] = a[2];
          lastState = state;
        }
        if (accT < 1) { accT = Math.min(1, accT + dt / .24); mixLin(accFrom, accTo, easeOutCubic(accT), acc); } else { acc[0] = accTo[0]; acc[1] = accTo[1]; acc[2] = accTo[2]; }

        /* ---------- история уровня, onset ---------- */
        histAcc += dt; while (histAcc >= .045) { histAcc -= .045; for (let i = 0; i < 6; i++) hist[i] = hist[i + 1]; hist[6] = lv; }
        if (lv - lastLv > .04 && lv > .3) onset = 1; onset = Math.max(0, onset - dt / .16); lastLv = lv;
        slowL += (lv - slowL) * (1 - Math.exp(-dt / .12));

        /* ---------- данные контента (по текущему состоянию) ---------- */
        g.letterSpacing = '0px';
        if (state === 'listening') {
          const tx = (m.showTranscript && m.transcript && m.transcript.text) ? m.transcript.text : '';
          D.lst.text = tx; D.lst.tw = tx ? text.measure(g, tx, F_LST) : 0; D.lst.final = !!(m.transcript && m.transcript.final);
        } else if (state === 'searching') D.sea.lw = text.measure(g, 'Ищу в сети', F_LAB);
        else if (state === 'success') {
          D.suc.label = m.success.label || ''; D.suc.sub = m.success.sub || '';
          D.suc.lw = text.measure(g, D.suc.label, F_SUC); D.suc.sw = D.suc.sub ? text.measure(g, D.suc.sub, F_LAB) : 0;
        } else if (state === 'alarm') { D.alm.label = m.alarm.label; D.alm.lw = text.measure(g, D.alm.label, F_SUC); }
        else if (state === 'pending_send') {
          D.pen.to = m.pending.to; D.pen.num = Math.max(0, Math.ceil(m.pending.remaining - 1e-6));
          if (D.pen.src !== m.pending.text) { D.pen.src = m.pending.text; D.pen.lines = text.wrap(g, m.pending.text, F_MSG, 346, 2); }
        } else if (state === 'speaking') {
          g.letterSpacing = '-0.2px';
          const rt = m.reply.text || '';
          if (rt) {
            if (D.spk.src !== rt) { // баланс строк / анти-«вдова», кэш по тексту
              D.spk.src = rt; let ls = text.wrap(g, rt, F_REPLY, 508, 4); const n0 = ls.length;
              if (n0 > 1) for (let w2 = 492; w2 > 508 * .55; w2 -= 12) { const t2 = text.wrap(g, rt, F_REPLY, w2, 4); if (t2.length !== n0 || t2[n0 - 1].slice(-1) === '…') break; ls = t2; }
              D.spk.lines = ls; D.spk.lw = ls.map(l => text.measure(g, l, F_REPLY));
            }
            // сколько строк уже проявлено: тело растёт вместе с текстом
            const sh = m.reply.shown, st0 = m.reply.streaming === false ? 1e9 : sh;
            let acc2 = 0, nv = 0, mw = 0;
            for (let i = 0; i < D.spk.lines.length; i++) { if (acc2 <= st0 + 2 || i === 0) { nv = i + 1; mw = Math.max(mw, D.spk.lw[i]); } acc2 += D.spk.lines[i].length + 1; }
            D.spk.nVis = nv; D.spk.mw = mw;
          }
          g.letterSpacing = '0px';
          const tr = (m.showTranscript && m.transcript && m.transcript.text) ? m.transcript.text : '';
          D.spk.hasTr = !!tr; if (tr) { const ln = text.wrap(g, '«' + tr + '»', F_TR, Math.max(260, D.spk.mw), 1); D.spk.tr = ln[0] || ''; }
        }

        /* ---------- цели геометрии ---------- */
        let tw = 148, th = 44, tr_ = 22, tN = 2.7, kmul = 1;
        if (state === 'listening') {
          if (D.lst.text) {
            const raw = clamp(Math.ceil(D.lst.tw + 92), 148, 520);
            if (Math.abs(raw - lstW) > 6 && m.t - lstWT > .09) { lstW = raw; lstWT = m.t; }
            tw = lstW;
          } else { lstW = 148; tw = 148; }
        } else if (state === 'thinking') { tw = 108; th = 36; tr_ = 18; tN = 2.6; }
        else if (state === 'searching') { tw = 300; th = 40; tr_ = 20; }
        else if (state === 'speaking') {
          const n = Math.max(1, D.spk.nVis || D.spk.lines.length);
          tw = clamp(Math.ceil(D.spk.mw + 98), 320, 606); th = 36 + Math.max(n * 26, 28) + (D.spk.hasTr ? 26 : 0);
          tr_ = Math.min(th / 2, 28); tN = 3.4;
        } else if (state === 'success') {
          tw = clamp(Math.ceil(D.suc.lw + (D.suc.sw ? D.suc.sw + 10 : 0) + 86), 176, 360); kmul = 1.4;
          if (sT >= .82) { tw = 56; th = 36; tr_ = 18; kmul = 1.6; }
        } else if (state === 'pending_send') { tw = 440; th = D.pen.lines.length > 1 ? 126 : 104; tr_ = 28; tN = 3.4; }
        else if (state === 'alarm') { tw = 212; tN = 2.6; kmul = 1.5; }
        tw += tw & 1; // чётная ширина — чёткие кромки в покое
        sW.target = tw; sH.target = th; sR.target = tr_; sN.target = tN;
        const sq = Math.sqrt(kmul);
        sW.k = 260 * kmul; sH.k = 320 * kmul; sR.k = 420 * kmul; sN.k = 200 * kmul;
        sW.d = 24 * sq; sH.d = 28 * sq; sR.d = 36 * sq; sN.d = 26 * sq;

        /* ---------- цели индикатора ---------- */
        let ixT = 0, iyT = -th / 2;
        const hasLst = state === 'listening' && !!D.lst.text;
        if (state === 'listening') ixT = hasLst ? -tw / 2 + 18 + 22.5 : 0;
        else if (state === 'searching') ixT = -(14 + 10 + D.sea.lw) / 2 + 7;
        else if (state === 'speaking') { ixT = -tw / 2 + 36; iyT = -(th - (18 + (D.spk.hasTr ? 26 : 0) + 13)); }
        else if (state === 'success') ixT = -tw / 2 + 33;
        else if (state === 'pending_send') { ixT = -tw / 2 + 40; iyT = -(th - 36); }
        else if (state === 'alarm') ixT = -(18 + 10 + D.alm.lw) / 2 + 9;
        sIX.target = ixT; sIY.target = iyT;

        for (let i = 0; i < 7; i++) setBar(i, 0, 3, 3, 0);
        if (state === 'listening') {
          for (let i = 0; i < 7; i++) setBar(i, (i - 3) * 7, 3, 3 + 17 * Math.pow(hist[i], .7), .95);
        } else if (state === 'thinking') {
          for (let i = 2; i <= 4; i++) setBar(i, (i - 3) * 10, 6, 6, 1);
        } else if (state === 'searching') setBar(3, 0, 4, 4, 1);
        else if (state === 'speaking') {
          const ph = [0, 1.3, 2.6], fr = [1.3, 1.7, 2.1], mu = [.8, 1, .65];
          for (let j = 0; j < 3; j++) {
            const li = clamp(lv * mu[j] + .12 * Math.sin(TAU * fr[j] * t + ph[j]) * (.4 + lv), 0, 1);
            setBar(2 + j, (j - 1) * 7, 4, 4 + 20 * Math.pow(li, .65), 1);
          }
        } else if (state === 'success') setBar(3, 0, 6, 6, sT < .22 ? 1 : 0);

        /* ---------- шаг пружин ---------- */
        if (snap) {
          sW.snap(tw); sH.snap(th); sR.snap(tr_); sN.snap(tN); sIX.snap(ixT); sIY.snap(iyT); sAura.snap(1);
          bars.forEach(b => { b.x.snap(b.x.target); b.w.snap(b.w.target); b.h.snap(b.h.target); b.a.snap(b.a.target); });
          STATES.forEach(s => sa[s] = s === state ? 1 : 0); inited = true;
        }
        sW.step(dt); sH.step(dt); sR.step(dt); sN.step(dt); sIX.step(dt); sIY.step(dt);
        for (let i = 0; i < 7; i++) { const b = bars[i]; b.x.step(dt); b.w.step(dt); b.h.step(dt); b.a.step(dt); }
        for (const s of STATES) {
          if (s === state && m.stateT > .07) sa[s] = Math.min(1, sa[s] + dt / .15);
          else sa[s] = Math.max(0, sa[s] - dt / .09);
        }
        const A = s => easeOutCubic(sa[s]);

        /* ---------- итоговая геометрия + «сохранение объёма» ---------- */
        let w = sW.pos, h = sH.pos;
        const dw = (w - tw) / tw; if (Math.abs(dw) < .12) h *= 1 - .12 * dw;
        const wSea = A('searching'), wThk = A('thinking'), wLst = A('listening'), wAl = A('alarm');
        w *= 1 + .02 * Math.sin(TAU * .42 * t) * wSea;
        w = Math.max(8, w); h = Math.max(8, h);
        const r = Math.min(sR.pos, w / 2, h / 2);
        let sc = 1 + wLst * (.018 * Math.sin(TAU * .7 * t) + .05 * lv) - wThk * .035 * (.5 + .5 * Math.sin(TAU * 1.1 * t));
        if (state === 'success' && sT > .52 && sT < .72) { const u = (sT - .52) / .2; sc += .02 * Math.sin(Math.PI * u); }
        let shake = 0, rot = 0; const tc = t % 1.8;
        if (wAl > 0 && tc < .9) { const env = smooth(0, .1, tc) * (1 - smooth(.7, .9, tc)) * wAl; shake = 1.6 * Math.sin(TAU * 24 * tc) * env; rot = .7 * Math.PI / 180 * Math.sin(TAU * 24 * tc + 1) * env; }

        const path = buildPoly(cx, bottom, w, h, r, sN.pos);
        const x0 = cx - w / 2, y0 = bottom - h;

        /* ---------- аура-множитель ---------- */
        let auraF = 1;
        if (state === 'listening') auraF = 1 + .15 * onset + .3 * lv;
        else if (state === 'thinking') auraF = .9 + .25 * (.5 + .5 * Math.sin(TAU * 1.1 * t));
        else if (state === 'searching') auraF = 1.1;
        else if (state === 'speaking') auraF = .8 + .6 * slowL;
        else if (state === 'success') {
          const u = (sT - .2) / .5; auraF = 1 + .9 * (u > 0 && u < 1 ? (u < .44 ? Math.sin(u / .44 * Math.PI / 2) : Math.pow(1 - (u - .44) / .56, 2)) : 0);
          if (sT > .82) auraF *= 1 - smooth(.82, 1, sT);
        } else if (state === 'pending_send') auraF = .9;
        else if (state === 'alarm') auraF = (.18 + .24 * (.5 + .5 * Math.sin(TAU * 1.8 * t))) / .22;
        sAura.target = auraF; sAura.step(dt);
        const auraMul = lerp(1.3, .55, kW) * Math.max(0, sAura.pos);

        /* ---------- слои: тень, аура ---------- */
        const gb = { x: x0, y: y0, w, h, r };
        g.save();
        g.globalAlpha = 1 - kW; L.shadow(g, gb, { y: 12, blur: 32, alpha: .62 });
        g.globalAlpha = kW; L.shadow(g, gb, { y: 14, blur: 40, alpha: .5 });
        g.globalAlpha = 1;
        glow(g, path, acc, 28, .22 * auraMul, dpr);
        glow(g, path, acc, 64, .10 * auraMul, dpr);
        g.restore();

        /* ---------- тело ---------- */
        g.save();
        g.translate(cx + shake, bottom); if (rot) g.rotate(rot); g.scale(sc, sc); g.translate(-cx, -bottom);
        g.fillStyle = BODY; g.fill(path);

        // кромка 1px (inset 0.5): штрих 2px под клипом тела
        const pulse = .5 + .5 * Math.sin(TAU * 1.1 * t);
        const rimT = lerp(.14, .10, kW) + (luma < .06 ? .02 : 0) + wThk * .08 * pulse, rimB = lerp(.07, .06, kW) + wThk * .04 * pulse;
        g.save(); g.clip(path);
        const rg = g.createLinearGradient(0, y0, 0, bottom); rg.addColorStop(0, 'rgba(255,255,255,' + rimT.toFixed(3) + ')'); rg.addColorStop(1, 'rgba(255,255,255,' + rimB.toFixed(3) + ')');
        g.strokeStyle = rg; g.lineWidth = 2; g.stroke(path);
        g.restore();

        /* ---------- свет по кромке: комета (searching) ---------- */
        const lightOp = luma > .55 ? 'source-over' : 'lighter';
        if (luma > .55) { lc[0] = acc[0] * .8; lc[1] = acc[1] * .8; lc[2] = acc[2] * .8; } else { lc[0] = acc[0]; lc[1] = acc[1]; lc[2] = acc[2]; }
        if (wSea > .01) {
          const head = ((t * .42) % 1) * perim, len = perim * .26, NS = 24;
          g.save(); g.globalCompositeOperation = lightOp; g.lineCap = 'butt';
          L.mix(lc, [255, 255, 255], luma > .55 ? 0 : .35, hc);
          for (let pass = 0; pass < 2; pass++) {
            g.lineWidth = pass ? 3.6 : 1.6;
            for (let j = 0; j < NS; j++) {
              const s0 = j / NS, s1 = (j + 1) / NS, sm = (s0 + s1) / 2;      // sm: 0 хвост .. 1 голова
              g.strokeStyle = rgba(j > NS - 5 ? hc : lc, Math.pow(sm, 2) * wSea * (pass ? .2 : 1));
              strokeSeg(g, head - len * (1 - s0), head - len * (1 - s1));
            }
          }
          g.restore();
        }
        // волны успеха: из центра низа в обе стороны, сходятся вверху
        if (state === 'success') {
          const u = clamp((sT - .20) / .42, 0, 1);
          if (u > 0 && u < 1) {
            const hd = perim / 2 * easeInOutCubic(u), wl = perim * .18, env = smooth(0, .12, u) * (1 - smooth(.78, 1, u));
            g.save(); g.globalCompositeOperation = lightOp; g.lineCap = 'butt'; g.lineWidth = 2.4;
            for (let side = 0; side < 2; side++) for (let j = 0; j < 16; j++) {
              const f0 = j / 16, f1 = (j + 1) / 16, fm = (f0 + f1) / 2, a = .9 * Math.pow(fm, 1.6) * env;
              const a0 = Math.max(hd - wl * (1 - f0), 0), a1 = Math.max(hd - wl * (1 - f1), 0); if (a1 - a0 < .01) continue;
              g.strokeStyle = rgba(lc, a);
              if (side) strokeSeg(g, perim - a1, perim - a0); else strokeSeg(g, a0, a1);
            }
            g.restore();
          }
        }

        /* ---------- контент (клип по телу) ---------- */
        g.save(); g.clip(path);
        const ix = cx + sIX.pos, iy = bottom + sIY.pos;
        g.textBaseline = 'alphabetic'; g.textAlign = 'left';

        // индикатор-столбики (общие, переезжающие)
        for (let i = 0; i < 7; i++) {
          const b = bars[i], a = clamp(b.a.pos, 0, 1); if (a < .01) continue;
          let bw = Math.max(0, b.w.pos), bh = Math.max(.5, b.h.pos);
          if (wThk > .01 && i >= 2 && i <= 4) { const s = 1 + .35 * Math.sin(TAU * 1.1 * t - (i - 2) * .7) * wThk; bw *= s; bh *= s; }
          g.fillStyle = rgba(acc, a * .95);
          g.beginPath(); g.roundRect(ix + b.x.pos - bw / 2, iy - bh / 2, bw, bh, Math.min(bw, bh) / 2); g.fill();
        }

        // listening: текст
        if (sa.listening > .01 && D.lst.text) {
          const al = A('listening'), rl = x0 + 77, rr = x0 + w - 15;
          if (D.lst.text !== lstPrev) { if (!D.lst.text.startsWith(lstPrev.slice(0, 3))) lstShown = 0; lstPrev = D.lst.text; }
          lstShown = Math.min(D.lst.text.length + 8, lstShown + 70 * dt);
          const over = D.lst.tw > 428, tx = over ? rr - D.lst.tw : rl;
          text.revealLines(g, [D.lst.text], tx, bottom - h / 2 + 4.8, 20, lstShown, { font: F_LST, color: D.lst.final ? C_TEXT : '#D9D9DE', alpha: al, fade: 5, dy: 2 });
          if (over) {
            const fg = g.createLinearGradient(rl, 0, rl + 16, 0); fg.addColorStop(0, BODY); fg.addColorStop(1, 'rgba(5,5,7,0)');
            g.fillStyle = fg; g.fillRect(rl - 2, bottom - h, 18, h);
          }
        }
        // searching
        if (sa.searching > .01) {
          const al = A('searching');
          g.save(); g.globalAlpha = al;
          g.strokeStyle = rgba(acc, .4); g.lineWidth = 1.6; g.beginPath(); g.arc(ix, iy, 7, 0, TAU); g.stroke();
          const ang = TAU * 1.2 * t; g.strokeStyle = rgba(acc, 1); g.lineCap = 'round'; g.beginPath(); g.arc(ix, iy, 7, ang, ang + 1.75); g.stroke();
          g.font = F_LAB; g.fillStyle = C_SEC; g.fillText('Ищу в сети', ix + 17, iy + 4.6);
          g.restore();
        }
        // speaking
        if (sa.speaking > .01 && D.spk.lines.length) {
          const al = A('speaking'), tx = x0 + 64, top = y0 + 18 + (D.spk.hasTr ? 26 : 0);
          if (D.spk.hasTr) { g.globalAlpha = al; g.font = F_TR; g.fillStyle = C_TR; g.fillText(D.spk.tr, tx, y0 + 18 + 12.5); g.globalAlpha = 1; }
          g.letterSpacing = '-0.2px';
          text.revealLines(g, D.spk.lines, tx, top + 19, 26, (state === 'speaking' && m.reply.shown < (m.reply.text || '').length - 1e-6) ? m.reply.shown : 1e4, { font: F_REPLY, color: C_TEXT, alpha: al, fade: 6, dy: 2.5 });
          g.letterSpacing = '0px';
        }
        // success
        if (sa.success > .01) {
          const fin = 1 - smooth(.82, .88, sT), al = A('success') * fin;
          const ringP = ev((sT - .10) / .20), R = lerp(3, 11, ringP);
          let clap = 1; if (sT > .52 && sT < .72) { const u = (sT - .52) / .2; clap = 1 + .12 * Math.sin(Math.PI * u) * Math.exp(-1.2 * u); }
          g.save(); g.globalAlpha = al; g.translate(ix, iy); g.scale(clap, clap);
          if (sT > .10) {
            if (sT > .52) { g.fillStyle = rgba(acc, .18 * smooth(.52, .6, sT)); g.beginPath(); g.arc(0, 0, R, 0, TAU); g.fill(); }
            g.strokeStyle = rgba(acc, 1); g.lineWidth = 2; g.lineCap = 'round'; g.beginPath(); g.arc(0, 0, R, -Math.PI / 2, -Math.PI / 2 + TAU * Math.max(.001, ringP)); g.stroke();
            const cp = ev((sT - .24) / .28); if (cp > 0) icons.draw(g, 'check', -6.5, -6.5, 13, acc, 2, cp);
          }
          g.restore();
          const le = ev((sT - .28) / .22), la = le * al, lx = ix + 25 + 6 * (1 - le);
          if (la > .005) {
            g.globalAlpha = la; g.font = F_SUC; g.fillStyle = C_TEXT; g.fillText(D.suc.label, lx, iy + 5.2);
            if (D.suc.sub) { g.font = F_LAB; g.fillStyle = C_SEC; g.fillText(D.suc.sub, lx + D.suc.lw + 10, iy + 4.8); }
            g.globalAlpha = 1;
          }
        }
        // pending_send
        if (sa.pending_send > .01) {
          const al = A('pending_send'), P = m.pending, frac = clamp(P.remaining / Math.max(.001, P.total), 0, 1);
          const close = P.remaining <= .25, last = P.remaining <= 1 && !close;
          const col = close ? ACC.success : acc;
          const lw = last ? lerp(3, 4.5, smooth(0, .3, 1 - P.remaining)) : 3, pa = last ? .8 + .2 * Math.sin(TAU * t) : 1;
          g.save(); g.globalAlpha = al; g.translate(ix, iy); if (close) g.scale(.9, .9);
          g.lineWidth = 3; g.strokeStyle = 'rgba(255,255,255,.12)'; g.beginPath(); g.arc(0, 0, 16.5, 0, TAU); g.stroke();
          if (frac > .002) { g.globalAlpha = al * pa; g.lineWidth = lw; g.lineCap = 'round'; g.strokeStyle = rgba(col, 1); g.beginPath(); g.arc(0, 0, 16.5, -Math.PI / 2, -Math.PI / 2 + TAU * frac); g.stroke(); g.globalAlpha = al; }
          g.font = F_NUM; g.fillStyle = C_TEXT; g.textAlign = 'center';   // табличная цифра: ячейка 9.2px
          const ds = String(D.pen.num); for (let i = 0; i < ds.length; i++) g.fillText(ds[i], (i - (ds.length - 1) / 2) * 9.2, 5.4);
          g.restore(); g.textAlign = 'left';
          const tx = x0 + 72; g.globalAlpha = al;
          g.font = F_LAB; g.fillStyle = C_SEC; g.fillText(D.pen.to, tx, y0 + 33.5);
          const nw = text.measure(g, D.pen.to, F_LAB); icons.draw(g, 'send', tx + nw + 8, y0 + 22, 14, rgba(ACC.pending_send, 1), 1.7);
          g.font = F_MSG; g.fillStyle = C_TEXT; for (let i = 0; i < D.pen.lines.length; i++) g.fillText(D.pen.lines[i], tx, y0 + 60 + 22 * i);
          const hy = bottom - 17; let hx = tx; g.font = F_HINT; g.fillStyle = C_TR; g.fillText('Два ', hx, hy); hx += text.measure(g, 'Два ', F_HINT);
          g.font = F_HINTB; g.fillStyle = C_TEXT; g.fillText('Alt', hx, hy); hx += text.measure(g, 'Alt', F_HINTB);
          g.font = F_HINT; g.fillStyle = C_TR; g.fillText(' — отправить, удержать и сказать «отмена»', hx, hy);
          g.globalAlpha = 1;
        }
        // alarm
        if (sa.alarm > .01) {
          const al = A('alarm'); let ang = 0;
          if (tc >= .9) { const tp = tc - .9; ang = 12 * Math.PI / 180 * Math.sin(TAU * 3 * tp) * Math.exp(-tp * 3.5); }
          g.save(); g.globalAlpha = al; g.translate(ix, iy - 9); g.rotate(ang);
          icons.draw(g, 'bell', -9, 0, 18, rgba(acc, 1), 1.7);
          g.restore();
          g.globalAlpha = al; g.font = F_SUC; g.fillStyle = C_TEXT; g.fillText(D.alm.label, ix + 19, iy + 5.2); g.globalAlpha = 1;
        }
        g.restore(); // клип контента
        g.restore(); // трансформ тела
        const bw_ = w * sc, bh_ = h * sc;
        return { x: cx - bw_ / 2, y: bottom - bh_, w: bw_, h: bh_, r: Math.min(r * sc, bw_ / 2, bh_ / 2) };
      },
      destroy() { }
    };
  }
});
