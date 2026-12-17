/* C2 «Optic Glass» — стеклянная лозенга с утопленной линзой-орбом. Одна поверхность, один источник света. */
EolStudio.register({
  id: 'c2', title: 'Optic Glass', tagline: 'Стеклянная лозенга с линзой-орбом, свет линзы живёт в теле',
  qt: 'QPainter: основа/кромки/свет — QPainterPath(addRoundedRect r=44) + QLinearGradient/QRadialGradient под setClipPath. Линза — OrbFBO look «lens» (≤96px GL) → drawImage в круг-клипе R=32. Кэш QPixmap: основа+кромка+внутренняя тень (ключ w,h шагом 8px), тени 9-slice, гнездо линзы, каустика. Динамика кадра: радиальный свет (меняем только alpha stop), кольца, текст.',
  cost: 'GL-орб 72px ≈0.4–0.8 мс GPU + 2D-слои ≈0.5 мс CPU. 60 fps в активных состояниях, 30 fps для thinking, в паузе 0. Backdrop-blur не используется — qtSafe по построению.',
  size: { w: 640, h: 168 },
  create(env) {
    const L = env.lib, F = L.FONT;
    const clamp = L.clamp, lerp = L.lerp, smooth = L.smooth, Spring = L.Spring, mixc = L.mix, rgba = L.rgba;
    const eo = L.easeOutCubic, eio = L.easeInOutCubic;
    const norm = (t, a, b) => clamp((t - a) / (b - a), 0, 1);
    const hex = h => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
    const PAL = {
      listening: ['#2FE0E6', '#3A74FF'], thinking: ['#AD7BFF', '#FF6BC1'], searching: ['#2EA8FF', '#8F61FF'],
      speaking: ['#FF9438', '#FF4D75'], success: ['#3EE6A6', '#B8FFE0'], pending_send: ['#2AABEE', '#5B7CFF'], alarm: ['#FF5A4F', '#FFB02E']
    };
    const P1 = {}, P2 = {}; for (const k in PAL) { P1[k] = hex(PAL[k][0]); P2[k] = hex(PAL[k][1]); }
    const NAME = { listening: 'СЛУШАЮ', thinking: 'ДУМАЮ', searching: 'ИЩУ', speaking: 'ГОВОРЮ', success: 'ГОТОВО', pending_send: 'TELEGRAM', alarm: 'ТАЙМЕР' };
    const T1 = '#F7F9FD', T2 = '#BAC2D3', TTR = '#AAB3C7';
    const fReply = '500 19px ' + F.display, fTr = '400 13px ' + F.ui, fLab = '600 11px ' + F.ui, fSucc = '600 19px ' + F.display;
    const fSub = '400 12px ' + F.ui, fPM = '400 17px ' + F.display, fPH = '600 13px ' + F.ui, fNum = '300 28px ' + F.ui, fKey = '500 11px ' + F.mono, fAl = '600 19px ' + F.display;
    const HAS_LS = typeof CanvasRenderingContext2D !== 'undefined' && 'letterSpacing' in CanvasRenderingContext2D.prototype;
    const TAU = 6.2832;

    const orb = env.orb ? env.orb({ size: 80, look: 'lens' }) : null;
    const sw = new Spring(360, 300, 28), sh = new Spring(88, 340, 30);
    const glowS = new Spring(.1, 260, 26), scaleS = new Spring(1, 420, 24), radS = new Spring(1, 200, 24);
    let init = false, cur = '', grpCur = '', labPrev = '', labCur = '', labT = 9, kickT = 9, cw = 360, trShown = 0, trLen = 0, prevSt = '';
    let memoTr = { key: '', lines: null, drop: 0 };
    let ghost = null, ghostT = 9, lastP = null;
    const PA = { grp: '', label: '', trL: null, trN: 0, trDrop: 0, rL: null, rN: 0, rE: 0, rVis: 0, rTrunc: false, off: 0, trShown: 0 };
    const PB = { grp: '', label: '', trL: null, trN: 0, trDrop: 0, rL: null, rN: 0, rE: 0, rVis: 0, rTrunc: false, off: 0, trShown: 0 };

    function txt(g, s, x, y, font, col, a, ls, align) {
      if (a <= .003) return;
      g.font = font; g.fillStyle = col; g.globalAlpha = a; g.textAlign = align || 'left'; g.textBaseline = 'alphabetic';
      if (ls && HAS_LS) g.letterSpacing = ls + 'px';
      g.fillText(s, x, y);
      if (ls && HAS_LS) g.letterSpacing = '0px';
      g.globalAlpha = 1;
    }
    function lw(g, s, font) { return L.text.measure(g, s, font); }
    function effShown(lines, S) {
      let rem = S, E = 0;
      for (let i = 0; i < lines.length; i++) { const n = lines[i].length; if (rem <= n) { E += Math.max(0, rem); return E; } E += n; rem -= n + 1; if (rem <= 0) return E; }
      return E;
    }
    function balance(g, s, font, maxW, maxL) {
      let ls = L.text.wrap(g, s, font, maxW, maxL); const n = ls.length; if (n < 2) return ls;
      for (let w = maxW - 12; w > maxW * .5; w -= 12) { const t2 = L.text.wrap(g, s, font, w, maxL); if (t2.length !== n || t2[n - 1].slice(-1) === '…') break; ls = t2; }
      return ls;
    }
    const roundedPath = (g, x, y, w, h, r) => { g.beginPath(); L.roundRect(g, x, y, w, h, r); };
    const ceil8 = v => Math.ceil(v / 8) * 8;

    function drawColumn(g, P, tx, y0, a, dy, acc, m) {
      if (a <= .004) return;
      let y = y0 + P.off + dy;
      if (P.grp === 'lab') {
        // метка + (транскрипт)
        const ly = y + 12;
        const la = a * (P.labA === undefined ? 1 : P.labA), ldy = P.labDy || 0;
        if (P.label) { g.globalAlpha = la; g.fillStyle = rgba(acc, 1); g.beginPath(); g.arc(tx + 2, ly - 4 + ldy, 2, 0, TAU); g.fill(); g.globalAlpha = 1; }
        txt(g, P.label, tx + 12, ly + ldy, fLab, T2, la, 1.32);
        if (P.trL) L.text.revealLines(g, P.trL, tx, ly + 6 + 13, 18, P.trShown + 5 + P.trN, { font: fTr, color: TTR, alpha: a * .95, fade: 5, dy: 2 });
      } else if (P.grp === 'speak') {
        if (P.trL) { L.text.revealLines(g, P.trL, tx, y + 13, 18, 1e6, { font: fTr, color: TTR, alpha: a * .95, fade: 5, dy: 2 }); y += P.trN * 18 + 8; }
        if (P.rL) L.text.revealLines(g, P.rL, tx, y + 19, 26, P.rS, { font: fReply, color: T1, alpha: a, fade: 6, dy: 3, lineAlpha: P.rTrunc ? (i, n) => (i === n - 1 ? .6 : 1) : null });
      }
    }

    return {
      draw(g, m) {
        const W = m.W, H = m.H, dpr = m.dpr || 1, t = m.t, dt = clamp(m.dt || .016, 0, .05);
        const st = m.state, bottom = H - 24, sT = st === 'success' ? m.success.t : 0, succ = st === 'success';
        const luma = m.bg ? m.bg.luma : .3, kL = smooth(.3, .62, luma);
        const bgc = m.bg ? m.bg.rgb : [20, 20, 20];
        const grp = (st === 'listening' || st === 'thinking' || st === 'searching') ? 'lab' : st === 'speaking' ? 'speak' : st;
        const blend = m.blend === undefined ? 1 : m.blend;
        const lv = Math.pow(clamp(m.level || 0, 0, 1), .8);

        if (st !== cur) {
          if (cur) { labPrev = labCur; labT = 0; if (st === 'listening' && cur === 'thinking') kickT = 0; }
          labCur = NAME[st]; if (!cur) labT = 9; prevSt = cur || st; cur = st;
        }
        labT += dt; kickT += dt;
        const acc1 = mixc(P1[m.prevState] || P1[st], P1[st], blend, [0, 0, 0]), acc2 = mixc(P2[m.prevState] || P2[st], P2[st], blend, [0, 0, 0]);

        // ---------- контент ----------
        const P = (lastP === PA) ? PB : PA; // двойной буфер для ghost
        P.grp = grp; P.label = labCur; P.labA = 1; P.labDy = 0;
        if (labT < .24 && labPrev && labPrev !== labCur) { const e2 = eo(norm(labT, .1, .24)); P.labA = e2; P.labDy = 3 * (1 - e2); } P.trL = null; P.trN = 0; P.rL = null; P.rN = 0; P.rVis = 0; P.rE = 0; P.rTrunc = false; P.rS = 0;
        const showTr = m.showTranscript && m.transcript && m.transcript.text && (grp === 'lab' || grp === 'speak' || succ);
        if (showTr) {
          const key = m.transcript.text;
          if (memoTr.key !== key) {
            const all = L.text.wrap(g, key, fTr, 500, 12);
            if (all.length > 2) { let d = 0; for (let i = 0; i < all.length - 2; i++) d += all[i].length + 1; memoTr = { key, lines: ['…' + all[all.length - 2], all[all.length - 1]], drop: d }; }
            else memoTr = { key, lines: all, drop: 0 };
          }
          P.trL = memoTr.lines; P.trN = P.trL.length; P.trDrop = memoTr.drop;
          const tl = key.length; if (tl < trLen) trShown = tl; trLen = tl;
          trShown = Math.min(tl, trShown + dt * 70); if (st !== 'listening' || m.transcript.final) trShown = tl;
          P.trShown = Math.max(0, trShown - P.trDrop);
        }
        const rText = m.reply && m.reply.text;
        if ((st === 'speaking' || succ) && rText) {
          P.rL = L.text.wrap(g, rText, fReply, 508, 4); P.rN = P.rL.length;
          P.rS = st === 'speaking' ? m.reply.shown : 1e6;
          P.rE = effShown(P.rL, P.rS); P.rTrunc = P.rL[P.rN - 1].slice(-1) === '…';
          let a2 = 0; for (let i = 0; i < P.rN; i++) { if (P.rE > a2) P.rVis = i + 1; a2 += P.rL[i].length; }
          if (st === 'speaking') P.rVis = Math.max(1, P.rVis);
          P.rS = P.rS >= 1e5 ? 1e6 : P.rE;
        }
        // ---------- размеры ----------
        let need = 0;
        if (P.trL) { for (let i = 0; i < P.trN; i++) need = Math.max(need, lw(g, P.trL[i], fTr)); }
        if (P.rL) {
          let a2 = 0;
          for (let i = 0; i < P.rVis; i++) {
            const full = lw(g, P.rL[i], fReply); let w2 = full;
            if (st === 'speaking' && P.rE < a2 + P.rL[i].length) w2 = Math.min(full, lw(g, P.rL[i].slice(0, Math.max(0, Math.ceil(P.rE - a2))), fReply) + 64);
            need = Math.max(need, w2); a2 += P.rL[i].length;
          }
        }
        let tw, th, pmL = null, succLabW = 0;
        if (st === 'pending_send') {
          pmL = balance(g, m.pending.text, fPM, 324, 3);
          tw = 520; th = Math.max(136, ceil8(92 + 24 * pmL.length));
        } else if (st === 'alarm') { tw = 400; th = 88; }
        else if (succ && sT >= .36) {
          succLabW = lw(g, m.success.label || '', fSucc); const sub = m.success.sub ? lw(g, m.success.sub, fSub) : 0;
          tw = clamp(ceil8(100 + Math.max(succLabW, sub) + 32), 288, 640); th = 88;
        } else {
          const streaming = (m.reply && m.reply.streaming) || (m.transcript && !m.transcript.final && st === 'listening');
          const nw = clamp(Math.round((100 + need + 32) / 8) * 8, 360, 640);
          if (nw > cw + 8 || (!streaming && Math.abs(nw - cw) > 8)) cw = nw;
          if (grp === 'lab' && !P.trL && !streaming) cw = 360;
          tw = cw;
          let ch = 0;
          if (grp === 'lab') ch = 16 + (P.trL ? 6 + P.trN * 18 : 0);
          else if (grp === 'speak') ch = (P.trL ? P.trN * 18 + 8 : 0) + P.rVis * 26;
          th = Math.max(88, ceil8(20 + ch + 20));
        }
        if (!init || m.vis < .04) { sw.snap(tw); sh.snap(th); cw = tw; init = true; }
        if (!(succ && sT < .36)) { sw.target = tw; sh.target = th; }
        sw.step(dt); sh.step(dt);
        const w = 2 * Math.round(sw.pos / 2), h = Math.max(80, Math.round(sh.pos * dpr) / dpr);
        const x0 = Math.round((W - w) / 2), y0 = Math.round((bottom - h) * dpr) / dpr;
        const rad = h > 160 ? 36 : 44;
        const bounds = { x: x0, y: y0, w, h, r: rad };
        const cx = x0 + 44, cy = y0 + 44, tx = x0 + 100;
        // вертикальное положение блока
        {
          let ch = 0; const eg = succ ? (P.rL ? 'speak' : 'lab') : grp;
          if (eg === 'lab') ch = 16 + (P.trL ? 6 + P.trN * 18 : 0);
          else if (eg === 'speak') ch = (P.trL ? P.trN * 18 + 8 : 0) + Math.max(1, P.rVis) * 26;
          P.off = Math.max(20, (h - ch) / 2);
          if (eg === 'lab' && !P.trL) P.off = 44 - 8; // метка по центру линзы
        }

        // ---------- свет/масштаб линзы ----------
        const pulseA = smooth(0, 1, Math.abs(Math.sin(t * Math.PI / .9)));
        let gT = .1, sc = 1, rT = 1;
        if (st === 'listening') { gT = .1 + .12 * lv; sc = 1 + .07 * lv + .012 * Math.sin(t * TAU / 3.2); rT = 1; }
        else if (st === 'thinking') { gT = .09 + .02 * Math.sin(t * 2.2); sc = 1 + .02 * Math.sin(t * TAU / 1.9); }
        else if (st === 'searching') { gT = .1; }
        else if (st === 'speaking') { gT = .12 + .14 * lv; sc = 1 + .09 * lv; rT = (150 + 50 * lv) / 170; }
        else if (st === 'pending_send') { gT = .1; sc = 1 + .01 * Math.sin(t * 2.4); }
        else if (st === 'alarm') { gT = .1 + .16 * smooth(0, 1, Math.abs(Math.sin(t * Math.PI / .9))); sc = 1 + .08 * smooth(0, 1, Math.abs(Math.sin(t * Math.PI / .9))); }
        else if (succ) {
          gT = sT < .12 ? lerp(.1, .26, eo(sT / .12)) : sT < .8 ? lerp(.26, .14, eo(norm(sT, .12, .6))) : lerp(.14, .08, eo(norm(sT, .8, 1)));
          const pre = eo(norm(sT, 0, .06)), x = norm(sT, .06, .38);
          sc = x <= 0 ? 1 - .08 * pre : .92 + .08 * L.springEase(x, .5, 12);
        }
        if (kickT < .22) sc *= lerp(.94, 1, L.easeOutBack(kickT / .22, 1.4));
        glowS.target = gT; scaleS.target = sc; radS.target = rT;
        const glowK = Math.max(0, glowS.step(dt)), lsc = scaleS.step(dt), rsc = radS.step(dt);

        // ---------- тени ----------
        g.save();
        const sa = lerp(1, .6, kL);
        L.shadow(g, bounds, { y: 10, blur: 26, alpha: .46 * sa, spread: -6 });
        L.shadow(g, bounds, { y: 14, blur: 38, alpha: .32 * sa, spread: -12 });
        // ambient от линзы
        if ((st === 'speaking' || st === 'listening') && kL < .5) {
          const ea = .12 * clamp(lv * 1.4 + .15, 0, 1) * (1 - kL * 2);
          g.save(); g.translate(x0 + w / 2, y0 + h + 4); g.scale(1, 16 / 110);
          const eg = g.createRadialGradient(0, 0, 0, 0, 0, 110 + 40 * lv); eg.addColorStop(0, rgba(acc1, ea)); eg.addColorStop(1, rgba(acc1, 0));
          g.fillStyle = eg; g.beginPath(); g.arc(0, 0, 110 + 40 * lv, 0, TAU); g.fill(); g.restore();
        }
        // внешний обод
        g.lineWidth = 1;
        g.strokeStyle = 'rgba(255,255,255,' + (.06 * (1 - kL)).toFixed(3) + ')'; roundedPath(g, x0 - .5, y0 - .5, w + 1, h + 1, rad + .5); g.stroke();
        if (kL > .01) { g.strokeStyle = 'rgba(10,16,32,' + (.35 * kL).toFixed(3) + ')'; roundedPath(g, x0 - .5, y0 - .5, w + 1, h + 1, rad + .5); g.stroke(); }

        // ---------- основа ----------
        const envK = .18 * (1 - kL);
        const bt = [0, 0, 0], bb = [0, 0, 0], T0 = [20, 25, 38], B0 = [14, 18, 28];
        for (let i = 0; i < 3; i++) { bt[i] = Math.min(42, lerp(T0[i], bgc[i] * .3, envK)); bb[i] = Math.min(42, lerp(B0[i], bgc[i] * .3, envK)); }
        const bg = g.createLinearGradient(0, y0, 0, y0 + h); const ba = lerp(.94, .985, kL); bg.addColorStop(0, rgba(bt, ba)); bg.addColorStop(1, rgba(bb, ba));
        g.fillStyle = bg; roundedPath(g, x0, y0, w, h, rad); g.fill();

        g.save(); roundedPath(g, x0, y0, w, h, rad); g.clip();
        // свет линзы
        {
          let gx = cx; if (st === 'searching') gx = cx + 24 * Math.sin(t * TAU / 3.2);
          const R0 = 170 * rsc;
          const rg = g.createRadialGradient(gx, cy, 0, gx, cy, R0);
          rg.addColorStop(0, rgba(acc1, glowK * 1.0)); rg.addColorStop(56 / 170, rgba(acc1, glowK * .42)); rg.addColorStop(84 / 170, rgba(acc1, glowK * .24)); rg.addColorStop(1, rgba(acc1, 0));
          g.globalCompositeOperation = 'lighter'; g.fillStyle = rg; g.fillRect(x0, y0, w, h); g.globalCompositeOperation = 'source-over';
        }
        // верхний свет
        const tg = g.createLinearGradient(0, y0, 0, y0 + .45 * h); tg.addColorStop(0, 'rgba(255,255,255,.08)'); tg.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = tg; g.fillRect(x0, y0, w, .45 * h);
        // внутренняя тень снизу
        const ig = g.createLinearGradient(0, y0 + h * .7, 0, y0 + h); ig.addColorStop(0, 'rgba(0,0,0,0)'); ig.addColorStop(1, 'rgba(0,0,0,.30)');
        g.fillStyle = ig; g.fillRect(x0, y0 + h * .7, w, h * .3);
        // каустика под линзой
        {
          g.save(); g.translate(cx, y0 + h - 10); g.scale(1, .12);
          const cg = g.createRadialGradient(0, 0, 0, 0, 0, 60); cg.addColorStop(0, rgba(acc2, .18)); cg.addColorStop(1, rgba(acc2, 0));
          g.fillStyle = cg; g.beginPath(); g.arc(0, 0, 60, 0, TAU); g.fill(); g.restore();
        }
        // кольца от гнезда (внутри стекла)
        const ringsOut = (n, r0, r1, a0, per, ph0) => {
          for (let i = 0; i < n; i++) { const ph = ((t / per + i * ph0) % 1 + 1) % 1; const e = eo(ph); g.globalAlpha = a0 * (1 - ph); g.strokeStyle = rgba(acc1, 1); g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, lerp(r0, r1, e), 0, TAU); g.stroke(); }
          g.globalAlpha = 1;
        };
        if (st === 'searching') ringsOut(2, 40, 66, .35, 1.8, .5);
        else if (st === 'alarm') ringsOut(2, 40, 66, .4, 1.1, .5);
        else if (st === 'speaking' && lv > .02) {
          for (let i = 0; i < 3; i++) { const ph = (t * .9 + i / 3) % 1; g.globalAlpha = .28 * (1 - ph) * lv; g.strokeStyle = rgba(acc1, 1); g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, 40 + 50 * ph, 0, TAU); g.stroke(); }
          g.globalAlpha = 1;
        } else if (succ && sT >= .6 && sT < .8) {
          const x = (sT - .6) / .2; g.globalAlpha = .5 * (1 - x); g.strokeStyle = rgba(acc1, 1); g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, lerp(36, 60, eo(x)), 0, TAU); g.stroke(); g.globalAlpha = 1;
        }
        g.restore(); // клип основы

        // ---------- кромка ----------
        {
          let aK = lerp(1, .8, kL);
          const bright = (st === 'listening' ? .2 * lv : 0) + (st === 'speaking' ? .1 * lv : 0);
          const rg2 = g.createLinearGradient(x0, y0, x0 + w, y0 + h);
          const A = v => Math.min(.55, (v + bright * (v > .1 ? 1 : .5))) * aK;
          rg2.addColorStop(0, 'rgba(255,255,255,' + A(.55) + ')'); rg2.addColorStop(.35, 'rgba(255,255,255,' + A(.18) + ')');
          rg2.addColorStop(.65, 'rgba(255,255,255,' + A(.06) + ')'); rg2.addColorStop(1, 'rgba(255,255,255,' + A(.22) + ')');
          g.lineWidth = 1; g.strokeStyle = rg2; roundedPath(g, x0 + .5, y0 + .5, w - 1, h - 1, rad - .5); g.stroke();
          g.strokeStyle = 'rgba(255,255,255,.05)'; roundedPath(g, x0 + 1.5, y0 + 1.5, w - 3, h - 3, rad - 1.5); g.stroke();
          let fa = 0, fc = acc1;
          if (succ) fa = (sT < .12 ? .7 * eo(sT / .12) : .7 * (1 - eo(norm(sT, .12, .5))));
          if (st === 'alarm') fa = .5 * smooth(0, 1, Math.abs(Math.sin(t * Math.PI / .9)));
          if (fa > .01) { g.strokeStyle = rgba(succ ? P1.success : acc1, fa); roundedPath(g, x0 + .5, y0 + .5, w - 1, h - 1, rad - .5); g.stroke(); }
        }

        // ---------- контент ----------
        g.save(); roundedPath(g, x0, y0, w, h, rad); g.clip();
        // смена группы -> ghost
        if (grp !== grpCur) {
          if (grpCur && (grp === 'pending_send' || grp === 'alarm') && lastP && (lastP.grp === 'lab' || lastP.grp === 'speak')) { ghost = lastP; ghostT = 0; }
          grpCur = grp;
        }
        ghostT += dt;
        const sw2 = m.stateT || 0;
        if (grp === 'lab' || grp === 'speak') {
          drawColumn(g, P, tx, y0, 1, 0, acc1, m);
        }
        if (ghost && ghostT < .12) drawColumn(g, ghost, tx, y0, 1 - eo(ghostT / .12), 0, acc1, m);
        // success
        if (succ) {
          const oldE = eo(norm(sT, .3, .56));
          if (oldE < .99) {
            if (P.rL || P.trL) { P.grp = P.rL ? 'speak' : 'lab'; P.label = ''; drawColumn(g, P, tx, y0, 1 - oldE, -6 * oldE, acc1, m); P.grp = 'success'; }
          }
          const e = eo(norm(sT, .36, .58)), lab = m.success.label || '', sub = m.success.sub || '';
          const ly = sub ? cy - 2 : cy + 7;
          txt(g, lab, tx, ly + 8 * (1 - e), fSucc, T1, e);
          if (sub) txt(g, sub, tx, cy + 16 + 8 * (1 - e), fSub, T2, e);
        }
        // pending
        if (st === 'pending_send') {
          const e = eo((m.stateT - .08) / .22), dy = 4 * (1 - e);
          txt(g, 'Telegram · ' + m.pending.to, tx, y0 + 20 + 13 + dy, fPH, T2, e);
          const n = pmL.length;
          L.text.revealLines(g, pmL, tx, y0 + 20 + 18 + 6 + 17 + dy, 24, 1e6, { font: fPM, color: T1, alpha: e, dy: 0 });
          // номер
          txt(g, m.pending.remaining.toFixed(1), x0 + w - 32, cy + 10 + dy, fNum, T1, e, 0, 'right');
          // hint
          const hy = y0 + h - 20 + dy, kw = lw(g, 'Alt', fKey) + 14;
          for (let i = 0; i < 2; i++) {
            const kx = tx + i * (kw + 4); g.globalAlpha = e; g.fillStyle = 'rgba(255,255,255,.07)'; g.strokeStyle = 'rgba(255,255,255,.2)'; g.lineWidth = 1;
            roundedPath(g, kx + .5, hy - 14.5, kw - 1, 18, 5); g.fill(); g.stroke(); g.globalAlpha = 1;
            txt(g, 'Alt', kx + 7, hy - 2, fKey, T2, e);
          }
          txt(g, '— отправить, удержать и сказать «отмена»', tx + 2 * kw + 14, hy - 1, fSub, T2, e);
        }
        if (st === 'alarm') {
          const e = eo((m.stateT - .08) / .22), ly = cy - 8 + (1 - e) * 4;
          g.globalAlpha = e; g.fillStyle = rgba(acc1, 1); g.beginPath(); g.arc(tx + 2, ly - 4, 2, 0, TAU); g.fill(); g.globalAlpha = 1;
          txt(g, 'ТАЙМЕР', tx + 12, ly, fLab, T2, e, 1.32);
          txt(g, m.alarm.label, tx, ly + 28, fAl, T1, e);
        }
        // метка slot для lab-группы (кросс-фейд текста метки)
        if (grp === 'lab' && labT < .12 && labPrev && labPrev !== labCur) {
          // поверх уже нарисованной новой метки: затираем нельзя, поэтому старую просто тонко растворяем выше
          const e = eo(norm(labT, 0, .11)), ly = y0 + P.off + 12;
          txt(g, labPrev, tx + 12, ly - 3 * e, fLab, T2, (1 - e) * .8, 1.32);
        }
        g.restore();
        lastP = P;

        // ---------- гнездо + линза ----------
        g.save();
        g.fillStyle = 'rgba(0,0,0,.28)'; g.beginPath(); g.arc(cx, cy, 39, 0, TAU); g.fill();
        const ng = g.createLinearGradient(0, cy - 39, 0, cy + 39); ng.addColorStop(0, 'rgba(0,0,0,.55)'); ng.addColorStop(1, 'rgba(255,255,255,.14)');
        g.strokeStyle = ng; g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, 38.5, 0, TAU); g.stroke();
        // обратный отсчёт-кольцо
        if (st === 'pending_send') {
          const fr = clamp(m.pending.remaining / m.pending.total, 0, 1), hot = 1 - smooth(.7, 1, m.pending.remaining);
          g.lineWidth = 2.5; g.lineCap = 'round'; g.strokeStyle = 'rgba(255,255,255,.12)'; g.beginPath(); g.arc(cx, cy, 42, 0, TAU); g.stroke();
          if (fr > .003) { g.strokeStyle = rgba(mixc(acc1, [255, 107, 94], hot, [0, 0, 0]), 1); g.beginPath(); g.arc(cx, cy, 42, -Math.PI / 2, -Math.PI / 2 + TAU * fr); g.stroke(); }
        }
        // линза
        const LR = 35 * lsc;
        g.save(); g.beginPath(); g.arc(cx, cy, LR, 0, TAU); g.clip();
        let ok = false;
        if (orb) { try { ok = orb.render(m, { color: acc1, color2: acc2, light: 0, progress: -1 }); } catch (e) { ok = false; } }
        if (ok) g.drawImage(orb.canvas, cx - 39.4 * lsc, cy - 39.4 * lsc, 78.8 * lsc, 78.8 * lsc);
        else {
          const lg = g.createRadialGradient(cx - 6, cy - 8, 2, cx, cy, LR); lg.addColorStop(0, rgba(mixc(acc1, [255, 255, 255], .35, [0, 0, 0]), 1)); lg.addColorStop(.55, rgba(acc1, 1)); lg.addColorStop(1, rgba(acc2, 1));
          g.fillStyle = lg; g.fillRect(cx - LR, cy - LR, LR * 2, LR * 2);
        }
        // внутренняя тень по краю
        const sg = g.createRadialGradient(cx, cy, 26 * lsc, cx, cy, LR); sg.addColorStop(0, 'rgba(0,0,0,0)'); sg.addColorStop(1, 'rgba(0,0,0,.35)');
        g.fillStyle = sg; g.fillRect(cx - LR, cy - LR, LR * 2, LR * 2);
        // блик
        g.save(); g.translate(cx - 10 * lsc, cy - 15 * lsc); g.rotate(-.5); g.scale(1, .55);
        const hg = g.createRadialGradient(0, 0, 0, 0, 0, 16 * lsc); hg.addColorStop(0, 'rgba(255,255,255,.4)'); hg.addColorStop(1, 'rgba(255,255,255,0)');
        g.fillStyle = hg; g.beginPath(); g.arc(0, 0, 16 * lsc, 0, TAU); g.fill(); g.restore();
        g.restore(); // клип линзы
        g.lineWidth = 1; g.strokeStyle = 'rgba(255,255,255,.22)'; g.beginPath(); g.arc(cx, cy, LR - .5, 0, TAU); g.stroke();
        // иконки
        if (succ) { const p = eo(norm(sT, .2, .52)); if (p > 0) L.icons.draw(g, 'check', cx - 16, cy - 16, 32, '#F4FFFA', 2.5, p); }
        if (st === 'pending_send') L.icons.draw(g, 'send', cx - 15, cy - 15, 30, '#FFFFFF', 1.8);
        g.restore();
        g.restore();
        return bounds;
      },
      destroy() { try { orb && orb.destroy && orb.destroy(); } catch (e) { } }
    };
  }
});
