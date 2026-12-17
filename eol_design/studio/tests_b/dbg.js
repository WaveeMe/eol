const {chromium}=require('/opt/node22/lib/node_modules/playwright');
(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--no-sandbox']});
const p=await b.newPage();p.on('console',m=>console.log(m.text().slice(0,1500)));p.on('pageerror',e=>console.log(e.message));
await p.goto('file://'+__dirname+'/test.html?sheet=self');
console.log(await p.evaluate(()=>{const o=EolLib.createOrb({size:100});if(!o)return "null";const gl=o.canvas.getContext("webgl2");return String(gl.isContextLost())+" "+gl.getError()}));
await b.close()})();
