/* C3 «Hairline HUD» — лёгкая типографика над волосяной линией; чернила адаптируются к фону, скрим только при необходимости. */
EolStudio.register({
  id: 'c3', title: 'Hairline HUD', tagline: 'Лёгкий текст над волосяной линией, чернила и скрим считаются по фону',
  qt: 'Всё 2D QPainter без GL/blur: drawText (QFont w300, setLetterSpacing), линия drawLine 1px по половине физ. пикселя, волны — QPainterPath из точек каждые 2px, пунктир — QPen.setDashPattern + offset. Скрим — 9-slice QPixmap (SDF-маска 96×96 в QImage, 2 кэша: чёрный/белый), opacity = scrimAlpha. Выбор полюса по 3 точкам фона ≤10 Гц через grabWindow (вне окна, без петли обратной связи). WA_TranslucentBackground.',
  cost: '≈0.2–0.4 мс/кадр CPU, без GL и фильтров. 60 fps только при волнах и пружинах, иначе 30 fps, в покое 0. Расчёт полюса/скрима — ~10 вычислений контраста на кадр.',
  size: { w: 560, h: 200 },
  create(env) {
    const L = env.lib, F = L.FONT;
    const clamp = L.clamp, lerp = L.lerp, smooth = L.smooth, Spring = L.Spring, mixc = L.mix;
    const eo = L.easeOutCubic, eio = L.easeInOutCubic;
    const norm = (t, a, b) => clamp((t - a) / (b - a), 0, 1);
    const hex = h => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
    const TAU = 6.2832;
    const HAS_LS = typeof CanvasRenderingContext2D !== 'undefined' && 'letterSpacing' in CanvasRenderingContext2D.prototype;

    const LIGHT = hex('#F4F6FA'), DARK = hex('#0B0D12');
    const INK = { L: [LIGHT, hex('#B5BCCB'), hex('#9AA2B3')], D: [DARK, hex('#4A5160'), hex('#5B6272')] };
    const ACC_D = { listening: '#3DDBD0', thinking: '#A58BFF', searching: '#4FB3FF', speaking: '#FFA25C', success: '#4BE3A0', pending_send: '#4C9BFF', alarm: '#FF6B5E' };
    const ACC_L = { listening: '#007C85', thinking: '#5B3FD6', searching: '#0B63C9', speaking: '#B8470A', success: '#0A7A4B', pending_send: '#1F5FD1', alarm: '#C2261B' };
    const AD = {}, AL = {}; for (const k in ACC_D) { AD[k] = hex(ACC_D[k]); AL[k] = hex(ACC_L[k]); }
    const NAME = { listening: 'СЛУШАЮ', thinking: 'ДУМАЮ', searching: 'ИЩУ', speaking: 'ГОВОРЮ', success: 'ГОТОВО', pending_send: 'TELEGRAM', alarm: 'ТАЙМЕР' };
    const STS = ['listening', 'thinking', 'searching', 'speaking', 'success', 'pending_send', 'alarm'];
    const fTr = '400 13px ' + F.ui, fLab = '500 10.5px ' + F.mono, fNum = '500 12px ' + F.mono, fHint = '400 12px ' + F.ui, fPH = '500 10.5px ' + F.mono;
    const rf = w => w + ' 26px ' + F.display, pf = w => w + ' 24px ' + F.display, bigF = '200 44px ' + F.display;

    // линейная яркость и контраст
    const lin = c => { c /= 255; return c <= .04045 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4); };
    const lum = c => .2126 * lin(c[0]) + .7152 * lin(c[1]) + .0722 * lin(c[2]);
    const YL = lum(LIGHT), YD = lum(DARK);
    const con = (y1, y2) => (Math.max(y1, y2) + .05) / (Math.min(y1, y2) + .05);
    const tmpC = [0, 0, 0];

    // 9-slice скрим: SDF-маска 96×96, два тинта
    const SE = 58, SB = 10, SS = 128; // ширина растушёвки по бокам/сверху и снизу (снизу слой кончается — край короткий)
    const sm5 = x => { x = clamp(x, 0, 1); return x * x * x * (x * (x * 6 - 15) + 10); };
    function mkScrim(col) {
      const S = SS, c = document.createElement('canvas'); c.width = c.height = S; const x = c.getContext('2d');
      const id = x.createImageData(S, S);
      for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) {
        const a = sm5(Math.min(i + .5, S - i - .5) / SE) * sm5((j + .5) / SE) * sm5((S - j - .5) / SB);
        const o = (j * S + i) * 4; id.data[o] = col[0]; id.data[o + 1] = col[1]; id.data[o + 2] = col[2]; id.data[o + 3] = Math.round(a * 255);
      }
      x.putImageData(id, 0, 0); return c;
    }
    const scrimDark = mkScrim([5, 7, 11]), scrimLight = mkScrim([255, 255, 255]);
    function drawScrim(g, c, x, y, w, h, a) {
      if (a <= .003) return;
      const S = SS, eh = SE, et = SE, eb = SB, smw = S - 2 * eh, smh = S - et - eb; g.globalAlpha = a;
      w = Math.max(w, 2 * eh + 2); h = Math.max(h, et + eb + 2); const mw = w - 2 * eh, mh = h - et - eb;
      g.drawImage(c, 0, 0, eh, et, x, y, eh, et); g.drawImage(c, eh, 0, smw, et, x + eh, y, mw, et); g.drawImage(c, S - eh, 0, eh, et, x + eh + mw, y, eh, et);
      g.drawImage(c, 0, et, eh, smh, x, y + et, eh, mh); g.drawImage(c, eh, et, smw, smh, x + eh, y + et, mw, mh); g.drawImage(c, S - eh, et, eh, smh, x + eh + mw, y + et, eh, mh);
      g.drawImage(c, 0, S - eb, eh, eb, x, y + et + mh, eh, eb); g.drawImage(c, eh, S - eb, smw, eb, x + eh, y + et + mh, mw, eb); g.drawImage(c, S - eh, S - eb, eh, eb, x + eh + mw, y + et + mh, eh, eb);
      g.globalAlpha = 1;
    }

    const sw = new Spring(280, 300, 30), hs = new Spring(0, 300, 30);
    const poleS = new Spring(0, 60, 15), scrimS = new Spring(0, 80, 17);
    const ampL = new Spring(.5, 480, 34), ampS = new Spring(1, 480, 34), haloS = new Spring(0, 480, 34);
    const wt = {}; STS.forEach(k => wt[k] = 0);
    let init = false, cur = '', labPrev = '', labCur = '', labT = 9, pole = 0, cw = 280, trShown = 0, trLen = 0, memoTr = { key: '', lines: null, drop: 0 };
    let headX, headC, gh = null;

    function txt(g, s, x, y, font, col, a, ls, align) {
      if (a <= .003) return;
      g.font = font; g.fillStyle = col; g.globalAlpha = a; g.textAlign = align || 'left'; g.textBaseline = 'alphabetic';
      if (ls && HAS_LS) g.letterSpacing = ls + 'px';
      g.fillText(s, x, y);
      if (ls && HAS_LS) g.letterSpacing = '0px';
      g.globalAlpha = 1;
    }
    const css = (c, a) => L.rgba(c, a);
    function effShown(lines, S) {
      let rem = S, E = 0;
      for (let i = 0; i < lines.length; i++) { const n = lines[i].length; if (rem <= n) { E += Math.max(0, rem); return E; } E += n; rem -= n + 1; if (rem <= 0) return E; }
      return E;
    }
    function balance(g, s, font, maxW, maxL) {
      let ls = L.text.wrap(g, s, font, maxW, maxL); const n = ls.length; if (n < 2) return ls;
      for (let w = maxW - 16; w > maxW * .5; w -= 16) { const t2 = L.text.wrap(g, s, font, w, maxL); if (t2.length !== n || t2[n - 1].slice(-1) === '…') break; ls = t2; }
      return ls;
    }
    function waveStroke(g, xa, xb, x0, w, yL, A, env, k1, k2, s1, s2, t, col, alpha, lwid) {
      g.beginPath();
      for (let x = xa; x <= xb + .01; x += 2) {
        const e = env((x - x0) / w, x);
        const y = yL + .5 + A * e * (Math.sin(k1 * x - s1 * t) * .6 + Math.sin(k2 * x - s2 * t + 1.3) * .4);
        if (x === xa) g.moveTo(x, y); else g.lineTo(x, y);
      }
      g.globalAlpha = alpha; g.strokeStyle = col; g.lineWidth = lwid; g.lineJoin = 'round'; g.lineCap = 'round'; g.stroke(); g.globalAlpha = 1;
    }
    const tri = x => { x = x - Math.floor(x); return 1 - Math.abs(2 * x - 1); };

    return {
      draw(g, m) {
        const W = m.W, H = m.H, dpr = m.dpr || 1, t = m.t, dt = clamp(m.dt || .016, 0, .05);
        const st = m.state, yL = H - 24, succ = st === 'success', sT = succ ? m.success.t : 0;
        const lv = Math.pow(clamp(m.level || 0, 0, 1), .8);
        const bgc = m.bg ? m.bg.rgb : [20, 20, 20];

        if (st !== cur) {
          if (cur) { labPrev = labCur; labT = 0; } else labT = 9;
          labCur = NAME[st]; cur = st;
        }
        labT += dt;
        if (!init || m.vis < .04) STS.forEach(k => wt[k] = k === st ? 1 : 0);
        else STS.forEach(k => { wt[k] += ((k === st ? 1 : 0) - wt[k]) * (1 - Math.exp(-dt * 13)); });

        const textual = st === 'listening' || st === 'thinking' || st === 'searching' || st === 'speaking';
        // ---------- полюс и скрим ----------
        const Yb = lum(bgc), cL = (YL + .05) / (Yb + .05), cD = (Yb + .05) / (YD + .05);
        if (!init) pole = cD > cL ? 1 : 0;
        else if (pole === 0 && cD > cL * 1.12) pole = 1; else if (pole === 1 && cL > cD * 1.12) pole = 0;
        poleS.target = pole; const pT = clamp(poleS.step(dt), -.05, 1.05), pc = clamp(pT, 0, 1);
        if (!init || m.vis < .04) { poleS.snap(pole); }
        const ink = [mixc(INK.L[0], INK.D[0], pc, [0, 0, 0]), mixc(INK.L[1], INK.D[1], pc, [0, 0, 0]), mixc(INK.L[2], INK.D[2], pc, [0, 0, 0])];
        const inkY = lum(ink[0]), Sc = pc < .5 ? [5, 7, 11] : [255, 255, 255], tgtC = st === 'alarm' ? 12 : 10;
        let sa = 0;
        if (con(inkY, Yb) < tgtC) {
          let lo = 0, hi = .96;
          for (let i = 0; i < 7; i++) { const mid = (lo + hi) / 2; tmpC[0] = bgc[0] + (Sc[0] - bgc[0]) * mid; tmpC[1] = bgc[1] + (Sc[1] - bgc[1]) * mid; tmpC[2] = bgc[2] + (Sc[2] - bgc[2]) * mid; if (con(inkY, lum(tmpC)) >= tgtC) hi = mid; else lo = mid; }
          sa = hi;
        }
        // «запас на неоднородный фон»: в студии виден только средний цвет, а под текстом может быть чужой текст/картинки.
        // Чистый скрим цвета противоположного полюса (на белой странице он невидим, но гасит чужой текст) держим как минимум на этом уровне.
        const hasTxt = (m.showTranscript && m.transcript && m.transcript.text && textual) || st === 'speaking' || st === 'success' || st === 'pending_send' || st === 'alarm';
        sa = Math.max(sa, pc > .5 ? .998 : .5 * (hasTxt ? 1 : .6));
        scrimS.target = sa; const scrimA = clamp(scrimS.step(dt), 0, .999);
        if (!init || m.vis < .04) scrimS.snap(sa);
        const darkInk = pc > .5, fw = darkInk ? 300 : 340, fReply = rf(fw);
        const accOf = s => mixc(AD[s], AL[s], pc, [0, 0, 0]);
        const blend = m.blend === undefined ? 1 : m.blend;
        const acc = mixc(accOf(m.prevState || st), accOf(st), blend, [0, 0, 0]);
        const accD = mixc(AD[m.prevState || st], AD[st], blend, [0, 0, 0]);

        // ---------- контент ----------
        let trL = null, trN = 0, trDrop = 0;
        if (m.showTranscript && m.transcript && m.transcript.text && (textual || succ)) {
          const key = m.transcript.text;
          if (memoTr.key !== key) {
            const all = L.text.wrap(g, key, fTr, 620, 12);
            if (all.length > 2) { let d = 0; for (let i = 0; i < all.length - 2; i++) d += all[i].length + 1; memoTr = { key, lines: ['…' + all[all.length - 2], all[all.length - 1]], drop: d }; }
            else memoTr = { key, lines: all, drop: 0 };
          }
          trL = memoTr.lines; trN = trL.length; trDrop = memoTr.drop;
        }
        let rL = null, rN = 0, rVis = 0, rE = 0, rTrunc = false, rS = 0;
        const rText = m.reply && m.reply.text;
        if (HAS_LS) g.letterSpacing = '-0.4px';
        if (rText && (st === 'speaking' || succ)) {
          rL = L.text.wrap(g, rText, fReply, 640, 4); rN = rL.length;
          rS = st === 'speaking' ? m.reply.shown : 1e6; rE = effShown(rL, rS); rTrunc = rL[rN - 1].slice(-1) === '…';
          let a2 = 0; for (let i = 0; i < rN; i++) { if (rE + 12 > a2 && (rE > 0 || st !== 'speaking' || i === 0)) rVis = i + 1; a2 += rL[i].length; }
          if (st === 'speaking') rVis = Math.max(1, rVis); rVis = Math.min(rVis, rN);
        }
        // ширина
        let need = 0;
        if (trL) for (let i = 0; i < trN; i++) need = Math.max(need, L.text.measure(g, trL[i], fTr) + 10);
        if (rL) {
          let a2 = 0;
          for (let i = 0; i < rVis; i++) {
            const full = L.text.measure(g, rL[i], fReply); let w2 = full;
            if (st === 'speaking' && rE < a2 + rL[i].length) w2 = Math.min(full, L.text.measure(g, rL[i].slice(0, Math.max(0, Math.ceil(rE - a2))), fReply) + 72);
            need = Math.max(need, w2); a2 += rL[i].length;
          }
        }
        let tw, thT, pmL = null;
        if (st === 'pending_send') {
          if (HAS_LS) g.letterSpacing = '0px';
          pmL = balance(g, m.pending.text, pf(300), 440, 3);
          tw = 560; thT = 16 + 12 + pmL.length * 32;
        } else if (st === 'alarm') {
          tw = 360; thT = 32;
        } else if (succ && sT >= .4) {
          if (HAS_LS) g.letterSpacing = '-0.4px';
          const lw2 = L.text.measure(g, m.success.label || '', fReply), sb = m.success.sub ? L.text.measure(g, m.success.sub, fTr) + 16 : 0;
          tw = Math.max(280, Math.ceil((lw2 + sb + 56) / 8) * 8); thT = 32;
        } else {
          const streaming = (m.reply && m.reply.streaming) || (m.transcript && !m.transcript.final && st === 'listening');
          const nw = clamp(Math.round(need / 8) * 8, 280, 640);
          if (nw > cw + 12 || (!streaming && Math.abs(nw - cw) > 12)) cw = nw;
          if (textual && !trL && !rL && !streaming) cw = 280;
          tw = cw; thT = (trL ? trN * 18 : 0) + (rL ? (trL ? 12 : 0) + rVis * 32 : 0);
        }
        if (HAS_LS) g.letterSpacing = '0px';
        if (!init || m.vis < .04) { sw.snap(tw); hs.snap(thT); cw = textual ? tw : 280; init = true; }
        const hold = succ && sT < .4;
        if (!hold) { sw.target = tw; hs.target = thT; }
        sw.step(dt); hs.step(dt);
        const w = 2 * Math.round(sw.pos / 2), x0 = Math.round((W - w) / 2), xe = x0 + w;
        const Hs = Math.max(0, hs.pos), top = yL - 16 - Hs;
        const bTop = Math.min(top, yL - 16 - 8), PX = 64, PT = 92, bounds = { x: x0 - PX, y: bTop - PT, w: w + 2 * PX, h: H - (bTop - PT), r: 24 };

        // ---------- скрим ----------
        const scrimEff = scrimA * (1 - .0);
        if (scrimEff > .02) {
          const sx = bounds.x, sy = bounds.y, sw2 = bounds.w, sh2 = bounds.h;
          const wd = 1 - smooth(.3, .7, pc);
          drawScrim(g, scrimDark, sx, sy, sw2, sh2, scrimEff * wd);
          drawScrim(g, scrimLight, sx, sy, sw2, sh2, scrimEff * (1 - wd));
        }

        g.textBaseline = 'alphabetic';
        const oldA = succ ? 1 - eo(norm(sT, .08, .4)) : 1;
        // транскрипт + ответ
        let yy = top;
        if (textual) gh = { t, trL: null, rL: null };
        if (trL && oldA > .01) {
          const tl = m.transcript.text.length; if (tl < trLen) trShown = tl; trLen = tl;
          trShown = Math.min(tl, trShown + dt * 70); if (st !== 'listening' || m.transcript.final) trShown = tl;
          const shownVis = Math.max(0, trShown - trDrop);
          g.globalAlpha = .5 * oldA; g.fillStyle = css(ink[0], 1); g.fillRect(x0, yy + 3, 1, trN * 18 - 6); g.globalAlpha = 1;
          if (gh) { gh.trL = trL; gh.trY = yy; gh.trN = trN; gh.x0 = x0; }
          L.text.revealLines(g, trL, x0 + 10, yy + 13, 18, shownVis + 5 + trN, { font: fTr, color: ink[2], alpha: oldA, fade: 5, dy: 2 });
          yy += trN * 18 + (rL ? 12 : 0);
        } else if (trL) yy += trN * 18 + (rL ? 12 : 0);
        if (rL && oldA > .01) {
          if (gh) { gh.rL = rL; gh.rY = yy; gh.x0 = x0; gh.fw = fw; }
          if (HAS_LS) g.letterSpacing = '-0.4px';
          L.text.revealLines(g, rL, x0, yy + 24, 32, st === 'speaking' ? rE : 1e6, { font: fReply, color: ink[0], alpha: oldA, fade: 6, dy: 3, lineAlpha: rTrunc ? (i, n) => (i === n - 1 ? .6 : 1) : null });
          if (HAS_LS) g.letterSpacing = '0px';
        }
        if ((st === 'pending_send' || st === 'alarm') && gh && m.stateT < .16 && gh.t > t - 1) {
          const ga = 1 - eo(m.stateT / .14);
          if (gh.trL) { g.globalAlpha = .5 * ga; g.fillStyle = css(ink[0], 1); g.fillRect(gh.x0, gh.trY + 3, 1, gh.trN * 18 - 6); g.globalAlpha = 1;
            L.text.revealLines(g, gh.trL, gh.x0 + 10, gh.trY + 13, 18, 1e6, { font: fTr, color: ink[2], alpha: ga, dy: 0 }); }
          if (gh.rL) { if (HAS_LS) g.letterSpacing = '-0.4px'; L.text.revealLines(g, gh.rL, gh.x0, gh.rY + 24, 32, 1e6, { font: fReply, color: ink[0], alpha: ga, dy: 0 }); if (HAS_LS) g.letterSpacing = '0px'; }
        }
        if (st === 'pending_send') {
          const e = eo((m.stateT - .12) / .22), dy = 5 * (1 - e);
          L.icons.draw(g, 'send', x0, top + dy - 1, 14, css(acc, 1), 1.5);
          txt(g, 'TELEGRAM · ' + m.pending.to.toUpperCase(), x0 + 22, top + 11 + dy, fPH, css(ink[1], 1), e, 1.7);
          if (HAS_LS) g.letterSpacing = '0px';
          L.text.revealLines(g, pmL, x0, top + 28 + 24 + dy, 32, 1e6, { font: pf(fw), color: ink[0], alpha: e, dy: 0 });
          txt(g, m.pending.remaining.toFixed(1), xe, yL - 20 + dy, bigF, css(ink[0], 1), e, -.9, 'right');
        }
        if (st === 'alarm') {
          const e = eo((m.stateT - .12) / .22);
          if (HAS_LS) g.letterSpacing = '-0.4px';
          txt(g, m.alarm.label, x0, yL - 16 - 8 + 5 * (1 - e), fReply, css(ink[0], 1), e);
          if (HAS_LS) g.letterSpacing = '0px';
        }
        if (succ) {
          const e = eo(norm(sT, .36, .62)), lab = m.success.label || '';
          if (e > .01) {
            if (HAS_LS) g.letterSpacing = '-0.4px';
            const shown = lab.length * e + 5, ly = yL - 16 - 8 + 6 * (1 - e);
            L.text.revealLines(g, [lab], x0, ly, 32, shown, { font: fReply, color: ink[0], alpha: 1, fade: 4, dy: 3 });
            if (m.success.sub) txt(g, m.success.sub, x0 + L.text.measure(g, lab, fReply) + 14, ly, fTr, css(ink[1], 1), e);
            if (HAS_LS) g.letterSpacing = '0px';
          }
        }

        // ---------- ватерлиния ----------
        const ly0 = yL;      // целочисленная линия
        const baseCol = css(ink[0], 1);
        const wD = wt.searching, wLw = wt.listening, wSp = wt.speaking, wTh = wt.thinking, wPd = wt.pending_send, wAl = wt.alarm, wSc = wt.success;
        // success: геометрия линии
        let lineX = x0, lineLen = w;
        if (succ) { const e = eio(norm(sT, .08, .4)); lineX = x0 + w * e; lineLen = w - w * e; }
        const succImp = succ ? (sT < .1 ? eo(sT / .1) : (1 - eo(norm(sT, .1, .22)))) : 0;
        // база
        let baseA = lerp(.5, .72, pc) * (1 - wD * .98);
        if (wPd > .01) baseA = .5;
        if (baseA > .01 && lineLen > .5) {
          if (succ) { g.fillStyle = css(mixc(ink[0], accOf('success'), succImp, [0, 0, 0]), lerp(.5, 1, succImp)); }
          else g.fillStyle = css(ink[0], baseA * (1 - wAl));
          const lh = succ ? 1 + .5 * succImp : 1;
          g.fillRect(lineX, ly0 - (lh - 1) / 2, lineLen, lh);
        }
        // searching: пунктир
        if (wD > .01) {
          g.save(); g.setLineDash([3, 5]); g.lineDashOffset = 48 * t; g.strokeStyle = css(acc, 1); g.globalAlpha = .85 * wD; g.lineWidth = 1;
          g.beginPath(); g.moveTo(x0, ly0 + .5); g.lineTo(xe, ly0 + .5); g.stroke(); g.restore();
          for (let i = 0; i < 2; i++) { const ph = ((t / 1.6 + i * .5) % 1 + 1) % 1; g.globalAlpha = .5 * (1 - ph) * wD; g.strokeStyle = css(acc, 1); g.lineWidth = 1; g.beginPath(); g.arc(xe, ly0 + .5, lerp(5, 20, eo(ph)), 0, TAU); g.stroke(); }
          g.globalAlpha = 1;
        }
        // listening: волна у правого конца
        ampL.target = .5 + 8.5 * lv; ampS.target = 1 + 10 * lv; haloS.target = lv; ampL.step(dt); ampS.step(dt); haloS.step(dt);
        if (wLw > .01) {
          const xa = Math.max(x0, xe - 120);
          waveStroke(g, xa, xe, xe - 120, 120, ly0, Math.max(0, ampL.pos), (u, x) => { const q = clamp((x - (xe - 120)) / 120, 0, 1); return Math.pow(q, 1.5); }, .21, .37, 2.4, 3.7, t, css(acc, 1), wLw, 1.25);
        }
        if (wSp > .01) {
          waveStroke(g, x0, xe, x0, w, ly0, Math.max(0, ampS.pos), (u) => Math.pow(Math.max(0, Math.sin(Math.PI * clamp(u, 0, 1))), .8), .14, .29, 2.0, 3.1, t, css(acc, 1), .9 * wSp, 1.25);
        }
        // thinking: бегущий сегмент
        if (wTh > .01) {
          const ph = tri(t / 1.7 * .5), p = eio(ph), edge = Math.min(p, 1 - p) * 2, segW = lerp(24, 56, smooth(0, .25, edge));
          const sx = x0 + (w - segW) * p;
          const gr = g.createLinearGradient(sx, 0, sx + segW, 0); const dirR = tri(t / 1.7 * .5 + .0001) > 0; // хвост всегда позади движения
          const movingRight = ((t / 1.7 * .5) % 1) < .5;
          gr.addColorStop(movingRight ? 0 : 1, css(acc, 0)); gr.addColorStop(movingRight ? 1 : 0, css(acc, 1));
          g.globalAlpha = wTh; g.fillStyle = gr; g.fillRect(sx, ly0, segW, 1); g.globalAlpha = 1;
        }
        // pending: шкала отсчёта
        if (wPd > .01 && st === 'pending_send') {
          const fr = clamp(m.pending.remaining / m.pending.total, 0, 1), hot = 1 - smooth(.7, 1, m.pending.remaining);
          const pc2 = mixc(acc, accOf('alarm'), hot, [0, 0, 0]);
          g.globalAlpha = wPd; g.fillStyle = css(pc2, 1); g.fillRect(x0, ly0 - .5, w * fr, 2); g.globalAlpha = 1;
          headX = x0 + w * fr; headC = pc2;
        }
        // alarm: пульсирующая линия
        let alP = 0;
        if (wAl > .01) {
          alP = smooth(0, 1, Math.abs(Math.sin(t * Math.PI / 1.1)));
          const lh = 1 + alP; g.globalAlpha = wAl * lerp(.5, 1, alP); g.fillStyle = css(acc, 1); g.fillRect(x0, ly0 + .5 - lh / 2, w, lh); g.globalAlpha = 1;
        }

        // ---------- точка/индикатор на конце ----------
        let dx = xe, dr = 2.5, glowOn = 1;
        if (st === 'pending_send') dx = headX === undefined ? xe : headX;
        if (succ) { dx = xe; }
        const dotA = succ ? 0 : 1;
        if (!succ) {
          let r = 2.5;
          r += wTh * .5 * Math.sin(t * TAU / 1.9) + wSp * 2 * lv + wAl * (.5 + 3.5 * alP);
          r = Math.max(1.5, r);
          const dcy = ly0 + .5;
          if (wD < .98 && wLw + wSp > .01) { const hr = 5 + 9 * haloS.pos; g.globalAlpha = .45 * (1 - lv * .6) * clamp(wLw + wSp, 0, 1); g.strokeStyle = css(acc, 1); g.lineWidth = 1; g.beginPath(); g.arc(dx, dcy, hr, 0, TAU); g.stroke(); g.globalAlpha = 1; }
          if (wAl > .01) { g.globalAlpha = .6 * (1 - alP) * wAl; g.strokeStyle = css(acc, 1); g.lineWidth = 1; g.beginPath(); g.arc(dx, dcy, lerp(6, 16, alP), 0, TAU); g.stroke(); g.globalAlpha = 1; }
          if (pc < .5 || true) {
            const ga = .22 * (1 - pc);
            if (ga > .01) { const rg = g.createRadialGradient(dx, dcy, 0, dx, dcy, 14); rg.addColorStop(0, css(accD, ga)); rg.addColorStop(1, css(accD, 0)); g.fillStyle = rg; g.fillRect(dx - 14, dcy - 14, 28, 28); }
          }
          g.fillStyle = css(acc, 1); g.beginPath(); g.arc(dx, dcy, r, 0, TAU); g.fill();
        } else {
          // success: точка → кольцо, галочка
          const dcy = ly0 + .5, sc = accOf('success');
          const imp = sT < .1 ? eo(sT / .1) : 1 - eo(norm(sT, .1, .22));
          const grow = eo(norm(sT, .28, .52)), pulse = sT >= .62 && sT < .82 ? Math.sin(Math.PI * (sT - .62) / .2) : 0;
          const R = lerp(2.5 + 1.5 * imp, 11, grow) + 2 * pulse * L.springEase(norm(sT, .62, .82), .55, 12) * 0 + 2 * pulse;
          const fade = 1 - .3 * eo(norm(sT, .82, 1));
          const cc = mixc(sc, ink[0], .3 * eo(norm(sT, .82, 1)), [0, 0, 0]);
          if (grow < .5) { g.fillStyle = css(sc, 1); g.beginPath(); g.arc(dx, dcy, R * (1 - grow * 1.2), 0, TAU); g.fill(); }
          if (grow > 0) { g.strokeStyle = css(cc, 1); g.lineWidth = 1.5; g.lineCap = 'round'; g.beginPath(); g.arc(dx - 12 * (1 - grow) * 0, dcy, R, -Math.PI / 2, -Math.PI / 2 + TAU * grow); g.stroke(); }
          const cp = eo(norm(sT, .4, .68)); if (cp > 0) L.icons.draw(g, 'check', dx - 6, dcy - 6, 12, css(cc, 1), 1.75, cp);
        }

        // ---------- метка и числа под линией ----------
        const by = yL + 15, labA = succ ? 1 : 1;
        const dotCol = css(acc, 1);
        const labX = x0 + 12;
        if (st !== 'pending_send') {
          const drawLab = (s, dy, a) => { g.globalAlpha = a; g.fillStyle = dotCol; g.beginPath(); g.arc(x0 + 2.5, by - 3.5 + dy, 2, 0, TAU); g.fill(); g.globalAlpha = 1; txt(g, s, labX, by + dy, fLab, css(ink[1], 1), a, 1.68); };
          if (labT < .24 && labPrev) { const e1 = eo(norm(labT, 0, .11)), e2 = eo(norm(labT, .09, .24)); drawLab(labPrev, -3 * e1, 1 - e1); drawLab(labCur, 3 * (1 - e2), e2); }
          else drawLab(labCur, 0, 1);
          if (st === 'thinking') txt(g, m.stateT.toFixed(1) + 'с', xe, by, fNum, css(ink[1], 1), 1, 0, 'right');
        } else {
          const e = eo((m.stateT - .08) / .22), kw = L.text.measure(g, 'Alt', fPH) + 12, hy = by;
          for (let i = 0; i < 2; i++) {
            const kx = x0 + i * (kw + 4); g.globalAlpha = e; g.strokeStyle = css(ink[0], .4); g.lineWidth = 1;
            g.beginPath(); L.roundRect(g, kx + .5, hy - 11.5, kw - 1, 16, 4); g.stroke(); g.globalAlpha = 1;
            txt(g, 'Alt', kx + 6, hy, fPH, css(ink[1], 1), e);
          }
          txt(g, 'Два Alt — отправить, удержать и сказать «отмена»', x0 + 2 * kw + 14, hy, fHint, css(ink[1], 1), e);
        }
        return bounds;
      },
      destroy() { }
    };
  }
});
