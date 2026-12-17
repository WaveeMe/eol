/* EolStudio — движок студии: цикл, симуляция модели m, фоны сцены, панель. (Coder A) */
(function () {
'use strict';
const LW = 760, LH = 440, MARGIN = 48;
const FONT = '"Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif';
const FONT_D = '"Segoe UI Variable Display","Segoe UI",Inter,system-ui,sans-serif';
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const clamp = (x, a, b) => x < a ? a : x > b ? b : x;
const lerp = (a, b, t) => a + (b - a) * t;
const easeOut = x => 1 - Math.pow(1 - x, 3);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const Q = new URLSearchParams(location.search);
const STILL = Q.get('still') === '1';
const DPR = Math.min(2, Number(Q.get('dpr')) || window.devicePixelRatio || 1);

const STATES = ['listening', 'thinking', 'searching', 'speaking', 'success', 'pending_send', 'alarm'];
const ACCENT = {
  listening: [45, 212, 191], thinking: [167, 139, 250], searching: [96, 190, 250], speaking: [255, 150, 100],
  success: [74, 222, 150], pending_send: [38, 150, 255], alarm: [255, 112, 67]
};
const accentFn = st => (ACCENT[st] || ACCENT.listening).slice();

/* ============================================================ утилиты рисования */
function rng(seed) { let a = seed >>> 0; return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function rr(g, x, y, w, h, r) { r = Math.max(0, Math.min(r, w / 2, h / 2)); g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
function rrTop(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x, y + h); g.lineTo(x, y + r); g.arcTo(x, y, x + r, y, r); g.lineTo(x + w - r, y); g.arcTo(x + w, y, x + w, y + r, r); g.lineTo(x + w, y + h); g.closePath(); }
const css = (c, a) => 'rgba(' + (c[0] | 0) + ',' + (c[1] | 0) + ',' + (c[2] | 0) + ',' + (a === undefined ? 1 : a) + ')';
const mixc = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
function glow(g, x, y, r, c, a) {
  const gr = g.createRadialGradient(x, y, 0, x, y, r);
  gr.addColorStop(0, css(c, a)); gr.addColorStop(.35, css(c, a * .35)); gr.addColorStop(1, css(c, 0));
  g.fillStyle = gr; g.fillRect(x - r, y - r, r * 2, r * 2);
}
function txt(g, s, x, y, size, weight, color, align, font) {
  g.font = weight + ' ' + size + 'px ' + (font || FONT); g.textAlign = align || 'left'; g.textBaseline = 'alphabetic';
  g.fillStyle = color; g.fillText(s, x, y);
}
function line(g, x1, y1, x2, y2, color, w) { g.strokeStyle = color; g.lineWidth = w || 1; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); }

/* ============================================================ ФОН: игра */
function drawGame(g, w, h) {
  const R = rng(11), vx = w * .5, vy = h * .42, f = h * .86, EH = 3.6, FOG = [86, 36, 98];
  const P = (X, Y, Z) => [vx + X / Z * f, vy - (Y - EH) / Z * f];
  const quad = (a, b, c, d) => { g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.lineTo(c[0], c[1]); g.lineTo(d[0], d[1]); g.closePath(); };
  const addQ = (p, a, b, c, d) => { p.moveTo(a[0], a[1]); p.lineTo(b[0], b[1]); p.lineTo(c[0], c[1]); p.lineTo(d[0], d[1]); p.closePath(); };
  const sc = h / 850;
  // небо
  let gr = g.createLinearGradient(0, 0, 0, vy + 6);
  gr.addColorStop(0, '#060616'); gr.addColorStop(.42, '#1a0f3e'); gr.addColorStop(.76, '#55225f'); gr.addColorStop(1, '#e0604f');
  g.fillStyle = gr; g.fillRect(0, 0, w, vy + 6);
  for (let i = 0; i < 110; i++) { g.fillStyle = 'rgba(255,255,255,' + (.12 + R() * .4) + ')'; g.fillRect(R() * w, R() * vy * .62, 1, 1); }
  g.globalCompositeOperation = 'lighter';
  glow(g, vx, vy, w * .62, [255, 110, 90], .6);
  glow(g, vx + w * .22, vy - h * .2, w * .2, [90, 120, 255], .16);
  g.globalCompositeOperation = 'source-over';
  // дальний скайлайн
  for (let L = 0; L < 2; L++) {
    const col = L ? [24, 13, 42] : [72, 32, 88]; let x = -10;
    while (x < w + 10) {
      const bw = 22 + R() * 50 * (1 + L * .3), bh = (34 + R() * 160) * sc * (L ? .72 : 1);
      g.fillStyle = css(col); g.fillRect(x, vy - bh, bw + 1, bh + 6);
      if (L) for (let y = vy - bh + 6; y < vy - 6; y += 7) for (let xx = x + 3; xx < x + bw - 3; xx += 6) if (R() < .17) { g.fillStyle = css(R() < .7 ? [255, 190, 110] : [130, 200, 255], .5 + R() * .4); g.fillRect(xx, y, 2, 3); }
      if (!L && R() < .16) { g.fillStyle = css(col); g.fillRect(x + bw / 2, vy - bh - 22 * sc, 1.5, 22 * sc); g.fillStyle = 'rgba(255,60,60,.9)'; g.fillRect(x + bw / 2 - .5, vy - bh - 24 * sc, 3, 3); }
      x += bw + R() * 5;
    }
  }
  // земля
  gr = g.createLinearGradient(0, vy, 0, h); gr.addColorStop(0, '#2d1634'); gr.addColorStop(.25, '#120c1c'); gr.addColorStop(1, '#06050a');
  g.fillStyle = gr; g.fillRect(0, vy, w, h - vy);
  const zn = 1.6, zf = 700;
  // тротуары
  g.fillStyle = '#1b1626'; quad(P(-4.4, 0, zn), P(-8.6, 0, zn), P(-8.6, 0, zf), P(-4.4, 0, zf)); g.fill();
  quad(P(4.4, 0, zn), P(8.6, 0, zn), P(8.6, 0, zf), P(4.4, 0, zf)); g.fill();
  // дорога
  gr = g.createLinearGradient(0, vy, 0, h); gr.addColorStop(0, '#2a1d38'); gr.addColorStop(.18, '#17121f'); gr.addColorStop(1, '#0a0910');
  g.fillStyle = gr; quad(P(-4.2, 0, zn), P(4.2, 0, zn), P(4.2, 0, zf), P(-4.2, 0, zf)); g.fill();
  // здания
  const signs = [], NEON = [[40, 235, 255], [255, 60, 190], [255, 150, 50], [150, 110, 255], [80, 255, 170]];
  const LIT = [[255, 198, 112], [255, 198, 112], [150, 206, 255], [255, 120, 200], [120, 255, 190]];
  for (const side of [-1, 1]) {
    let z = 560;
    while (z > 9) {
      const len = 8 + R() * 18, gap = R() < .22 ? 4 + R() * 6 : .5, z1 = z, z0 = Math.max(8, z - len);
      const X = side * (8.8 + R() * 2.6), hgt = 18 + R() * 84;
      const base = [20 + R() * 18, 16 + R() * 12, 40 + R() * 32];
      const fogT = 1 - Math.exp(-z0 / 95), col = mixc(base, FOG, fogT * .88);
      const A = P(X, 0, z1), B = P(X, 0, z0), C = P(X, hgt, z0), D = P(X, hgt, z1);
      g.fillStyle = css(col); quad(A, B, C, D); g.fill();
      const spill = Math.min(1100, 34 / z0 * f);
      const lg = g.createLinearGradient(0, B[1], 0, B[1] - spill); lg.addColorStop(0, css([255, 140, 100], .2 * (1 - fogT))); lg.addColorStop(1, css([255, 140, 100], 0));
      g.fillStyle = lg; quad(A, B, C, D); g.fill();
      // окна
      const wp = [new Path2D(), new Path2D(), new Path2D(), new Path2D(), new Path2D()];
      for (let zc = z0 + .8; zc < z1 - 1.4; zc += 2.1) for (let yc = 1.6; yc < hgt - 1.5; yc += 3.05) {
        if (R() > .34) continue;
        const k = (R() * LIT.length) | 0;
        addQ(wp[k], P(X, yc, zc), P(X, yc, zc + 1.25), P(X, yc + 1.55, zc + 1.25), P(X, yc + 1.55, zc));
      }
      for (let k = 0; k < 5; k++) { g.fillStyle = css(LIT[k], .88 * (1 - fogT * .75)); g.fill(wp[k]); }
      // неон
      if (z0 < 170 && z0 > 11 && R() < .5) {
        const nc = NEON[(R() * NEON.length) | 0], yb = 3 + R() * Math.min(hgt - 14, 16), sh = 4 + R() * 7, zs = z0 + len * (.15 + R() * .5);
        const qa = P(X, yb, zs + 1.1), qb = P(X, yb, zs), qc = P(X, yb + sh, zs), qd = P(X, yb + sh, zs + 1.1);
        g.save(); g.shadowColor = css(nc, .95); g.shadowBlur = Math.max(5, f / zs * 1.6);
        g.fillStyle = css(nc); quad(qa, qb, qc, qd); g.fill(); g.fillStyle = css(mixc(nc, [255, 255, 255], .6)); quad(qa, qb, qc, qd); g.fill(); g.restore();
        signs.push({ x: qb[0], y: B[1], c: nc, z: zs, s: f / zs });
      }
      if (z0 < 260 && R() < .45) {
        const nc = NEON[(R() * NEON.length) | 0], yb = 5 + R() * 10;
        g.save(); g.shadowColor = css(nc, .9); g.shadowBlur = Math.max(4, f / z0 * .9);
        g.fillStyle = css(mixc(nc, [255, 255, 255], .5)); quad(P(X, yb, z1), P(X, yb, z0), P(X, yb + .38, z0), P(X, yb + .38, z1)); g.fill(); g.restore();
      }
      if (z0 < 120 && R() < .22) { // билборд
        const bc = NEON[(R() * NEON.length) | 0], yb = hgt > 30 ? 12 + R() * 8 : 4, bh = 7, zs = z0 + 1.2, zl = Math.min(len - 2.4, 9);
        const qa = P(X, yb, zs + zl), qb = P(X, yb, zs), qc = P(X, yb + bh, zs), qd = P(X, yb + bh, zs + zl);
        const bg = g.createLinearGradient(qb[0], qb[1], qc[0], qc[1]); bg.addColorStop(0, css(bc, .95)); bg.addColorStop(1, css(mixc(bc, [20, 10, 60], .7), .95));
        g.save(); g.shadowColor = css(bc, .7); g.shadowBlur = f / zs * 1.2; g.fillStyle = bg; quad(qa, qb, qc, qd); g.fill(); g.restore();
        signs.push({ x: qb[0], y: B[1], c: bc, z: zs, s: f / zs * .8 });
      }
      z = z0 - gap;
    }
  }
  // разметка
  const fz = z => Math.exp(-z / 140);
  for (let z = 3; z < 300; z += 6) { g.fillStyle = 'rgba(255,226,176,' + (.85 * fz(z)).toFixed(3) + ')'; quad(P(-.1, 0, z), P(.1, 0, z), P(.1, 0, z + 2.6), P(-.1, 0, z + 2.6)); g.fill(); }
  for (const sx of [-3.9, 3.9]) { g.fillStyle = 'rgba(190,215,255,.34)'; quad(P(sx - .07, 0, zn), P(sx + .07, 0, zn), P(sx + .07, 0, 360), P(sx - .07, 0, 360)); g.fill(); }
  for (let x = -3.6; x < 3.8; x += .85) { g.fillStyle = 'rgba(235,235,245,.5)'; quad(P(x, 0, 19.4), P(x + .45, 0, 19.4), P(x + .45, 0, 21.8), P(x, 0, 21.8)); g.fill(); }
  // фонари
  for (const side of [-1, 1]) for (const z of [13, 30, 52, 82, 125, 180]) {
    const X = side * 7.6, a = P(X - .06, 0, z), b = P(X + .06, 0, z), c = P(X + .06, 8.5, z), d = P(X - .06, 8.5, z);
    g.fillStyle = css(mixc([14, 12, 22], FOG, 1 - Math.exp(-z / 80))); quad(a, b, c, d); g.fill();
    const top = P(X - side * 1.1, 8.5, z); line(g, c[0], c[1], top[0], top[1], css([20, 16, 30]), Math.max(1, f / z * .06));
    g.globalCompositeOperation = 'lighter'; glow(g, top[0], top[1], f / z * 3.8 + 6, [255, 176, 110], .75); glow(g, top[0], top[1] + f / z * 3, f / z * 6, [255, 150, 90], .12); g.globalCompositeOperation = 'source-over';
  }
  // машина впереди
  { const z = 21, a = P(-3.1, .25, z), b = P(-1.1, .25, z), c = P(-1.2, 1.55, z), d = P(-3.0, 1.55, z);
    const body = g.createLinearGradient(0, d[1], 0, a[1]); body.addColorStop(0, '#1d1830'); body.addColorStop(1, '#0a0912');
    g.fillStyle = body; quad(a, b, c, d); g.fill();
    const rf = [P(-2.8, 1.55, z), P(-1.4, 1.55, z), P(-1.55, 2.2, z), P(-2.65, 2.2, z)]; g.fillStyle = '#120f1e'; quad(rf[0], rf[1], rf[2], rf[3]); g.fill();
    g.fillStyle = 'rgba(120,150,230,.22)'; quad(P(-2.72, 1.6, z), P(-1.48, 1.6, z), P(-1.6, 2.1, z), P(-2.6, 2.1, z)); g.fill();
    g.globalCompositeOperation = 'lighter';
    for (const X of [-2.85, -1.35]) { const p = P(X, 1.0, z); glow(g, p[0], p[1], f / z * 1.6, [255, 40, 40], .85); g.fillStyle = 'rgba(255,170,150,.95)'; g.fillRect(p[0] - f / z * .2, p[1] - f / z * .06, f / z * .4, f / z * .12); }
    const p0 = P(-2.1, 0, z); glow(g, p0[0], p0[1] + 6, f / z * 2.4, [255, 50, 40], .22);
    g.globalCompositeOperation = 'source-over'; }
  // отражения на мокром асфальте
  g.globalCompositeOperation = 'lighter'; g.filter = 'blur(' + Math.max(3, Math.round(h * .008)) + 'px)';
  for (const s of signs) {
    const sw = Math.max(6, s.s * .55), len = Math.min(h - s.y, 380 * (s.s / 60 + .2));
    const lg2 = g.createLinearGradient(0, s.y, 0, s.y + len); lg2.addColorStop(0, css(s.c, .22)); lg2.addColorStop(1, css(s.c, 0));
    g.fillStyle = lg2; g.fillRect(s.x - sw / 2, s.y, sw, len);
  }
  g.filter = 'none';
  for (const s of signs) glow(g, s.x, s.y - s.s * 5, s.s * 9 + 14, s.c, .16);
  g.globalCompositeOperation = 'source-over';
  // дымка + блум
  const hz = g.createLinearGradient(0, vy - 110 * sc, 0, vy + 50 * sc); hz.addColorStop(0, css(FOG, 0)); hz.addColorStop(.6, css([150, 60, 110], .4)); hz.addColorStop(1, css(FOG, 0));
  g.fillStyle = hz; g.fillRect(0, vy - 110 * sc, w, 160 * sc);
  g.globalCompositeOperation = 'lighter'; glow(g, vx, vy + 8, w * .3, [255, 140, 110], .22); g.globalCompositeOperation = 'source-over';
  // дождь
  g.strokeStyle = 'rgba(200,215,255,.07)'; g.lineWidth = 1; g.beginPath();
  for (let i = 0; i < 380; i++) { const x = R() * w, y = R() * h, l = 10 + R() * 20; g.moveTo(x, y); g.lineTo(x - l * .12, y + l); } g.stroke();
  // виньетка + зерно
  const vg = g.createRadialGradient(vx, h * .5, Math.min(w, h) * .32, vx, h * .5, Math.hypot(w, h) * .56);
  vg.addColorStop(0, 'rgba(2,2,12,0)'); vg.addColorStop(1, 'rgba(2,2,12,.7)'); g.fillStyle = vg; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 1400; i++) { g.fillStyle = R() < .5 ? 'rgba(255,255,255,.035)' : 'rgba(0,0,0,.06)'; g.fillRect(R() * w, R() * h, 1, 1); }
  drawHUD(g, w, h, vx);
}
function drawHUD(g, w, h, vx) {
  const sh = (fn) => { g.save(); g.shadowColor = 'rgba(0,0,0,.65)'; g.shadowBlur = 5; g.shadowOffsetY = 1; fn(); g.restore(); };
  const WH = 'rgba(255,255,255,.94)', DIM = 'rgba(255,255,255,.62)';
  // перекрестие
  const cx = vx, cy = h * .5 - 8; g.strokeStyle = 'rgba(255,255,255,.85)'; g.lineWidth = 1.6;
  sh(() => { g.beginPath(); g.moveTo(cx - 12, cy); g.lineTo(cx - 5, cy); g.moveTo(cx + 5, cy); g.lineTo(cx + 12, cy); g.moveTo(cx, cy - 12); g.lineTo(cx, cy - 5); g.moveTo(cx, cy + 5); g.lineTo(cx, cy + 12); g.stroke(); });
  // компас
  const cw = Math.min(380, w * .4), cxx = w / 2, cyy = 30, heading = 37;
  g.save(); g.beginPath(); g.rect(cxx - cw / 2, cyy - 14, cw, 40); g.clip();
  const mask = g.createLinearGradient(cxx - cw / 2, 0, cxx + cw / 2, 0); mask.addColorStop(0, 'rgba(0,0,0,0)'); mask.addColorStop(.2, 'rgba(0,0,0,1)'); mask.addColorStop(.8, 'rgba(0,0,0,1)'); mask.addColorStop(1, 'rgba(0,0,0,0)');
  for (let d = -80; d <= 80; d += 5) {
    const deg = Math.round((heading + d) / 5) * 5, dd = ((deg % 360) + 360) % 360, x = cxx + (deg - heading) * 4.4, a = 1 - Math.abs(x - cxx) / (cw / 2);
    if (a <= 0) continue; const major = dd % 15 === 0;
    line(g, x, cyy + 2, x, cyy + (major ? 11 : 6), 'rgba(255,255,255,' + (.9 * a) + ')', 1.4);
    const L = { 0: 'С', 45: 'СВ', 90: 'В', 135: 'ЮВ', 180: 'Ю', 225: 'ЮЗ', 270: 'З', 315: 'СЗ' }[dd];
    if (L) txt(g, L, x, cyy - 2, 12, 700, 'rgba(255,255,255,' + (.95 * a) + ')', 'center');
  }
  g.restore();
  g.fillStyle = '#ffb454'; g.beginPath(); g.moveTo(cxx, cyy + 17); g.lineTo(cxx - 4, cyy + 24); g.lineTo(cxx + 4, cyy + 24); g.closePath(); g.fill();
  // миникарта
  const mr = Math.min(70, h * .1), mx = 28 + mr, my = h - 30 - mr;
  g.save(); g.beginPath(); g.arc(mx, my, mr, 0, 7); g.clip();
  g.fillStyle = 'rgba(10,14,28,.82)'; g.fillRect(mx - mr, my - mr, mr * 2, mr * 2);
  g.fillStyle = 'rgba(40,90,160,.5)'; g.beginPath(); g.ellipse(mx - mr * .55, my + mr * .5, mr * .5, mr * .24, .5, 0, 7); g.fill();
  g.strokeStyle = 'rgba(120,140,190,.55)'; g.lineWidth = 3;
  [[-1, -.4, 1, -.55], [-.3, -1, -.45, 1], [-1, .35, 1, .2], [.35, -1, .5, 1], [-1, -.9, 1, .6]].forEach(l => { g.beginPath(); g.moveTo(mx + l[0] * mr, my + l[1] * mr); g.lineTo(mx + l[2] * mr, my + l[3] * mr); g.stroke(); });
  g.strokeStyle = '#ffb454'; g.lineWidth = 2.4; g.beginPath(); g.moveTo(mx, my + mr * .2); g.lineTo(mx - mr * .02, my - mr * .38); g.lineTo(mx + mr * .45, my - mr * .62); g.stroke();
  g.restore();
  g.strokeStyle = 'rgba(255,255,255,.6)'; g.lineWidth = 2.5; g.beginPath(); g.arc(mx, my, mr, 0, 7); g.stroke();
  g.fillStyle = '#fff'; g.beginPath(); g.moveTo(mx, my - 8); g.lineTo(mx + 6, my + 7); g.lineTo(mx, my + 3.5); g.lineTo(mx - 6, my + 7); g.closePath(); g.fill();
  g.fillStyle = '#ff5a5a'; g.beginPath(); g.arc(mx + mr * .45, my - mr * .62, 4, 0, 7); g.fill();
  // полоски
  const bx = mx + mr + 18, bw = 150;
  const bar = (y, v, c1, c2, label) => { sh(() => txt(g, label, bx, y - 4, 10.5, 650, DIM)); g.fillStyle = 'rgba(0,0,0,.5)'; rr(g, bx, y, bw, 8, 4); g.fill(); const gr = g.createLinearGradient(bx, 0, bx + bw, 0); gr.addColorStop(0, c1); gr.addColorStop(1, c2); g.fillStyle = gr; rr(g, bx, y, bw * v, 8, 4); g.fill(); };
  bar(my + mr - 60, .78, '#ff4d5e', '#ff8a5c', 'ЗДОРОВЬЕ'); bar(my + mr - 34, .54, '#3d7bff', '#4cc3ff', 'БРОНЯ'); bar(my + mr - 8, .9, '#d8dde8', '#ffffff', 'ВЫНОСЛИВОСТЬ');
  // патроны
  const ax = w - 34; sh(() => { txt(g, '24', ax - 86, h - 44, 46, 700, WH, 'right', FONT_D); txt(g, '/ 120', ax - 78, h - 46, 17, 600, DIM, 'left'); txt(g, 'ШТУРМОВАЯ ВИНТОВКА', ax, h - 108, 10.5, 650, DIM, 'right'); });
  g.fillStyle = WH; rr(g, ax - 118, h - 98, 118, 5, 2.5); g.fill(); g.fillStyle = 'rgba(255,255,255,.35)'; rr(g, ax - 74, h - 92, 28, 5, 2); g.fill();
  for (let i = 0; i < 3; i++) { g.fillStyle = i < 2 ? '#ffb454' : 'rgba(255,255,255,.3)'; g.beginPath(); g.arc(ax - 10 - i * 14, h - 20, 4.5, 0, 7); g.fill(); }
  // задание
  const qx = w - 34; sh(() => { txt(g, 'ЗАДАНИЕ', qx, 40, 10.5, 700, '#ffb454', 'right'); txt(g, 'Доставить груз в порт', qx, 62, 16, 650, WH, 'right'); txt(g, '340 м · Восточный причал', qx, 82, 12.5, 500, DIM, 'right'); });
  g.fillStyle = 'rgba(255,255,255,.2)'; rr(g, qx - 160, 94, 160, 3, 1.5); g.fill(); g.fillStyle = '#ffb454'; rr(g, qx - 160, 94, 160 * .62, 3, 1.5); g.fill();
  // уровень / деньги
  sh(() => { txt(g, '$ 12 480', 34, 44, 20, 700, WH, 'left', FONT_D); txt(g, 'УР. 27', 34, 66, 11, 700, DIM); });
  g.fillStyle = 'rgba(255,255,255,.2)'; rr(g, 34, 74, 110, 3, 1.5); g.fill(); g.fillStyle = '#4cc3ff'; rr(g, 34, 74, 110 * .38, 3, 1.5); g.fill();
}

/* ============================================================ ФОН: Windows 11 Dark */
function folderIc(g, x, y, s) { g.fillStyle = '#e6b44c'; rr(g, x, y + s * .12, s * .46, s * .3, s * .08); g.fill(); g.fillStyle = '#f7cf6b'; rr(g, x, y + s * .26, s, s * .62, s * .12); g.fill(); g.fillStyle = 'rgba(255,255,255,.18)'; g.fillRect(x + 1, y + s * .3, s - 2, 1.2); }
function fileIc(g, x, y, s, col, label) {
  g.fillStyle = col; rr(g, x + s * .12, y, s * .76, s, s * .12); g.fill();
  g.fillStyle = 'rgba(255,255,255,.28)'; g.beginPath(); g.moveTo(x + s * .62, y); g.lineTo(x + s * .88, y + s * .26); g.lineTo(x + s * .62, y + s * .26); g.closePath(); g.fill();
  if (label) txt(g, label, x + s * .5, y + s * .78, s * .3, 800, 'rgba(255,255,255,.95)', 'center');
}
function drawDark(g, w, h) {
  const R = rng(5);
  // обои
  let gr = g.createLinearGradient(0, 0, w, h); gr.addColorStop(0, '#0b1d44'); gr.addColorStop(.55, '#050c1e'); gr.addColorStop(1, '#030610');
  g.fillStyle = gr; g.fillRect(0, 0, w, h);
  const bcx = w * .5, bcy = h * .46, pr = Math.min(w, h) * .62;
  g.save(); g.globalCompositeOperation = 'lighter'; g.filter = 'blur(' + Math.round(Math.min(w, h) * .018) + 'px)';
  for (let layer = 0; layer < 2; layer++) for (let i = 0; i < 8; i++) {
    g.save(); g.translate(bcx, bcy); g.rotate(i * Math.PI * 2 / 8 + .25 + layer * .2);
    const pg = g.createLinearGradient(0, 0, pr, 0);
    if (!layer) { pg.addColorStop(0, 'rgba(25,70,220,0)'); pg.addColorStop(.3, 'rgba(36,104,255,.55)'); pg.addColorStop(.75, 'rgba(70,170,255,.4)'); pg.addColorStop(1, 'rgba(120,200,255,0)'); }
    else { pg.addColorStop(0, 'rgba(120,70,255,0)'); pg.addColorStop(.4, 'rgba(120,90,255,.28)'); pg.addColorStop(1, 'rgba(60,200,255,0)'); }
    g.fillStyle = pg; g.beginPath(); g.ellipse(pr * (.5 - layer * .08), 0, pr * (.5 - layer * .06), pr * (.13 - layer * .04), 0, 0, 7); g.fill(); g.restore();
  }
  g.restore();
  glow(g, bcx, bcy, pr * .55, [30, 120, 255], .5);
  glow(g, bcx - pr * .2, bcy - pr * .1, pr * .3, [150, 90, 255], .18);
  // иконки рабочего стола
  [['Корзина', '#5b7fa3'], ['Этот компьютер', '#4a9ae8'], ['Telegram', '#2aabee'], ['Игры', '#8a63ff']].forEach((ic, i) => {
    const x = 22, y = 18 + i * 82;
    g.save(); g.shadowColor = 'rgba(0,0,0,.4)'; g.shadowBlur = 8; g.fillStyle = ic[1]; rr(g, x + 10, y, 34, 34, 8); g.fill(); g.restore();
    g.fillStyle = 'rgba(255,255,255,.3)'; rr(g, x + 16, y + 6, 22, 7, 3); g.fill();
    g.save(); g.shadowColor = 'rgba(0,0,0,.8)'; g.shadowBlur = 4; txt(g, ic[0], x + 27, y + 54, 11.5, 500, '#fff', 'center'); g.restore();
  });
  // окна
  const ww = Math.min(w - 250, 840), wh = h - MARGIN - 52 - 20;
  const wx = clamp((w - ww) / 2 + 36, 20, w - ww - 20), wy = 54;
  if (wx > 70) winSettings(g, wx - 84, 22, Math.min(ww * .72, wx + ww - 120), wh - 20);
  winExplorer(g, wx, wy, ww, wh);
  taskbar(g, w, h);
}
function winFrame(g, x, y, w, h, fill) {
  g.save(); g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 46; g.shadowOffsetY = 16; g.fillStyle = fill; rr(g, x, y, w, h, 9); g.fill(); g.restore();
  g.strokeStyle = 'rgba(255,255,255,.09)'; g.lineWidth = 1; rr(g, x + .5, y + .5, w - 1, h - 1, 9); g.stroke();
}
function caption(g, x, y, w) {
  const cx = x + w - 138; g.strokeStyle = 'rgba(255,255,255,.85)'; g.lineWidth = 1;
  line(g, cx + 18, y + 19.5, cx + 28, y + 19.5, 'rgba(255,255,255,.85)'); g.strokeRect(cx + 63.5, y + 14.5, 10, 10); line(g, cx + 108, y + 14, cx + 118, y + 24, 'rgba(255,255,255,.85)'); line(g, cx + 118, y + 14, cx + 108, y + 24, 'rgba(255,255,255,.85)');
}
function winSettings(g, x, y, w, h) {
  winFrame(g, x, y, w, h, '#1b1b1d');
  g.save(); rr(g, x, y, w, h, 9); g.clip();
  txt(g, 'Параметры', x + 46, y + 25, 12, 500, '#ffffffd0'); caption(g, x, y, w);
  g.fillStyle = '#4cc2ff'; g.beginPath(); g.arc(x + 44, y + 76, 20, 0, 7); g.fill(); txt(g, 'Игрок', x + 76, y + 72, 14, 650, '#fff'); txt(g, 'Локальная учётная запись', x + 76, y + 90, 11.5, 400, '#ffffff99');
  ['Система', 'Bluetooth и устройства', 'Сеть и Интернет', 'Персонализация', 'Приложения'].forEach((s, i) => { if (i === 0) { g.fillStyle = '#2d2d30'; rr(g, x + 14, y + 114 + i * 36, 210, 32, 6); g.fill(); g.fillStyle = '#60cdff'; rr(g, x + 14, y + 123, 3, 14, 2); g.fill(); } txt(g, s, x + 46, y + 135 + i * 36, 13, 400, '#ffffffdd'); g.fillStyle = '#8f8f95'; rr(g, x + 24, y + 124 + i * 36, 14, 14, 4); g.fill(); });
  txt(g, 'Система', x + 270, y + 80, 26, 650, '#fff', 'left', FONT_D);
  for (let i = 0; i < 4; i++) { g.fillStyle = '#272729'; rr(g, x + 270, y + 112 + i * 62, w - 300, 54, 6); g.fill(); g.strokeStyle = 'rgba(255,255,255,.06)'; rr(g, x + 270.5, y + 112.5 + i * 62, w - 301, 53, 6); g.stroke(); txt(g, ['Дисплей', 'Звук', 'Уведомления', 'Питание'][i], x + 300, y + 136 + i * 62, 13.5, 500, '#fff'); txt(g, ['Мониторы, яркость, ночной свет', 'Уровни громкости, устройства вывода', 'Оповещения, режим «Не беспокоить»', 'Спящий режим, экономия заряда'][i], x + 300, y + 154 + i * 62, 11.5, 400, '#ffffff99'); }
  g.restore();
}
function winExplorer(g, x, y, w, h) {
  winFrame(g, x, y, w, h, '#202020');
  g.save(); rr(g, x, y, w, h, 9); g.clip();
  g.fillStyle = '#191919'; g.fillRect(x, y, w, 40);
  g.fillStyle = '#2b2b2b'; rrTop(g, x + 8, y + 7, 190, 33, 8); g.fill(); g.fillStyle = '#202020'; g.fillRect(x + 8, y + 36, 190, 4);
  g.fillStyle = '#2b2b2b'; g.fillRect(x + 8, y + 33, 190, 7);
  folderIc(g, x + 20, y + 15, 16); txt(g, 'Загрузки', x + 44, y + 28, 12.5, 400, '#fff'); line(g, x + 177, y + 19, x + 185, y + 27, '#ffffffaa'); line(g, x + 185, y + 19, x + 177, y + 27, '#ffffffaa');
  txt(g, '+', x + 214, y + 28, 18, 300, '#ffffffcc', 'center'); caption(g, x, y, w);
  // панель адреса
  const ty = y + 40; g.fillStyle = '#202020'; g.fillRect(x, ty, w, 48);
  [['←', 0], ['→', 34], ['↑', 68], ['⟳', 102]].forEach(a => txt(g, a[0], x + 28 + a[1], ty + 30, 16, 400, a[1] === 34 ? '#ffffff55' : '#ffffffdd', 'center'));
  g.fillStyle = '#2b2b2b'; rr(g, x + 150, ty + 8, w - 150 - 250, 32, 6); g.fill(); g.strokeStyle = 'rgba(255,255,255,.05)'; rr(g, x + 150.5, ty + 8.5, w - 151 - 250, 31, 6); g.stroke();
  folderIc(g, x + 162, ty + 17, 14); txt(g, 'Этот компьютер   ›   Загрузки', x + 184, ty + 29, 12.5, 400, '#ffffffe0');
  g.fillStyle = '#2b2b2b'; rr(g, x + w - 232, ty + 8, 218, 32, 6); g.fill(); txt(g, 'Поиск: Загрузки', x + w - 190, ty + 29, 12.5, 400, '#ffffff99');
  g.strokeStyle = '#ffffff99'; g.lineWidth = 1.4; g.beginPath(); g.arc(x + w - 208, ty + 22, 5, 0, 7); g.stroke(); line(g, x + w - 204.5, ty + 25.5, x + w - 200, ty + 30, '#ffffff99', 1.4);
  // командная строка
  const cy = ty + 48; g.fillStyle = '#202020'; g.fillRect(x, cy, w, 40); line(g, x, cy + 39.5, x + w, cy + 39.5, '#2e2e2e');
  let cx = x + 16; [['＋  Создать', 90], ['✂', 30], ['⧉', 30], ['⎘', 30], ['Сортировка  ⌄', 112], ['Просмотр  ⌄', 104], ['···', 40]].forEach((b, i) => { txt(g, b[0], cx + b[1] / 2, cy + 25, 12.5, 400, '#ffffffe6', 'center'); cx += b[1]; if (i === 3) { line(g, cx + 3, cy + 10, cx + 3, cy + 30, '#ffffff22'); cx += 8; } });
  // навигация
  const ny = cy + 40, nw = 188; g.fillStyle = '#202020'; g.fillRect(x, ny, nw, h - (ny - y));
  const nav = [['Главная', '#8fb8ff'], ['Галерея', '#c492ff'], ['OneDrive', '#4aa3ff'], null, ['Рабочий стол', '#4cc2ff'], ['Загрузки', '#4cc38a', 1], ['Документы', '#9aa4b2'], ['Изображения', '#6ab0ff'], ['Музыка', '#ff7a8a'], ['Видео', '#b58cff']];
  let nyy = ny + 10; nav.forEach(n => { if (!n) { line(g, x + 14, nyy + 3.5, x + nw - 14, nyy + 3.5, '#ffffff14'); nyy += 10; return; } if (n[2]) { g.fillStyle = '#2d2d2d'; rr(g, x + 8, nyy, nw - 16, 32, 6); g.fill(); g.fillStyle = '#60cdff'; rr(g, x + 8, nyy + 9, 3, 14, 2); g.fill(); } g.fillStyle = n[1]; rr(g, x + 20, nyy + 9, 14, 14, 4); g.fill(); txt(g, n[0], x + 46, nyy + 21, 12.5, 400, '#ffffffdd'); nyy += 33; });
  line(g, x + nw + .5, ny, x + nw + .5, y + h, '#ffffff10');
  // список
  const lx = x + nw + 1, lw = w - nw - 1; g.fillStyle = '#272727'; g.fillRect(lx, ny, lw, h - (ny - y));
  const cols = [lx + 46, lx + lw * .40, lx + lw * .60, lx + lw - 24];
  ['Имя', 'Дата изменения', 'Тип', 'Размер'].forEach((c, i) => { txt(g, c, cols[i], ny + 22, 12, 400, '#ffffffa6', i === 3 ? 'right' : 'left'); if (i) line(g, cols[i] - 10, ny + 8, cols[i] - 10, ny + 26, '#ffffff1c'); });
  txt(g, 'Сегодня', lx + 18, ny + 54, 12.5, 650, '#fff');
  const rows = [['Отчёт_Q4_финансы.xlsx', '09.12.2026 18:42', 'Лист Microsoft Excel', '184 КБ', '#1f8a4c', 'X'], ['Скриншот 2026-12-09.png', '09.12.2026 17:42', 'Файл «PNG»', '2,4 МБ', '#4a8fe8', ''], ['Договор_аренды.pdf', '09.12.2026 12:08', 'Adobe Acrobat', '812 КБ', '#d64541', 'PDF'], ['installer_x64.exe', '08.12.2026 22:31', 'Приложение', '96,2 МБ', '#7a64ff', ''], ['Фото_отпуск.zip', '08.12.2026 19:05', 'Сжатая ZIP-папка', '1,8 ГБ', '#d9a441', 'ZIP'], ['Презентация_стратегия.pptx', '07.12.2026 15:20', 'Презентация PowerPoint', '14,7 МБ', '#d35a2e', 'P'], ['Музыка_для_работы.mp3', '06.12.2026 09:14', 'Звук MP3', '8,1 МБ', '#e0528f', ''], ['Заметки.txt', '05.12.2026 21:50', 'Текстовый документ', '3 КБ', '#8a8f98', ''], ['Резюме_Иванов.docx', '04.12.2026 11:02', 'Документ Microsoft Word', '96 КБ', '#2b6cd9', 'W'], ['Видео_обзор.mp4', '03.12.2026 20:37', 'Файл «MP4»', '412 МБ', '#9d5bd6', '']];
  rows.forEach((r, i) => {
    const ry = ny + 64 + i * 34; if (ry > y + h - 40) return;
    if (i === 2) { g.fillStyle = 'rgba(96,205,255,.15)'; rr(g, lx + 8, ry, lw - 16, 32, 5); g.fill(); g.strokeStyle = 'rgba(96,205,255,.35)'; rr(g, lx + 8.5, ry + .5, lw - 17, 31, 5); g.stroke(); }
    fileIc(g, lx + 22, ry + 6, 20, r[4], r[5]); txt(g, r[0], cols[0], ry + 21, 12.5, 400, '#ffffffe8'); txt(g, r[1], cols[1], ry + 21, 12.5, 400, '#ffffffa6'); txt(g, r[2].length > 18 ? r[2].slice(0, 17) + '…' : r[2], cols[2], ry + 21, 12.5, 400, '#ffffffa6'); txt(g, r[3], cols[3], ry + 21, 12.5, 400, '#ffffffa6', 'right');
  });
  g.fillStyle = '#202020'; g.fillRect(x, y + h - 28, w, 28); txt(g, '10 элементов', x + 16, y + h - 10, 11.5, 400, '#ffffffa6'); txt(g, 'Выбран 1 элемент: 812 КБ', x + 120, y + h - 10, 11.5, 400, '#ffffffa6');
  g.restore();
}
function taskbar(g, w, h) {
  const th = 48, ty = h - th;
  g.fillStyle = 'rgba(24,26,32,.94)'; g.fillRect(0, ty, w, th); line(g, 0, ty + .5, w, ty + .5, 'rgba(255,255,255,.07)');
  const icons = [['#60cdff', 'win'], ['#2b2f3a', 'search'], ['#2b2f3a', 'view'], ['#e6b44c', 'folder'], ['#2f7de1', 'edge'], ['#2aabee', 'tg'], ['#7a64ff', 'steam'], ['#e0528f', 'music']];
  const iw = 44, startX = w / 2 - icons.length * iw / 2;
  icons.forEach((ic, i) => {
    const cx = startX + i * iw + iw / 2, cy = ty + 24;
    if (i === 3 || i === 5) { g.fillStyle = 'rgba(255,255,255,.06)'; rr(g, cx - 20, cy - 20, 40, 40, 6); g.fill(); g.fillStyle = i === 3 ? '#60cdff' : 'rgba(255,255,255,.4)'; rr(g, cx - (i === 3 ? 8 : 3), ty + 43, i === 3 ? 16 : 6, 3, 1.5); g.fill(); }
    if (ic[1] === 'win') { g.fillStyle = '#4cc2ff'; [[-9, -9], [1, -9], [-9, 1], [1, 1]].forEach(o => g.fillRect(cx + o[0], cy + o[1], 8, 8)); }
    else if (ic[1] === 'search') { g.strokeStyle = '#fff'; g.lineWidth = 1.6; g.beginPath(); g.arc(cx - 2, cy - 2, 7, 0, 7); g.stroke(); line(g, cx + 3, cy + 3, cx + 9, cy + 9, '#fff', 1.8); }
    else if (ic[1] === 'view') { g.strokeStyle = '#fff'; g.lineWidth = 1.4; rr(g, cx - 10, cy - 8, 14, 12, 2); g.stroke(); rr(g, cx - 5, cy - 3, 14, 12, 2); g.stroke(); }
    else if (ic[1] === 'folder') folderIc(g, cx - 12, cy - 11, 24);
    else if (ic[1] === 'edge') { const eg = g.createLinearGradient(cx - 11, cy - 11, cx + 11, cy + 11); eg.addColorStop(0, '#35c4e8'); eg.addColorStop(1, '#2461d8'); g.fillStyle = eg; g.beginPath(); g.arc(cx, cy, 11, 0, 7); g.fill(); g.fillStyle = 'rgba(10,20,50,.55)'; g.beginPath(); g.arc(cx + 2, cy + 3, 6, 0, 7); g.fill(); }
    else if (ic[1] === 'tg') { g.fillStyle = '#2aabee'; g.beginPath(); g.arc(cx, cy, 11, 0, 7); g.fill(); g.fillStyle = '#fff'; g.beginPath(); g.moveTo(cx - 6, cy); g.lineTo(cx + 6, cy - 5); g.lineTo(cx + 3, cy + 6); g.lineTo(cx, cy + 2); g.closePath(); g.fill(); }
    else { g.fillStyle = ic[0]; rr(g, cx - 11, cy - 11, 22, 22, 6); g.fill(); g.fillStyle = 'rgba(255,255,255,.7)'; g.beginPath(); g.arc(cx, cy, 4, 0, 7); g.fill(); }
  });
  const rx = w - 16; txt(g, '21:47', rx, ty + 20, 12, 400, '#fff', 'right'); txt(g, '09.12.2026', rx, ty + 36, 12, 400, '#fff', 'right');
  [['^', 128], ['wifi', 104], ['vol', 82], ['bat', 58]].forEach(t => {
    const cx = rx - t[1] - 38; g.strokeStyle = '#fff'; g.fillStyle = '#fff'; g.lineWidth = 1.5;
    if (t[0] === '^') { g.beginPath(); g.moveTo(cx - 4, ty + 27); g.lineTo(cx, ty + 22); g.lineTo(cx + 4, ty + 27); g.stroke(); }
    else if (t[0] === 'wifi') { for (let r = 3; r <= 9; r += 3) { g.beginPath(); g.arc(cx, ty + 29, r, -2.3, -.84); g.stroke(); } g.beginPath(); g.arc(cx, ty + 28, 1.3, 0, 7); g.fill(); }
    else if (t[0] === 'vol') { g.beginPath(); g.moveTo(cx - 6, ty + 20); g.lineTo(cx - 2, ty + 20); g.lineTo(cx + 3, ty + 15); g.lineTo(cx + 3, ty + 33); g.lineTo(cx - 2, ty + 28); g.lineTo(cx - 6, ty + 28); g.closePath(); g.fill(); g.beginPath(); g.arc(cx + 3, ty + 24, 6, -1, 1); g.stroke(); }
    else { rr(g, cx - 8, ty + 19, 15, 9, 2); g.stroke(); g.fillRect(cx - 6, ty + 21, 9, 5); g.fillRect(cx + 8, ty + 22, 2, 3); }
  });
}

/* ============================================================ ФОН: белый браузер */
function drawWhite(g, w, h) {
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
  // шапка браузера
  g.fillStyle = '#dee1e6'; g.fillRect(0, 0, w, 40);
  g.fillStyle = '#fff'; rrTop(g, 10, 8, 232, 32, 9); g.fill();
  g.fillStyle = '#7c8cff'; g.beginPath(); g.arc(28, 24, 6, 0, 7); g.fill(); txt(g, 'Эол — голосовой ассистент', 42, 28, 12, 400, '#1f1f1f');
  line(g, 220, 19, 228, 27, '#5f6368', 1.4); line(g, 228, 19, 220, 27, '#5f6368', 1.4);
  txt(g, 'Новости · Лента', 262, 28, 12, 400, '#5f6368'); txt(g, '+', 408, 29, 18, 300, '#5f6368', 'center');
  const cx0 = w - 138; line(g, cx0 + 18, 20, cx0 + 28, 20, '#222'); g.strokeStyle = '#222'; g.lineWidth = 1; g.strokeRect(cx0 + 63.5, 15.5, 10, 10); line(g, cx0 + 108, 15, cx0 + 118, 25, '#222'); line(g, cx0 + 118, 15, cx0 + 108, 25, '#222');
  g.fillStyle = '#fff'; g.fillRect(0, 40, w, 44); line(g, 0, 84.5, w, 84.5, '#dadce0');
  [['←', 26], ['→', 56], ['⟳', 86]].forEach(a => txt(g, a[0], a[1], 68, 16, 400, a[1] === 56 ? '#bbb' : '#5f6368', 'center'));
  g.fillStyle = '#eef1f6'; rr(g, 112, 47, w - 112 - 130, 30, 15); g.fill();
  g.strokeStyle = '#5f6368'; g.lineWidth = 1.4; rr(g, 128, 60, 9, 7, 1.5); g.stroke(); g.beginPath(); g.arc(132.5, 60, 2.8, Math.PI, 0); g.stroke();
  txt(g, 'eol.app', 148, 67, 13, 400, '#1f1f1f'); txt(g, '/blog/голосовой-оверлей', 192, 67, 13, 400, '#6a6f76');
  g.fillStyle = '#7c8cff'; g.beginPath(); g.arc(w - 98, 62, 11, 0, 7); g.fill(); txt(g, 'И', w - 98, 66.5, 11.5, 700, '#fff', 'center'); txt(g, '⋮', w - 56, 67, 18, 400, '#5f6368', 'center');
  // страница
  const top = 85, cw = Math.min(1060, w - 64), x0 = (w - cw) / 2, s = clamp(cw / 1060, .72, 1);
  g.save(); g.beginPath(); g.rect(0, top, w, h - top); g.clip();
  // навигация сайта
  g.fillStyle = '#12141a'; rr(g, x0, top + 22, 26, 26, 8); g.fill(); g.fillStyle = '#7c8cff'; g.beginPath(); g.arc(x0 + 13, top + 35, 6, 0, 7); g.fill();
  txt(g, 'Эол', x0 + 36, top + 42, 19, 750, '#0d0f14', 'left', FONT_D);
  ['Продукт', 'Тарифы', 'Блог', 'Документация'].forEach((l, i) => txt(g, l, x0 + 160 + i * 96 * s, top + 41, 14, i === 2 ? 600 : 450, i === 2 ? '#0d0f14' : '#4b5260'));
  g.fillStyle = '#0d0f14'; rr(g, x0 + cw - 170, top + 21, 170, 36, 18); g.fill(); txt(g, 'Скачать для Windows', x0 + cw - 85, top + 43.5, 12.5, 600, '#fff', 'center');
  line(g, x0, top + 72.5, x0 + cw, top + 72.5, '#edeef2');
  // hero
  const hy = top + 112, hs = 50 * s, tw = cw * .52;
  txt(g, 'ГОЛОСОВОЙ АССИСТЕНТ ДЛЯ WINDOWS', x0, hy, 12, 700, '#5560d6');
  txt(g, 'Голос, который', x0, hy + hs * 1.2, hs, 750, '#0b0d12', 'left', FONT_D); txt(g, 'понимает контекст', x0, hy + hs * 2.35, hs, 750, '#0b0d12', 'left', FONT_D);
  ['Эол слушает, отвечает и выполняет команды прямо', 'поверх игры или браузера — без переключения окон', 'и без лишних кнопок. Всё остаётся на вашем компьютере.'].forEach((l, i) => txt(g, l, x0, hy + hs * 2.35 + 44 + i * 26 * s, 17 * s, 400, '#434a58'));
  const by = hy + hs * 2.35 + 44 + 3 * 26 * s + 14;
  g.fillStyle = '#0d0f14'; rr(g, x0, by, 196, 46, 23); g.fill(); txt(g, 'Попробовать бесплатно', x0 + 98, by + 28, 13.5, 600, '#fff', 'center');
  g.strokeStyle = '#d5d8df'; g.lineWidth = 1.2; rr(g, x0 + 208, by + .5, 150, 45, 22.5); g.stroke(); txt(g, 'Смотреть демо', x0 + 283, by + 28, 13.5, 600, '#0d0f14', 'center');
  // иллюстрация
  const ix = x0 + tw + 30, iw = cw - tw - 30, ih = Math.min(300 * s, 330);
  let pg = g.createLinearGradient(ix, hy - 30, ix + iw, hy + ih); pg.addColorStop(0, '#ffe3d2'); pg.addColorStop(.55, '#e5defc'); pg.addColorStop(1, '#cfe6ff');
  g.fillStyle = pg; rr(g, ix, hy - 30, iw, ih, 24); g.fill();
  glow(g, ix + iw * .65, hy + ih * .35, ih * .45, [140, 150, 255], .45); glow(g, ix + iw * .25, hy + ih * .7, ih * .35, [255, 170, 130], .4);
  g.fillStyle = 'rgba(255,255,255,.92)'; g.save(); g.shadowColor = 'rgba(80,70,160,.25)'; g.shadowBlur = 30; g.shadowOffsetY = 12; rr(g, ix + iw * .14, hy + ih * .28, iw * .72, ih * .38, 18); g.fill(); g.restore();
  g.fillStyle = '#7c8cff'; g.beginPath(); g.arc(ix + iw * .14 + 34, hy + ih * .28 + 36, 14, 0, 7); g.fill(); g.fillStyle = '#e4e6ee'; rr(g, ix + iw * .14 + 60, hy + ih * .28 + 26, iw * .36, 8, 4); g.fill(); rr(g, ix + iw * .14 + 60, hy + ih * .28 + 42, iw * .24, 8, 4); g.fill();
  // логотипы
  const ly = by + 96; txt(g, 'НАМ ДОВЕРЯЮТ', x0, ly, 11, 700, '#8a909c');
  for (let i = 0; i < 5; i++) { g.fillStyle = '#e9ebf0'; rr(g, x0 + i * (cw / 5), ly + 16, cw / 5 - 24, 26, 13); g.fill(); }
  // карточки
  const cy = ly + 76, cwid = (cw - 48) / 3, ch = 230 * s;
  const tones = [['#ffe9c7', '#ffd0a8'], ['#d9f0e3', '#bfe5d4'], ['#dfe6ff', '#c9d4ff']], titles = ['Команды голосом без пауз', 'Ответ за секунду, а не за минуту', 'Приватность по умолчанию'], subs = ['Громкость, таймеры, сообщения — одной фразой, не отрываясь от дела.', 'Эол отвечает потоком, пока вы продолжаете играть или работать.', 'Распознавание и ответы работают локально, ничего не уходит в сеть.'];
  for (let i = 0; i < 3; i++) {
    const x = x0 + i * (cwid + 24); g.fillStyle = '#fff'; g.save(); g.shadowColor = 'rgba(20,24,40,.10)'; g.shadowBlur = 24; g.shadowOffsetY = 8; rr(g, x, cy, cwid, ch, 18); g.fill(); g.restore(); g.strokeStyle = '#eceef3'; rr(g, x + .5, cy + .5, cwid - 1, ch - 1, 18); g.stroke();
    const cg = g.createLinearGradient(x, cy, x + cwid, cy + 100 * s); cg.addColorStop(0, tones[i][0]); cg.addColorStop(1, tones[i][1]); g.fillStyle = cg; rr(g, x + 10, cy + 10, cwid - 20, 100 * s, 12); g.fill();
    g.fillStyle = 'rgba(255,255,255,.65)'; g.beginPath(); g.arc(x + cwid * (.3 + .2 * i), cy + 60 * s, 22 * s, 0, 7); g.fill();
    txt(g, titles[i], x + 20, cy + 100 * s + 40, 15.5 * Math.max(s, .85), 700, '#0d0f14'); txt(g, subs[i].slice(0, Math.floor(cwid / 7.2)), x + 20, cy + 100 * s + 62, 12.5, 400, '#5a6170'); txt(g, subs[i].slice(Math.floor(cwid / 7.2), Math.floor(cwid / 3.6)).trim(), x + 20, cy + 100 * s + 80, 12.5, 400, '#5a6170');
  }
  // статья
  const ay = cy + ch + 60; txt(g, 'Как это работает', x0, ay, 26 * s, 750, '#0b0d12', 'left', FONT_D);
  for (let i = 0; i < 7; i++) { g.fillStyle = '#e6e8ee'; rr(g, x0, ay + 26 + i * 22, cw * (i % 3 === 2 ? .52 : .9 - (i % 2) * .08), 9, 4.5); g.fill(); }
  // скроллбар
  g.fillStyle = '#f3f4f7'; g.fillRect(w - 12, top, 12, h - top); g.fillStyle = '#c3c7cf'; rr(g, w - 9, top + 8, 6, (h - top) * .42, 3); g.fill();
  g.restore();
}

/* ============================================================ симуляция */
const DLG = {
  short: { q: 'Сколько будет двенадцать умножить на семнадцать', r: 'Двести четыре. Если нужно, могу записать это в заметки.', think: 1.1, hold: 1.8 },
  search: { q: 'Какая завтра будет погода в Москве', r: 'Завтра в Москве облачно с прояснениями, днём около плюс одиннадцати, к вечеру возможен небольшой дождь. Ветер западный, до шести метров в секунду. Зонт лучше взять с собой.', think: .9, search: 1.7, hold: 2.2 },
  cmd: { q: 'Поставь громкость на шестьдесят процентов', r: 'Готово.', cmd: 'Громкость 60', think: .9, hold: 1 }
};
const SUCCESS_LABELS = ['Громкость 60', 'Запись пошла', 'Таймер 5 минут'];
const FALLBACK_STYLES = { morph: { name: 'Пружинный морф', inMs: 620, outMs: 380 }, optical: { name: 'Оптическое проявление', inMs: 520, outMs: 420 }, slice: { name: 'Световой срез', inMs: 560, outMs: 420 } };
const stylesDef = () => (window.EolLib && EolLib.reveal && EolLib.reveal.STYLES) || FALLBACK_STYLES;

const S = {
  t: 0, state: 'listening', prevState: 'listening', stateT: 0, blendT: 1, blend: 1,
  want: false, dir: 'out', p: 1, hideSpeed: 1, manualP: null, scrubDir: 'in',
  level: 0, slow: 0, levelRaw: 0, auto: true, manualLevel: .55, speed: 1, qt: false,
  showTr: true, style: 'morph', wind: 'up', scn: 'short', dlg: DLG.short, successIdx: 0,
  transcript: { text: '', final: false, show: true }, typed: 0, typedDone: null,
  reply: { text: '', shown: 0, streaming: false }, replyDelay: 0,
  success: { label: 'Громкость 60', sub: '', t: 0 }, pending: { to: 'Мама', text: 'Буду через десять минут, не жди с ужином', remaining: 5, total: 5 },
  alarm: { label: 'Таймер 5 минут' }, script: null, scriptT: 0, si: 0,
  bg: Q.get('bg') || 'game', compare: false, ci: 0, still: STILL
};

function setDir(d) { if (S.dir !== d) { S.dir = d; S.p = 1 - S.p; } }
function visibleNow() { return S.want || !(S.dir === 'out' && S.p >= 1); }
function show() { S.manualP = null; S.want = true; setDir('in'); }
function hide(speed) { S.manualP = null; S.want = false; S.hideSpeed = speed || 1; setDir('out'); }
function stopScript() { S.script = null; }
function enterState(name, o) {
  o = o || {};
  const vis = visibleNow();
  if (vis && name !== S.state) { S.prevState = S.state; S.blendT = 0; S.blend = 0; } else if (!vis) { S.prevState = name; S.blendT = 1; S.blend = 1; }
  S.state = name; S.stateT = 0;
  const d = S.dlg, tr = S.transcript, R = S.reply;
  S.typed = 0; S.typedDone = null;
  if (name === 'listening') { tr.text = ''; tr.final = false; R.text = ''; R.shown = 0; R.streaming = false; }
  else { tr.text = d.q; tr.final = true; }
  if (name === 'thinking' || name === 'searching') { R.text = ''; R.shown = 0; R.streaming = false; }
  if (name === 'speaking') { R.text = d.r && !d.cmd ? d.r : DLG.short.r; R.shown = 0; R.streaming = true; S.replyDelay = .35; }
  if (name === 'success') { S.success.label = o.label || SUCCESS_LABELS[S.successIdx++ % SUCCESS_LABELS.length]; S.success.sub = o.sub || ''; S.success.t = 0; }
  if (name === 'pending_send') { S.pending.remaining = S.pending.total = 5; S.pending.to = 'Мама'; S.pending.text = 'Буду через десять минут, не жди с ужином'; }
  show();
}
function runScenario(kind) {
  const d = DLG[kind]; S.dlg = d; S.scn = kind;
  const nW = d.q.split(' ').length, steps = [{ at: 0, f: () => enterState('listening') }];
  let t = .25 + nW / 3.3 + .75;
  steps.push({ at: t, f: () => enterState('thinking') }); t += d.think;
  if (d.search) { steps.push({ at: t, f: () => enterState('searching') }); t += d.search; }
  if (d.cmd) steps.push({ at: t, f: () => enterState('success', { label: d.cmd }) });
  else { steps.push({ at: t, f: () => enterState('speaking') }); t += .35 + d.r.length / 35 + d.hold; steps.push({ at: t, f: () => hide() }); }
  S.script = steps; S.scriptT = 0; S.si = 0; syncUI();
}
function speechEnv(t, seed) {
  const syl = Math.pow(Math.abs(Math.sin(Math.PI * (t * 4.6 + .9 * Math.sin(t * 1.7 + seed)))), .8);
  const word = smooth(-.6, -.1, Math.sin(6.2832 * 2.4 * t + .8 * Math.sin(t * .7) + seed * 3)) * (.35 + .65 * smooth(-.9, -.55, Math.sin(t * .9 + seed)));
  const emph = .62 + .38 * Math.sin(t * 2.3 + seed * 5) * Math.sin(t * .9 + seed);
  return clamp(syl * word * emph * 1.05 + .04 * word, 0, 1);
}
function update(dt, still) {
  S.t += dt; S.stateT += dt;
  if (S.blendT < 1) S.blendT = Math.min(1, S.blendT + dt / .25); S.blend = easeOut(S.blendT);
  if (S.script) {
    S.scriptT += dt;
    while (S.script && S.si < S.script.length && S.scriptT >= S.script[S.si].at) S.script[S.si++].f();
    if (S.script && S.si >= S.script.length) S.script = null;
  }
  const st = S.state, tr = S.transcript, R = S.reply;
  tr.show = S.showTr;
  if (st === 'listening') {
    const words = S.dlg.q.split(' ');
    if (S.stateT > .25 && S.typed < words.length) S.typed = Math.min(words.length, S.typed + dt * 3.3);
    tr.text = words.slice(0, Math.floor(S.typed + 1e-6)).join(' ');
    if (S.typed >= words.length) { if (S.typedDone == null) S.typedDone = S.stateT; tr.final = S.stateT - S.typedDone > .5; } else tr.final = false;
  }
  if (st === 'speaking') {
    if (S.replyDelay > 0) S.replyDelay -= dt; else R.shown = Math.min(R.text.length, R.shown + 35 * dt);
    R.streaming = R.shown < R.text.length - 1e-6;
  } else if (st === 'success' || st === 'pending_send' || st === 'alarm') R.streaming = false;
  if (st === 'success') { S.success.t = clamp(S.stateT / 1.7, 0, 1); if (!still && S.want && S.stateT >= 1.7) hide(.65); }
  if (st === 'pending_send') {
    S.pending.remaining = Math.max(0, S.pending.total - S.stateT);
    if (!still && S.pending.remaining <= 0 && S.want) enterState('success', { label: 'Отправлено', sub: S.pending.to });
  }
  // уровень
  let gate = 0;
  if (st === 'listening') gate = S.typed < S.dlg.q.split(' ').length && S.stateT > .25 ? 1 : (S.typedDone != null && S.stateT - S.typedDone < .3 ? .5 : 0);
  else if (st === 'speaking') gate = R.streaming && S.replyDelay <= 0 ? 1 : 0;
  let raw = S.auto ? Math.min(1, gate * speechEnv(S.stateT + 3.1, st === 'speaking' ? 1.3 : 4.1) * (st === 'speaking' ? 1.12 : .95)) : S.manualLevel;
  S.levelRaw = raw;
  S.level += (raw - S.level) * (1 - Math.exp(-dt * (raw > S.level ? 22 : 7)));
  S.slow += (S.level - S.slow) * (1 - Math.exp(-dt * 2.2));
  // reveal
  if (S.manualP != null) { S.p = S.manualP; S.dir = S.scrubDir; }
  else if (S.p < 1) {
    const sd = stylesDef()[S.style] || FALLBACK_STYLES.morph, ms = (S.dir === 'in' ? sd.inMs : sd.outMs * S.hideSpeed) || 500;
    S.p = Math.min(1, S.p + dt * 1000 / ms);
  }
}

/* ============================================================ сцены */
const concepts = [];
let scenes = [], booted = false, frozen = false;
const el = {};
const BG_FN = { game: drawGame, dark: drawDark, white: drawWhite };
const BG_NAME = { game: 'Игра', dark: 'Windows Dark', white: 'Белый браузер' };
const orbFactory = opts => { try { return window.EolLib && EolLib.createOrb ? (EolLib.createOrb(opts) || null) : null; } catch (e) { return null; } };

function makeScene(id) {
  const s = { id, k: 1 };
  s.el = document.createElement('div'); s.el.className = 'scene';
  s.bg = document.createElement('canvas'); s.out = document.createElement('canvas');
  s.layer = document.createElement('canvas'); s.layer.width = Math.round(LW * DPR); s.layer.height = Math.round(LH * DPR);
  s.out.width = s.layer.width; s.out.height = s.layer.height;
  s.lg = s.layer.getContext('2d'); s.og = s.out.getContext('2d');
  s.tag = document.createElement('div'); s.tag.className = 'scene-tag'; s.tag.innerHTML = '<span>' + BG_NAME[id] + '</span><i>L —</i>';
  s.el.append(s.bg, s.out, s.tag);
  s.samp = document.createElement('canvas'); s.samp.width = s.samp.height = 16; s.sg = s.samp.getContext('2d', { willReadFrequently: true });
  s.luma = null; s.rgb = [128, 128, 128]; s.lastSample = -1;
  s.m = { bg: { id, luma: .5, rgb: [128, 128, 128] }, accent: accentFn, W: LW, H: LH, dpr: DPR };
  s.opts = { W: LW, H: LH, windDir: 'up', accent: [255, 255, 255], dpr: DPR, qtSafe: false };
  s.err = ''; s.inst = null;
  return s;
}
function layout() {
  const area = el.stage.getBoundingClientRect(), W = Math.max(200, area.width), H = Math.max(200, area.height);
  const cmp = scenes.length > 1;
  el.scenes.className = cmp ? 'compare' : '';
  el.stage.className = cmp ? 'compare' : '';
  el.scenes.style.padding = cmp ? '0 18px' : '0';
  scenes.forEach(s => {
    let sw, sh, k, vw, vh;
    if (!cmp) { sw = W; sh = H; k = Math.min(1, sw / (LW + 24), sh / (LH + MARGIN + 16)); vw = sw; vh = sh; s.bgScale = 1; }
    else {
      sw = Math.floor((W - 36 - 28) / 3); k = sw * .96 / LW; if (640 * k > H - 40) k = (H - 40) / 640;
      sh = Math.round(640 * k); s.bgScale = k; vw = sw / k; vh = sh / k;
    }
    s.k = k; s.sw = sw; s.sh = sh; s.vw = vw; s.vh = vh;
    s.el.style.width = sw + 'px'; s.el.style.height = sh + 'px';
    s.bg.width = Math.round(sw * DPR); s.bg.height = Math.round(sh * DPR); s.bg.style.cssText = 'left:0;top:0;width:' + sw + 'px;height:' + sh + 'px';
    const g = s.bg.getContext('2d'); g.setTransform(DPR * s.bgScale, 0, 0, DPR * s.bgScale, 0, 0);
    try { g.save(); BG_FN[s.id](g, s.vw, s.vh); g.restore(); } catch (e) { showErr('фон ' + s.id + ': ' + e.message); console.error(e); }
    s.lw = LW * k; s.lh = LH * k; s.lx = (sw - s.lw) / 2; s.ly = sh - MARGIN * k - s.lh;
    s.out.style.cssText = 'left:' + s.lx + 'px;top:' + s.ly + 'px;width:' + s.lw + 'px;height:' + s.lh + 'px';
    s.lastSample = -1;
  });
  const s0 = scenes[0]; if (s0) el.lsz.textContent = LW + '×' + LH + ' @' + DPR + (scenes[0].k < 1 ? ' · ×' + s0.k.toFixed(2) : '');
}
function sampleBg(s, now) {
  if (now - s.lastSample < 100) return; s.lastSample = now;
  const k = s.k;
  const rx = (s.lx + 130 * k) * DPR, ry = (s.ly + (LH - 24 - 140) * k) * DPR, rw = 500 * k * DPR, rh = 140 * k * DPR;
  try {
    s.sg.drawImage(s.bg, rx, ry, rw, rh, 0, 0, 16, 16);
    const d = s.sg.getImageData(0, 0, 16, 16).data; let r = 0, g = 0, b = 0;
    for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; }
    const n = d.length / 4; r /= n; g /= n; b /= n;
    const l = (.2126 * r + .7152 * g + .0722 * b) / 255;
    s.luma = s.luma == null ? l : s.luma + (l - s.luma) * .35;
    s.rgb = [r, g, b]; s.m.bg.luma = s.luma; s.m.bg.rgb = s.rgb;
    if (s.tag) s.tag.lastChild.textContent = 'L ' + s.luma.toFixed(2);
  } catch (e) { /* tainted/unsupported */ }
}
function createInstances() {
  const def = concepts[S.ci]; showErr('');
  scenes.forEach(s => {
    if (s.inst) { try { s.inst.destroy && s.inst.destroy(); } catch (e) { } s.inst = null; }
    if (!def) return;
    try { s.inst = def.create({ lib: window.EolLib, dpr: DPR, orb: orbFactory }); } catch (e) { showErr('create(' + def.id + '): ' + (e && e.message)); console.error(e); }
  });
  updateInfo();
}
function buildScenes() {
  scenes.forEach(s => { if (s.inst) { try { s.inst.destroy && s.inst.destroy(); } catch (e) { } } });
  el.scenes.innerHTML = '';
  scenes = (S.compare ? ['game', 'dark', 'white'] : [S.bg]).map(makeScene);
  scenes.forEach(s => el.scenes.appendChild(s.el));
  layout(); createInstances();
}
function showErr(msg) {
  if (!el.errbox) return;
  el.errbox.style.display = msg ? 'block' : 'none'; el.errbox.textContent = msg || '';
  el.errbar.style.display = msg ? 'block' : 'none'; el.errbar.textContent = msg || '';
}

function fallbackCompose(dst, layer, b, style, p, dir, o) {
  if (dir === 'out' && p >= 1) return; const a = dir === 'in' ? easeOut(p) : 1 - easeOut(p), cx = b.x + b.w / 2, cy = b.y + b.h;
  dst.save(); dst.globalAlpha = clamp(a, 0, 1); dst.translate(cx, cy); const sc = .94 + .06 * a; dst.scale(sc, sc); dst.translate(-cx, -cy); dst.drawImage(layer, 0, 0, o.W, o.H); dst.restore();
}
let lastErrMsg = '';
function renderScene(s, dt) {
  const m = s.m, g = s.lg;
  m.t = S.t; m.dt = dt; m.state = S.state; m.prevState = S.prevState; m.stateT = S.stateT; m.blend = S.blend;
  m.level = S.level; m.slow = S.slow; m.levelRaw = S.levelRaw;
  m.vis = S.dir === 'in' ? S.p : 1 - S.p;
  m.transcript = S.transcript; m.reply = S.reply; m.success = S.success; m.pending = S.pending; m.alarm = S.alarm;
  m.showTranscript = S.showTr; m.qtSafe = S.qt; m.W = LW; m.H = LH; m.dpr = DPR;
  const og = s.og; og.setTransform(1, 0, 0, 1, 0, 0); og.clearRect(0, 0, s.out.width, s.out.height);
  if (S.dir === 'out' && S.p >= 1) return;
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, s.layer.width, s.layer.height); g.setTransform(DPR, 0, 0, DPR, 0, 0);
  let b = null;
  if (s.inst) { try { g.save(); b = s.inst.draw(g, m); g.restore(); if (s.err) { s.err = ''; showErr(''); } } catch (e) { g.restore(); const msg = 'draw(' + (concepts[S.ci] && concepts[S.ci].id) + '): ' + (e && e.message); if (msg !== lastErrMsg) { console.error(e); lastErrMsg = msg; } s.err = msg; showErr(msg); } }
  if (!b || !(b.w > 0)) b = { x: LW / 2 - 150, y: LH - 24 - 90, w: 300, h: 90, r: 24 };
  og.setTransform(DPR, 0, 0, DPR, 0, 0);
  const o = s.opts; o.windDir = S.wind; o.accent = accentFn(S.state); o.qtSafe = S.qt;
  const comp = window.EolLib && EolLib.reveal && EolLib.reveal.compose || fallbackCompose;
  try { comp(og, s.layer, b, S.style, S.p, S.dir, o); } catch (e) { const msg = 'reveal.compose: ' + (e && e.message); if (msg !== lastErrMsg) { console.error(e); lastErrMsg = msg; } showErr(msg); og.setTransform(DPR, 0, 0, DPR, 0, 0); fallbackCompose(og, s.layer, b, S.style, S.p, S.dir, o); }
}

/* ============================================================ панель */
function updateInfo() {
  const d = concepts[S.ci]; el.infoTitle.textContent = d ? '· ' + d.title : '';
  el.infoQt.textContent = d ? (d.qt || '—') : 'Концепты не зарегистрированы'; el.infoCost.textContent = d ? ((d.cost || '—') + (d.size ? '  ·  тело ≈ ' + d.size.w + '×' + d.size.h + ' px' : '')) : '';
}
function renderConcepts() {
  el.concepts.innerHTML = '';
  concepts.forEach((c, i) => {
    const b = document.createElement('button'); b.className = 'cc'; b.dataset.act = 'concept'; b.dataset.v = i;
    b.innerHTML = '<kbd>' + (i + 1) + '</kbd><span class="ct"></span><span class="cs"></span>'; b.querySelector('.ct').textContent = c.title || c.id; b.querySelector('.cs').textContent = c.tagline || '';
    el.concepts.appendChild(b);
  });
  syncUI();
}
function setRange(inp, v) { inp.value = v; inp.style.setProperty('--v', ((v - inp.min) / (inp.max - inp.min) * 100) + '%'); }
function syncUI() {
  if (!el.panel) return;
  const on = (sel, f) => $$(sel).forEach(b => b.classList.toggle('on', f(b.dataset.v)));
  on('[data-act=concept]', v => +v === S.ci); on('[data-act=bg]', v => v === S.bg && !S.compare); on('[data-act=style]', v => v === S.style);
  on('[data-act=wind]', v => v === S.wind); on('[data-act=scn]', v => v === S.scn);
  on('[data-act=state]', v => v === S.state && visibleNow());
  on('[data-act=scrubdir]', v => S.manualP != null && v === S.scrubDir); on('[data-act=scrubfree]', () => S.manualP == null);
  el.tgCmp.checked = S.compare; el.tgTr.checked = S.showTr; el.tgQt.checked = S.qt; el.tgAuto.checked = S.auto;
  el.rgLevel.disabled = S.auto;
  setRange(el.rgSlow, S.speed); el.ovSlow.textContent = S.speed.toFixed(2) + '×';
  setRange(el.rgLevel, S.auto ? S.level : S.manualLevel);
  $$('[data-act=dialog]').forEach(b => b.disabled = false);
  const dlgBtn = $('[data-act=dialog]'); dlgBtn.firstChild.nodeValue = S.script ? '↻ Перезапустить диалог ' : '▶ Симуляция полного диалога ';
}
function act(a, v) {
  switch (a) {
    case 'concept': if (concepts[+v]) { S.ci = +v; stopScript(); createInstances(); } break;
    case 'bg': S.bg = v; S.compare = false; buildScenes(); break;
    case 'compare': S.compare = !S.compare; buildScenes(); break;
    case 'state': stopScript(); S.dlg = DLG[S.scn]; enterState(v); break;
    case 'hide': stopScript(); hide(); break;
    case 'show': stopScript(); if (!S.want) { show(); } break;
    case 'toggle': stopScript(); S.want ? hide() : show(); break;
    case 'style': S.style = v; break;
    case 'wind': S.wind = v; break;
    case 'scn': S.scn = v; S.dlg = DLG[v]; break;
    case 'dialog': runScenario(S.scn); break;
    case 'test': stopScript(); enterState('success'); break;
    case 'pending': stopScript(); enterState('pending_send'); break;
    case 'stop': stopScript(); if (S.state === 'pending_send' || S.state === 'alarm') hide(); break;
    case 'scrubdir': S.scrubDir = v; if (S.manualP == null) S.manualP = S.p; break;
    case 'scrubfree': S.manualP = null; break;
    case 'tr': S.showTr = !S.showTr; break;
    case 'qt': S.qt = !S.qt; break;
    case 'auto': S.auto = !S.auto; if (!S.auto) S.manualLevel = S.level; break;
    case 'slowtoggle': S.speed = S.speed < 1 ? 1 : .25; break;
  }
  syncUI();
}
function bindUI() {
  el.panel.addEventListener('click', e => { const b = e.target.closest('[data-act]'); if (b) act(b.dataset.act, b.dataset.v); });
  el.tgCmp.addEventListener('change', () => act('compare'));
  el.tgTr.addEventListener('change', () => act('tr')); el.tgQt.addEventListener('change', () => act('qt')); el.tgAuto.addEventListener('change', () => act('auto'));
  el.rgLevel.addEventListener('input', () => { S.manualLevel = +el.rgLevel.value; el.rgLevel.style.setProperty('--v', S.manualLevel * 100 + '%'); });
  el.rgSlow.addEventListener('input', () => { S.speed = +el.rgSlow.value; setRange(el.rgSlow, S.speed); el.ovSlow.textContent = S.speed.toFixed(2) + '×'; });
  el.rgScrub.addEventListener('input', () => { S.manualP = +el.rgScrub.value; stopScript(); syncUI(); });
  const keys = { g: ['bg', 'game'], d: ['bg', 'dark'], w: ['bg', 'white'], k: ['compare'], z: ['state', 'listening'], x: ['state', 'thinking'], c: ['state', 'searching'], v: ['state', 'speaking'], b: ['state', 'success'], n: ['state', 'pending_send'], m: ['state', 'alarm'], h: ['hide'], '7': ['style', 'morph'], '8': ['style', 'optical'], '9': ['style', 'slice'], t: ['tr'], q: ['qt'], a: ['auto'], l: ['slowtoggle'], escape: ['stop'], enter: ['dialog'], ' ': ['toggle'], '1': ['concept', 0], '2': ['concept', 1], '3': ['concept', 2], '4': ['concept', 3], '5': ['concept', 4] };
  window.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target; if (t && (t.tagName === 'INPUT' && t.type === 'text')) return;
    const k = keys[(e.key || '').toLowerCase()] || keys[(e.code || '').replace('Key', '').toLowerCase()];
    if (!k) return;
    if ((e.key === ' ' || e.key === 'Enter') && t && t.tagName === 'BUTTON') return;
    e.preventDefault(); act(k[0], k[1]);
  });
  let rt = 0; new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => { if (scenes.length) layout(); }, 90); }).observe(el.stage);
}

/* ============================================================ цикл */
let last = 0, fAcc = 0, fN = 0, msAcc = 0;
function frame(now) {
  requestAnimationFrame(frame);
  if (frozen) return;
  const raw = Math.min(.05, (now - last) / 1000 || .016); last = now;
  const dt = raw * S.speed, t0 = performance.now();
  update(dt, false);
  scenes.forEach(s => { sampleBg(s, now); renderScene(s, dt); });
  msAcc += performance.now() - t0; fN++; fAcc += raw;
  if (fAcc >= .5) {
    const fps = fN / fAcc; el.fps.innerHTML = '<b class="' + (fps >= 55 ? 'fps-good' : fps < 30 ? 'fps-bad' : '') + '">' + Math.round(fps) + '</b> fps';
    el.ft.textContent = (msAcc / fN).toFixed(1) + ' мс'; fAcc = 0; fN = 0; msAcc = 0;
    if (S.manualP == null) { el.rgScrub.value = S.dir === 'in' ? S.p : 1 - S.p; el.rgScrub.style.setProperty('--v', (S.dir === 'in' ? S.p : 1 - S.p) * 100 + '%'); el.ovScrub.textContent = (S.dir === 'in' ? 'вход ' : 'выход ') + S.p.toFixed(2); }
    else { el.ovScrub.textContent = S.scrubDir === 'in' ? 'вход ' + S.p.toFixed(2) : 'выход ' + S.p.toFixed(2); el.rgScrub.style.setProperty('--v', S.p * 100 + '%'); }
    if (S.auto) setRange(el.rgLevel, S.level);
    el.ovLevel.textContent = (S.auto ? S.level : S.manualLevel).toFixed(2);
    const dl = $('[data-act=dialog]'); const want = S.script ? '↻ Перезапустить диалог ' : '▶ Симуляция полного диалога '; if (dl.firstChild.nodeValue !== want) dl.firstChild.nodeValue = want;
    $$('[data-act=state]').forEach(b => b.classList.toggle('on', b.dataset.v === S.state && visibleNow()));
  }
}

function pickConcept(v) {
  if (v == null) return 0; const n = Number(v); if (!isNaN(n) && n >= 1 && n <= concepts.length) return n - 1;
  const i = concepts.findIndex(c => c.id === v); return i >= 0 ? i : 0;
}
function boot() {
  if (booted) return; booted = true;
  ['stage', 'scenes', 'errbar', 'errbox', 'concepts', 'panel', 'tgCmp', 'tgTr', 'tgQt', 'tgAuto', 'rgLevel', 'rgSlow', 'rgScrub', 'ovLevel', 'ovSlow', 'ovScrub', 'fps', 'ft', 'lsz', 'infoTitle', 'infoQt', 'infoCost'].forEach(id => el[id] = document.getElementById(id));
  if (!BG_FN[S.bg]) S.bg = 'game';
  S.ci = pickConcept(Q.get('c')); renderConcepts(); bindUI();
  if (Q.get('style') && stylesDef()[Q.get('style')]) S.style = Q.get('style');
  if (Q.get('wind')) S.wind = Q.get('wind');
  if (Q.get('tr') != null) S.showTr = Q.get('tr') !== '0';
  if (Q.get('qt') === '1') S.qt = true;
  if (Q.get('cmp') === '1') S.compare = true;
  buildScenes();
  window.addEventListener('error', e => showErr('Ошибка: ' + (e.message || e)));
  if (STILL) {
    const st = STATES.includes(Q.get('s')) ? Q.get('s') : 'listening', tt = Number(Q.get('t') != null ? Q.get('t') : 3), vis = Q.get('vis') != null ? Number(Q.get('vis')) : 1;
    S.auto = false; S.manualLevel = Q.get('lv') != null ? Number(Q.get('lv')) : .55; S.level = S.slow = S.manualLevel; S.scn = Q.get('d') || 'short'; S.dlg = DLG[S.scn] || DLG.short;
    if (Q.get('scn') && DLG[Q.get('scn')]) { S.scn = Q.get('scn'); S.dlg = DLG[S.scn]; }
    enterState(st); S.manualP = vis; S.scrubDir = 'in'; S.dir = 'in'; S.p = vis;
    S.blendT = 1; S.blend = 1; S.prevState = st;
    const step = 1 / 60, n = Math.max(1, Math.round(tt / step));
    for (let i = 0; i < n; i++) { update(step, true); S.level = S.slow = S.manualLevel; scenes.forEach(s => { sampleBg(s, 1e9 + i * 200); renderScene(s, step); }); }
    scenes.forEach(s => { s.lastSample = -1; sampleBg(s, 2e9); renderScene(s, step); });
    frozen = true; syncUI(); el.ovScrub.textContent = 'вход ' + vis.toFixed(2);
    requestAnimationFrame(() => requestAnimationFrame(() => { window.__ready = true; }));
    requestAnimationFrame(frame);
    return;
  }
  syncUI();
  setTimeout(() => { S.dlg = DLG[S.scn]; enterState('listening'); }, 350);
  last = performance.now(); requestAnimationFrame(frame);
  window.__ready = true;
}

window.EolStudio = {
  register(def) { if (!def || !def.id) return; const i = concepts.findIndex(c => c.id === def.id); if (i >= 0) concepts[i] = def; else concepts.push(def); if (booted) { renderConcepts(); if (concepts.length === 1) createInstances(); } },
  state: S, concepts, act
};
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
