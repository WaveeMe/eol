// node tools/dialog.js <c> <bg> [scn=short|search|cmd] [--step=0.3 --dur=12 --qt=1 --scale=1 --act=dialog|pending]
// Детерминированная симуляция (виртуальные часы) -> shots/dlg/<c>_<bg>_<scn>_NNN.png (кроп слоя 760x440) + контактный лист.
const { chromium } = require('/opt/node22/lib/node_modules/playwright');
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..');
const pos = process.argv.slice(2).filter(a => !a.startsWith('--'));
const opt = {}; process.argv.slice(2).filter(a => a.startsWith('--')).forEach(a => { const [k, v] = a.slice(2).split('='); opt[k] = v === undefined ? '1' : v; });
(async () => {
  const [c, bg, scn] = [pos[0] || '1', pos[1] || 'game', pos[2] || 'short'];
  const step = Number(opt.step || .3), dur = Number(opt.dur || 12);
  const b = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--no-sandbox'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push('pageerror: ' + e.message)); p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  await p.addInitScript(() => {
    let now = 0, cbs = [];
    window.requestAnimationFrame = cb => { cbs.push(cb); return cbs.length; };
    const pn = performance.now.bind(performance);
    performance.now = () => now;
    window.__tick = n => { for (let i = 0; i < n; i++) { now += 1000 / 60; const l = cbs; cbs = []; l.forEach(f => f(now)); } };
  });
  const q = new URLSearchParams({ c, bg }); if (opt.qt) q.set('qt', '1'); if (opt.style) q.set('style', opt.style);
  await p.goto('file://' + path.resolve(root, '../overlay_studio.html') + '?' + q);
  await p.waitForFunction('window.EolStudio', null, { timeout: 30000 });
  await p.evaluate(() => window.__tick(5));
  await p.waitForTimeout(600); // дать отработать boot-таймеру
  await p.evaluate(() => window.__tick(2));
  await p.evaluate(s => { window.EolStudio.state.auto = true; window.EolStudio.act('scn', s); }, scn).catch(() => { });
  await p.evaluate(() => window.EolStudio.act('dialog'));
  const dir = path.join(root, 'shots/dlg'); fs.mkdirSync(dir, { recursive: true });
  const box = await (await p.$('#stage')).boundingBox();
  const lw = 760, lh = 440, MARGIN = 48;
  const clip = { x: box.x + box.width / 2 - 380, y: box.y + box.height - MARGIN - lh, width: lw, height: lh };
  const n = Math.round(dur / step), per = Math.round(step * 60);
  const pre = `${c}_${bg}_${scn}`;
  fs.readdirSync(dir).filter(f => f.startsWith(pre + '_')).forEach(f => fs.unlinkSync(path.join(dir, f)));
  for (let i = 0; i < n; i++) {
    await p.evaluate(k => window.__tick(k), per);
    await p.screenshot({ path: path.join(dir, `${pre}_${String(i).padStart(3, '0')}.png`), clip });
  }
  console.log(pre, n, 'frames', errs.length ? 'ERR: ' + [...new Set(errs)].join(' | ') : 'ok');
  await b.close();
})().catch(e => { console.error('FAIL', e.message.slice(0, 600)); process.exit(1); });
