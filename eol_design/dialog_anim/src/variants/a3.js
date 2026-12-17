(window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'a3', title:'Жидкая капля',
  desc:'Орб — капля жидкого стекла: тянется ведомым шаром, шейка (smooth-union метаболлов) утолщается до капсулы и «звенит» пружинами по трём модам; текст заливается волной. Закрытие — втягивание, разрыв шейки и отлетающая капля.',
  qt:'Высокий риск: GLSL SDF в QOpenGLWidget/FBO, пружины на CPU (QVariantAnimation, не OutElastic), окно фиксированного размера 460+24×104+24 заранее, иначе ломается композиция DWM. Без шейдера шейка ломаная — не рекомендуется.',
  cost:'ВЫСОКАЯ по реализации, СРЕДНЯЯ по ресурсам: шейдер лёгкий (SDF из 4–6 примитивов), но нужна физика, синхронизация звона со звуком и запас окна. Самый дорогой по wow и самый рискованный для переноса.',
  inMs:800, outMs:620,
  mount(ctx){
    const bez=(x1,y1,x2,y2)=>{const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
      return x=>{if(x<=0)return 0;if(x>=1)return 1;let t=x;for(let i=0;i<8;i++){const e=((ax*t+bx)*t+cx)*t-x;if(Math.abs(e)<1e-5)break;const d=(3*ax*t+2*bx)*t+cx;if(Math.abs(d)<1e-6)break;t-=e/d}
        return((ay*t+by)*t+cy)*t}};
    const E_out=bez(.16,1,.3,1),E_soft=bez(.25,.8,.25,1),E_in=bez(.55,0,.8,.2),E_io=bez(.65,0,.35,1),E_lead=bez(.3,0,.1,1);
    const cl=(x,a=0,b=1)=>x<a?a:x>b?b:x, lerp=(a,b,t)=>a+(b-a)*t, seg=(t,a,b)=>cl((t-a)/(b-a));
    const sstep=(a,b,x)=>{const t=cl((x-a)/(b-a));return t*t*(3-2*t)};

    const DPR=2,W=ctx.W,H=ctx.H,LEN=ctx.capW-104;
    const CX=ctx.capX+52,CY=ctx.capY+52;
    const cv=document.createElement('canvas');cv.width=W*DPR;cv.height=H*DPR;
    cv.style.cssText='position:absolute;left:0;top:0;width:'+W+'px;height:'+H+'px;z-index:1;pointer-events:none';
    ctx.stage.insertBefore(cv,ctx.capsule);
    const gl=cv.getContext('webgl2',{premultipliedAlpha:true,alpha:true,antialias:false,preserveDrawingBuffer:true});
    if(!gl)throw new Error('WebGL2 недоступен');
    const VS='#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}';
    const FS=`#version 300 es
precision highp float;
uniform vec2 uSz;uniform float uDpr;
uniform sampler2D uBg,uBgB;
uniform vec2 uA,uBc,uCm,uSc;      // центры шаров, центр моды, масштаб (sx,sy)
uniform vec4 uR;                   // rA, rB, rBridge, smin k
uniform vec3 uD1,uD2;              // капельки (x,y,r)
uniform vec4 uDrop;                // капля отрыва: x,y,r, kTether
uniform vec4 uDropS;               // alpha, fadeMix, ring r, ring a
uniform float uNeck;
uniform float uFill,uFrame,uGlowB,uGlowA,uWob,uTw,uBodyA;
uniform vec3 uCol,uCol2;
out vec4 o;
float smin(float a,float b,float k){if(k<1e-3)return min(a,b);float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}
float sdSeg(vec2 p,vec2 a,vec2 b){vec2 pa=p-a,ba=b-a;float h=clamp(dot(pa,ba)/max(dot(ba,ba),1e-4),0.,1.);return length(pa-ba*h);}
float body(vec2 p){
 vec2 q=(p-uCm)/uSc+uCm;
 float dA=length(q-uA)-uR.x;
 float dB=length(q-uBc)-uR.y;
 vec2 pa=q-uA,ba=uBc-uA;float hh=clamp(dot(pa,ba)/max(dot(ba,ba),1e-4),0.,1.);
 float dBr=length(pa-ba*hh)-uR.z*(1.-uNeck*sin(3.14159*hh));
 float d=smin(smin(dA,dB,uR.w),dBr,uR.w);
 if(uD1.z>.3)d=smin(d,length(q-uD1.xy)-uD1.z,7.);
 if(uD2.z>.3)d=smin(d,length(q-uD2.xy)-uD2.z,7.);
 if(uDrop.z>.3&&uDrop.w>.5)d=smin(d,length(q-uDrop.xy)-uDrop.z,uDrop.w);
 d*=min(uSc.x,uSc.y);
 vec2 r=q-uA;
 d+=uWob*sin(atan(r.y,r.x)*3.+uTw)*smoothstep(0.,40.,length(r));
 return d;
}
void main(){
 vec2 pos=vec2(gl_FragCoord.x,uSz.y*uDpr-gl_FragCoord.y)/uDpr;
 float d=body(pos);
 vec2 e=vec2(1.,0.);
 vec2 g=vec2(body(pos+e.xy)-body(pos-e.xy),body(pos+e.yx)-body(pos-e.yx));
 vec2 n=length(g)>1e-4?normalize(g):vec2(0.,-1.);
 float cover=smoothstep(.8,-.8,d)*uBodyA;
 float tIn=clamp(-d/12.,0.,1.);
 float band=pow(1.-tIn,2.);
 vec2 su=1./uSz;
 vec2 off=-n*10.*band;
 vec3 bs,bb;
 bs.r=texture(uBg,(pos+off*1.18)*su).r;bs.g=texture(uBg,(pos+off)*su).g;bs.b=texture(uBg,(pos+off*.82)*su).b;
 bb.r=texture(uBgB,(pos+off*1.18)*su).r;bb.g=texture(uBgB,(pos+off)*su).g;bb.b=texture(uBgB,(pos+off*.82)*su).b;
 vec3 bg=mix(bb,bs*1.12,pow(1.-tIn,1.3)*.9);
 float lum=dot(bg,vec3(.3,.59,.11));bg=mix(vec3(lum),bg,1.3);
 float ty=clamp((pos.y-uA.y)/104.+.5,0.,1.);
 vec3 matte=mix(vec3(30.,27.,54.),vec3(14.,12.,28.),ty)/255.;
 vec3 body_=mix(bg,matte,.64);
 body_=mix(bg*.92,body_,uFill);
 body_+=mix(uCol2,uCol,.3)*.12*band*(.4+.6*uFill);
 // key-light сверху-слева + мягкий контр-свет снизу-справа
 float key=max(0.,dot(n,normalize(vec2(-.62,-.78))));
 float rim=smoothstep(-5.,-.3,d)*(1.-smoothstep(-.3,.9,d));
 body_+=vec3(1.)*rim*pow(key,1.6)*.55;
 float kb=max(0.,dot(n,normalize(vec2(.6,.8))));
 body_+=mix(uCol2,uCol,.5)*rim*pow(kb,2.)*.35;
 // широкий мягкий блик внутри у верха
 body_+=vec3(1.)*.05*smoothstep(0.,22.,-d)*(1.-smoothstep(22.,36.,-d))*key*uFill;
 // рамка 1.5px
 float fr=1.-smoothstep(0.,.8,abs(d+.75)-.75);
 vec2 rr=pos-uCm;
 float gm=.5+.5*cos(atan(rr.y,rr.x)-uTw*.25);
 body_=mix(body_,mix(uCol2,uCol,gm)*1.1,fr*uFrame*.92);
 // альфа: край (линза) виден всегда, заливка нарастает
 float al=cover*mix(max(uFill,band*.78),1.,uFill);
 // свечение
 float gg=exp(-max(d,0.)/(uGlowB*.38+.01))*uGlowA*(uGlowB>.01?1.:0.)*(1.-cover);
 vec3 rgb=body_*al+mix(uCol,uCol2,.35)*gg;
 float a=al+gg;
 // капля отрыва (отдельный слой)
 if(uDropS.x>0.||uDropS.w>0.){
  vec2 dc=pos-uDrop.xy;
  float dd=length(dc)-uDrop.z;
  float c2=smoothstep(.8,-.8,dd)*uDropS.x;
  vec2 nn=length(dc)>1e-3?dc/length(dc):vec2(0.,-1.);
  float tt=clamp(-dd/max(uDrop.z,1.),0.,1.);
  vec3 base=mix(uCol*.9+.08,vec3(.043,.024,.125),uDropS.y);
  vec3 bead=mix(base,base*.45+bg*.25,tt*.6)+mix(uCol2,uCol,.4)*.25*(1.-tt)*(1.-uDropS.y);
  float kk=max(0.,dot(nn,normalize(vec2(-.6,-.8))));
  bead+=vec3(1.)*pow(kk,3.)*.7*(1.-tt)*(1.-uDropS.y);
  bead+=vec3(1.)*exp(-pow(length(dc-vec2(-uDrop.z*.35,-uDrop.z*.4))/(uDrop.z*.3),2.))*.5*(1.-uDropS.y);
  rgb=rgb*(1.-c2)+bead*c2;a=a*(1.-c2)+c2;
  // кольцо
  float rg=exp(-pow((length(dc)-uDropS.z)/1.0,2.))*uDropS.w;
  rgb+=mix(uCol,vec3(1.),.4)*rg;a=max(a,rg);
 }
 rgb=min(rgb,vec3(a));
 o=vec4(rgb,a);
}`;
    const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));return o};
    const pr=gl.createProgram();gl.attachShader(pr,sh(gl.VERTEX_SHADER,VS));gl.attachShader(pr,sh(gl.FRAGMENT_SHADER,FS));gl.linkProgram(pr);
    if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(pr));
    const U={};for(const n of ['uSz','uDpr','uBg','uBgB','uA','uBc','uCm','uSc','uR','uD1','uD2','uDrop','uDropS','uFill','uFrame','uGlowB','uGlowA','uNeck','uWob','uTw','uBodyA','uCol','uCol2'])U[n]=gl.getUniformLocation(pr,n);
    const mkTex=()=>{const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);return t};
    const tBg=mkTex(),tBlur=mkTex();
    const blurC=document.createElement('canvas');blurC.width=W;blurC.height=H;
    let bgVer=-1;
    function uploadBg(){
      if(bgVer===ctx.bgVersion)return;bgVer=ctx.bgVersion;
      const b=blurC.getContext('2d');b.clearRect(0,0,W,H);b.filter='blur(13px)';b.drawImage(ctx.bgCanvas,-24,-24,W+48,H+48);b.filter='none';
      gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tBg);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,ctx.bgCanvas);
      gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,tBlur);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,blurC);
    }
    ctx.glass.style.display='none';

    // «звон»: затухающий синус, стартует с нуля (k=420,c=13), нормирован на пик
    const ringF=(tms)=>{if(tms<=0)return 0;const t=tms/1000,z=13/2,wd=Math.sqrt(420-z*z);return Math.exp(-z*t)*Math.sin(wd*t)/.62};
    const spring=(tms,k,c)=>{if(tms<=0)return 0;const t=tms/1000,z=c/2,wd=Math.sqrt(Math.max(k-z*z,1));return Math.exp(-z*t)*Math.sin(wd*t)/(.55)};

    // текст
    function textIn(t){
      const ch=ctx.chars(),n=ch.length;if(!n)return;
      const step=Math.min(18,(800-420-170)/Math.max(1,n-1));
      for(let i=0;i<n;i++){
        const s0=420+i*step,u=seg(t,s0,s0+170),e=E_out(u);
        const wave=1.5*Math.sin(i*.9-t*.025)*(1-seg(t,s0,s0+300))*sstep(0,.2,u);
        const st=ch[i].style;st.opacity=e;
        st.transform='translateY('+(6*(1-e)+wave).toFixed(2)+'px)';
        st.filter='';
      }
    }
    function textOut(t){
      const ch=ctx.chars(),n=ch.length;if(!n)return;
      for(let i=0;i<n;i++){
        const e=E_in(seg(t,i*2,i*2+90));const st=ch[i].style;
        st.opacity=1-e;st.transform='translateX('+(-16*e).toFixed(2)+'px)';st.filter=e<=.01?'':'blur('+(5*e).toFixed(2)+'px)';
      }
    }

    return {
      renderAt(p,dir){
        uploadBg();
        const c=ctx.color,c2=ctx.color2;
        const t=p*(dir==='in'?800:620);
        const P={xB:0,rA:42,rB:42,rb:0,k:0,neck:0,sx:1,sy:1,fill:0,frame:0,glowA:0,glowB:24,wob:0,body:1,orbA:1,orbS:1,swirl:0,
          d1:[0,0,0],d2:[0,0,0],drop:[0,0,0,0],dropS:[0,0,0,0]};
        if(dir==='in'){
          const f=ringF(t-400);
          const ap=E_out(seg(t,0,100));
          const q=E_lead(seg(t,80,440));
          P.xB=LEN*q;
          const ex=E_out(seg(t,300,440));
          P.rA=lerp(42*lerp(.8,1,ap),52,E_out(seg(t,200,440)));
          P.rB=t<80?P.rA:lerp(lerp(42,36,sstep(80,200,t)),52,ex);
          P.rb=lerp(5,52,Math.pow(seg(t,110,440),2.0))*(t<80?0:1);
          P.k=lerp(26,0,E_out(seg(t,80,440)));
          P.wob=1.6*Math.sin(Math.PI*seg(t,0,260));P.neck=.55*(1-sstep(250,440,t));
          const prog=seg(t,80,440);
          // капельки по пути, втягиваются к 440
          const drops=[[.30,7,1],[.62,5,-1]];
          const arr=[];
          for(let j=0;j<2;j++){
            const [fx,R0,sg]=drops[j],x=LEN*fx;
            const alive=sstep(0,1,cl((P.xB-x)/22));
            const yoff=sg*lerp(P.rb+R0+9,0,sstep(300,440,t));
            arr.push([CX+x,CY+yoff,R0*alive*(1-sstep(395,440,t))]);
          }
          P.d1=arr[0];P.d2=arr[1];
          // звон: длина, высота, кривизна торцов
          P.sx=1+.045*f;P.sy=1-.03*f;
          P.rA*=1+.012*f;P.rB*=1+.012*f;
          P.fill=E_soft(seg(t,120,520));P.frame=P.fill;
          const gE=E_out(seg(t,300,800));
          P.glowA=.55*gE*(1+.1*f*(t>400?1:0));P.glowB=24*gE;
          // орб
          const orbA=E_out(seg(t,0,60));
          P.orbA=orbA;
          P.orbS=t<100?lerp(.8,1,ap):(t<260?1+.08*sstep(80,260,t):1+.08*Math.max(-.5,1-0*0)*0);
          if(t<100)P.orbS=lerp(.8,1,ap);
          else if(t<260)P.orbS=1+.08*sstep(100,260,t);
          else P.orbS=1+.08*(1-Math.min(1,spring(t-260,300,15)*0+0));
          // пружинный возврат орба 1.08→1.0 (k=300,c=15)
          if(t>=260){const tt=(t-260)/1000,z=7.5,wd=Math.sqrt(300-z*z);const y=Math.exp(-z*tt)*(Math.cos(wd*tt)+z/wd*Math.sin(wd*tt));P.orbS=1+.08*y}
          P.swirl=.5*Math.sin(Math.PI*seg(t,80,440));
        }else{
          const q=E_io(seg(t,80,360));
          P.xB=LEN*(1-q);
          P.rA=lerp(52,42,q);P.rB=P.rA;
          P.rb=52*(1-E_io(seg(t,80,300)));
          P.k=lerp(0,26,E_io(seg(t,80,300)));
          P.wob=0;P.neck=.55*sstep(60,220,t);
          const bounce=spring(t-300,500,18)*.05*(t<500?1:0);
          P.sx=1+bounce;P.sy=1-bounce;
          const ft=1-E_io(seg(t,0,360));
          P.fill=1;P.frame=ft;P.glowA=.55*ft;P.glowB=24*ft;
          P.body=1-sstep(300,430,t);
          // капля отрыва
          const th=-30*Math.PI/180,dx=Math.cos(th),dy=Math.sin(th);
          const dv=E_out(seg(t,300,480));
          const rr=lerp(38,38+32,dv);
          const dR=lerp(4,10,E_out(seg(t,300,370)))*lerp(1,.6,seg(t,480,620));
          if(t>=300){
            const fade=seg(t,480,620);
            P.drop=[CX+dx*rr,CY+dy*rr,dR,12*(1-sstep(330,400,t))*(dv<.2?1:1)];
            if(P.drop[3]<.5)P.drop[3]=0;
            P.dropS=[t<620?E_in(1-fade*fade)*(1-sstep(.85,1,fade)):0,E_in(fade),0,0];
            const ru=seg(t,560,620);
            if(ru>0&&ru<1){P.dropS[2]=lerp(8,20,E_out(ru));P.dropS[3]=.3*(1-ru)}
            if(fade<=0)P.dropS[0]=sstep(300,330,t);
          }
          // орб: гасим после того как диск схлопнулся
          const ou=E_in(seg(t,400,520));
          P.orbA=1-ou;P.orbS=1-.2*ou+.03*bounce*10;
          P.swirl=0;
        }
        // uniforms
        gl.viewport(0,0,cv.width,cv.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
        gl.useProgram(pr);
        gl.uniform2f(U.uSz,W,H);gl.uniform1f(U.uDpr,DPR);gl.uniform1i(U.uBg,0);gl.uniform1i(U.uBgB,1);
        gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tBg);gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,tBlur);
        gl.uniform2f(U.uA,CX,CY);gl.uniform2f(U.uBc,CX+P.xB,CY);gl.uniform2f(U.uCm,CX+P.xB/2,CY);gl.uniform2f(U.uSc,P.sx,P.sy);
        gl.uniform4f(U.uR,P.rA,P.rB,P.rb,P.k);
        gl.uniform3f(U.uD1,P.d1[0],P.d1[1],P.d1[2]);gl.uniform3f(U.uD2,P.d2[0],P.d2[1],P.d2[2]);
        gl.uniform4f(U.uDrop,P.drop[0],P.drop[1],P.drop[2],P.drop[3]);gl.uniform4f(U.uDropS,P.dropS[0],P.dropS[1],P.dropS[2],P.dropS[3]);
        gl.uniform1f(U.uFill,P.fill);gl.uniform1f(U.uFrame,P.frame);gl.uniform1f(U.uGlowB,P.glowB);gl.uniform1f(U.uGlowA,P.glowA);
        gl.uniform1f(U.uWob,P.wob);gl.uniform1f(U.uNeck,P.neck);gl.uniform1f(U.uTw,t*.004);gl.uniform1f(U.uBodyA,dir==='in'?(p<=0?0:1):P.body);
        gl.uniform3f(U.uCol,c[0],c[1],c[2]);gl.uniform3f(U.uCol2,c2[0],c2[1],c2[2]);
        gl.drawArrays(gl.TRIANGLES,0,3);
        ctx.orb.style.opacity=P.orbA;ctx.orb.style.transform='scale('+P.orbS.toFixed(4)+')';ctx.orbSwirl=P.swirl;
        if(dir==='in')textIn(t);else textOut(t);
        if(dir==='in'&&p>=1){for(const s of ctx.chars()){s.style.opacity='';s.style.transform='';s.style.filter=''}}
        if(dir==='out'&&p>=1){ctx.orb.style.opacity='0';for(const s of ctx.chars())s.style.opacity='0'}
      },
      destroy(){cv.remove();ctx.glass.style.display='';ctx.orb.style.opacity='';ctx.orb.style.transform='';for(const s of ctx.chars()){s.style.opacity='';s.style.transform='';s.style.filter=''}}
    };
  }
});
