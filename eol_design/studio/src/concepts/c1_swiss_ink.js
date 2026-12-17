/* C1 «Swiss Ink» — плотное чернильное тело, сетка 8px, типографика, один пиксель цвета. */
EolStudio.register({
  id: 'c1', title: 'Swiss Ink', tagline: 'Чернильное тело, сетка 8px, типографика и один пиксель цвета',
  qt: 'Целиком QPainter: drawRoundedRect (тело, рамка 1px, inner-highlight через QLinearGradient в QPen), бары/квадраты/кольцо — drawRoundedRect/drawArc, галочка — частичный QPainterPath по длине. Тени — 9-slice QPixmap, перегенерация ступенями 8px. Текст: QTextLayout/QFontMetrics, setLetterSpacing для меток, tnum или моно для чисел. Строки wrap кэшируются по (text,maxW).',
  cost: 'Только Canvas2D/QPainter, GL не нужен. ≈0.3–0.6 мс/кадр CPU; 60 fps пока идут пружины и бары, 30 fps в thinking, в покое 0 перерисовок.',
  size: { w: 560, h: 232 },
  create(env) {
    const L = env.lib, F = L.FONT;
    const clamp = L.clamp, lerp = L.lerp, smooth = L.smooth, Spring = L.Spring, mixc = L.mix, rgba = L.rgba;
    const eo = L.easeOutCubic, eio = L.easeInOutCubic;
    const norm = (t, a, b) => clamp((t - a) / (b - a), 0, 1);
    const R = 14, X0 = 20;

    const ACC = {
      listening: [61, 219, 208], thinking: [165, 139, 255], searching: [79, 179, 255], speaking: [255, 162, 92],
      success: [75, 227, 160], pending_send: [76, 155, 255], alarm: [255, 107, 94]
    };
    const NAME = { listening: 'ЖДУ', thinking: 'ДУМАЮ', searching: 'ПОИСК', speaking: 'ГОВОРЮ', success: 'ГОТОВО', pending_send: 'TELEGRAM', alarm: 'ТАЙМЕР' };
    const MUTE = [142, 150, 168];
    const INK_T = '#F2F4F8', INK_2 = '#A9B0BF', INK_TR = '#9AA2B4';
    const fReply = '500 20px ' + F.display, fTr = '400 13px ' + F.ui, fLab = '500 10.5px ' + F.mono, fNum = '500 12px ' + F.mono;
    const fPR = '600 15px ' + F.ui, fPM = '400 17px ' + F.display, fSucc = '600 17px ' + F.display, fHint = '400 12px ' + F.ui, fAl = '600 15px ' + F.ui;
    const HAS_LS = typeof CanvasRenderingContext2D !== 'undefined' && 'letterSpacing' in CanvasRenderingContext2D.prototype;

    const sw = new Spring(320, 380, 30), sh = new Spring(48, 420, 34);
    const barL = [0, 1, 2, 3, 4].map(() => new Spring(3, 520, 36)), barS = [0, 1, 2, 3, 4].map(() => new Spring(2, 520, 36));
    const GL = [.55, .85, 1, .8, .5], GS = [.6, .9, 1, .9, .6];
    let init = false, cur = '', prevInd = '', indT = 9, labPrev = '', labCur = '', labT = 9, flashT = 9;
    let cw = 320, trA = 0, ruleA = 0, trShown = 0, trLen = 0, lastT = 0, replyKey = '';
    let memoTr = { key: '', lines: null, drop: 0 }, gh = null;

    // ---------- вспомогательные ----------
    function txt(g, s, x, y, font, col, a, ls, align) {
      if (a <= .003) return;
      g.font = font; g.fillStyle = col; g.globalAlpha = a; g.textAlign = align || 'left'; g.textBaseline = 'alphabetic';
      if (ls && HAS_LS) g.letterSpacing = ls + 'px';
      g.fillText(s, x, y);
      if (ls && HAS_LS) g.letterSpacing = '0px';
      g.globalAlpha = 1;
    }
    function lw(g, s, font, ls) { let w = L.text.measure(g, s, font); if (ls && HAS_LS) w += ls * s.length; return w; }
    function effShown(lines, S) { // «сырые» символы -> символы по строкам (без пробелов переноса)
      let rem = S, E = 0;
      for (let i = 0; i < lines.length; i++) { const n = lines[i].length; if (rem <= n) { E += Math.max(0, rem); return E; } E += n; rem -= n + 1; if (rem <= 0) return E; }
      return E;
    }
    function ring(g, cx, cy, r, w, col, a, from, to) {
      g.globalAlpha = a; g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round';
      g.beginPath(); g.arc(cx, cy, r, from, to); g.stroke(); g.globalAlpha = 1;
    }
    const pulseW = x => smooth(0, .25, x) * (1 - smooth(.25, .6, x));
    const tri = x => { x = x - Math.floor(x); return 1 - Math.abs(2 * x - 1); };

    // ---------- индикатор ----------
    function drawInd(g, kind, zx, zy, a, fade, m, acc, st) {
      if (a <= .004) return;
      const t = m.t, cx = zx + 8, cy = zy + 8, col = L.rgba(acc, 1);
      g.save(); g.globalAlpha = a;
      if (kind === 'listening') {
        g.fillStyle = col;
        for (let i = 0; i < 5; i++) {
          const h = lerp(barL[i].pos, 4, fade), x = zx + i * 3.6;
          g.beginPath(); L.roundRect(g, x, zy + 16 - h, 1.6, h, .8); g.fill();
        }
      } else if (kind === 'speaking') {
        g.fillStyle = col;
        for (let i = 0; i < 5; i++) {
          const h = lerp(barS[i].pos, 3, fade), x = zx + i * 3.6;
          g.beginPath(); L.roundRect(g, x, cy - h / 2, 1.6, h, .8); g.fill();
        }
      } else if (kind === 'thinking') {
        for (let i = 0; i < 3; i++) {
          const x = (t / 1.2 - i * .16) % 1, p = pulseW(x < 0 ? x + 1 : x);
          g.globalAlpha = a * (.25 + .75 * p); g.fillStyle = col;
          g.beginPath(); L.roundRect(g, zx + i * 6, cy - 2, 4, 4, 1); g.fill();
        }
      } else if (kind === 'searching') {
        g.fillStyle = L.rgba(acc, .25); g.fillRect(zx, cy - .5, 16, 1);
        const p = eio(tri(t / 1.4)); g.globalAlpha = a; g.fillStyle = col;
        g.beginPath(); L.roundRect(g, zx + 10 * p, cy - 1, 6, 2, 1); g.fill();
      } else if (kind === 'success') {
        const s = m.success.t;
        const bars = 1 - norm(s, 0, .1);
        if (bars > .01) { // бары схлопываются в точку
          g.fillStyle = col;
          for (let i = 0; i < 5; i++) { const h = lerp(2, 5 + 3 * i % 3, bars * bars); g.beginPath(); L.roundRect(g, zx + i * 3.6, cy - h / 2, 1.6, h, .8); g.fill(); }
        }
        const rp = eo(norm(s, .06, .34)), hold = norm(s, .58, .78);
        const ra = (.6 + .4 * Math.sin(Math.PI * hold)) * (hold >= 1 ? 1 : 1) * (s < .58 ? 1 : 1);
        if (rp > 0) ring(g, cx, cy, 7, 1.5, col, ra, -Math.PI / 2, -Math.PI / 2 + rp * Math.PI * 2);
        const cp = eo(norm(s, .28, .56));
        if (cp > 0) L.icons.draw(g, 'check', cx - 6, cy - 6, 12, col, 1.75, cp);
      } else if (kind === 'pending_send') {
        L.icons.draw(g, 'send', zx + 1, zy + 1, 14, col, 1.5);
      } else if (kind === 'alarm') {
        const ph = (t / 1.1) % 1, e = eo(ph);
        g.fillStyle = col; g.beginPath(); g.arc(cx, cy, 4, 0, 6.2832); g.fill();
        ring(g, cx, cy, lerp(8, 14, e), 1, col, .5 * (1 - e) * a, 0, 6.2832);
      }
      g.restore();
    }

    // ---------- основной draw ----------
    return {
      draw(g, m) {
        const W = m.W, H = m.H, dpr = m.dpr || 1, t = m.t, dt = clamp(m.dt || .016, 0, .05);
        const st = m.state, bottom = H - 24;
        const luma = m.bg ? m.bg.luma : .3, kL = smooth(.35, .6, luma);
        g.textBaseline = 'alphabetic';

        // смена состояния
        if (st !== cur) {
          if (cur) { prevInd = cur; indT = 0; flashT = 0; }
          labPrev = labCur; labCur = NAME[st]; labT = cur ? 0 : 9; cur = st;
          if (!prevInd) indT = 9;
        }
        indT += dt; labT += dt; flashT += dt;
        const acc = mixc(ACC[m.prevState] || ACC[st], ACC[st], m.blend === undefined ? 1 : m.blend, [0, 0, 0]);

        // уровни/бары
        const lv = Math.pow(clamp(m.level || 0, 0, 1), .7);
        for (let i = 0; i < 5; i++) {
          barL[i].target = 3 + 13 * clamp(lv * GL[i] + .12 * Math.sin(t * 3.1 + i * 1.3), 0, 1); barL[i].step(dt);
          barS[i].target = 2 + 12 * clamp((m.level || 0) * GS[i], 0, 1); barS[i].step(dt);
        }

        // ---------- раскладка контента ----------
        const textual = st === 'listening' || st === 'thinking' || st === 'searching' || st === 'speaking';
        const succ = st === 'success', sT = succ ? m.success.t : 0;
        if (textual) gh = null;
        let trL = null, trN = 0, trDrop = 0;
        if (m.showTranscript && m.transcript && m.transcript.text && (textual || succ)) {
          const key = m.transcript.text;
          if (memoTr.key !== key) {
            const all = L.text.wrap(g, key, fTr, 496, 12);
            if (all.length > 2) { let d = 0; for (let i = 0; i < all.length - 2; i++) d += all[i].length + 1; memoTr = { key, lines: ['…' + all[all.length - 2], all[all.length - 1]], drop: d }; }
            else memoTr = { key, lines: all, drop: 0 };
          }
          trL = memoTr.lines; trN = trL.length; trDrop = memoTr.drop;
        }
        let rL = null, rN = 0, rVis = 0, rE = 0, rTrunc = false;
        const rText = m.reply && m.reply.text;
        if (rText && (st === 'speaking' || succ)) {
          rL = L.text.wrap(g, rText, fReply, 520, 4);
          const S = st === 'speaking' ? m.reply.shown : 1e6;
          rE = effShown(rL, S); rN = rL.length; rTrunc = rL[rN - 1].slice(-1) === '…';
          let acc2 = 0; for (let i = 0; i < rN; i++) { if (rE > acc2) rVis = i + 1; acc2 += rL[i].length; }
          if (st === 'speaking') rVis = Math.max(rVis, 1);
        }
        const hasTr = !!trL, hasRe = !!rL;
        // ширина по контенту
        let need = 280;
        if (hasTr) { let mx = 0; for (let i = 0; i < trN; i++) mx = Math.max(mx, lw(g, trL[i], fTr)); need = Math.max(need, mx + 10); }
        if (hasRe) {
          let acc2 = 0;
          for (let i = 0; i < rVis; i++) {
            const full = lw(g, rL[i], fReply); let w2 = full;
            if (st === 'speaking' && rE < acc2 + rL[i].length) w2 = Math.min(full, lw(g, rL[i].slice(0, Math.max(0, Math.ceil(rE - acc2))), fReply) + 64);
            need = Math.max(need, w2); acc2 += rL[i].length;
          }
        }
        let tw, th;
        let pmL = null;
        if (st === 'pending_send') {
          pmL = L.text.wrap(g, m.pending.text, fPM, 430, 3);
          tw = 480; th = 152 + (pmL.length - 1) * 24;
        } else if (st === 'alarm') { tw = 360; th = 96; }
        else if (succ && sT >= .34) {
          const lab = m.success.label || '', sub = m.success.sub || '';
          tw = clamp(44 + lw(g, lab, fSucc) + (sub ? 14 + lw(g, sub, fHint) : 0) + 24, 224, 560); th = 48;
        } else {
          const streaming = (m.reply && m.reply.streaming) || (m.transcript && !m.transcript.final && st === 'listening');
          let nw = clamp(Math.round((need + 40) / 8) * 8, 320, 560);
          if (nw > cw + 12 || (!streaming && Math.abs(nw - cw) > 12)) cw = nw;
          if (st === 'thinking' || st === 'searching' || st === 'listening') { if (!hasTr && !streaming) cw = 320; }
          tw = cw;
          th = 48 + ((hasTr || hasRe) ? 9 : 0) + (hasTr ? 12 + trN * 18 : 0) + (hasRe ? 14 + rVis * 28 : 0);
        }
        if (!init || m.vis < .04) { sw.snap(tw); sh.snap(th); cw = textual ? tw : 320; init = true; }
        const holdSize = succ && sT < .2;
        if (!holdSize) { sw.target = tw; sh.target = th; }
        sw.step(dt); sh.step(dt);

        // ---------- геометрия тела ----------
        const w = 2 * Math.round(sw.pos / 2), h = Math.max(40, Math.round(sh.pos * dpr) / dpr);
        const x0 = Math.round((W - w) / 2), y0 = Math.round((bottom - h) * dpr) / dpr;
        const bounds = { x: x0, y: y0, w, h, r: R };

        g.save();
        // success: hold-масштаб
        if (succ) { const x = norm(sT, .58, .78); const sc = 1 + .03 * Math.sin(Math.PI * x) * (x > 0 && x < 1 ? 1 : 0); if (sc !== 1) { g.translate(W / 2, bottom); g.scale(sc, sc); g.translate(-W / 2, -bottom); } }

        // ---------- тени ----------
        const sa = lerp(1, .55, kL);
        L.shadow(g, bounds, { y: 6, blur: 20, alpha: .5 * sa, spread: -3 });
        L.shadow(g, bounds, { y: 10, blur: 30, alpha: .34 * sa, spread: -8 });

        // внешнее кольцо separation
        g.lineWidth = 1;
        g.strokeStyle = 'rgba(255,255,255,' + (.05 * (1 - kL)).toFixed(3) + ')';
        g.beginPath(); L.roundRect(g, x0 - .5, y0 - .5, w + 1, h + 1, R + .5); g.stroke();
        if (kL > .01) { g.strokeStyle = 'rgba(0,0,0,' + (.55 * kL).toFixed(3) + ')'; g.beginPath(); L.roundRect(g, x0 - .5, y0 - .5, w + 1, h + 1, R + .5); g.stroke(); }

        // ---------- тело ----------
        const fl = succ ? (sT < .1 ? .85 * eo(sT / .1) : sT < .78 ? lerp(.85, .35, eo(norm(sT, .1, .5))) : lerp(.35, 0, eo(norm(sT, .78, 1)))) : 0;
        const gr = g.createLinearGradient(0, y0, 0, y0 + h);
        gr.addColorStop(0, '#0B0D12'); gr.addColorStop(.6, '#0B0D12'); gr.addColorStop(1, '#090B0F');
        g.fillStyle = gr; g.beginPath(); L.roundRect(g, x0, y0, w, h, R); g.fill();
        if (fl > .01) { g.fillStyle = L.rgba(ACC.success, .06 * (fl / .85)); g.beginPath(); L.roundRect(g, x0, y0, w, h, R); g.fill(); }
        // accent-bleed под индикатором
        if ((st === 'listening' || st === 'speaking') && lv > .02) {
          g.save(); g.beginPath(); L.roundRect(g, x0, y0, w, h, R); g.clip();
          const rg = g.createRadialGradient(x0 + 28, y0 + 24, 0, x0 + 28, y0 + 24, 14 + 10 * lv);
          rg.addColorStop(0, L.rgba(acc, .10 * lv)); rg.addColorStop(1, L.rgba(acc, 0));
          g.fillStyle = rg; g.fillRect(x0, y0, 80, 60); g.restore();
        }
        // рамка 1px
        const alP = st === 'alarm' ? .25 + .25 * (smooth(0, 1, Math.abs(Math.sin(t * Math.PI / 1.1)))) : 0;
        g.lineWidth = 1; g.strokeStyle = 'rgba(255,255,255,.09)';
        g.beginPath(); L.roundRect(g, x0 + .5, y0 + .5, w - 1, h - 1, R - .5); g.stroke();
        const entryFlash = (!succ && flashT < .2) ? .25 * (1 - eo(flashT / .2)) : 0;
        const bA = Math.max(fl, alP, entryFlash);
        if (bA > .01) { g.strokeStyle = L.rgba(succ ? ACC.success : st === 'alarm' ? ACC.alarm : acc, bA); g.beginPath(); L.roundRect(g, x0 + .5, y0 + .5, w - 1, h - 1, R - .5); g.stroke(); }
        // inner highlight
        const hg = g.createLinearGradient(x0, 0, x0 + w, 0), ex = 14 / w;
        hg.addColorStop(0, 'rgba(255,255,255,0)'); hg.addColorStop(ex, 'rgba(255,255,255,0)'); hg.addColorStop(.5, 'rgba(255,255,255,.16)');
        hg.addColorStop(1 - ex, 'rgba(255,255,255,0)'); hg.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = hg; g.fillRect(x0 + 1, y0 + 1, w - 2, 1);

        // ---------- контент (клип по телу) ----------
        g.save(); g.beginPath(); L.roundRect(g, x0, y0, w, h, R); g.clip();
        const right = x0 + w - X0;

        // индикатор
        const zx = x0 + X0, zy = y0 + 16;
        if (indT < .22 && prevInd && prevInd !== st) drawInd(g, prevInd, zx, zy, 1 - eo(indT / .12), eo(indT / .14), m, ACC[prevInd], prevInd);
        drawInd(g, st, zx, zy, prevInd && prevInd !== st ? eo((indT - .06) / .16) : 1, 0, m, acc, st);

        // метка
        const labCol = mixc(MUTE, acc, .7, [0, 0, 0]), MUTE_PREV = labCol;
        const lx = x0 + 44, ly = y0 + 28;
        const labMul = succ ? 0 : 1; // «ГОТОВО» не рисуем: на его месте крупная метка успеха
        if (labT < .24) {
          // последовательный кросс-фейд: старая метка гаснет, затем проявляется новая (без одновременной видимости)
          const e1 = eo(norm(labT, 0, .11)), e2 = eo(norm(labT, .09, .24));
          txt(g, labPrev, lx, ly - 3 * e1, fLab, L.rgba(MUTE_PREV, 1), 1 - e1, 1.47);
          txt(g, labCur, lx, ly + 3 * (1 - e2), fLab, L.rgba(labCol, 1), e2 * labMul, 1.47);
        } else txt(g, labCur, lx, ly, fLab, L.rgba(labCol, 1), labMul, 1.47);

        // правый слот
        if (st === 'thinking') txt(g, m.stateT.toFixed(1) + 'с', right, ly, fNum, INK_2, 1, 0, 'right');
        else if (st === 'searching') txt(g, 'WEB', right, ly, fNum, INK_2, .9, 1, 'right');
        else if (st === 'pending_send') {
          const rem = m.pending.remaining, tot = m.pending.total;
          const ns = rem.toFixed(1), nwid = 22;
          txt(g, ns, right, ly, fNum, INK_2, 1, 0, 'right');
          const rc = right - nwid - 14, rcy = y0 + 24;
          ring(g, rc, rcy, 7, 1.5, 'rgba(255,255,255,.12)', 1, 0, 6.2832);
          ring(g, rc, rcy, 7, 1.5, '#4C9BFF', 1, -Math.PI / 2, -Math.PI / 2 + 6.2832 * clamp(rem / tot, 0, 1));
        } else if (st === 'alarm') {
          const kw = lw(g, 'СТОП', fLab, 1.2) + 12;
          g.fillStyle = 'rgba(255,255,255,.05)'; g.strokeStyle = 'rgba(255,255,255,.18)'; g.lineWidth = 1;
          g.beginPath(); L.roundRect(g, right - kw + .5, y0 + 16.5, kw - 1, 15, 4); g.fill(); g.stroke();
          txt(g, 'СТОП', right - kw + 6, ly - .5, fLab, INK_2, 1, 1.2);
        }

        // линейка
        const hasBelow = hasTr || hasRe || st === 'pending_send' || st === 'alarm';
        const ruleTgt = (succ ? (sT < .15 ? 1 : 0) : (hasBelow ? 1 : 0)) && (hasBelow || succ) ? 1 : 0;
        ruleA += (ruleTgt - ruleA) * (1 - Math.exp(-dt * 14));
        const ryy = y0 + 40;
        if (st === 'searching') {
          g.fillStyle = 'rgba(255,255,255,.035)'; g.fillRect(x0 + X0, ryy, w - 2 * X0, 1);
          g.save(); g.beginPath(); g.rect(x0 + X0, ryy - 1, w - 2 * X0, 3); g.clip();
          const span = w - 2 * X0 + 96, p = eio((t / 1.8) % 1), hx = x0 + X0 - 96 + span * p;
          const lg = g.createLinearGradient(hx, 0, hx + 96, 0);
          lg.addColorStop(0, L.rgba(acc, 0)); lg.addColorStop(.5, L.rgba(acc, .9)); lg.addColorStop(1, L.rgba(acc, .9));
          g.fillStyle = lg; g.fillRect(hx, ryy, 96, 1); g.restore();
        } else if (ruleA > .01) { g.fillStyle = 'rgba(255,255,255,' + (.07 * ruleA).toFixed(3) + ')'; g.fillRect(x0 + X0, ryy, w - 2 * X0, 1); }

        // транскрипт + ответ
        const oldA = succ ? 1 - eo(norm(sT, 0, .15)) : 1, oldDy = succ ? -3 * eo(norm(sT, 0, .15)) : 0;
        const trTgt = hasTr ? 1 : 0; trA += (trTgt - trA) * (1 - Math.exp(-dt * 14));
        let yc = y0 + 41;
        if (hasTr && oldA > .01) {
          const top = yc + 12 + (1 - trA) * 4 + oldDy;
          const tl = m.transcript.text.length; if (tl < trLen) trShown = tl; trLen = tl;
          trShown = Math.min(tl, trShown + dt * 70); if (st !== 'listening' || m.transcript.final) trShown = tl;
          const shownVis = Math.max(0, trShown - trDrop);
          gh = gh || {}; gh.trL = trL; gh.trTop = top; gh.trN = trN; gh.acc = acc; gh.t = t;
          g.globalAlpha = trA * oldA; g.fillStyle = L.rgba(acc, .9);
          g.beginPath(); L.roundRect(g, x0 + X0, top + 2, 2, trN * 18 - 4, 1); g.fill(); g.globalAlpha = 1;
          L.text.revealLines(g, trL, x0 + X0 + 10, top + 13, 18, shownVis + 5 + trN, { font: fTr, color: INK_TR, alpha: trA * oldA, fade: 5, dy: 2 });
          yc = top - oldDy - (1 - trA) * 4 + trN * 18;
        } else if (hasTr) yc = yc + 12 + trN * 18;
        if (hasRe && oldA > .01) {
          const top = yc + 14 + oldDy;
          gh = gh || {}; gh.rL = rL; gh.rTop = top; gh.rE = rE; gh.t = t;
          const lineA = rTrunc ? (i, n) => (i === n - 1 ? .6 : 1) : null;
          L.text.revealLines(g, rL, x0 + X0, top + 20, 28, st === 'speaking' ? rE : 1e6, { font: fReply, color: INK_T, alpha: oldA, fade: 6, dy: 3, lineAlpha: lineA });
        }

        // успех: новая метка
        if (succ) {
          const e = eo(norm(sT, .2, .44));
          if (e > .01) {
            const lab = m.success.label || '', sub = m.success.sub || '';
            txt(g, lab, x0 + 44, y0 + 30 + 6 * (1 - e), fSucc, INK_T, e);
            if (sub) txt(g, sub, x0 + 44 + lw(g, lab, fSucc) + 14, y0 + 29 + 6 * (1 - e), fHint, INK_2, e);
          }
        }

        // призрак предыдущего текста: короткий плавный фейд при входе в pending/alarm
        if ((st === 'pending_send' || st === 'alarm') && gh && m.stateT < .16 && prevInd && gh.t > t - 1) {
          const ga = 1 - eo(m.stateT / .14);
          if (gh.trL) { g.globalAlpha = ga; g.fillStyle = L.rgba(gh.acc, .9); g.beginPath(); L.roundRect(g, x0 + X0, gh.trTop + 2, 2, gh.trN * 18 - 4, 1); g.fill(); g.globalAlpha = 1;
            L.text.revealLines(g, gh.trL, x0 + X0 + 10, gh.trTop + 13, 18, 1e6, { font: fTr, color: INK_TR, alpha: ga, dy: 0 }); }
          if (gh.rL) L.text.revealLines(g, gh.rL, x0 + X0, gh.rTop + 20, 28, 1e6, { font: fReply, color: INK_T, alpha: ga, dy: 0 });
        }
        // pending
        if (st === 'pending_send') {
          const e = eo((m.stateT - .12) / .22), dy = 4 * (1 - e), top = y0 + 41 + 12 + dy;
          const toW = lw(g, 'КОМУ', fLab, 1.47);
          txt(g, 'КОМУ', x0 + X0, top + 14, fLab, '#8E96A8', e, 1.47);
          txt(g, m.pending.to, x0 + X0 + toW + 12, top + 15, fPR, INK_T, e);
          const t2 = top + 30, n = pmL.length;
          g.globalAlpha = e * .9; g.fillStyle = '#4C9BFF'; g.beginPath(); L.roundRect(g, x0 + X0, t2 + 2, 2, n * 24 - 4, 1); g.fill(); g.globalAlpha = 1;
          L.text.revealLines(g, pmL, x0 + X0 + 12, t2 + 17, 24, 1e6, { font: fPM, color: INK_T, alpha: e, dy: 0 });
          // подсказка
          const hy = y0 + h - 22 + dy, kc = ['Alt', 'Alt'], kw = lw(g, 'Alt', fLab, 0) + 12;
          const hotA = m.pending.remaining < 1 ? Math.sin(Math.PI * clamp((1 - m.pending.remaining) / .6, 0, 1)) : 0;
          for (let i = 0; i < 2; i++) {
            const kx = x0 + X0 + i * (kw + 4);
            g.globalAlpha = e; g.fillStyle = 'rgba(255,255,255,' + (.05 + .09 * hotA).toFixed(3) + ')'; g.strokeStyle = 'rgba(255,255,255,.18)'; g.lineWidth = 1;
            g.beginPath(); L.roundRect(g, kx + .5, hy - 11.5, kw - 1, 16, 4); g.fill(); g.stroke(); g.globalAlpha = 1;
            txt(g, 'Alt', kx + 6, hy, fLab, INK_2, e);
          }
          txt(g, '— отправить · удержать и сказать «отмена»', x0 + X0 + 2 * kw + 12, hy, fHint, INK_2, e);
          // полоса отсчёта 2px
          const fr = clamp(m.pending.remaining / m.pending.total, 0, 1), hot = 1 - smooth(.7, 1, m.pending.remaining);
          const bc = mixc([76, 155, 255], [255, 107, 94], hot, [0, 0, 0]);
          g.fillStyle = L.rgba(bc, .16); g.fillRect(x0, y0 + h - 2, w, 2);
          g.fillStyle = L.rgba(bc, 1); g.fillRect(x0, y0 + h - 2, w * fr, 2);
        }
        // alarm
        if (st === 'alarm') {
          const e = eo((m.stateT - .12) / .22);
          txt(g, m.alarm.label, x0 + X0, y0 + 41 + 14 + 15 + 4 * (1 - e), fAl, INK_T, e);
        }
        g.restore(); // клип
        g.restore(); // масштаб
        return bounds;
      },
      destroy() { }
    };
  }
});
