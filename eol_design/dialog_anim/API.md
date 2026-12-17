# API превью анимаций капсулы Эола
Файлы: src/shell.html (оболочка), src/variants/<id>.js (по файлу на вариант), build.js -> dist/index.html (один самодостаточный HTML), render.js -> PNG-кадры.
Вариант = чистая функция прогресса (детерминированно, без собственного rAF, прерываемо):
```js
(window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'a1', title:'Ветряная нить', desc:'...одна строка...',
  qt:'как ляжет в Qt', cost:'цена по перформансу',
  inMs:760, outMs:540,
  mount(ctx){ // ctx: {stage:HTMLElement(640x360, position:relative, тёмный/«игровой» фон),
              //  capsule:HTMLElement(.capsule, absolute по центру stage, 300x104 стекло; внутри canvas.orb 84x84 и .txt),
              //  W:640,H:360, color:[r,g,b] 0..1 цвет состояния, state}
    // создай нужные канвасы/элементы внутри ctx.stage (z-index над/под капсулой) и верни:
    return { renderAt(p, dir, ctx){ /* p 0..1 прогресс фазы; dir 'in'|'out'; p=1,dir='in' => капсула полностью видна;
                        p=1,dir='out' => полностью скрыта, ничего не торчит */ },
             destroy(){} };
  }
});
```
Shell: выбор варианта, кнопки «Появиться», «Исчезнуть», «Повтор (in→пауза→out)», ползунок скраббинга p, замедление 1×/0.25×, состояния (слушаю/думаю/ищу/говорю), фон тёмный/игровой, ?still=1&v=a1&dir=in&p=0.5 для статичных кадров (window.__ready=true), ?v=.. автозапуск.
Капсула в оболочке: стекло (backdrop-filter blur, рамка цвета состояния, свечение), орб — WebGL canvas с шейдером «Стеклянный шторм» (/mnt/project-files/eol_design/sketch/pro/shaders/v01_glass_storm.frag; смотри как он подключён в /mnt/project-files/eol_design/sketch/pro/template.html), текст справа «Ищу в интернете» и т.п.
Стиль: студийное качество, 60fps, без картинок-заглушек, всё процедурно. Сохраняй JS чистым, без внешних зависимостей/CDN.
