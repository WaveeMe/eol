/* EolLib — общая библиотека overlay_studio (Coder B).
   Математика/пружины · текст · иконки · орб (WebGL) · reveal-компоновщик · тени.
   Автономно, без зависимостей. window.EolLib */
(function(){
'use strict';

/* ───────────────────────── математика ───────────────────────── */
const clamp=(x,a,b)=>x<a?a:x>b?b:x;
const lerp=(a,b,t)=>a+(b-a)*t;
function smooth(a,b,x){const t=clamp((x-a)/(b-a),0,1);return t*t*(3-2*t);}
const easeOutCubic=x=>{x=clamp(x,0,1);const u=1-x;return 1-u*u*u;};
const easeInCubic=x=>{x=clamp(x,0,1);return x*x*x;};
const easeInOutCubic=x=>{x=clamp(x,0,1);return x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;};
const easeOutExpo=x=>{x=clamp(x,0,1);return x>=1?1:1-Math.pow(2,-10*x);};
const easeOutBack=(x,s)=>{x=clamp(x,0,1);s=s===undefined?1.70158:s;const u=x-1;return 1+(s+1)*u*u*u+s*u*u;};
/* step-response пружины на x∈[0..1]; omega — «скорость» (рад на единицу x). y(0)=0, y(1)=1 (хвост дожимается) */
function springEase(x,zeta,omega){
  if(x<=0)return 0; if(x>=1)return 1;
  zeta=zeta===undefined?.7:zeta; omega=omega===undefined?14:omega;
  let y;
  if(zeta<.9999){
    const wd=omega*Math.sqrt(1-zeta*zeta);
    y=1-Math.exp(-zeta*omega*x)*(Math.cos(wd*x)+zeta*omega/wd*Math.sin(wd*x));
  }else if(zeta<1.0001){
    y=1-Math.exp(-omega*x)*(1+omega*x);
  }else{
    const s=Math.sqrt(zeta*zeta-1),r1=-omega*(zeta-s),r2=-omega*(zeta+s);
    y=1-(r2*Math.exp(r1*x)-r1*Math.exp(r2*x))/(r2-r1);
  }
  const k=smooth(.88,1,x);           // мягкая «посадка» ровно в 1
  return y+(1-y)*k;
}
/* Пружина (масса 1): k — жёсткость, d — демпфирование. Точное аналитическое решение — стабильна при любых dt */
class Spring{
  constructor(pos,k,d){this.pos=pos||0;this.vel=0;this.target=this.pos;this.k=k===undefined?180:k;this.d=d===undefined?2*Math.sqrt(this.k)*.8:d;}
  snap(v){this.pos=v;this.target=v;this.vel=0;return this;}
  step(dt){
    if(dt>.05)dt=.05; if(dt<=0)return this.pos;
    const w0=Math.sqrt(this.k),z=this.d/(2*w0),x=this.pos-this.target,v=this.vel;
    let nx,nv;
    if(z<.9999){
      const wd=w0*Math.sqrt(1-z*z),e=Math.exp(-z*w0*dt),c=Math.cos(wd*dt),s=Math.sin(wd*dt),B=(v+z*w0*x)/wd;
      nx=e*(x*c+B*s); nv=e*(v*c+s*(-z*w0*B-x*wd));
    }else if(z<1.0001){
      const e=Math.exp(-w0*dt),B=v+w0*x;
      nx=e*(x+B*dt); nv=e*(B-w0*(x+B*dt));
    }else{
      const q=Math.sqrt(z*z-1),r1=-w0*(z-q),r2=-w0*(z+q),c2=(v-r1*x)/(r2-r1),c1=x-c2,e1=Math.exp(r1*dt),e2=Math.exp(r2*dt);
      nx=c1*e1+c2*e2; nv=c1*r1*e1+c2*r2*e2;
    }
    this.pos=this.target+nx; this.vel=nv; return this.pos;
  }
}
function hsl(h,s,l){ // h 0..360, s,l 0..1 -> [r,g,b] 0..255
  h=((h%360)+360)%360/360;
  const f=(n)=>{const k=(n+h*12)%12,a=s*Math.min(l,1-l);return Math.round(255*(l-a*Math.max(-1,Math.min(k-3,9-k,1))));};
  return [f(0),f(8),f(4)];
}
function mix(a,b,t,out){out=out||[0,0,0];out[0]=a[0]+(b[0]-a[0])*t;out[1]=a[1]+(b[1]-a[1])*t;out[2]=a[2]+(b[2]-a[2])*t;return out;}
function rgba(c,a){return 'rgba('+(c[0]+.5|0)+','+(c[1]+.5|0)+','+(c[2]+.5|0)+','+(a===undefined?1:Math.round(clamp(a,0,1)*1000)/1000)+')';}
function rgb(c){return 'rgb('+(c[0]+.5|0)+','+(c[1]+.5|0)+','+(c[2]+.5|0)+')';}

/* ───────────────────────── шрифты ───────────────────────── */
const FONT={
  ui:'"Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif',
  display:'"Segoe UI Variable Display","Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif',
  mono:'"Cascadia Mono","Cascadia Code",Consolas,"SF Mono",ui-monospace,monospace'
};

/* ───────────────────────── путь скруглённого прямоугольника ───────────────────────── */
function roundRect(g,x,y,w,h,r){
  r=Math.max(0,Math.min(r||0,w/2,h/2));
  g.moveTo(x+r,y);g.lineTo(x+w-r,y);g.arcTo(x+w,y,x+w,y+r,r);
  g.lineTo(x+w,y+h-r);g.arcTo(x+w,y+h,x+w-r,y+h,r);
  g.lineTo(x+r,y+h);g.arcTo(x,y+h,x,y+h-r,r);
  g.lineTo(x,y+r);g.arcTo(x,y,x+r,y,r);g.closePath();
}

/* ───────────────────────── текст ───────────────────────── */
const _mCache=new Map();
function measure(g,str,font){
  const k=font+'|'+str,c=_mCache.get(k);
  if(c!==undefined)return c;
  g.font=font;const w=g.measureText(str).width;
  if(_mCache.size>6000)_mCache.clear();
  _mCache.set(k,w);return w;
}
const _wCache=new Map();
function wrap(g,str,font,maxW,maxLines){
  maxLines=maxLines||99;
  const key=font+'|'+maxW+'|'+maxLines+'|'+str,hit=_wCache.get(key);
  if(hit)return hit;
  const lines=[];
  const words=String(str).split(/\s+/);
  let cur='';
  let over=false;
  const pushLine=(s)=>{if(lines.length<maxLines)lines.push(s);else over=true;};
  for(let i=0;i<words.length;i++){
    let w=words[i];
    if(!w)continue;
    if(over)break;
    const tryS=cur?cur+' '+w:w;
    if(measure(g,tryS,font)<=maxW){cur=tryS;continue;}
    if(cur){pushLine(cur);cur='';}
    // слово длиннее строки — мягко рвём по символам (с дефисом)
    while(measure(g,w,font)>maxW&&w.length>2&&!over){
      let lo=1,hi=w.length-1;
      while(lo<hi){const mid=(lo+hi+1)>>1;if(measure(g,w.slice(0,mid)+'-',font)<=maxW)lo=mid;else hi=mid-1;}
      pushLine(w.slice(0,lo)+'-');w=w.slice(lo);
    }
    cur=w;
  }
  if(cur&&!over)pushLine(cur);
  else if(cur&&over){/* отброшено */}
  if(over&&lines.length){ // усечение последней строки многоточием
    let s=lines[lines.length-1];
    while(s.length>1&&measure(g,s+'…',font)>maxW)s=s.slice(0,-1).replace(/[\s\-]+$/,'');
    lines[lines.length-1]=s+'…';
  }
  if(_wCache.size>200)_wCache.clear();
  _wCache.set(key,lines);
  return lines;
}
const _rv={x:0,y:0,chars:0};
/* Рисует lines с проявлением последних ~fade символов (альфа по символу + мелкий сдвиг по y).
   opts:{font,color:css|[r,g,b],alpha,fade(6),dy(2.5),align:'left'|'center'|'right',baseline,lineAlpha:[..]|fn(i,n)->0..1, w:ширина для align}
   Возвращает общий объект {x,y,chars}: позиция «курсора» после последнего проявленного символа (переиспользуется!). */
function revealLines(g,lines,x,y,lh,shown,opts){
  opts=opts||{};
  const font=opts.font||('15px '+FONT.ui),fade=opts.fade||6,dy=opts.dy===undefined?2.5:opts.dy,A=opts.alpha===undefined?1:opts.alpha;
  const col=opts.color===undefined?'#fff':(typeof opts.color==='string'?opts.color:rgb(opts.color));
  const align=opts.align||'left';
  g.font=font;g.textBaseline=opts.baseline||'alphabetic';g.textAlign='left';g.fillStyle=col;
  let left=shown;const n=lines.length;
  _rv.x=x;_rv.y=y;_rv.chars=0;
  const ga0=g.globalAlpha;
  for(let i=0;i<n&&left>0;i++){
    const ln=lines[i],len=ln.length;
    const la=(opts.lineAlpha?(typeof opts.lineAlpha==='function'?opts.lineAlpha(i,n):opts.lineAlpha[i]):1)*A;
    if(la<=.003){left-=len;continue;}
    const full=Math.min(len,Math.floor(Math.max(0,left-fade)));
    const tail=Math.min(len,Math.ceil(left));
    const w=measure(g,ln,font);
    let ox=x;
    if(align==='center')ox=x-w/2;else if(align==='right')ox=x-w;
    const yy=y+i*lh;
    g.globalAlpha=ga0*la;
    if(full>0){g.fillText(full>=len?ln:ln.slice(0,full),ox,yy);}
    let cx=ox+(full>0?(full>=len?w:measure(g,ln.slice(0,full),font)):0);
    for(let j=full;j<tail;j++){
      const t=clamp((left-j)/fade,0,1),e=t*t*(3-2*t);
      const ch=ln[j];
      const wPre=measure(g,ln.slice(0,j+1),font),wCh=measure(g,ch,font);
      const gx=ox+wPre-wCh;
      g.globalAlpha=ga0*la*e;
      if(ch!==' ')g.fillText(ch,gx,yy+dy*(1-e));
      cx=ox+wPre;
    }
    _rv.x=cx;_rv.y=yy;_rv.chars+=Math.min(len,tail);
    left-=len;
  }
  g.globalAlpha=ga0;
  return _rv;
}
const text={measure,wrap,revealLines};

/* ───────────────────────── иконки (24×24, stroke) ───────────────────────── */
const _P={};
function mkIcons(){
  const P=(d)=>new Path2D(d);
  _P.mic=[P('M12 3.2a3 3 0 0 1 3 3v5.6a3 3 0 0 1-6 0V6.2a3 3 0 0 1 3-3z'),P('M5.6 11.2a6.4 6.4 0 0 0 12.8 0'),P('M12 17.6v3.2M8.6 20.8h6.8')];
  _P.spark=[P('M12 3.2c.7 4.9 2.9 7.1 8 8.8-5.1 1.7-7.3 3.9-8 8.8-.7-4.9-2.9-7.1-8-8.8 5.1-1.7 7.3-3.9 8-8.8z')];
  _P.search=[P('M10.8 4.4a6.4 6.4 0 1 1 0 12.8 6.4 6.4 0 0 1 0-12.8z'),P('M15.6 15.6l4.8 4.8')];
  _P.check=[P('M5 12.6l4.6 4.6L19 7.2')];
  _P.send=[P('M21.2 3.6L2.9 10.8c-.7.3-.7 1.3.1 1.5l4.5 1.4 1.8 5.5c.2.7 1 .8 1.5.3l2.4-2.3 4.4 3.3c.6.4 1.4.1 1.6-.6L22.7 4.9c.2-.9-.7-1.6-1.5-1.3z'),P('M7.6 13.8l9.8-6.2')];
  _P.bell=[P('M6 16.4V11a6 6 0 0 1 12 0v5.4l1.7 2.1H4.3z'),P('M10 21a2.2 2.2 0 0 0 4 0'),P('M12 3.2V5')];
  _P.close=[P('M6.2 6.2l11.6 11.6M17.8 6.2L6.2 17.8')];
  _P.wave=[P('M4 10.4v3.2'),P('M8 7.2v9.6'),P('M12 4v16'),P('M16 7.6v8.8'),P('M20 10.4v3.2')];
}
mkIcons();
const CHECK_LEN=20.9;
const WAVE_H=[.16,.48,1,.44,.16];
function iconDraw(g,name,x,y,size,color,lineW,progress){
  const paths=_P[name];if(!paths)return;
  const s=size/24;
  g.save();g.translate(x,y);g.scale(s,s);
  g.strokeStyle=typeof color==='string'?color:rgb(color);
  g.lineWidth=(lineW===undefined?1.8:lineW)/s*(size/24>0?1:1)*1; // lineW задаётся в итоговых px
  g.lineCap='round';g.lineJoin='round';
  if(name==='check'){
    const p=progress===undefined?1:clamp(progress,0,1);
    if(p<=0){g.restore();return;}
    g.setLineDash([CHECK_LEN*p+.001,CHECK_LEN*2]);
    g.stroke(paths[0]);g.setLineDash([]);
  }else if(name==='wave'&&progress!==undefined){
    const a=clamp(progress,0,1);
    g.beginPath();
    for(let i=0;i<5;i++){const cx=4+i*4,h=(2+WAVE_H[i]*(8*a+ (1-a)*0.001)+.0)*1;g.moveTo(cx,12-h);g.lineTo(cx,12+h);}
    g.stroke();
  }else{
    for(let i=0;i<paths.length;i++)g.stroke(paths[i]);
  }
  g.restore();
}
const icons={draw:iconDraw,names:['mic','spark','search','check','send','bell','close','wave']};

/* ───────────────────────── тени ───────────────────────── */
const _shSprites=new Map();
function shadowSprite(r,blur){
  const key=(r*2|0)+'_'+(blur*2|0);
  let s=_shSprites.get(key);if(s)return s;
  const m=Math.ceil(blur*1.6),k=Math.ceil(r)+2,side=2*(m+k)+2;
  const c=document.createElement('canvas');c.width=c.height=side;
  const g=c.getContext('2d');
  const OFF=side+50;
  g.shadowColor='#000';g.shadowBlur=blur;g.shadowOffsetX=OFF;g.shadowOffsetY=0;
  g.fillStyle='#000';g.beginPath();roundRect(g,m-OFF,m,2*k+2,2*k+2,r);g.fill();
  s={c,m,k,side};
  if(_shSprites.size>64)_shSprites.clear();
  _shSprites.set(key,s);return s;
}
function shadowLayer(g,x,y,w,h,r,blur,alpha){
  if(alpha<=.002||w<=0||h<=0)return;
  const s=shadowSprite(r,blur),c=s.c,m=s.m,k=s.k,e=m+k,side=s.side;
  if(w<2*k+2||h<2*k+2){ // крохотное тело — одна растянутая копия
    {const ga0=g.globalAlpha;g.globalAlpha=ga0*alpha;g.drawImage(c,0,0,side,side,x-m,y-m,w+2*m,h+2*m);g.globalAlpha=ga0;}return;
  }
  const ga=g.globalAlpha;g.globalAlpha=ga*alpha;
  const X=x-m,Y=y-m,Wd=w+2*m,Hd=h+2*m,mw=Wd-2*e,mh=Hd-2*e,sm=side-2*e;
  g.drawImage(c,0,0,e,e,X,Y,e,e);
  g.drawImage(c,e,0,sm,e,X+e,Y,mw,e);
  g.drawImage(c,side-e,0,e,e,X+e+mw,Y,e,e);
  g.drawImage(c,0,e,e,sm,X,Y+e,e,mh);
  g.drawImage(c,e,e,sm,sm,X+e,Y+e,mw,mh);
  g.drawImage(c,side-e,e,e,sm,X+e+mw,Y+e,e,mh);
  g.drawImage(c,0,side-e,e,e,X,Y+e+mh,e,e);
  g.drawImage(c,e,side-e,sm,e,X+e,Y+e+mh,mw,e);
  g.drawImage(c,side-e,side-e,e,e,X+e+mw,Y+e+mh,e,e);
  g.globalAlpha=ga;
}
/* Чистая многослойная тень: контактная + средняя + ambient. bounds {x,y,w,h,r}; o:{y:14,blur:34,alpha:.38,spread:0,hollow:false} */
function shadow(g,b,o){
  o=o||{};
  const oy=o.y===undefined?14:o.y,bl=o.blur===undefined?34:o.blur,al=o.alpha===undefined?.38:o.alpha,sp=o.spread||0;
  const r=(b.r||0)+sp,x=b.x-sp,y=b.y-sp,w=b.w+2*sp,h=b.h+2*sp;
  shadowLayer(g,x,y+oy*.9,w+bl*.3,h,r+bl*.15,bl,al*.55);   // ambient (широкая)
  shadowLayer(g,x,y+oy*.45,w,h,r,Math.max(4,bl*.38),al*.62);
  shadowLayer(g,x,y+Math.max(1,oy*.12),w,h,r,Math.max(2,bl*.1),al*.5);   // контакт
  if(o.hollow){g.save();g.globalCompositeOperation='destination-out';g.beginPath();roundRect(g,b.x,b.y,b.w,b.h,b.r||0);g.fillStyle='#000';g.fill();g.restore();}
}

/* ───────────────────────── орб (WebGL) ───────────────────────── */
const ORB_VS_300='#version 300 es\nvoid main(){vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));gl_Position=vec4(p*2.-1.,0.,1.);}';
const ORB_VS_100='attribute vec2 aP;void main(){gl_Position=vec4(aP,0.,1.);}';
const ORB_FS=`
precision highp float;
uniform vec2 uRes;
uniform float uTime,uLevel,uSlow,uRad,uLight,uLook,uSeed;
uniform vec4 uState;   // x слушаю, y думаю, z говорю, w тревога
uniform vec4 uExt;     // x поиск, y успех(t 0..1, -1 нет), z прогресс отсчёта(1..0, -1 нет), w «сохранять цвет»
uniform vec3 uCol,uCol2;
#define PI 3.14159265
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;mat2 m=mat2(1.6,-1.2,1.2,1.6);for(int i=0;i<5;i++){s+=a*vn(p);p=m*p+7.3;a*=.5;}return s;}
float fbm3(vec2 p){float s=0.,a=.5;mat2 m=mat2(1.6,-1.2,1.2,1.6);for(int i=0;i<3;i++){s+=a*vn(p);p=m*p+7.3;a*=.5;}return s;}
vec2 rot(vec2 p,float a){float c=cos(a),s=sin(a);return vec2(c*p.x-s*p.y,s*p.x+c*p.y);}
vec3 tone(vec3 c,float k){
 float L=dot(c,vec3(.2126,.7152,.0722));
 float Lt=1.-exp(-L*k);
 vec3 o=c*(Lt/max(L,1e-4));
 o=mix(vec3(Lt),o,1.22);
 float mx=max(o.r,max(o.g,o.b));
 o/=max(1.,mx);
 o=mix(o,vec3(Lt),smoothstep(.88,1.,Lt)*.3);
 return clamp(o,0.,1.);
}
vec2 plasma(vec2 uv,float t,float warp,float swirl,float dirS){
 uv=rot(uv,swirl*(1.-min(length(uv),1.)));
 vec2 q=vec2(fbm(uv*1.5+t*.15),fbm(uv*1.5+5.2-t*.12));
 vec2 q2=vec2(fbm(uv*2.3+warp*q+vec2(1.7,9.2)+t*.08),fbm(uv*2.3+warp*q+vec2(8.3,2.8)-t*.1));
 float f=fbm(uv*1.7+warp*q2+vec2(t*.1));
 float fl=0.;
 for(int k=0;k<2;k++){
  float ph=fract(uTime*.16*abs(dirS)+float(k)*.5);
  float sc=dirS>0.?mix(1.7,1.,ph):mix(1.,1.7,ph);
  fl+=fbm3(uv*sc*2.1+warp*.6*q2+float(k)*3.1)*sin(ph*PI);
 }
 f=mix(f,fl*.9+.06,.4*min(abs(dirS),1.));
 float v=1.-abs(2.*fbm3(uv*2.8+warp*.9*q2-t*.07)-1.);
 return vec2(f,pow(v,6.));
}
vec3 palette(float f,vec3 voidc,vec3 acc){
 vec3 c=mix(voidc,uCol2*.62,smoothstep(.05,.45,f));
 c=mix(c,uCol,smoothstep(.45,.8,f));
 c=mix(c,acc*1.1,smoothstep(.82,1.,f)*.8);
 return c;
}
// студийное окружение: большой софтбокс слева-сверху, тонкий страйп справа-снизу, цветные контровые
vec3 env(vec3 r,vec3 acc){
 vec2 l=rot(r.xy-vec2(-.46,.52),.62);
 vec2 q=abs(l)-vec2(.27,.12);
 float sd=length(max(q,0.))+min(max(q.x,q.y),0.)-.035;
 float key=smoothstep(.09,-.012,sd);
 key*=1.-.45*(smoothstep(.016,.002,abs(l.x))+smoothstep(.016,.002,abs(l.y)))*step(sd,0.);
 vec2 b=rot(r.xy-vec2(.52,-.44),-.6)/vec2(.34,.055);
 float strip=smoothstep(1.,.15,length(b));
 float back=smoothstep(.2,-1.,r.z);
 vec3 e=vec3(.025,.03,.05)+acc*.12*smoothstep(-.9,.9,r.y);
 e+=vec3(1.,.985,.96)*key*1.55;
 e+=mix(uCol2,vec3(1.),.35)*strip*.75;
 e+=mix(uCol,uCol2,.5)*back*(.35+.35*smoothstep(-.6,.8,r.x));
 return e;
}
void main(){
 float m=min(uRes.x,uRes.y);
 float sc=.2/uRad;
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m*sc;
 float px=sc/m;
 float r=length(p);
 float wI=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);
 float act=1.-wI;
 float srch=uExt.x;
 float suc=uExt.y,sOn=step(0.,suc),sT=max(suc,0.);
 float keep=uExt.w;
 float L=uLevel*(1.-wI*.9*(1.-keep));
 float pulse=pow(.5+.5*sin(uTime*6.*PI),3.)*uState.w;
 float R=W(.185,.19,.2,.205,.2)+.006*sin(uTime*.6)*wI+.012*L+.02*pulse+sOn*.02*exp(-sT*7.);
 float look=uLook;
 float isRing=step(.5,look)*step(look,1.5);
 float isLens=step(1.5,look)*step(look,2.5);
 float isCore=step(2.5,look);
 float spd=W(.15,.6,1.,.9,2.6)*(1.-.5*srch)+srch*.5;
 float t=uTime*spd;
 float swirl=W(.5,1.1+1.2*uSlow,2.4,1.2+1.2*uSlow,2.)*(1.-.5*srch);
 float warp=W(1.6,2.2+1.2*uLevel,2.6,2.2+1.2*uLevel,3.2+pulse);
 float bright=W(.42,.62+.5*uLevel,.8+.08*sin(uTime*7.5),.72+.55*uLevel,.9+1.1*pulse);
 bright*=1.+sOn*.7*exp(-sT*4.)+srch*.35+sOn*.25;
 bright=mix(bright,max(bright,.7),keep);
 float desat=wI*.45*(1.-keep);
 float dirS=uState.z-uState.x;
 vec3 acc=clamp(uCol+(uCol-uCol2)*.4,0.,1.3);
 acc=mix(acc,vec3(1.),.12);
 vec3 voidc=mix(uCol2,vec3(.35,0.,.6),.5)*.1;
 float lite=uLight;

 // форма: сфера/линза (диск) либо кольцо
 float Rm=R*.78,hw=R*.205;
 float ringD=abs(r-Rm)-hw;
 float d=mix(r-R,ringD,isRing);
 d=mix(d,r-R*.9,isCore);
 float s=smoothstep(px*1.2,-px*1.2,d)*(1.-isCore);

 vec3 inside=vec3(0.);
 vec3 Ls=normalize(vec3(-.48,.62,.62));
 if(isCore<.5&&r<R*1.05){
  vec3 n;vec2 pr;
  if(isRing>.5){
   float tt=clamp((r-Rm)/hw,-1.,1.);
   vec2 rad=p/max(r,1e-4);
   n=normalize(vec3(rad*tt*.92,sqrt(max(1.-tt*tt*.85,.04))));
   pr=p/R;
  }else if(isLens>.5){
   pr=p/R;
   float rr0=min(length(pr),1.);
   float zl=sqrt(max(1.-rr0*rr0,0.));
   n=normalize(vec3(pr*(.55+.5*rr0*rr0),mix(.55,1.,zl*zl)));  // плосковыпуклая: пологий центр, крутая кромка
  }else{
   pr=p/R;
   float rr0=min(length(pr),1.);
   n=normalize(vec3(pr,sqrt(max(1.-rr0*rr0,0.))));
  }
  float rr=min(length(pr),1.);
  float z=n.z;
  float Fr=pow(1.-z,2.2);
  vec3 vv=vec3(0.,0.,1.);
  vec3 rf=refract(-vv,n,.667);
  vec2 shift=rf.xy*(.45+.5*(1.-z))*mix(1.,.8,isRing);
  vec2 uv0=pr+shift*.9;
  float wv=sin(rr*9.+uTime*3.*(uState.x-uState.z));
  uv0*=1.+.12*(uState.x+uState.z)*wv*(.4+.6*uLevel);
  if(uState.w>.01) uv0+=uState.w*.04*vec2(sin(uTime*37.+uv0.y*9.),cos(uTime*41.+uv0.x*9.));
  vec2 pl=plasma(uv0,t,warp,swirl,dirS);
  float f=pow(smoothstep(.3,.85,pl.x),1.9);
  vec3 col=palette(f,voidc,acc);
  col+=mix(uCol2,acc,.6)*pl.y*(.1+.8*smoothstep(.3,.75,f))*.9;
  // дисперсия: R/B на разных коэффициентах преломления, нарастает к кромке
  float edgeM=smoothstep(.55,1.,rr);
  if(edgeM>.01){
   float ca=(.014+.024*uLevel*act+.02*pulse)*edgeM+.01*Fr;
   vec3 cr=palette(pow(smoothstep(.3,.85,plasma(uv0*(1.+ca),t,warp,swirl,dirS).x),1.9),voidc,acc);
   vec3 cb=palette(pow(smoothstep(.3,.85,plasma(uv0*(1.-ca),t,warp,swirl,dirS).x),1.9),voidc,acc);
   col=vec3(mix(col.r,cr.r,edgeM),col.g,mix(col.b,cb.b,edgeM));
  }
  // задняя «стенка» плазмы — инвертированное изображение сквозь стекло (глубина)
  vec2 pl2=plasma(-uv0*.62+vec2(3.1,1.4)+rf.xy*.5,t*.7,warp*.8,-swirl*.5,0.);
  col+=mix(uCol2,uCol,.3)*pow(pl2.x,3.)*.42*(1.-Fr*.8);
  col*=1.+uState.w*.5*(vn(uv0*6.+uTime*30.)-.5);
  // эмиссия ядра (мягкий внутренний свет)
  float core=exp(-rr*rr*3.)*(.35+.9*uLevel*(uState.x+.6*uState.z)+.25*uState.y*(.5+.5*sin(uTime*7.5)));
  core+=.5*sOn*exp(-sT*3.)*exp(-rr*rr*2.);
  col+=acc*core*.55;
  col+=vec3(1.,.97,.9)*exp(-rr*rr*260.)*(.22+.35*L+.4*sOn*exp(-sT*4.));
  // thinking: спираль-молния (в поиске — нет)
  float a=atan(p.y,p.x);
  float sector=exp((cos(a-uTime*2.5+rr*5.)-1.)*7.)*smoothstep(1.,.2,rr)*smoothstep(0.,.25,rr);
  col+=acc*sector*uState.y*(1.-.85*srch)*(.9+.4*sin(uTime*7.5))*(.3+pl.y*1.5);
  // searching: луч-радар, прометающий линзу, + бегущий блик по кромке
  float sa=fract(a/(2.*PI)+uTime*.62);
  float beam=pow(sa,5.)*smoothstep(.0,.3,rr)*smoothstep(1.,.5,rr);
  float beamHead=exp(-pow((1.-sa)/.012,2.))*smoothstep(1.,.2,rr);
  col+=mix(acc,vec3(1.),.35)*(beam*.95+beamHead*1.1)*srch;
  float glint=exp(-pow(fract((a-uTime*1.6)/(2.*PI)+.5)-.5,2.)/.0035)*smoothstep(.78,.97,rr)*srch;
  col+=vec3(1.)*glint*.9;
  col*=bright;
  col*=1.-.62*rr*rr*(1.-.5*isLens);
  // внутренняя каустика (фокус света напротив источника)
  vec2 cu=uv0-vec2(.18,-.55)*(1.-z);
  float cs=pow(smoothstep(.55,1.,1.-length(cu*vec2(.9,1.3)-vec2(.1,-.62))),4.)*.5;
  col+=acc*cs*(.3+.5*bright);
  // кромка-«толщина»: тёмное поглощение у края + возврат света (полное внутреннее отражение)
  float absorb=smoothstep(.62,.98,rr)*(1.-smoothstep(.98,1.,rr))*.45;
  col*=1.-absorb*(1.-isRing*.6);
  float tir=exp(-pow((rr-.925)/.028,2.))*(.35+.65*smoothstep(.6,-.8,dot(pr,Ls.xy)*1.2));
  col+=mix(uCol2,uCol,.6)*tir*.42*(.5+bright);
  // Френель по Шлику + окружение (софтбоксы), без «толстого» градиента
  float F=.04+.96*pow(1.-z,5.);
  vec3 refl=reflect(-vv,n);
  col+=env(refl,acc)*(F*1.2+.13+.05*isLens);
  col+=mix(uCol2,uCol,smoothstep(.4,1.,Fr))*Fr*(.45+.7*uLevel*act+.35*pulse)*(.55+.45*smoothstep(-.8,.8,pr.y))*mix(1.,1.5,uState.z)*.9;
  // тонкий спекуляр: резкий + мягкий (Blinn-Phong от ключа)
  vec3 hh=normalize(Ls+vv);
  float nh=max(dot(n,hh),0.);
  col+=vec3(1.,.985,.96)*(pow(nh,600.)*1.5+pow(nh,40.)*.1);
  vec3 L2=normalize(vec3(.55,-.5,.5));
  col+=mix(vec3(1.),uCol2,.4)*pow(max(dot(n,normalize(L2+vv)),0.),120.)*.45;
  // тонкая яркая кромка
  float edge=exp(-pow((d+px)/(px*1.7),2.));
  col+=mix(uCol,acc,.5)*edge*(.35+.4*smoothstep(-.9,.9,pr.y))*(wI*.35+.7)*mix(1.,.65,isRing);
  // линза: преломлённый «зрачок» + тонированный объём
  if(isLens>.5){
   float ap=exp(-rr*rr*(5.-3.*L));
   col=mix(col*.6,col,.5)+mix(uCol,vec3(1.),.45)*ap*(.35+.65*bright)*.6;
  }
  // кольцо: внутренний светящийся ободок отверстия
  col=mix(col,vec3(dot(col,vec3(.3,.59,.11))),desat);
  inside=tone(col,1.35);
  // светлый фон: тёмный контур стекла (иначе кромка теряется на белом)
  float cont=exp(-pow((d+px*.3)/(px*1.2),2.))*lite;
  inside=mix(inside,mix(uCol2,vec3(0.),.55)*.55,cont*.7);
 }
 inside*=s;
 if(isLens>.5)inside*=1.;

 // ореол: узкий + широкий
 float dd=max(d,0.);
 float hn=exp(-dd/(R*.3))*W(.22,.32,.4,.45+.3*uLevel,.7+.6*pulse);
 float hw2=exp(-dd/(R*(W(1.,.8,1.2,1.5,1.3))))*W(.04,.06,.08,.1+.05*uLevel,.14);
 hn*=(1.-.8*isLens);hw2*=(1.-.8*isLens);
 vec3 halo=(mix(uCol2,uCol,.35)*hn*.55+uCol2*hw2)*(1.-s)*(1.+uState.w*.5);
 // лучи при речи
 vec2 dir=normalize(p+1e-6);
 float rays=smoothstep(.32,.85,vn(dir*4.2+vec2(uTime*.5,uTime*.3))*.55+vn(dir*8.5+vec2(-uTime*.7,3.))*.45);
 rays*=rays;
 float rl=.02+.09*uLevel;
 float rayI=rays*exp(-dd/rl)*smoothstep(0.,.012,dd)*uState.z*(.25+.75*uLevel)*(1.-isLens)*mix(1.,step(Rm,r),isRing);
 float gl=clamp(dd/(rl*2.),0.,1.);
 halo+=mix(uCol*1.1,uCol2,gl)*rayI*.42;
 // слушаю: сходящиеся мягкие волны
 float ringW=pow(.5+.5*sin((dd*22.+uTime*2.2)*PI*.7),6.)*exp(-dd/.07)*smoothstep(0.,.01,dd)*uState.x*(.2+.8*uLevel)*(1.-isLens)*mix(1.,step(Rm,r),isRing);
 halo+=mix(uCol,uCol2,.4)*ringW*.1;
 // успех: расходящееся кольцо-ударная волна
 float Rs=R+.02+.1*(1.-exp(-sT*3.4));
 float ws=.005+.012*sT;
 float shock=exp(-pow((r-Rs)/ws,2.))*pow(max(1.-sT,0.),1.5)*sOn*step(.0001,sT);
 halo+=mix(uCol,vec3(1.),.35)*shock*.8;
 // ядро-look: светящееся ядро без стекла
 if(isCore>.5){
  float cr=r/(R*.9);
  vec2 pl=plasma(p/R*.9,t,warp*.7,swirl,dirS);
  float body=smoothstep(1.,.0,cr);
  float hot=exp(-cr*cr*(4.5-1.5*L));
  vec3 cc=mix(uCol2,uCol,smoothstep(.0,.7,body+pl.x*.35));
  vec3 c=cc*(.35+.9*body*body)*(.85+.4*pl.x);
  c+=acc*pl.y*body*.35;
  c+=vec3(1.,.97,.92)*hot*(.7+.7*bright);
  c*=bright*1.05;
  inside=tone(c*smoothstep(1.15,.55,cr),1.4);
  inside*=smoothstep(1.,.0,cr)*.0+1.;
  s=smoothstep(1.,.35,cr);
 }
 // обратный отсчёт: дуга по часовой от верха
 float arc=0.;
 if(uExt.z>=0.){
  float Ra=R*1.2+.012;
  float a01=fract(atan(p.x,p.y)/(2.*PI));
  float prog=uExt.z;
  float line=exp(-pow((r-Ra)/(px*1.5),2.));
  float lineSoft=exp(-pow((r-Ra)/(px*5.),2.))*.35;
  float vis=smoothstep(prog,prog-.012,a01);
  float head=exp(-pow((a01-prog)/.02,2.))*step(a01,prog+.03);
  float tail=.45+.55*smoothstep(0.,prog,a01);
  arc=(line*(.28+vis*(tail*.9))+lineSoft*vis+head*line*.5);
  halo+=mix(uCol,vec3(1.),.35)*arc*(1.+.0);
 }
 vec3 atm=uCol2*.05*exp(-r*3.)*(.4+.6*act)*(1.-isLens);
 vec3 hl=tone(halo+atm,1.1);
 // свет на белом: гало превращается в окрашенную полупрозрачность
 float hA=max(hl.r,max(hl.g,hl.b));
 vec3 hlLight=(hl/max(hA,1e-3))*(1.-.38*lite)*min(hA*1.5,1.);
 hl=mix(hl,hlLight,lite);
 // затухание гало к краю холста (никаких обрезанных квадратов)
 float edgeFade=1.-smoothstep(.5*sc*.68,.5*sc*.99,r);
 hl*=edgeFade;
 vec3 o=inside+hl;
 o+=(h21(gl_FragCoord.xy+fract(uTime)*91.)-.5)/255.*step(.001,max(o.r,max(o.g,o.b)));
 float al=clamp(max(s,max(o.r,max(o.g,o.b))*mix(1.,1.15,lite)),0.,1.);
 if(isCore>.5)al=clamp(max(o.r,max(o.g,o.b)),0.,1.);
 o=min(max(o,0.),vec3(al));
 FRAG=vec4(o,al);
}
`;

const ORB_PAL={ // [w(x,y,z,w), search, keep, c, c2]
  idle:     {w:[0,0,0,0],se:0,keep:0,c:[.55,.62,.80],c2:[.40,.45,.65]},
  listening:{w:[1,0,0,0],se:0,keep:0,c:[.12,.88,.92],c2:[.22,.46,1.0]},
  thinking: {w:[0,1,0,0],se:0,keep:0,c:[.68,.48,1.0],c2:[1.0,.42,.76]},
  searching:{w:[0,.42,0,0],se:1,keep:0,c:[.18,.68,1.0],c2:[.56,.38,1.0]},
  speaking: {w:[0,0,1,0],se:0,keep:0,c:[1.0,.58,.22],c2:[1.0,.30,.46]},
  success:  {w:[0,0,0,0],se:0,keep:1,c:[.28,.92,.62],c2:[.10,.62,.58]},
  pending_send:{w:[0,0,0,0],se:0,keep:1,c:[.16,.62,1.0],c2:[.38,.86,1.0]},
  alarm:    {w:[0,0,0,1],se:0,keep:0,c:[1.0,.35,.35],c2:[1.0,.72,.28]}
};
const LOOKS={glass:0,ring:1,lens:2,core:3};
const LOOK_RAD={glass:.30,ring:.40,lens:.46,core:.30};

function createOrb(cfg){
  cfg=cfg||{};
  const size=cfg.size||84,look=cfg.look||'glass';
  const dpr=cfg.dpr||Math.min(2,(typeof devicePixelRatio==='number'&&devicePixelRatio)||1);
  const cv=document.createElement('canvas');
  cv.width=cv.height=Math.max(8,Math.round(size*dpr));
  let gl=null,v2=true;
  try{
    const attr={alpha:true,premultipliedAlpha:true,antialias:false,depth:false,stencil:false,preserveDrawingBuffer:true,powerPreference:'high-performance'};
    gl=cv.getContext('webgl2',attr);
    if(!gl){gl=cv.getContext('webgl',attr);v2=false;}
  }catch(e){gl=null;}
  if(!gl)return null;
  const sh=(type,src)=>{const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s)+'\n'+src.split('\n').map((l,i)=>(i+1)+': '+l).join('\n').slice(0,0));return s;};
  let prog,U={};
  try{
    const head=v2?'#version 300 es\nprecision highp float;\nout vec4 fragColor;\n#define FRAG fragColor\n':'precision highp float;\n#define FRAG gl_FragColor\n';
    const fsrc=head+ORB_FS.replace('precision highp float;','');
    prog=gl.createProgram();
    gl.attachShader(prog,sh(gl.VERTEX_SHADER,v2?ORB_VS_300:ORB_VS_100));
    gl.attachShader(prog,sh(gl.FRAGMENT_SHADER,fsrc));
    if(!v2)gl.bindAttribLocation(prog,0,'aP');
    gl.linkProgram(prog);
    if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(prog));
    ['uRes','uTime','uLevel','uSlow','uRad','uLight','uLook','uSeed','uState','uExt','uCol','uCol2'].forEach(n=>U[n]=gl.getUniformLocation(prog,n));
  }catch(e){
    if(typeof console!=='undefined')console.error('EolLib.createOrb shader:',e.message);
    return null;
  }
  let vao=null,vbo=null;
  if(v2){vao=gl.createVertexArray();}
  else{vbo=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,vbo);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);}
  let lost=false;
  cv.addEventListener('webglcontextlost',e=>{e.preventDefault();lost=true;},false);

  // внутреннее сглаженное состояние (без аллокаций в render)
  const S={w:[0,0,0,0],se:0,keep:0,c:[.55,.62,.8],c2:[.4,.45,.65],lv:0,slow:0,t:-1,init:false,lastT:0};
  const orb={
    canvas:cv,ok:true,size,look,
    render(m,o){
      if(lost)return false;
      o=o||{};
      m=m||{};
      const st=m.state||'idle';
      const P=ORB_PAL[st]||ORB_PAL.idle;
      const t=m.t||0;
      let dt=S.init?t-S.lastT:0;
      if(dt<0||dt>.25)dt=S.init?.016:0;
      if(m.dt>0&&dt===0&&S.init)dt=Math.min(m.dt,.1);
      S.lastT=t;
      const snap=!S.init||o.snap;
      const k=snap?1:1-Math.exp(-dt*5);
      for(let i=0;i<4;i++)S.w[i]+=(P.w[i]-S.w[i])*k;
      S.se+=(P.se-S.se)*k;S.keep+=(P.keep-S.keep)*k;
      let c1=P.c,c2=P.c2;
      if(o.color){c1=_tmpA;c1[0]=o.color[0]/255;c1[1]=o.color[1]/255;c1[2]=o.color[2]/255;
        if(o.color2){c2=_tmpB;c2[0]=o.color2[0]/255;c2[1]=o.color2[1]/255;c2[2]=o.color2[2]/255;}
        else{c2=_tmpB;c2[0]=c1[0]*.72;c2[1]=c1[1]*.62;c2[2]=Math.min(1,c1[2]*.9+.2);}}
      for(let i=0;i<3;i++){S.c[i]+=(c1[i]-S.c[i])*k;S.c2[i]+=(c2[i]-S.c2[i])*k;}
      // эффективный уровень по состоянию
      let raw;
      const lvIn=m.level===undefined?0:m.level;
      if(st==='thinking'){const b=.5+.5*Math.sin(t*5.6);raw=.15+.85*Math.pow(b,1.3);}
      else if(st==='searching'){const b=.5+.5*Math.sin(t*7.2);raw=.22+.78*Math.pow(b,1.2);}
      else if(st==='alarm')raw=Math.sin(t*12.57)>0?.85:.15;
      else if(st==='success')raw=.35;
      else if(st==='pending_send')raw=.12+.05*Math.sin(t*2.2);
      else if(st==='idle')raw=0;
      else raw=lvIn;
      if(o.level!==undefined)raw=o.level;
      const kk=snap?1:1-Math.exp(-dt*(raw>S.lv?30:8));
      S.lv+=(raw-S.lv)*kk;
      S.slow+=(S.lv-S.slow)*(snap?1:1-Math.exp(-dt*1.8));
      S.init=true;
      // успех / отсчёт
      let suc=-1;
      if(st==='success'){suc=m.success&&m.success.t!==undefined?m.success.t:clamp((m.stateT||0)/1.7,0,1);suc=Math.max(suc,.0002);}
      let pg=-1;
      if(st==='pending_send'&&m.pending&&m.pending.total>0)pg=clamp(m.pending.remaining/m.pending.total,0,1);
      if(o.progress!==undefined)pg=o.progress;
      const lk=o.look||look;
      const lookIdx=LOOKS[lk]===undefined?0:LOOKS[lk];
      const rad=o.radius||LOOK_RAD[lk]||.3;
      const light=o.light!==undefined?o.light:(m.bg&&m.bg.luma!==undefined?clamp((m.bg.luma-.45)/.4,0,1):0);

      gl.viewport(0,0,cv.width,cv.height);
      gl.disable(gl.BLEND);
      gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(prog);
      gl.uniform2f(U.uRes,cv.width,cv.height);
      gl.uniform1f(U.uTime,t);gl.uniform1f(U.uLevel,S.lv);gl.uniform1f(U.uSlow,S.slow);
      gl.uniform1f(U.uRad,rad);gl.uniform1f(U.uLight,light);gl.uniform1f(U.uLook,lookIdx);gl.uniform1f(U.uSeed,0);
      gl.uniform4f(U.uState,S.w[0],S.w[1],S.w[2],S.w[3]);
      gl.uniform4f(U.uExt,S.se,suc,pg,S.keep);
      gl.uniform3f(U.uCol,S.c[0],S.c[1],S.c[2]);gl.uniform3f(U.uCol2,S.c2[0],S.c2[1],S.c2[2]);
      if(v2){gl.bindVertexArray(vao);gl.drawArrays(gl.TRIANGLES,0,3);}
      else{gl.bindBuffer(gl.ARRAY_BUFFER,vbo);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,3);}
      return true;
    },
    destroy(){try{const e=gl.getExtension('WEBGL_lose_context');e&&e.loseContext();}catch(_){}}
  };
  return orb;
}
const _tmpA=[0,0,0],_tmpB=[0,0,0];

/* ───────────────────────── reveal-компоновщик ───────────────────────── */
const STYLES={
  morph:{name:'Пружинный морф',inMs:640,outMs:330},
  optical:{name:'Оптическое проявление',inMs:560,outMs:380},
  slice:{name:'Световой срез',inMs:620,outMs:420}
};
let _sc=null,_sg=null,_mini2=null,_mini2g=null;
function getScratch(w,h){
  if(!_sc){_sc=document.createElement('canvas');_sg=_sc.getContext('2d');}
  if(_sc.width!==w||_sc.height!==h){_sc.width=w;_sc.height=h;}
  _sg.setTransform(1,0,0,1,0,0);_sg.globalAlpha=1;_sg.globalCompositeOperation='source-over';_sg.filter='none';
  _sg.clearRect(0,0,w,h);
  return _sg;
}
const WIND={left:[-1,0],right:[1,0],up:[0,-1],down:[0,1]};
function drawPlain(dst,layer,W,H){dst.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);}
function hasFilter(dst){return 'filter' in dst;}

function rampStops(gr,f0,f1,inv){ // плавный переход alpha 1→0 (или 0→1 при inv) между f0..f1 по доле градиента
  const st=[0,.25,.5,.75,1],al=[1,.9,.5,.1,0];
  for(let i=0;i<5;i++){
    const off=clamp(f0+(f1-f0)*st[i],0,1);
    const a=inv?1-al[i]:al[i];
    gr.addColorStop(off,'rgba(0,0,0,'+a+')');
  }
}

function composeOptical(dst,layer,b,p,dir,o,W,H,k){
  const wind=WIND[o.windDir]||WIND.right,dx=wind[0],dy=wind[1];
  const isIn=dir==='in';
  let e,alpha,blur,off,scale,soft=.55;
  if(isIn){
    e=1-Math.pow(1-p,3.1);            // мягкое торможение
    alpha=smooth(0,.55,p)*.0+smooth(0,.5,e);
    blur=10*Math.pow(1-e,1.5);
    off=-18*(1-e)*(1-e*.0);           // приходит с наветренной стороны
    scale=1+.028*(1-e);
  }else{
    e=p*p*(3-2*p)*.4+p*.6;
    alpha=1-smooth(.4,1,p);
    blur=10*Math.pow(p,1.25);
    off=18*easeInCubic(p);
    scale=1-.02*easeInCubic(p);
  }
  const drift=(isIn?1:-1)*2*Math.sin((1-(isIn?e:1-e))*Math.PI)*(1-e*0);
  const sg=getScratch(layer.width,layer.height);
  const cx=b.x+b.w/2,cy=b.y+b.h/2;
  sg.setTransform(k,0,0,k,0,0);
  sg.translate(cx+dx*off-dy*drift,cy+dy*off+dx*drift);sg.scale(scale,scale);sg.translate(-cx,-cy);
  const safe=o.qtSafe||!hasFilter(sg);
  if(!safe&&blur>.25){
    sg.filter='blur('+(blur*k).toFixed(2)+'px)';
    sg.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
    sg.filter='none';
  }else if(blur>.25){
    // Qt-safe: стопка смещённых копий с убывающей альфой (имитация расфокуса)
    const bb=blur*.55;
    sg.globalAlpha=.2;
    sg.drawImage(layer,0,0,layer.width,layer.height,bb,0,W,H);
    sg.drawImage(layer,0,0,layer.width,layer.height,-bb,0,W,H);
    sg.drawImage(layer,0,0,layer.width,layer.height,0,bb*.7,W,H);
    sg.drawImage(layer,0,0,layer.width,layer.height,0,-bb*.7,W,H);
    sg.globalAlpha=.35+.65*(1-blur/10);
    sg.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
    sg.globalAlpha=.6*(1-blur/10);
    sg.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
    sg.globalAlpha=1;
  }else sg.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
  // «ветер»: маска-градиент вдоль направления
  sg.setTransform(k,0,0,k,0,0);
  sg.globalCompositeOperation='destination-in';
  const ext=(Math.abs(dx)*b.w+Math.abs(dy)*b.h)/2+22;
  const gr=sg.createLinearGradient(cx-dx*ext,cy-dy*ext,cx+dx*ext,cy+dy*ext);
  const e2=isIn?e:p;
  const edge=e2*(1+soft);
  rampStops(gr,edge-soft,edge,!isIn);
  // inv==true (выход): 0 там, где уже унесло (наветренная сторона), 1 — ещё держится
  sg.fillStyle=gr;sg.fillRect(0,0,W,H);
  sg.globalCompositeOperation='source-over';
  const ga=dst.globalAlpha;dst.globalAlpha=ga*alpha;
  dst.drawImage(_sc,0,0,_sc.width,_sc.height,0,0,W,H);
  dst.globalAlpha=ga;
}

function bodyTint(layer,b,k){
  // цвет тела — по четырём углам (там нет текста), растягивается билинейно в 2×2 -> гладкий градиент без «размазни» контента
  if(!_mini2){_mini2=document.createElement('canvas');_mini2.width=2;_mini2.height=2;_mini2g=_mini2.getContext('2d');}
  const ins=Math.min(b.r||0,b.w/2,b.h/2)*.35+3,ps=Math.min(8,Math.max(2,b.h/4));
  const g=_mini2g;g.clearRect(0,0,2,2);g.imageSmoothingEnabled=true;g.imageSmoothingQuality='high';
  const x0=b.x+ins,x1=b.x+b.w-ins-ps,y0=b.y+ins,y1=b.y+b.h-ins-ps,q=ps*k;
  g.drawImage(layer,x0*k,y0*k,q,q,0,0,1,1);
  g.drawImage(layer,x1*k,y0*k,q,q,1,0,1,1);
  g.drawImage(layer,x0*k,y1*k,q,q,0,1,1,1);
  g.drawImage(layer,x1*k,y1*k,q,q,1,1,1,1);
  return _mini2;
}

function composeMorph(dst,layer,b,p,dir,o,W,H,k){
  const isIn=dir==='in';
  const cxB=b.x+b.w/2,bot=b.y+b.h;
  let wF,hF,cA,bA,glowA,coreA,dotS=1;
  const DOT=5,LINE=3;
  if(isIn){
    wF=springEase(clamp(p/.5,0,1),.74,13);
    hF=springEase(clamp((p-.27)/.73,0,1),.58,15);
    cA=smooth(.6,.92,p);
    bA=smooth(0,.07,p);
    coreA=(1-smooth(.26,.55,p))*smooth(0,.08,p);
    glowA=smooth(0,.12,p)*(1-smooth(.5,.95,p));
  }else{
    const u=p;
    cA=1-smooth(0,.28,u);
    hF=1-easeInOutCubic(clamp((u-.1)/.55,0,1));
    wF=1-easeInCubic(clamp((u-.5)/.42,0,1));
    bA=1-smooth(.9,1,u);
    coreA=smooth(.3,.62,u)*(1-smooth(.88,1,u));
    glowA=smooth(.25,.6,u)*(1-smooth(.85,1,u));
    dotS=1-.6*smooth(.88,1,u);
  }
  const w=lerp(DOT*dotS,b.w,wF),h=lerp(LINE*dotS,b.h,hF);
  const x=cxB-w/2,y=bot-h;
  const rad=Math.min(h/2,w/2,Math.max(b.r||0,h<b.h?h/2:0));
  const r=h>=b.h*.999&&w>=b.w*.999?(b.r||0):Math.min(rad,Math.max(b.r||0,Math.min(h,w)/2));
  const ga=dst.globalAlpha;
  // 1) «тело» — размазанный тинт слоя, растянутый в текущий rrect
  const mAlpha=(1-cA)*bA;
  if(mAlpha>.003){
    if(o.shadow!==false&&h>6){dst.globalAlpha=ga;shadow(dst,{x:x,y:y,w:w,h:h,r:r},{y:3+9*hF,blur:22,alpha:.36*mAlpha});}
    const tint=bodyTint(layer,b,k);
    dst.save();dst.beginPath();roundRect(dst,x,y,w,h,r);dst.clip();
    dst.globalAlpha=ga*mAlpha;dst.imageSmoothingEnabled=true;
    dst.drawImage(tint,0,0,2,2,x,y,w,h);
    dst.restore();
  }
  // 2) настоящий слой: клип по текущему rrect (+ запас под тень, растущий с высотой)
  if(cA>.003){
    const pad=(o.pad===undefined?44:o.pad)*hF*hF*hF;
    dst.save();dst.beginPath();roundRect(dst,x-pad,y-pad,w+2*pad,h+2*pad,r+pad);dst.clip();
    dst.globalAlpha=ga*cA;
    dst.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
    dst.restore();
  }
  // 3) свет: тонкая светящаяся линия, акцентное свечение (additive)
  if((glowA>.003||coreA>.003)&&!o.noGlow){
    const ac=o.accent||[120,170,255],lt=o.light?1:0,op=lt?'source-over':'lighter',coreC=lt?mix(ac,[10,24,70],.55):[255,255,255];
    dst.save();dst.globalCompositeOperation=op;
    const cy=y+h/2;
    const gw=w*.5+26,gh=Math.max(10,h*.5+10);
    dst.translate(cxB,cy);dst.scale(gw,gh);
    let gr=dst.createRadialGradient(0,0,0,0,0,1);
    gr.addColorStop(0,rgba(ac,(lt?.3:.5)*glowA));gr.addColorStop(.35,rgba(ac,(lt?.12:.2)*glowA));gr.addColorStop(1,rgba(ac,0));
    dst.globalAlpha=ga;dst.fillStyle=gr;dst.fillRect(-1,-1,2,2);
    dst.restore();
    dst.save();dst.globalCompositeOperation=op;
    dst.translate(cxB,cy);dst.scale(w*.5+6,Math.max(1.4,Math.min(h*.5,3)));
    gr=dst.createRadialGradient(0,0,0,0,0,1);
    gr.addColorStop(0,rgba(coreC,.95*coreA));gr.addColorStop(.5,rgba(lt?ac:mix(ac,[255,255,255],.5),.5*coreA));gr.addColorStop(1,rgba(ac,0));
    dst.globalAlpha=ga;dst.fillStyle=gr;dst.fillRect(-1,-1,2,2);
    dst.restore();
  }
  dst.globalAlpha=ga;
}

function composeSlice(dst,layer,b,p,dir,o,W,H,k){
  const isIn=dir==='in';
  const ac=o.accent||[120,170,255];
  const wd=o.windDir;
  const mode=o.sliceMode||((wd==='up'||wd==='down')?'center':'sweep');
  const rtl=wd==='left';
  let e=isIn?easeInOutCubic(p):1-easeInOutCubic(1-p);   // out: тот же срез в обратную сторону
  // для out: p 0→1 : линия идёт от конца к началу
  if(!isIn)e=1-easeInOutCubic(p);
  const lineA=smooth(0,.1,isIn?p:1-p)*(1-smooth(.9,1,isIn?p:1-p));
  const feather=Math.min(46,b.w*.14);
  const x0=b.x-6,x1=b.x+b.w+6;
  const sg=getScratch(layer.width,layer.height);
  sg.setTransform(k,0,0,k,0,0);
  sg.drawImage(layer,0,0,layer.width,layer.height,0,0,W,H);
  sg.globalCompositeOperation='destination-in';
  let gr,lines;
  const cxB=b.x+b.w/2;
  const margin=feather+8;
  if(mode==='center'){
    const hw=e*(b.w/2+margin);
    const f=Math.min(feather,Math.max(hw,1));
    gr=sg.createLinearGradient(0,0,W,0);
    const o0=clamp((cxB-hw)/W,0,1),o1=clamp((cxB-hw+f)/W,0,1),o2=clamp((cxB+hw-f)/W,0,1),o3=clamp((cxB+hw)/W,0,1);
    gr.addColorStop(0,'rgba(0,0,0,0)');gr.addColorStop(o0,'rgba(0,0,0,0)');
    addSm(gr,o0,o1,false);addSm(gr,o2,o3,true);
    gr.addColorStop(o3,'rgba(0,0,0,0)');gr.addColorStop(1,'rgba(0,0,0,0)');
    lines=[cxB-hw,cxB+hw];
  }else{
    const lx=rtl?lerp(x1+margin,x0,e):lerp(x0,x1+margin,e);
    const f=feather;
    gr=sg.createLinearGradient(0,0,W,0);
    if(!rtl){
      const o0=clamp((lx-f)/W,0,1),o1=clamp(lx/W,0,1);
      gr.addColorStop(0,'rgba(0,0,0,1)');addSm(gr,o0,o1,true);gr.addColorStop(1,'rgba(0,0,0,0)');
      if(o1>=1)gr=null;
    }else{
      const o0=clamp(lx/W,0,1),o1=clamp((lx+f)/W,0,1);
      gr.addColorStop(0,'rgba(0,0,0,0)');addSm(gr,o0,o1,false);gr.addColorStop(1,'rgba(0,0,0,1)');
    }
    lines=[lx];
  }
  sg.fillStyle=gr||'#000';sg.fillRect(0,0,W,H);
  sg.globalCompositeOperation='source-over';
  const ga=dst.globalAlpha;
  dst.drawImage(_sc,0,0,_sc.width,_sc.height,0,0,W,H);
  // свет на линии
  if(lineA>.004&&!o.noGlow){
    const cy=b.y+b.h/2,hh=b.h/2+14;
    const grow=smooth(0,.18,isIn?p:1-p);
    const hv=hh*(.35+.65*grow);
    const lt=o.light?1:0,coreC=lt?mix(ac,[10,24,70],.55):[255,255,255],mx=lt?mix(ac,[10,24,70],.25):mix(ac,[255,255,255],.35);
    dst.save();dst.globalCompositeOperation=lt?'source-over':'lighter';
    for(let i=0;i<lines.length;i++){
      const lx=lines[i];
      const side=mode==='center'?(i===0?1:-1):(rtl?-1:1); // сторона уже раскрытого контента относительно линии: «позади» линии
      const behind=mode==='center'?(i===0?1:-1):(rtl?1:-1);
      // широкий мягкий ореол, перекошенный в сторону раскрытого
      ellipseGlow(dst,lx+behind*26,cy,78,hv*1.05,ac,(lt?.2:.34)*lineA,.0,ga);
      ellipseGlow(dst,lx,cy,26,hv,mx,(lt?.38:.5)*lineA,0,ga);
      // тонкое ядро
      ellipseGlow(dst,lx,cy,2.4,hv*.98,coreC,.95*lineA,1,ga);
    }
    dst.restore();
  }
  dst.globalAlpha=ga;
}
function addSm(gr,a,b,inv){ // плавная ступенька между оффсетами a<b (alpha 0→1, inv: 1→0)
  const al=[0,.1,.5,.9,1];
  for(let i=0;i<5;i++){const off=a+(b-a)*(i/4);const v=inv?1-al[i]:al[i];gr.addColorStop(clamp(off,0,1),'rgba(0,0,0,'+v+')');}
}
function ellipseGlow(g,cx,cy,rx,ry,col,a,hard,ga){
  g.save();g.translate(cx,cy);g.scale(rx,ry);
  const gr=g.createRadialGradient(0,0,0,0,0,1);
  gr.addColorStop(0,rgba(col,a));
  gr.addColorStop(hard?.25:.3,rgba(col,a*(hard?.55:.4)));
  gr.addColorStop(.65,rgba(col,a*(hard?.12:.1)));
  gr.addColorStop(1,rgba(col,0));
  g.globalAlpha=ga;g.fillStyle=gr;g.fillRect(-1,-1,2,2);g.restore();
}

/* compose(dst, layer, bounds, style, p, dir, opts)
   dst: 2D-контекст с применённым dpr; layer: offscreen canvas размером (W·dpr)×(H·dpr) с телом; детерминированно по p и dir. */
function compose(dst,layer,bounds,style,p,dir,opts){
  const o=opts||{};
  dir=dir==='out'?'out':'in';
  p=p<0?0:p>1?1:p;
  const W=o.W||760,H=o.H||440;
  const k=layer.width/W;
  if(dir==='in'){
    if(p<=0)return;
    if(p>=1){drawPlain(dst,layer,W,H);return;}
  }else{
    if(p>=1)return;
    if(p<=0){drawPlain(dst,layer,W,H);return;}
  }
  const b=bounds||{x:0,y:0,w:W,h:H,r:0};
  if(style==='optical')composeOptical(dst,layer,b,p,dir,o,W,H,k);
  else if(style==='slice')composeSlice(dst,layer,b,p,dir,o,W,H,k);
  else composeMorph(dst,layer,b,p,dir,o,W,H,k);
}
const reveal={STYLES,compose};

/* ───────────────────────── экспорт ───────────────────────── */
window.EolLib={
  version:'1.0',
  clamp,lerp,smooth,easeOutCubic,easeInCubic,easeInOutCubic,easeOutExpo,easeOutBack,springEase,Spring,hsl,mix,rgba,rgb,
  FONT,text,icons,roundRect,shadow,createOrb,reveal
};
})();
