// Скриншоты студии.
// node tools/render.js [концепты] [состояния] [фоны] [vis] [--lv=0.6 --t=3 --tr=1 --style=morph --wind=up --qt=1 --cmp --full --dpr=1 --html=path --scale=1]
//   концепты: "1,2,3" | "all" | id (c1,...)      состояния: "listening,speaking" | "all"
//   фоны: "game,dark,white" | "all"               vis: "1" или "0.3,0.7,1"
// Пример: node tools/render.js all listening,speaking all 1
// PNG -> studio/shots/<c>_<state>_<bg>[_v<vis>][_cmp].png ; по умолчанию снимается только #stage, --full — вся страница с панелью.
const { chromium } = require('/opt/node22/lib/node_modules/playwright');
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..');
const pos = process.argv.slice(2).filter(a => !a.startsWith('--'));
const opt = {}; process.argv.slice(2).filter(a => a.startsWith('--')).forEach(a => { const [k, v] = a.slice(2).split('='); opt[k] = v === undefined ? '1' : v; });
const ALL_S = ['listening', 'thinking', 'searching', 'speaking', 'success', 'pending_send', 'alarm'], ALL_BG = ['game', 'dark', 'white'];
const list = (v, all) => !v || v === 'all' ? all : v.split(',');
(async () => {
  const html = path.resolve(root, opt.html || '../overlay_studio.html');
  const cs = list(pos[0], ['1', '2', '3', '4', '5']), ss = list(pos[1], ['listening']), bgs = list(pos[2], ['game']), viss = list(pos[3], ['1']);
  const b = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: Number(opt.scale || 1) });
  const errs = []; p.on('pageerror', e => errs.push('pageerror: ' + e.message)); p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  fs.mkdirSync(path.join(root, 'shots'), { recursive: true });
  for (const c of cs) for (const s of ss) for (const bg of (opt.cmp ? [bgs[0]] : bgs)) for (const v of viss) {
    const q = new URLSearchParams({ still: '1', c, s, bg, vis: v, lv: opt.lv || '0.6', t: opt.t || '3', tr: opt.tr || '1', style: opt.style || 'morph', wind: opt.wind || 'up', dpr: opt.dpr || '1' });
    if (opt.qt) q.set('qt', '1'); if (opt.cmp) q.set('cmp', '1'); if (opt.scn) q.set('scn', opt.scn);
    errs.length = 0;
    await p.goto('file://' + html + '?' + q);
    await p.waitForFunction('window.__ready===true', null, { timeout: 60000 });
    const f = path.join(root, 'shots', `${c}_${s}_${opt.cmp ? 'cmp' : bg}${v !== '1' ? '_v' + v : ''}${opt.style ? '_' + opt.style : ''}.png`);
    await (opt.full ? p : await p.$('#stage')).screenshot({ path: f });
    console.log(f, errs.length ? 'ERR: ' + errs.join(' | ') : 'ok');
  }
  await b.close();
})().catch(e => { console.error('FAIL', e.message.slice(0, 600)); process.exit(1); });
