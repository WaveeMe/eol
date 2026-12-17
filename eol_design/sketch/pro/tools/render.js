// node render.js "<variants e.g. 1,2,3 or all>" "<states e.g. listening,speaking>" "<levels e.g. 0.1,0.8>" [bg=dark|game] [t=3]
// Пишет PNG в pro/shots/vNN_<state>_l<level>.png. Предварительно: node build.js
const {chromium}=require('/opt/node22/lib/node_modules/playwright');
const fs=require('fs'),path=require('path');
const root=path.join(__dirname,'..');
(async()=>{
 const [vs,ss,ls,bg='dark',t='3']=process.argv.slice(2);
 const html=path.join(root,'index.html');
 const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--no-sandbox']});
 const p=await b.newPage({viewport:{width:640,height:760},deviceScaleFactor:1});
 const n=JSON.parse(fs.readFileSync(html,'utf8').match(/const SHADERS=(\[.*?\]);\nconst \$/s)[1]).length;
 const variants=vs==='all'?[...Array(n)].map((_,i)=>i+1):vs.split(',').map(Number);
 fs.mkdirSync(path.join(root,'shots'),{recursive:true});
 for(const v of variants)for(const s of ss.split(','))for(const l of ls.split(',')){
  await p.goto(`file://${html}?still=1&v=${v}&s=${s}&lv=${l}&t=${t}&bg=${bg}`);
  await p.waitForFunction('window.__ready===true',null,{timeout:60000});
  const err=await p.textContent('#err');
  const el=await p.$('#stage');
  const f=path.join(root,'shots',`v${String(v).padStart(2,'0')}_${s}_l${l}.png`);
  await el.screenshot({path:f});console.log(f,err?('ERR: '+err):'ok');
 }
 await b.close();
})().catch(e=>{console.error('FAIL',e.message.slice(0,400));process.exit(1)});
