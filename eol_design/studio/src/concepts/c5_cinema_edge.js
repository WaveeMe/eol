/* C5 «Cinema Edge» — кино, а не UI: крупные центрированные субтитры + одна световая линия-«кромка» как единственный индикатор.
   Нет коробок и рамок. Читаемость: адаптивные чернила (светлые/тёмные по яркости фона, гистерезис) + локальный эллиптический скрим + ореол букв. */
EolStudio.register({
  id: 'c5', title: 'Cinema Edge',
  tagline: 'Субтитры без коробки и световая кромка: голос меняет её ширину, цвет и ритм; чернила адаптируются к фону',
  qt: 'Линия: QLinearGradient по X (альфа-ленточка, DestinationIn-маска в QImage 760×120) + три прямоугольника с вертикальным гаусс-градиентом (6/14/34 px), CompositionMode_Plus на тёмном и SourceOver на светлом. Осциллограф — QPolygonF на 131 точку (QPen RoundCap, один широкий α-проход + ядро). Скрим — QRadialGradient с QTransform.scale(1,0.5), 6 стопов. Текст: QPainterPath.addText → 3 прохода strokePath (8/4/2 px, α .10/.18/.30) + fillPath вместо blur; путь строки кэшируется на смену lines, последние ~6 глифов проявления рисуются вручную. Цифры — setFeature("tnum",1) (Qt 6.7+) либо ячейки.',
  cost: 'Canvas2D, GL не нужен. ≈0.6 мс CPU/кадр (линия: 5–8 fillRect/drawImage, текст: до 4 строк × 3 прохода). Idle 30 Гц, активные анимации 60 Гц. Dirty-rect: полоса 40px вокруг bounds.',
  size: { w: 640, h: 190 },
  create(env) {
    const L = env.lib, FONT = L.FONT, text = L.text, icons = L.icons;
    const { clamp, lerp, smooth, easeOutCubic, easeInOutCubic, springEase, Spring, rgba, mix } = L;
    const TAU = Math.PI * 2;
    const CX = 380, YL = 388, RB = 366, LH_ = 120, LY0 = YL - 60;

    /* ---------- палитра ---------- */
    const STATES = ['listening', 'thinking', 'searching', 'speaking', 'success', 'pending_send', 'alarm'];
    const ACC_L = { listening: [45, 212, 191], thinking: [167, 139, 250], searching: [56, 189, 248], speaking: [255, 164, 92], success: [52, 211, 153], pending_send: [42, 171, 238], alarm: [255, 90, 60] };
    const ACC_D = { listening: [14, 159, 142], thinking: [109, 79, 224], searching: [10, 127, 194], speaking: [217, 96, 31], success: [18, 148, 95], pending_send: [14, 127, 191], alarm: [214, 58, 28] };
    const PRI = [[255, 255, 255], [11, 12, 16]], SEC = [[201, 204, 214], [58, 61, 74]], TRC = [[174, 179, 194], [86, 90, 107]];
    const lin = v => { v /= 255; return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
    const unlin = v => 255 * (v <= .0031308 ? v * 12.92 : 1.055 * Math.pow(v, 1 / 2.4) - .055);
    const mixLin = (a, b, t, o) => { for (let i = 0; i < 3; i++) o[i] = unlin(lerp(lin(a[i]), lin(b[i]), t)); return o; };
    const WHITE = [255, 255, 255];

    /* ---------- перенос: склейка предлогов, баланс «вдов» ---------- */
    const GLUE = { 'в': 1, 'к': 1, 'с': 1, 'и': 1, 'а': 1, 'о': 1, 'у': 1, 'на': 1, 'по': 1, 'за': 1, 'из': 1, 'от': 1, 'до': 1, 'не': 1, 'я': 1 };
    const wcache = new Map();
    function wrapRaw(g, str, font, maxW) {
      const words = String(str).split(/\s+/).filter(Boolean), toks = [];
      for (let i = 0; i < words.length; i++) { let tk = words[i]; while (GLUE[tk.toLowerCase()] && i + 1 < words.length) tk += ' ' + words[++i]; toks.push(tk); }
      const lines = []; let cur = '';
      for (const tk of toks) { const s = cur ? cur + ' ' + tk : tk; if (cur && text.measure(g, s, font) > maxW) { lines.push(cur); cur = tk; } else cur = s; }
      if (cur) lines.push(cur); return lines;
    }
    function wrapBal(g, str, font, maxW) {
      let lines = wrapRaw(g, str, font, maxW);
      if (lines.length > 1) {
        const n0 = lines.length;
        for (let mw = maxW - 24; mw >= 420; mw -= 24) {
          if (text.measure(g, lines[n0 - 1], font) >= .32 * text.measure(g, lines[0], font)) break;
          const l2 = wrapRaw(g, str, font, mw); if (l2.length !== n0) break; lines = l2;
        }
      }
      return lines;
    }
    function wrapFit(g, str, font, maxW, maxLines) {
      const key = font + '|' + maxW + '|' + maxLines + '|' + str, hit = wcache.get(key); if (hit) return hit;
      let lines = wrapBal(g, str, font, maxW);
      if (lines.length > maxLines) {
        let s = lines.slice(maxLines - 1).join(' ');
        while (s.length > 1 && text.measure(g, s + '…', font) > maxW) s = s.slice(0, -1).replace(/[\s,;:\-]+$/, '');
        lines = lines.slice(0, maxLines - 1); lines.push(s + '…');
      }
      if (wcache.size > 300) wcache.clear(); wcache.set(key, lines); return lines;
    }
    const fontR = fs => '600 ' + fs + 'px ' + FONT.display;
    function fitReply(g, str) {
      const opts = [[30, 40, 2], [26, 36, 3], [23, 32, 4]];
      for (let i = 0; i < 3; i++) {
        const [fs, lh, mx] = opts[i]; g.letterSpacing = (-.01 * fs) + 'px';
        const full = wrapBal(g, str, fontR(fs), 640);
        if (full.length <= mx || i === 2) { const ln = wrapFit(g, str, fontR(fs), 640, mx); g.letterSpacing = '0px'; return { lines: ln, fs, lh }; }
      }
    }

    /* ---------- состояния ---------- */
    const sp = (k, d, v) => new Spring(v, k, d);
    const sHW = sp(180, 22, 110), sTH = sp(400, 34, 2), sGN = sp(240, 26, .5), sInk = sp(120, 22, 0);
    const sW2 = sp(180, 24, 120), sTop = sp(220, 26, 370), sBot = sp(220, 26, 396);
    const sa = {}; STATES.forEach(s => sa[s] = 0);
    const accL = [45, 212, 191], accD = [14, 159, 142], fL = [0, 0, 0], fD = [0, 0, 0], tL = [45, 212, 191], tD = [14, 159, 142];
    const acc = [45, 212, 191], tmp = [0, 0, 0], tmp2 = [0, 0, 0];
    let accT = 1, lastState = '', inited = false, inkT = 0;
    let baseA = 1, presence = 0;
    const osc = new Float32Array(96); let oscAcc = 0;
    const sparks = []; let lvPrev = 0, lvPrevT = 0, sparkCool = 0;
    let rLayers = [];                                   // слои ответа (кросс-фейд)
    const T = { lines: [], fsT: 24, lh: 32, fs: sp(220, 26, 24), y: sp(220, 26, 359), vis: 0, born: false, age: 0, shown: 0, prevTxt: '', w: 0, maxLW: 0 };
    let trTxt = '', wasHidden = true, pendRem = 5;
    const lineA = [1, 1, 1, 1];

    /* ---------- вуаль для светлых страниц: почти непрозрачная, плавно растворяется по краям ---------- */
    const VE = 48, VB = 14, VS = 128;
    const sm5 = x => { x = clamp(x, 0, 1); return x * x * x * (x * (x * 6 - 15) + 10); };
    const veil = (() => {
      const c = document.createElement('canvas'); c.width = c.height = VS; const x = c.getContext('2d'), id = x.createImageData(VS, VS);
      for (let j = 0; j < VS; j++) for (let i = 0; i < VS; i++) {
        const a = sm5(Math.min(i + .5, VS - i - .5) / VE) * sm5((j + .5) / VE) * sm5((VS - j - .5) / VB), o = (j * VS + i) * 4;
        id.data[o] = id.data[o + 1] = id.data[o + 2] = 255; id.data[o + 3] = Math.round(a * 255);
      }
      x.putImageData(id, 0, 0); return c;
    })();
    function drawVeil(g, x, y, w, h, a) {
      if (a <= .003) return; const S = VS, eh = VE, et = VE, eb = VB, smw = S - 2 * eh, smh = S - et - eb;
      w = Math.max(w, 2 * eh + 2); h = Math.max(h, et + eb + 2); const mw = w - 2 * eh, mh = h - et - eb; g.globalAlpha = a;
      g.drawImage(veil, 0, 0, eh, et, x, y, eh, et); g.drawImage(veil, eh, 0, smw, et, x + eh, y, mw, et); g.drawImage(veil, S - eh, 0, eh, et, x + eh + mw, y, eh, et);
      g.drawImage(veil, 0, et, eh, smh, x, y + et, eh, mh); g.drawImage(veil, eh, et, smw, smh, x + eh, y + et, mw, mh); g.drawImage(veil, S - eh, et, eh, smh, x + eh + mw, y + et, eh, mh);
      g.drawImage(veil, 0, S - eb, eh, eb, x, y + et + mh, eh, eb); g.drawImage(veil, eh, S - eb, smw, eb, x + eh, y + et + mh, mw, eb); g.drawImage(veil, S - eh, S - eb, eh, eb, x + eh + mw, y + et + mh, eh, eb);
      g.globalAlpha = 1;
    }

    /* ---------- offscreen: слой света ---------- */
    const dprE = env.dpr || 1;
    const lc = document.createElement('canvas'); lc.width = Math.round(760 * dprE); lc.height = Math.round(LH_ * dprE);
    const lg = lc.getContext('2d');
    const gprof = [], NG = 9; for (let i = 0; i < NG; i++) { const u = (i / (NG - 1)) * 2 - 1; gprof.push([i / (NG - 1), Math.exp(-3 * u * u) * (1 - Math.pow(u, 4))]); }

    function vBloom(c, x0, x1, y, h, col, a) {
      if (a <= .003 || x1 - x0 < 1) return;
      const gr = c.createLinearGradient(0, y - h / 2, 0, y + h / 2);
      for (let i = 0; i < NG; i++) gr.addColorStop(gprof[i][0], rgba(col, a * gprof[i][1]));
      c.fillStyle = gr; c.fillRect(x0, y - h / 2, x1 - x0, h);
    }
    function blob(c, x, y, rx, ry, col, a) {
      if (a <= .003) return;
      c.save(); c.translate(x, y); c.scale(rx, ry);
      const gr = c.createRadialGradient(0, 0, 0, 0, 0, 1);
      gr.addColorStop(0, rgba(col, a)); gr.addColorStop(.35, rgba(col, a * .5)); gr.addColorStop(.7, rgba(col, a * .12)); gr.addColorStop(1, rgba(col, 0));
      c.fillStyle = gr; c.fillRect(-1, -1, 2, 2); c.restore();
    }

    return {
      draw(g, m) {
        const dt = clamp(m.dt || 1 / 60, .001, .033), t = m.t, state = m.state, dpr = m.dpr || dprE;
        const luma = m.bg ? m.bg.luma : .1, lv = clamp(m.level || 0, 0, 1);
        const snap = !inited || m.vis < .02;
        const sT = m.success ? m.success.t : 0;
        const P = m.pending, rem = P ? P.remaining : 0;

        /* ---------- чернила (гистерезис + пружина) ---------- */
        if (luma > .60) inkT = 1; else if (luma < .40) inkT = 0;
        sInk.target = inkT; if (snap) sInk.snap(inkT); sInk.step(dt);
        const ink = clamp(sInk.pos, 0, 1);
        const pri = mix(PRI[0], PRI[1], ink, [0, 0, 0]), sec = mix(SEC[0], SEC[1], ink, [0, 0, 0]), trc = mix(TRC[0], TRC[1], ink, [0, 0, 0]);

        /* ---------- акцент (линейный свет, 220 мс) ---------- */
        if (state !== lastState) {
          if (lastState && !snap) { fL[0] = accL[0]; fL[1] = accL[1]; fL[2] = accL[2]; fD[0] = accD[0]; fD[1] = accD[1]; fD[2] = accD[2]; accT = 0; } else accT = 1;
          const a = ACC_L[state] || ACC_L.listening, b = ACC_D[state] || ACC_D.listening;
          for (let i = 0; i < 3; i++) { tL[i] = a[i]; tD[i] = b[i]; }
          lastState = state;
        }
        if (accT < 1) { accT = Math.min(1, accT + dt / .22); const e = easeOutCubic(accT); mixLin(fL, tL, e, accL); mixLin(fD, tD, e, accD); }
        else for (let i = 0; i < 3; i++) { accL[i] = tL[i]; accD[i] = tD[i]; }
        mix(accL, accD, ink, acc);

        /* ---------- фазы (кросс-фейд 180 мс) ---------- */
        if (snap) STATES.forEach(s => sa[s] = s === state ? 1 : 0);
        for (const s of STATES) sa[s] = clamp(sa[s] + (s === state ? dt : -dt) / .18, 0, 1);
        const A = s => smooth(0, 1, sa[s]);

        /* ---------- осциллограф: история голоса (пакет в индекс 0, 16 мс) ---------- */
        oscAcc += dt; while (oscAcc >= .016) { oscAcc -= .016; osc.copyWithin(1, 0, 95); osc[0] = lv; }

        /* ---------- искры (onset) ---------- */
        sparkCool -= dt; if (t - lvPrevT > .08) { if (state === 'listening' && lv - lvPrev > .3 && sparkCool <= 0) { if (sparks.length >= 3) sparks.shift(); sparks.push({ age: 0 }); sparkCool = .14; } lvPrev = lv; lvPrevT = t; }
        for (let i = sparks.length - 1; i >= 0; i--) { sparks[i].age += dt; if (sparks[i].age > 1.2) sparks.splice(i, 1); }

        /* ---------- контент ---------- */
        g.letterSpacing = '0px';
        const hasTr = !!(m.showTranscript && m.transcript && m.transcript.text);
        // желаемый ответ
        let want = null;
        if (state === 'speaking' && m.reply.text) { const f = fitReply(g, m.reply.text); want = { key: 'speak', lines: f.lines, fs: f.fs, lh: f.lh, color: 0, shown: (m.reply.shown < m.reply.text.length - 1e-6) ? m.reply.shown : 1e4 }; }
        else if (state === 'pending_send' && P) {
          g.letterSpacing = '-0.26px'; const ln = wrapFit(g, P.text, fontR(26), 560, 2); g.letterSpacing = '0px';
          want = { key: 'pend', lines: ln, fs: 26, lh: 36, color: 0, shown: 1e4 };
        } else if (state === 'alarm') want = { key: 'alarm', lines: [m.alarm.label], fs: 30, lh: 40, color: 0, shown: 1e4 };
        if (snap && !wasHidden) { rLayers = []; }
        wasHidden = snap;
        let act = null;
        for (const l of rLayers) if (!l.dying && want && l.key === want.key) act = l;
        if (want && !act) { act = { key: want.key, age: snap ? 1 : -.08, dying: false, dieAge: 0 }; rLayers.push(act); }
        for (const l of rLayers) if (l !== act && !l.dying) { l.dying = true; l.dieAge = 0; }
        if (act) { act.lines = want.lines; act.fs = want.fs; act.lh = want.lh; act.shown = want.shown; }
        for (let i = rLayers.length - 1; i >= 0; i--) { const l = rLayers[i]; if (l.dying) { l.dieAge += dt; if (l.dieAge > .16) rLayers.splice(i, 1); } else l.age += dt; }
        // верх ответа (для позиции transcript)
        const nR = act ? act.lines.length : 0, lhR = act ? act.lh : 36;
        const replyTop = RB - nR * lhR;

        // transcript-слой: в listening/thinking/searching — крупная «живая» подпись, при ответе — 14px над ним
        const big = state === 'listening' || state === 'thinking' || state === 'searching';
        const small = state === 'speaking';
        const wantTr = hasTr && (big || small);
        if (wantTr) {
          const raw = m.transcript.text, fin = !!m.transcript.final || state !== 'listening';
          trTxt = '«' + raw + (fin ? '»' : '');
          T.fsT = big ? 24 : 14; T.lh = big ? 32 : 20;
          const f = (big ? 'italic 500 24px ' : 'italic 500 14px ') + FONT.ui;
          T.font = f; T.lines = wrapFit(g, trTxt, f, 600, big ? 3 : 1);
          T.yT = big ? RB - .2 * 32 : replyTop - 14 - 5;
        }
        const tvT = wantTr ? 1 : 0;
        if (snap || !T.born) { T.fs.snap(T.fsT); T.y.snap(T.yT || 359); T.born = true; if (snap) { T.vis = 0; T.age = -.08; } }
        if (!wantTr && T.vis <= .001) T.age = -.08;
        T.fs.target = T.fsT; T.y.target = T.yT || 359; T.fs.step(dt); T.y.step(dt);
        if (wantTr) { if (T.age < 0) T.age += dt; T.vis = Math.min(1, T.vis + (T.age >= 0 ? dt / .2 : 0)); } else T.vis = Math.max(0, T.vis - dt / .12);
        if (T.prevTxt !== trTxt) { if (!trTxt.startsWith(T.prevTxt.slice(0, 3)) || state !== 'listening') T.shown = state === 'listening' ? 0 : 1e4; T.prevTxt = trTxt; }
        T.shown = state === 'listening' ? Math.min(trTxt.length + 8, T.shown + 70 * dt) : 1e4;

        /* ---------- цели линии ---------- */
        let hwT = 110, thT = 2, gnT = .5, baT = 1, kHW = 180;
        const br = .5 + .5 * Math.sin(TAU * t / 2.6);
        if (state === 'listening') { hwT = (110 + 170 * Math.pow(lv, .8)) * (1 + .04 * Math.sin(TAU * .5 * t)); thT = 2 + 2 * lv; gnT = .45 + .9 * lv; baT = 1; }
        else if (state === 'thinking') { hwT = 130; thT = 1.6 + br; gnT = .6 - .25 * br; baT = .4; }
        else if (state === 'searching') { hwT = 280; thT = 2; gnT = .45; baT = .28; }
        else if (state === 'speaking') { hwT = 260; thT = 2; gnT = .6 + .5 * (m.slow || 0); baT = .0; }
        else if (state === 'pending_send') { hwT = 260 * clamp(rem / Math.max(.001, P.total), 0, 1); thT = rem < 1 ? 2 + 1.5 * (.5 + .5 * Math.sin(TAU * 2 * t)) : 2; gnT = .55; kHW = 500; baT = 1; }
        else if (state === 'alarm') { hwT = 320; thT = 2.4; gnT = .6 + .6 * Math.pow(.5 + .5 * Math.sin(TAU * 1.7 * t), 2.2); baT = .35 + .1 * Math.sin(TAU * .5 * t); kHW = 500; }
        else if (state === 'success') {
          kHW = 180 * 1.8;
          if (sT < .08) { hwT = 280; thT = 6; gnT = 2.2; }
          else if (sT < .30) { const u = easeInOutCubic((sT - .08) / .22); hwT = lerp(280, 22, u); thT = lerp(6, 2, u); gnT = lerp(2.2, .9, u); }
          else if (sT < .84) { hwT = 22; thT = 2; gnT = .9; if (sT > .64) gnT *= 1 + .4 * Math.sin(Math.PI * clamp((sT - .64) / .2, 0, 1)); if (sT > .66) gnT += .6 * Math.exp(-(sT - .66) * 14); }
          else { const u = easeInOutCubic((sT - .84) / .16); hwT = lerp(22, 0, u); thT = lerp(2, 1, u); gnT = .9 * (1 - u); }
        }
        sHW.k = kHW; sHW.d = state === 'success' ? 22 * 1.34 : (kHW > 400 ? 44 : 22);
        sHW.target = hwT; sTH.target = thT; sGN.target = gnT;
        if (snap) { sHW.snap(hwT); sTH.snap(thT); sGN.snap(gnT); baseA = baT; }
        sHW.step(dt); sTH.step(dt); sGN.step(dt); baseA += (baT - baseA) * (1 - Math.exp(-dt * 12));
        const hw = Math.max(0, sHW.pos), th = Math.max(.6, sTH.pos), gain = Math.max(0, sGN.pos);

        /* ---------- скрим ---------- */
        let txtPres = 0;
        for (const l of rLayers) txtPres = Math.max(txtPres, l.dying ? 1 - l.dieAge / .16 : clamp((l.age + .1) / .3, 0, 1));
        txtPres = Math.max(txtPres, T.vis);
        if (state === 'success') txtPres = Math.max(txtPres * 0, smooth(.3, .45, sT) * (1 - smooth(.84, 1, sT)));
        presence += (txtPres - presence) * (1 - Math.exp(-dt * 9));
        const mid = smooth(.3, .45, luma) * (1 - smooth(.55, .7, luma));
        const Aa = lerp(.62, .82, ink) * (1 + .15 * mid), Amax = Math.min(.88, Aa);
        const scr = mix([5, 6, 10], WHITE, ink, [0, 0, 0]);
        const lineAmt = clamp(hw / 40, 0, 1);
        g.save();
        // вуаль на светлом фоне (по размерам прошлого кадра)
        if (ink > .02) {
          const vw2 = Math.min(380, sW2.pos + 50), vt = Math.max(-40, sTop.pos - 80);
          drawVeil(g, CX - vw2 - 12, vt, 2 * vw2 + 24, m.H - vt, .985 * smooth(0, .6, ink));
        }
        // эллипс над текстом
        if (presence > .01) {
          g.save(); g.translate(CX, 330); g.scale(360, 180);
          const gr = g.createRadialGradient(0, 0, 0, 0, 0, 1);
          for (let i = 0; i <= 5; i++) { const r = i / 5; gr.addColorStop(r, rgba(scr, i === 5 ? 0 : Amax * Math.pow(1 - r, lerp(2.2, 1.25, ink)) * presence)); }
          g.fillStyle = gr; g.fillRect(-1, -1, 2, 2); g.restore();
        }
        // эллипс под линией + подсказки (читаемость hint на светлых страницах)
        { const hp = Math.max(sa.pending_send, sa.searching); const a3 = Amax * 1.1 * hp;
          if (a3 > .01) { g.save(); g.translate(CX, 404); g.scale(430, 48);
            const gr = g.createRadialGradient(0, 0, 0, 0, 0, 1);
            for (let i = 0; i <= 5; i++) { const r = i / 5; gr.addColorStop(r, rgba(scr, i === 5 ? 0 : Math.min(.95, a3) * (1 - smooth(.45, 1, r)))); }
            g.fillStyle = gr; g.fillRect(-1, -1, 2, 2); g.restore(); } }
        // эллипс у линии
        { g.save(); g.translate(CX, YL); g.scale(300, 40);
          const gr = g.createRadialGradient(0, 0, 0, 0, 0, 1); const a2 = Amax * lerp(.5, 1, ink) * (.5 + .5 * presence) * lineAmt;
          for (let i = 0; i <= 5; i++) { const r = i / 5; gr.addColorStop(r, rgba(scr, i === 5 ? 0 : a2 * (1 - smooth(.25, 1, r)))); }
          g.fillStyle = gr; g.fillRect(-1, -1, 2, 2); g.restore(); }
        g.restore();

        /* ---------- СВЕТ: рисуем в offscreen-слой ---------- */
        lg.setTransform(1, 0, 0, 1, 0, 0); lg.globalCompositeOperation = 'source-over'; lg.globalAlpha = 1; lg.clearRect(0, 0, lc.width, lc.height);
        lg.setTransform(dprE, 0, 0, dprE, 0, -LY0 * dprE);
        const flash = state === 'success' ? (1 - smooth(.08, .3, sT)) * .6 * (1 - ink) : 0;
        const lcol = mix(acc, WHITE, flash, tmp);
        const gm = lerp(1, .85, ink);
        lg.globalCompositeOperation = 'lighter';
        if (hw > .5) {
          const x0 = CX - hw, x1 = CX + hw;
          // bloom
          const bA = (.35 + .65 * Math.max(baseA, state === 'speaking' ? 1 : 0)) * gain * gm;
          vBloom(lg, x0, x1, YL, 34, lcol, .14 * bA); vBloom(lg, x0, x1, YL, 14, lcol, .28 * bA); vBloom(lg, x0, x1, YL, 6, lcol, .55 * bA);
          // ядро
          const coreA = baseA * (1 - A('speaking') * .95);
          if (coreA > .01) {
            lg.save();
            if (ink > .02) { lg.shadowColor = rgba(acc, .25 * ink * coreA); lg.shadowBlur = 6 * dprE; lg.shadowOffsetY = 2 * dprE; }
            lg.fillStyle = rgba(lcol, Math.min(1, coreA)); lg.fillRect(x0, YL - th / 2, x1 - x0, th);
            lg.restore();
            const inner = mix(lcol, WHITE, .55 * (1 - ink), tmp2);
            lg.fillStyle = rgba(inner, coreA * .9); lg.fillRect(x0, YL - th * .25, x1 - x0, th * .5);
          }
          // listening: искры (отрезки градиента, не точки)
          if (sa.listening > .01) for (const s of sparks) {
            const x = s.age * 420, a = Math.exp(-3.2 * s.age) * A('listening'); if (a < .01) continue;
            const wsz = 45;
            for (const sg of [-1, 1]) {
              const cxs = CX + sg * x, gr = lg.createLinearGradient(cxs - wsz, 0, cxs + wsz, 0);
              const c2 = mix(acc, WHITE, .6 * (1 - ink), tmp2);
              gr.addColorStop(0, rgba(c2, 0)); gr.addColorStop(.5, rgba(c2, a)); gr.addColorStop(1, rgba(c2, 0));
              lg.fillStyle = gr; lg.fillRect(cxs - wsz, YL - th * .9 - 1, wsz * 2, th * 1.8 + 2);
              blob(lg, cxs, YL, wsz * 1.1, 9, acc, a * .45);
            }
          }
          // thinking: медленный перелив
          if (sa.thinking > .01) { const x = 130 * Math.sin(TAU * t / 2.6), a = A('thinking'); blob(lg, CX + x, YL, 45, 4, mix(acc, WHITE, .4 * (1 - ink), tmp2), .55 * a); blob(lg, CX + x, YL, 80, 14, acc, .28 * a); }
          // searching: скан слева направо
          if (sa.searching > .01) {
            const a = A('searching'), cyc = 1.25, ph = t % cyc;
            if (ph < .95) {
              const u = easeInOutCubic(ph / .95), hx = CX - 280 + 560 * u, tail = 150;
              const gr = lg.createLinearGradient(hx - tail, 0, hx, 0);
              for (let i = 0; i <= 6; i++) { const d = (1 - i / 6) * tail; gr.addColorStop(i / 6, rgba(acc, .9 * Math.exp(-d / 60) * a)); }
              lg.fillStyle = gr; lg.fillRect(hx - tail, YL - 1.2, tail, 2.4);
              blob(lg, hx - 30, YL, 70, 6, acc, .25 * a);
              blob(lg, hx, YL, 28, 3.2, mix(acc, WHITE, .6 * (1 - ink), tmp2), .95 * a); blob(lg, hx, YL, 120, 16, acc, .38 * a);
            }
          }
          // speaking: осциллограф
          if (sa.speaking > .01) {
            const a = A('speaking'), AMP = 14; let pk = 0;
            lg.lineJoin = 'round'; lg.lineCap = 'round';
            const col2 = mix(acc, WHITE, .0, tmp2);
            for (let i = 0; i <= 130; i++) { const u0 = Math.abs(i - 65) / 65; pk = Math.max(pk, osc[Math.min(95, Math.floor(u0 * 95))]); }
            const pts = (c) => { c.beginPath(); for (let i = 0; i <= 130; i++) { const x = -260 + 4 * i, u = Math.abs(x) / 260, s = osc[Math.min(95, Math.floor(u * 95))]; const y = YL - AMP * s * Math.sin(TAU * (u * 6 - t * 1.4)) * (1 - Math.pow(u, 2.4)); if (i) c.lineTo(CX + x, y); else c.moveTo(CX + x, y); } };
            pts(lg); lg.strokeStyle = rgba(col2, (.10 + .10 * ink) * a * gm); lg.lineWidth = 18; lg.stroke();
            pts(lg); lg.strokeStyle = rgba(col2, (.22 + .2 * ink) * a * gm); lg.lineWidth = 8; lg.stroke();
            pts(lg); lg.strokeStyle = rgba(col2, a); lg.lineWidth = 2.2 + 1.1 * ink; lg.stroke();
            if (pk > .5) { pts(lg); lg.strokeStyle = rgba(mix(acc, WHITE, .5 * (1 - ink) * smooth(.5, 1, pk), tmp2), a * smooth(.5, .9, pk) * .8); lg.lineWidth = 1.2; lg.stroke(); }
          }
          // маска: края — smoothstep
          lg.globalCompositeOperation = 'destination-in';
          const mk = lg.createLinearGradient(x0, 0, x1, 0);
          const ms = [[0, 0], [.06, .1], [.14, .4], [.22, .8], [.28, 1], [.72, 1], [.78, .8], [.86, .4], [.94, .1], [1, 0]];
          for (const s of ms) mk.addColorStop(s[0], 'rgba(0,0,0,' + s[1] + ')');
          lg.fillStyle = mk; lg.fillRect(x0, LY0, x1 - x0, LH_);
          lg.globalCompositeOperation = 'lighter';
        } else { lg.globalCompositeOperation = 'lighter'; }
        // после маски: вспышка у правого края скана, колпачки тревоги
        if (sa.searching > .01) { const ph = t % 1.25; if (ph >= .95) { const q = (ph - .95) / .12; const a = Math.max(0, 1 - q) * .8 * A('searching'); blob(lg, CX + 280, YL, 34, 9, acc, a); blob(lg, CX + 280, YL, 12, 3, mix(acc, WHITE, .6 * (1 - ink), tmp2), a); } }
        if (sa.alarm > .01) {
          const a = A('alarm'), p = Math.pow(.5 + .5 * Math.sin(TAU * 1.7 * t), 2.2);
          const cIn = mix([255, 90, 60], [214, 58, 28], ink, [0, 0, 0]), cEdge = mix([255, 176, 32], [214, 120, 0], ink, [0, 0, 0]);
          for (const sg of [-1, 1]) {
            const ln = 90 + 60 * p, ex = CX + sg * 320, gr = lg.createLinearGradient(ex, 0, ex - sg * ln, 0);
            gr.addColorStop(0, rgba(cEdge, Math.min(1, (.35 + .65 * p) * a * (1 + .6 * ink)))); gr.addColorStop(.5, rgba(cIn, Math.min(1, (.25 + .5 * p) * a * (1 + .8 * ink)))); gr.addColorStop(1, rgba(cIn, 0));
            lg.fillStyle = gr; lg.fillRect(Math.min(ex, ex - sg * ln), YL - 2 - ink, ln, 4 + 2 * ink);
            blob(lg, ex - sg * 30, YL, 70, 14, cEdge, .5 * p * a * gm);
          }
        }
        // композит слоя
        g.save();
        g.globalCompositeOperation = 'lighter'; g.globalAlpha = 1 - ink; if (ink < .999) g.drawImage(lc, 0, 0, lc.width, lc.height, 0, LY0, 760, LH_);
        g.globalCompositeOperation = 'source-over'; g.globalAlpha = ink; if (ink > .001) {
          g.drawImage(lc, 0, 0, lc.width, lc.height, 0, LY0, 760, LH_);
          // «свет на белом»: мягкая тень вниз, чтобы линия не плыла
          if (hw > 1) { const sg2 = g.createLinearGradient(0, YL + th / 2, 0, YL + 24); sg2.addColorStop(0, rgba(acc, .10 * baseA)); sg2.addColorStop(1, rgba(acc, 0)); g.fillStyle = sg2; g.globalAlpha = ink * Math.min(1, hw / 40); g.fillRect(CX - hw * .8, YL + th / 2, hw * 1.6, 24); }
        }
        g.restore();

        /* ---------- текст ---------- */
        const haloC = mix([5, 6, 10], WHITE, ink, [0, 0, 0]);
        let topEdge = YL - 30, maxLW = 0;
        const drawBlock = (lines, fsT, fsCur, lh, lastBase, shown, font, color, alpha, shift, lAlpha, tracking, ghost) => {
          if (alpha <= .004 || !lines.length) return;
          const s = fsCur / fsT, n = lines.length, first = lastBase - (n - 1) * lh;
          g.save(); g.translate(CX, lastBase + shift); g.scale(s, s); g.translate(-CX, -lastBase);
          g.letterSpacing = tracking + 'px';
          const o = { font, color, align: 'center', lineAlpha: lAlpha, fade: 6, dy: 2.5, alpha };
          // ореол: 2 прохода shadowBlur, затем сама заливка
          g.shadowColor = rgba(haloC, lerp(.55, .85, ink) * Math.min(1, alpha)); g.shadowBlur = lerp(18, 14, ink) * dpr; g.shadowOffsetY = 2 * dpr; text.revealLines(g, lines, CX, first, lh, shown, o);
          g.shadowColor = rgba(haloC, lerp(.6, .85, ink) * Math.min(1, alpha)); g.shadowBlur = lerp(4, 3, ink) * dpr; g.shadowOffsetY = 1 * dpr; text.revealLines(g, lines, CX, first, lh, shown, o);
          g.shadowColor = 'rgba(0,0,0,0)'; g.shadowBlur = 0; g.shadowOffsetY = 0;
          if (ghost > .01) { const o2 = { font, color, align: 'center', lineAlpha: lAlpha, fade: 6, dy: 2.5, alpha: alpha * .35 * ghost }; text.revealLines(g, lines, CX + 1, first, lh, shown, o2); }
          text.revealLines(g, lines, CX, first, lh, shown, o);
          g.restore(); g.letterSpacing = '0px';
          for (let i = 0; i < n; i++) maxLW = Math.max(maxLW, text.measure(g, lines[i], font) * s);
          topEdge = Math.min(topEdge, lastBase + shift - (n - 1) * lh * s - lh * .8 * s);
        };
        // слои ответа
        for (const l of rLayers) {
          const n = l.lines.length, font = fontR(l.fs), lastBase = RB - .2 * l.lh;
          let sh, al;
          if (l.dying) { const q = clamp(l.dieAge / .12, 0, 1); al = 1 - q; sh = -6 * easeOutCubic(q); for (let i = 0; i < 4; i++) lineA[i] = 1; drawBlock(l.lines, l.fs, l.fs, l.lh, lastBase, 1e4, font, pri, al, sh, lineA, -.01 * l.fs, 0); }
          else {
            for (let i = 0; i < 4; i++) lineA[i] = easeOutCubic((l.age - .045 * i) / .26);
            const e0 = lineA[0]; drawBlock(l.lines, l.fs, l.fs, l.lh, lastBase, l.shown, font, pri, 1, 8 * (1 - e0), lineA, -.01 * l.fs, 1 - e0);
          }
        }
        // transcript
        if (T.vis > .004 && T.lines.length) {
          const bigW = smooth(14, 24, T.fs.pos), col = mix(trc, pri, bigW * .92, tmp);
          for (let i = 0; i < 4; i++) lineA[i] = 1;
          drawBlock(T.lines, T.fsT, Math.max(8, T.fs.pos), T.lh, T.y.pos, T.shown, T.font, [col[0], col[1], col[2]], easeOutCubic(T.vis) * .95, 0, lineA, .1, 0);
        }
        // pending: заголовок + подсказка
        if (sa.pending_send > .01 && P) {
          const a = A('pending_send');
          g.save(); g.globalAlpha = a; g.textBaseline = 'alphabetic'; g.textAlign = 'left';
          const f1 = '400 13px ' + FONT.ui, f2 = '600 13px ' + FONT.ui, s1 = 'Сообщение: ', s2 = String(P.to).toUpperCase();
          g.letterSpacing = '0px'; const w1 = text.measure(g, s1, f1); g.letterSpacing = '1.04px'; const w2 = text.measure(g, s2, f2); g.letterSpacing = '0px';
          const y = replyTop - 14 - 5, x = CX - (w1 + w2) / 2;
          g.shadowColor = rgba(haloC, lerp(.55, .85, ink)); g.shadowBlur = lerp(10, 8, ink) * dpr; g.shadowOffsetY = 1 * dpr;
          g.font = f1; g.fillStyle = rgba(sec, 1); g.fillText(s1, x, y);
          g.letterSpacing = '1.04px'; g.font = f2; g.fillStyle = rgba(sec, 1); g.fillText(s2, x + w1, y); g.letterSpacing = '0px';
          // подсказка под линией
          const num = String(Math.max(0, Math.ceil(rem - 1e-6))), fn = '600 14px ' + FONT.ui, fh = '400 12.5px ' + FONT.ui, fhb = '600 12.5px ' + FONT.ui;
          const cell = 8.7, wn = num.length * cell, wc = text.measure(g, ' с', fn), wsep = text.measure(g, ' · ', fh);
          const pA = 'Два ', pB = 'Alt', pC = ' — отправить, удержать и сказать «отмена»';
          const wA = text.measure(g, pA, fh), wB = text.measure(g, pB, fhb), wC = text.measure(g, pC, fh);
          const tot = wn + wc + wsep + wA + wB + wC; let hx = CX - tot / 2; const hy = 412;
          g.font = fn; g.fillStyle = rgba(pri, 1); g.textAlign = 'center'; for (let i = 0; i < num.length; i++) g.fillText(num[i], hx + (i + .5) * cell, hy); g.textAlign = 'left'; hx += wn;
          g.fillStyle = rgba(sec, 1); g.fillText(' с', hx, hy); hx += wc; g.font = fh; g.fillText(' · ', hx, hy); hx += wsep;
          g.fillText(pA, hx, hy); hx += wA; g.font = fhb; g.fillStyle = rgba(pri, 1); g.fillText(pB, hx, hy); hx += wB; g.font = fh; g.fillStyle = rgba(sec, 1); g.fillText(pC, hx, hy);
          g.restore();
          maxLW = Math.max(maxLW, tot);
        }
        // searching: подпись
        if (sa.searching > .01) {
          g.save(); g.globalAlpha = A('searching'); g.font = '500 13px ' + FONT.ui; g.textAlign = 'center'; g.fillStyle = rgba(sec, 1);
          g.shadowColor = rgba(haloC, lerp(.55, .85, ink)); g.shadowBlur = lerp(10, 8, ink) * dpr; g.shadowOffsetY = 1 * dpr;
          g.fillText('Ищу в сети', CX, 412); g.restore();
        }
        // success: кольцо, галочка, подпись
        if (sa.success > .01) {
          const fin = 1 - smooth(.84, .96, sT), RY = 306;
          const u = clamp((sT - .24) / .16, 0, 1);
          if (u > 0 && fin > .01) {
            const sc = .6 + .4 * springEase(u, .5, 14), sweep = easeOutCubic(u) * TAU;
            g.save(); g.globalAlpha = fin; g.translate(CX, RY); g.scale(sc, sc);
            const hg = Math.max(0, sT > .66 ? .6 * Math.exp(-(sT - .66) * 14) : 0);
            g.shadowColor = rgba(acc, (.55 + hg) * (1 - ink * .6)); g.shadowBlur = 14 * dpr;
            g.strokeStyle = rgba(acc, 1); g.lineWidth = 2.5; g.lineCap = 'round'; g.beginPath(); g.arc(0, 0, 22, -Math.PI / 2, -Math.PI / 2 + Math.max(.001, sweep)); g.stroke();
            g.shadowColor = 'rgba(0,0,0,0)'; g.shadowBlur = 0;
            const cp = easeOutCubic((sT - .38) / .28);
            if (cp > 0) icons.draw(g, 'check', -18, -18, 36, acc, 3, cp);
            g.restore();
            topEdge = Math.min(topEdge, RY - 26);
          }
          const le = easeOutCubic((sT - .42) / .22);
          if (le > .005 && fin > .01) {
            g.save(); g.globalAlpha = le * fin; g.textAlign = 'center'; g.textBaseline = 'alphabetic';
            g.translate(0, 8 * (1 - le));
            g.shadowColor = rgba(haloC, lerp(.55, .85, ink)); g.shadowBlur = lerp(18, 14, ink) * dpr; g.shadowOffsetY = 2 * dpr;
            g.font = '600 26px ' + FONT.display; g.fillStyle = rgba(pri, 1); g.letterSpacing = '-0.26px';
            const lab = m.success.label || '';
            g.fillText(lab, CX, 358); g.shadowBlur = lerp(4, 3, ink) * dpr; g.shadowOffsetY = 1 * dpr; g.fillText(lab, CX, 358); g.shadowColor = 'rgba(0,0,0,0)'; g.shadowBlur = 0; g.fillText(lab, CX, 358);
            g.letterSpacing = '0px';
            if (m.success.sub) { g.font = '400 14px ' + FONT.ui; g.fillStyle = rgba(sec, 1); g.fillText(m.success.sub, CX, 379); }
            g.restore();
            maxLW = Math.max(maxLW, text.measure(g, lab, '600 26px ' + FONT.display));
          }
        }

        /* ---------- bounds (плотные вокруг текста + линии) ---------- */
        const hasHint = sa.pending_send > .01 || sa.searching > .01;
        sW2.target = Math.max(hw + 10, maxLW / 2 + 14, 40); sTop.target = Math.min(YL - 22, topEdge - 6); sBot.target = hasHint ? 420 : YL + 12;
        if (snap) { sW2.snap(sW2.target); sTop.snap(sTop.target); sBot.snap(sBot.target); }
        sW2.step(dt); sTop.step(dt); sBot.step(dt);
        inited = true;
        const W2 = Math.min(380, Math.max(30, sW2.pos)), top = Math.max(0, sTop.pos), bot = Math.min(m.H, sBot.pos);
        return { x: CX - W2, y: top, w: 2 * W2, h: bot - top, r: 0 };
      },
      destroy() { }
    };
  }
});
