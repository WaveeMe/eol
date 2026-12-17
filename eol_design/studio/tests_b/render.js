// node render.js "<query>" out.png   (например: "sheet=orb&states=listening&size=200")
const {chromium}=require('/opt/node22/lib/node_modules/playwright');
const path=require('path');
(async()=>{
 const [q,out]=process.argv.slice(2);
 const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--no-sandbox']});
 const p=await b.newPage({viewport:{width:1000,height:700},deviceScaleFactor:1});
 p.on('console',m=>console.log('console:',m.text().slice(0,600)));
 p.on('pageerror',e=>console.log('pageerror:',e.message.slice(0,600)));
 await p.goto('file://'+path.join(__dirname,'test.html')+'?'+q);
 await p.waitForFunction('window.__ready===true',null,{timeout:60000});
 const err=await p.textContent('#err');if(err)console.log('ERR:',err);
 const el=await p.$('#c');await el.screenshot({path:out});console.log('ok',out);
 await b.close();
})().catch(e=>{console.error('FAIL',e.message.slice(0,500));process.exit(1)});
