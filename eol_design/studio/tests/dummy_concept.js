// Временный тестовый концепт (НЕ в сборке по умолчанию): node build.js --with=tests/dummy_concept.js --out=tests/test_studio.html
EolStudio.register({
  id: 'dummy', title: 'Dummy Pill', tagline: 'Тестовое тело для проверки движка',
  qt: 'QPainter.drawRoundedRect + drawText; ничего не кэшируется.', cost: 'Canvas2D, ~0.2 мс/кадр, GL не нужен', size: { w: 520, h: 110 },
  create(env) {
    let w = 300, h = 84;
    const FONT = '"Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif';
    function wrap(g, s, maxW, maxLines) {
      const words = s.split(' '), lines = []; let cur = '';
      for (const wd of words) { const t = cur ? cur + ' ' + wd : wd; if (g.measureText(t).width > maxW && cur) { lines.push(cur); cur = wd; } else cur = t; }
      if (cur) lines.push(cur); return lines.slice(0, maxLines);
    }
    return {
      draw(g, m) {
        const acc = m.accent(m.state), cx = m.W / 2, bottom = m.H - 24;
        g.font = '500 19px ' + FONT;
        let text = '', sub = '';
        if (m.state === 'listening') text = m.transcript.text || '…';
        else if (m.state === 'thinking') text = 'Думаю…';
        else if (m.state === 'searching') text = 'Ищу в сети…';
        else if (m.state === 'speaking') text = m.reply.text.slice(0, Math.floor(m.reply.shown));
        else if (m.state === 'success') text = m.success.label, sub = m.success.sub;
        else if (m.state === 'pending_send') text = m.pending.to + ': ' + m.pending.text, sub = 'Отправка через ' + Math.ceil(m.pending.remaining) + ' с';
        else text = m.alarm.label;
        const maxW = 520, lines = wrap(g, text, maxW, 4);
        const tw = Math.max(120, ...lines.map(l => g.measureText(l).width));
        const tw2 = (m.showTranscript && m.state !== 'listening' && m.transcript.text) ? 0 : 0;
        const th = lines.length * 26 + (sub ? 22 : 0) + (m.showTranscript && m.state !== 'listening' ? 24 : 0);
        const tw_ = tw + 96, th_ = Math.max(64, th + 38);
        const k = 1 - Math.exp(-m.dt * 14); w += (tw_ - w) * k; h += (th_ - h) * k;
        const x = cx - w / 2, y = bottom - h;
        g.save(); g.shadowColor = 'rgba(0,0,0,.45)'; g.shadowBlur = 30; g.shadowOffsetY = 10;
        const lum = m.bg.luma, dark = lum < .55;
        g.fillStyle = dark ? '#17191f' : '#ffffff'; g.beginPath(); g.roundRect(x, y, w, h, 22); g.fill(); g.restore();
        g.strokeStyle = dark ? 'rgba(255,255,255,.1)' : 'rgba(0,0,0,.08)'; g.beginPath(); g.roundRect(x + .5, y + .5, w - 1, h - 1, 22); g.stroke();
        // индикатор: орб-заглушка, радиус от уровня
        const r = 12 + m.level * 6;
        g.fillStyle = 'rgba(' + acc + ',1)'; g.beginPath(); g.arc(x + 36, y + h / 2, r, 0, 7); g.fill();
        g.fillStyle = 'rgba(' + acc + ',.2)'; g.beginPath(); g.arc(x + 36, y + h / 2, r + 7 + m.slow * 8, 0, 7); g.fill();
        g.fillStyle = dark ? '#f3f5fa' : '#0e1118'; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
        let ty = y + 20; if (m.showTranscript && m.state !== 'listening' && m.transcript.text) { g.font = '400 13px ' + FONT; g.fillStyle = dark ? '#9aa2b4' : '#566070'; g.fillText('«' + m.transcript.text + '»', x + 68, ty + 6); ty += 24; }
        g.font = '500 19px ' + FONT; g.fillStyle = dark ? '#f3f5fa' : '#0e1118';
        lines.forEach((l, i) => g.fillText(l, x + 68, ty + 18 + i * 26));
        if (sub) { g.font = '400 13px ' + FONT; g.fillStyle = dark ? '#9aa2b4' : '#566070'; g.fillText(sub, x + 68, ty + 18 + lines.length * 26 - 2); }
        if (m.state === 'success') { g.strokeStyle = '#fff'; g.lineWidth = 3; g.beginPath(); g.moveTo(x + 29, y + h / 2); g.lineTo(x + 34, y + h / 2 + 5); g.lineTo(x + 44, y + h / 2 - 5); g.stroke(); }
        return { x, y, w, h, r: 22 };
      },
      destroy() {}
    };
  }
});
