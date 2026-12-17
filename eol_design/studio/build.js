// node build.js [--out=path] [--with=file.js,...] [--no-concepts]
// shell.html + src/lib.js + src/studio.js + src/concepts/*.js (по алфавиту) -> ../overlay_studio.html
// Каждый файл идёт в отдельном <script>: синтаксическая ошибка в одном концепте не роняет остальные.
const fs = require('fs'), path = require('path');
const root = __dirname;
const arg = (n, d) => { const a = process.argv.find(x => x.startsWith('--' + n + '=')); return a ? a.slice(n.length + 3) : d; };
const out = path.resolve(root, arg('out', '../overlay_studio.html'));
const extra = arg('with', '').split(',').filter(Boolean).map(p => path.resolve(root, p));
const noConcepts = process.argv.includes('--no-concepts');

const shell = fs.readFileSync(path.join(root, 'src/shell.html'), 'utf8');
const files = [];
const lib = path.join(root, 'src/lib.js');
if (fs.existsSync(lib)) files.push(lib); else console.warn('[build] WARN: src/lib.js не найден — пропущен (движок работает на fallback)');
files.push(path.join(root, 'src/studio.js'));
const cdir = path.join(root, 'src/concepts');
if (!noConcepts && fs.existsSync(cdir)) {
  fs.readdirSync(cdir).filter(f => f.endsWith('.js')).sort().forEach(f => files.push(path.join(cdir, f)));
}
files.push(...extra);

const tags = files.map(f => {
  const src = fs.readFileSync(f, 'utf8').replace(/<\/script/gi, '<\\/script');
  return '<script>/* ' + path.relative(root, f) + ' */\n' + src + '\n</script>';
}).join('\n');

const re = /<script>\s*\/\*INJECT_JS\*\/\s*<\/script>/;
let html;
if (re.test(shell)) html = shell.replace(re, () => tags);
else if (shell.includes('/*INJECT_JS*/')) html = shell.replace('/*INJECT_JS*/', () => '</script>' + tags + '<script>');
else throw new Error('в shell.html нет маркера /*INJECT_JS*/');

fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, html);
console.log('[build] ' + files.length + ' файлов -> ' + out + ' (' + (html.length / 1024).toFixed(0) + ' КБ)');
files.forEach(f => console.log('   + ' + path.relative(root, f)));
