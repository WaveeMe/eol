/* B4 «Воздушная волна»: кольцо-волна от орба, рефракция реального фона (ctx.bgCanvas) в шейдере,
   капсула проявляется строго внутри круга, текст — непрерывная развёртка с blur за фронтом. */
(function(){
 const clamp=(x,a,b)=>Math.min(b===undefined?1:b,Math.max(a===undefined?0:a,x));
 const sstep=(a,b,x)=>{const t=clamp((x-a)/(b-a));return t*t*(3-2*t)};
 function bez(x1,y1,x2,y2){
  const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
  const X=t=>((ax*t+bx)*t+cx)*t,Y=t=>((ay*t+by)*t+cy)*t,dX=t=>(3*ax*t+2*bx)*t+cx;
  return x=>{x=clamp(x);let t=x;for(let i=0;i<6;i++){const e=X(t)-x;if(Math.abs(e)<1e-5)break;const d=dX(t);if(Math.abs(d)<1e-6)break;t-=e/d}
   let lo=0,hi=1;if(t<0||t>1){t=x;for(let i=0;i<24;i++){X(t)<x?lo=t:hi=t;t=(lo+hi)/2}}return Y(clamp(t))};
 }
 const waveIn=bez(.16,.84,.3,1),waveOut=bez(.6,0,.9,.4),orbOutE=bez(.5,0,.75,0),easeText=bez(.22,1,.36,1);
 const easeOut3=x=>1-Math.pow(1-clamp(x),3);
 // аналитическая пружина (шаг 0->1), k=260, c=20, m=1
 function spring(t,k,c){const w0=Math.sqrt(k),z=c/(2*w0);if(t<=0)return 0;
  if(z<1){const wd=w0*Math.sqrt(1-z*z);return 1-Math.exp(-z*w0*t)*(Math.cos(wd*t)+z*w0/wd*Math.sin(wd*t))}
  return 1-Math.exp(-w0*t)*(1+w0*t)}
 const IN=620,OUT=420,SOFT=64;

 const VS=`attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}`;
 const FS=`precision highp float;
uniform vec2 uRes;uniform vec2 uO;uniform float uR;uniform float uAmp;uniform float uTail;uniform float uPx;uniform vec3 uCol;uniform float uSp;
uniform sampler2D uBg;
float bump(float d,float w){float x=d/w;return exp(-x*x);}
// профиль искажения (px) и его производная
float D(float d,float w){return bump(d,w);}
float L(float d,float w){float x=d/w;return 2.*x*exp(-x*x);}   // линза: светлее снаружи, темнее внутри
void main(){
 vec2 px=vec2(gl_FragCoord.x,uRes.y-gl_FragCoord.y)/uPx;      // css px, y вниз
 vec2 v=px-uO;float len=max(length(v),.001);vec2 n=v/len;float ang=atan(v.y,v.x);
 float wob=(.7*sin(ang*5.+uR*.035)+.4*sin(ang*9.-uR*.05))*smoothstep(30.,120.,uR);
 float dist=len+wob*uAmp;
 vec2 disp=vec2(0.);float lum=0.,core=0.;float lumR=0.,lumB=0.;
 for(int k=0;k<3;k++){
  float rk=uR-uSp*float(k);float a=k==0?1.:(k==1?.35:.12);float w=9.+4.*float(k);
  if(k>0&&(uTail<.5||rk<4.))continue;
  float d=dist-rk;
  disp+=n*(-6.)*a*D(d,w);
  lum+=a*L(d,w);lumR+=a*L(d+1.5,w);lumB+=a*L(d-1.5,w);
  core+=a*bump(d,1.7);
 }
 float db=dist>uR?dist-uR:(uTail>.5?max(0.,(uR-2.*uSp)-dist):uR-dist);
 float band=1.-smoothstep(20.,28.,db);
 vec2 css=uRes/uPx;
 vec2 pr=px+disp*1.25,pg=px+disp,pb=px+disp*.75;
 vec3 c=vec3(texture2D(uBg,pr/css).r,texture2D(uBg,pg/css).g,texture2D(uBg,pb/css).b);
 vec3 tint=mix(vec3(1.),uCol,.45);
 vec3 light=vec3(max(lumR,0.),max(lum,0.),max(lumB,0.))*.55*tint+core*.4*mix(vec3(1.),uCol,.55);
 float dark=clamp(max(max(-lumR,-lum),-lumB)*.45,0.,.6);
 c=c*(1.-dark)+light;
 c+=uCol*bump(dist-uR,16.)*.07;
 float a=band*uAmp;
 // вне полосы a=0 -> прозрачно, фон остаётся родным
 gl_FragColor=vec4(c*a,a);
}`;

 (window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'b4',title:'Воздушная волна',
  desc:'Кольцо-волна расходится от орба: в полосе фронта шейдер преломляет реальный фон (хроматика R/B), капсула и рамка проявляются строго внутри круга, текст «развёртывается» за фронтом с blur 10→0; обратный ход — схлопывание.',
  qt:'QOpenGLWidget/QQuickFBO + GLSL-шейдер кольца; фон под окном снимается один раз (QScreen::grabWindow) и подаётся текстурой. Прогресс — QVariantAnimation 0→1 + QEasingCurve::BezierSpline, орб — OutBack/пружина, текст — QImage + маска DestinationIn, blur — 4 предрассчитанных уровня.',
  cost:'Средняя–высокая: шейдер с ~6–8 выборками фона на пиксель (окно ~500×150, дёшево по площади) + анимированный blur стекла; риск — захват фона (под видео рефракция «замирает», допустимо за 620 мс). Бюджет ≤2 мс GPU/кадр. В превью рефракция настоящая: берётся процедурный фон ctx.bgCanvas.',
  inMs:IN,outMs:OUT,
  mount(ctx){
   const stage=ctx.stage,cap=ctx.capsule,glass=ctx.glass,orb=ctx.orb,txt=ctx.txt;
   const PX=2,SW=ctx.W,SH=ctx.H;
   // --- WebGL кольцо (под капсулой, над фоном)
   const gc=document.createElement('canvas');gc.width=SW*PX;gc.height=SH*PX;
   gc.style.cssText='position:absolute;left:0;top:0;width:'+SW+'px;height:'+SH+'px;z-index:1;pointer-events:none';
   stage.appendChild(gc);
   let gl=null,prog=null,U={},tex=null,texVer=-1;
   try{
    gl=gc.getContext('webgl',{premultipliedAlpha:true,alpha:true,antialias:false,preserveDrawingBuffer:true});
    const mk=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));return o};
    prog=gl.createProgram();gl.attachShader(prog,mk(gl.VERTEX_SHADER,VS));gl.attachShader(prog,mk(gl.FRAGMENT_SHADER,FS));gl.linkProgram(prog);
    if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(prog));
    for(const n of ['uRes','uO','uR','uAmp','uTail','uPx','uCol','uSp','uBg'])U[n]=gl.getUniformLocation(prog,n);
    const bf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,bf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    const al=gl.getAttribLocation(prog,'a');gl.enableVertexAttribArray(al);gl.vertexAttribPointer(al,2,gl.FLOAT,false,0,0);
    tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);
    for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);
   }catch(e){console.error('b4 ring shader: '+e.message);gl=null}
   // --- 2D: подсветка рамки на фронте, пульс, вспышка (над капсулой)
   const fc=document.createElement('canvas');fc.width=SW*PX;fc.height=SH*PX;
   fc.style.cssText='position:absolute;left:0;top:0;width:'+SW+'px;height:'+SH+'px;z-index:4;pointer-events:none';
   stage.appendChild(fc);const g2=fc.getContext('2d');
   const brad=()=>{const r=parseFloat(getComputedStyle(glass).borderTopLeftRadius);return isFinite(r)?r:cap.offsetHeight/2};
   function rr(g,x,y,w,h,r){r=Math.min(r,w/2,h/2);g.beginPath();g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath()}
   const css=(c,a)=>'rgba('+Math.round(c[0]*255)+','+Math.round(c[1]*255)+','+Math.round(c[2]*255)+','+a+')';

   function cleanChars(){for(const s of ctx.chars()){s.style.opacity='';s.style.filter='';s.style.transform=''}}
   function cleanAll(){
    glass.style.webkitMaskImage=glass.style.maskImage='';glass.style.backdropFilter=glass.style.webkitBackdropFilter='';glass.style.visibility='';
    orb.style.transform='';orb.style.opacity='';orb.style.visibility='';txt.style.visibility='';ctx.orbSwirl=0;
    cleanChars();
   }
   function setBlur(b){const v=b>=.999?'':(b<=.01?'saturate(1.35)':'blur('+(28*b).toFixed(2)+'px) saturate(1.35)');glass.style.backdropFilter=v;glass.style.webkitBackdropFilter=v}
   function setMask(ox,oy,rc,full){
    if(full){glass.style.webkitMaskImage=glass.style.maskImage='';return}
    const m='radial-gradient(circle at '+ox.toFixed(1)+'px '+oy.toFixed(1)+'px,#000 '+Math.max(0,rc-10).toFixed(1)+'px,transparent '+Math.max(.01,rc).toFixed(1)+'px)';
    glass.style.webkitMaskImage=m;glass.style.maskImage=m;
   }
   function drawRing(ox,oy,R,amp,tail){
    if(!gl)return;
    gl.viewport(0,0,gc.width,gc.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
    if(amp<=0.002)return;
    if(texVer!==ctx.bgVersion||texVer<0){gl.bindTexture(gl.TEXTURE_2D,tex);gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,ctx.bgCanvas);texVer=ctx.bgVersion}
    gl.useProgram(prog);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);gl.uniform1i(U.uBg,0);
    gl.uniform2f(U.uRes,gc.width,gc.height);gl.uniform2f(U.uO,ox,oy);gl.uniform1f(U.uR,R);gl.uniform1f(U.uAmp,amp);gl.uniform1f(U.uTail,tail?1:0);
    gl.uniform1f(U.uPx,PX);gl.uniform3fv(U.uCol,ctx.color);gl.uniform1f(U.uSp,26);
    gl.drawArrays(gl.TRIANGLES,0,3);
   }
   function drawFx(o){
    g2.setTransform(PX,0,0,PX,0,0);g2.clearRect(0,0,SW,SH);
    const cx=cap.offsetLeft,cy=cap.offsetTop,cw=cap.offsetWidth,ch=cap.offsetHeight,r=brad();
    const col=ctx.color;
    if(o.front>0.01){ // рамка ярче на фронте волны (+40%)
     const gr=g2.createRadialGradient(o.ox,o.oy,Math.max(0,o.R-12),o.ox,o.oy,o.R+12);
     gr.addColorStop(0,css(col,0));gr.addColorStop(.5,css(col,.55*o.front));gr.addColorStop(1,css(col,0));
     g2.save();rr(g2,cx,cy,cw,ch,r);g2.strokeStyle=gr;g2.lineWidth=2;g2.shadowColor=css(col,.8*o.front);g2.shadowBlur=8;g2.stroke();g2.restore();
    }
    if(o.pulse>0.01){ // «последний вздох» рамки: 1.0 -> 1.35 -> 1.0
     g2.save();rr(g2,cx,cy,cw,ch,r);g2.strokeStyle=css(col,.5*o.pulse);g2.lineWidth=1.5;g2.shadowColor=css(col,.9*o.pulse);g2.shadowBlur=14;g2.stroke();g2.restore();
    }
    if(o.flash>0.01){ // вспышка #FFF7E6, 40 мс
     const gr=g2.createRadialGradient(o.ox,o.oy,0,o.ox,o.oy,34);
     gr.addColorStop(0,'rgba(255,247,230,'+(.95*o.flash)+')');gr.addColorStop(.4,'rgba(255,247,230,'+(.35*o.flash)+')');gr.addColorStop(1,'rgba(255,247,230,0)');
     g2.fillStyle=gr;g2.fillRect(o.ox-40,o.oy-40,80,80);
    }
   }
   function layoutChars(){
    const cs=ctx.chars();const tl=txt.offsetLeft;let x0=1e9,x1=-1e9;const xs=[];
    for(const s of cs){const a=tl+s.offsetLeft,b=a+s.offsetWidth;xs.push((a+b)/2);x0=Math.min(x0,a);x1=Math.max(x1,b)}
    return {cs,xs,x0,x1};
   }
   function textSweep(L,edge,soft){ // edge в координатах капсулы
    for(let i=0;i<L.cs.length;i++){
     const u=easeText(clamp((edge-L.xs[i])/soft)),s=L.cs[i].style;
     s.opacity=u.toFixed(3);s.filter=u<.999?'blur('+(10*(1-u)).toFixed(2)+'px)':'';s.transform='translateX('+(8*(1-u)).toFixed(2)+'px)';
    }
   }
   function textAll(L,a,blur){for(const c of L.cs){c.style.opacity=a.toFixed(3);c.style.filter=blur>.05?'blur('+blur.toFixed(2)+'px)':'';c.style.transform=''}}

   return {
    renderAt(p,dir,c){
     const cw=cap.offsetWidth,ch=cap.offsetHeight,cx=cap.offsetLeft,cy=cap.offsetTop;
     const oxl=orb.offsetLeft+orb.offsetWidth/2,oyl=orb.offsetTop+orb.offsetHeight/2;
     const ox=cx+oxl,oy=cy+oyl;
     const far=Math.max(Math.hypot(oxl,oyl),Math.hypot(cw-oxl,oyl),Math.hypot(oxl,ch-oyl),Math.hypot(cw-oxl,ch-oyl));
     const Rmax=far+24;
     const t=dir==='in'?p*IN:p*OUT;
     let orbS,orbOp,r,rc,amp,tail,glowK,blurK,txtMode,flash=0,front=0,pulse=0,swirl=0,hidden=false,full=false;
     if(dir==='in'){
      if(t<=0)hidden=true;
      if(t<60)orbS=.35*easeOut3(t/60);
      else{const sp=spring((t-60)/1000,260,20);const s=1+(sp-1)*(1-sstep(.75,1,p));orbS=.35+.65*s}
      orbOp=clamp(t/60);
      const q=waveIn((t-40)/420);r=q*Rmax;
      amp=(t<40?0:1)*sstep(0,.04,q)*(1-sstep(.7,1,q));tail=true;
      rc=Math.max(r,46*orbS);if(t>=460&&r>=Rmax-.5)full=true;
      glowK=easeOut3((t-40)/580);blurK=clamp((t-40)/420);blurK=blurK*blurK*(3-2*blurK);
      front=amp*(t<460?1:0)*.9;
      if(t>420)pulse=Math.sin(Math.PI*clamp((t-420)/200));
      swirl=2.4*(1-easeOut3((t-60)/300));
     }else{
      const qo=waveOut(t/360);r=Rmax*(1-qo);
      amp=.85*(t<360?1:0)*(1-sstep(.8,1,qo))*sstep(0,.05,qo+.05);tail=false;
      if(t<260)orbS=1;else orbS=1-orbOutE((t-260)/160);
      orbOp=1-sstep(.8,1,clamp((t-260)/160));
      rc=Math.max(r,46*orbS);
      glowK=1-sstep(0,300,t);blurK=1-clamp(t/360);blurK=blurK*blurK*(3-2*blurK);
      front=amp*.9;
      flash=Math.max(0,1-Math.abs(t-400)/20)*(t>=380&&t<=420?1:0);
      if(p>=1)hidden=true;
     }
     // видимость
     const vis=hidden?'hidden':'';cap.style.visibility=vis;
     if(hidden){cleanAll();cap.style.visibility='hidden';ctx.setGlow(0,0);drawRing(0,0,0,0,false);drawFx({ox,oy,R:0,front:0,pulse:0,flash:0});return}
     // орб
     if(dir==='in'&&p>=1&&false){}
     const atRest=dir==='in'&&p>=1;
     if(atRest){orb.style.transform='';orb.style.opacity='';ctx.orbSwirl=0}
     else{orb.style.transform='scale('+Math.max(0.0001,orbS).toFixed(4)+')';orb.style.opacity=orbOp.toFixed(3);ctx.orbSwirl=swirl}
     // стекло: маска круга + размытие подложки
     setMask(oxl,oyl,rc,full||atRest);
     if(atRest)setBlur(1);else setBlur(blurK);
     const gb=24*glowK,ga=.55*glowK,fa=.9*clamp(glowK*2.2);
     if(atRest){ctx.setGlow(24,.55);ctx.setFrameAlpha(.9)}else{ctx.setGlow(gb,ga);ctx.setFrameAlpha(dir==='in'?.9*clamp((t-40)/120):.9*clamp((420-t)/120+.3))}
     // текст
     const L=layoutChars();
     if(L.cs.length){
      if(dir==='in'){
       if(atRest)cleanChars();
       else{
        const s=easeText(clamp((t-200)/420));
        let edge=L.x0-SOFT*.2+s*(L.x1-L.x0+SOFT*1.4);
        const rl=waveIn((t-130)/420)*Rmax;edge=Math.min(edge,ox+rl);
        if(t<200)edge=-1e4;
        textSweep(L,edge,SOFT);
       }
      }else{
       const e=clamp(t/60);const ee=e*e;textAll(L,1-ee,8*ee);
      }
     }
     drawRing(ox,oy,r,amp,tail);
     drawFx({ox,oy,R:r,front,pulse,flash});
    },
    destroy(){cleanAll();try{if(gl){const x=gl.getExtension('WEBGL_lose_context');x&&x.loseContext()}}catch(e){}gc.remove();fc.remove()}
   };
  }
 });
})();
