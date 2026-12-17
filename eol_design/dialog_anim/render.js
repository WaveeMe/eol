// Плёнка кадров варианта и одиночные кадры.
//  node render.js a1 [a2 ...|all] [--n 12] [--cols 3] [--state searching] [--bg dark|game] [--full] [--scale 1]
//      -> frames/<id>_in.png, frames/<id>_out.png (контактные листы N кадров, p=0..1)
//  node render.js a1 --frame in:0.5 [--frame out:0.3 ...]   -> frames/<id>_in_0.50.png
// Перед запуском: node build.js. Печатает ошибки консоли страницы.
const {chromium}=require('/opt/node22/lib/node_modules/playwright');
const fs=require('fs'),path=require('path');
const root=__dirname;
(async()=>{
 const a=process.argv.slice(2),ids=[],frames=[];const o={n:12,cols:3,state:'searching',bg:'dark',full:false,scale:1};
 for(let i=0;i<a.length;i++){const x=a[i];
  if(x==='--n')o.n=+a[++i];else if(x==='--cols')o.cols=+a[++i];else if(x==='--state')o.state=a[++i];else if(x==='--bg')o.bg=a[++i];
  else if(x==='--full')o.full=true;else if(x==='--scale')o.scale=+a[++i];else if(x==='--frame')frames.push(a[++i]);else ids.push(x)}
 const html=path.join(root,'dist','index.html');
 const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--no-sandbox']});
 const pg=await b.newPage({viewport:{width:640,height:360},deviceScaleFactor:o.scale});
 const errs=[];pg.on('console',m=>{if((m.type()==='error'||m.type()==='warning')&&!/GPU stall/.test(m.text()))errs.push(m.type()+': '+m.text())});pg.on('pageerror',e=>errs.push('pageerror: '+e.message));
 await pg.goto('file://'+html+'?still=1&bg='+o.bg+'&s='+o.state);
 await pg.waitForFunction('window.__ready===true',null,{timeout:60000});
 const all=await pg.evaluate(()=>EOL_VARIANTS.map(v=>v.id));
 const list=(ids.length===0||ids[0]==='all')?all:ids;
 const clip=o.full?{x:0,y:0,width:640,height:360}:{x:90,y:60,width:460,height:240};
 fs.mkdirSync(path.join(root,'frames'),{recursive:true});
 for(const id of list){
  const meta=await pg.evaluate(id=>{const v=EOL_VARIANTS.find(v=>v.id===id);return v?{inMs:v.inMs,outMs:v.outMs}:null},id);
  if(!meta){console.log(id,'нет такого варианта (есть: '+all.join(',')+')');continue}
  const shot=async(dir,p)=>{
   const t=3+(dir==='in'?p*meta.inMs:p*meta.outMs)/1000;
   await pg.evaluate(([id,dir,p,t,s,bg])=>window.__frame({variant:id,dir,p,t,state:s,bg}),[id,dir,p,t,o.state,o.bg]);
   await pg.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
   return (await pg.screenshot({clip})).toString('base64');
  };
  if(frames.length){
   for(const f of frames){const [d,pp]=f.split(':');const img=await shot(d,+pp);const fn=path.join(root,'frames',`${id}_${d}_${(+pp).toFixed(2)}.png`);fs.writeFileSync(fn,Buffer.from(img,'base64'));console.log(fn)}
   continue;
  }
  for(const dir of ['in','out']){
   const imgs=[];for(let i=0;i<o.n;i++){const p=i/(o.n-1);imgs.push({p,b64:await shot(dir,p)})}
   const pg2=await b.newPage();
   const png=await pg2.evaluate(async([imgs,cols,w,h,dir,id])=>{
    const rows=Math.ceil(imgs.length/cols);const c=document.createElement('canvas');c.width=cols*w;c.height=rows*h;const g=c.getContext('2d');g.fillStyle='#000';g.fillRect(0,0,c.width,c.height);
    for(let i=0;i<imgs.length;i++){const im=new Image();im.src='data:image/png;base64,'+imgs[i].b64;await im.decode();const x=(i%cols)*w,y=Math.floor(i/cols)*h;g.drawImage(im,x,y,w,h);
     g.strokeStyle='rgba(255,255,255,.25)';g.strokeRect(x+.5,y+.5,w-1,h-1);g.font='bold 13px monospace';g.fillStyle='#fff';g.shadowColor='#000';g.shadowBlur=3;g.fillText(id+' '+dir+' p='+imgs[i].p.toFixed(2),x+8,y+16)}
    return c.toDataURL('image/png').split(',')[1]},[imgs,o.cols,clip.width*o.scale,clip.height*o.scale,dir,id]);
   await pg2.close();
   const fn=path.join(root,'frames',`${id}_${dir}.png`);fs.writeFileSync(fn,Buffer.from(png,'base64'));console.log(fn);
  }
 }
 const pe=await pg.evaluate(()=>window.__errors);
 const all2=[...new Set([...errs,...pe])];
 console.log(all2.length?'CONSOLE ERRORS:\n'+all2.join('\n'):'console: ok (no errors)');
 await b.close();
})().catch(e=>{console.error('FAIL',e.message.slice(0,600));process.exit(1)});
