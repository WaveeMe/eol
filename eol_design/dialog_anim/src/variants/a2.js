(window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'a2', title:'Стеклянная диафрагма',
  desc:'Орб — линза: из неё раскрывается ирис-капсула с настоящей рефракцией и хроматикой на краю; рамка вращающимся градиентом, пружинный «перелёт», блик; закрытие — зажим линзы и искра с лучами.',
  qt:'Средний риск: GLSL в QOpenGLWidget/QQuickFramebufferObject (SDF-капсула, uOpen/uAberr/uGlow). Фон Windows не отдаёт живьём — один grabWindow в начале in и в начале out; fallback без шейдера беднее.',
  cost:'ВЫСОКАЯ по сложности, низкая по нагрузке (<1 мс/кадр, fullscreen-pass 484×128); реальный риск — захват фона и FBO с альфой поверх DWM.',
  inMs:640, outMs:460,
  mount(ctx){
    const bez=(x1,y1,x2,y2)=>{const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
      return x=>{if(x<=0)return 0;if(x>=1)return 1;let t=x;for(let i=0;i<8;i++){const e=((ax*t+bx)*t+cx)*t-x;if(Math.abs(e)<1e-5)break;const d=(3*ax*t+2*bx)*t+cx;if(Math.abs(d)<1e-6)break;t-=e/d}
        return((ay*t+by)*t+cy)*t}};
    const E_out=bez(.16,1,.3,1),E_soft=bez(.25,.8,.25,1),E_in=bez(.55,0,.8,.2),E_iris=bez(.2,.9,.15,1),E_close=bez(.7,0,.84,0),E_io=bez(.65,0,.35,1);
    const cl=(x,a=0,b=1)=>x<a?a:x>b?b:x, lerp=(a,b,t)=>a+(b-a)*t, seg=(t,a,b)=>cl((t-a)/(b-a));
    const sstep=(a,b,x)=>{const t=cl((x-a)/(b-a));return t*t*(3-2*t)};

    const DPR=2,W=ctx.W,H=ctx.H;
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
uniform vec2 uC;
uniform float uE,uL,uBody,uAb,uDisp,uFrame,uGlowB,uGlowA,uRot,uSheen,uLobe,uLobeRot,uRimW;
uniform float uOrbRing;
uniform vec4 uSpark; // x радиус ядра, y альфа ядра, z длина лучей, w альфа лучей
uniform float uBloom;
uniform vec3 uCol,uCol2;
out vec4 o;
void main(){
 vec2 pos=vec2(gl_FragCoord.x,uSz.y*uDpr-gl_FragCoord.y)/uDpr;
 vec2 rel=pos-uC;
 float ang=atan(rel.y,rel.x);
 float r=mix(42.,52.,uE);
 vec2 b=vec2(uL*uE,0.);
 float h=clamp(dot(rel,b)/max(dot(b,b),1e-4),0.,1.);
 vec2 pn=b*h;
 vec2 dv=rel-pn;
 float dl=length(dv);
 vec2 n=dl>1e-3?dv/dl:vec2(0.,-1.);
 float lobe=uLobe*cos(6.*(ang+uLobeRot));
 float d=dl-r-lobe;
 float cover=smoothstep(.8,-.8,d)*uBody;
 vec3 rgb=vec3(0.);float a=0.;
 // --- тело стекла ---
 float tIn=clamp(-d/10.,0.,1.);
 float edgeW=pow(1.-tIn,2.);
 vec2 off=-n*uDisp*edgeW;
 vec2 oR=off-n*uAb*(1.-tIn),oB=off+n*uAb*(1.-tIn);
 vec2 su=1./uSz;
 float sw=pow(1.-tIn,1.5)*.9;
 vec3 bs,bb;
 bs.r=texture(uBg,(pos+oR)*su).r;bs.g=texture(uBg,(pos+off)*su).g;bs.b=texture(uBg,(pos+oB)*su).b;
 bb.r=texture(uBgB,(pos+oR)*su).r;bb.g=texture(uBgB,(pos+off)*su).g;bb.b=texture(uBgB,(pos+oB)*su).b;
 vec3 bg=mix(bb,bs*1.1,sw);
 float lum=dot(bg,vec3(.3,.59,.11));bg=mix(vec3(lum),bg,1.35);
 float ty=clamp(rel.y/104.+.5,0.,1.);
 vec3 matte=mix(vec3(30.,27.,54.),vec3(14.,12.,28.),ty)/255.;
 vec3 body=mix(bg,matte,.64);
 body+=mix(uCol2,uCol,.3)*.10*edgeW; // внутреннее свечение у кромки
 // бортик-блик
 float key=.5+.5*dot(n,normalize(vec2(-.7,-.8)));
 float rim=smoothstep(-3.2,-.4,d)*(1.-smoothstep(-.4,.9,d));
 body+=vec3(1.)*rim*uRimW*(.35+.65*key);
 // блик-sheen
 float sh=exp(-pow((pos.x-pos.y*.45-uSheen)/26.,2.))*.11;
 body+=vec3(1.)*sh*smoothstep(-2.,-12.,d)*step(0.,uSheen)*0.9;
 // рамка
 float fr=1.-smoothstep(0.,.8,abs(d+.75)-.75);
 float gm=.5+.5*cos(ang-uRot);
 vec3 fc=mix(uCol2,uCol,gm)*1.1;
 body=mix(body,fc,fr*uFrame*.92);
 // --- свечение снаружи ---
 float gg=exp(-max(d,0.)/(uGlowB*.38+.01))*uGlowA*(uGlowB>.01?1.:0.);
 gg*=1.-cover;
 vec3 gcol=mix(uCol,uCol2,.35);
 rgb=body*cover+gcol*gg;
 a=cover+gg;
 // --- аберрационные кольца вокруг орба ---
 float orr=length(rel);
 float ringR=exp(-pow((orr-(40.+uOrbRing))/1.3,2.));
 float ringB=exp(-pow((orr-(40.-uOrbRing))/1.3,2.));
 vec3 rc=vec3(1.,.25,.2)*ringR+vec3(.2,.45,1.)*ringB;
 float rca=step(.01,uOrbRing)*.55;
 rgb+=rc*rca;a=max(a,(ringR+ringB)*rca*.8);
 // --- искра + лучи + bloom ---
 if(uSpark.y>0.||uSpark.w>0.||uBloom>0.){
  vec3 sc=mix(uCol*1.2+.3,vec3(1.),.6);
  float core=smoothstep(uSpark.x+.9,uSpark.x-.5,orr)*uSpark.y*step(.01,uSpark.x);
  vec2 q=abs(rel);vec2 dr=vec2(.7071);
  float t=clamp(dot(q,dr),uSpark.x+3.,uSpark.x+3.+uSpark.z);
  float rd=length(q-dr*t);
  float rays=smoothstep(1.3,.2,rd)*uSpark.w*step(.5,uSpark.z);
  float bl=exp(-orr*orr/(22.*22.))*uBloom;
  vec3 add=sc*(core+rays)+mix(uCol,vec3(1.),.4)*bl;
  float aa=clamp(core+rays+bl,0.,1.);
  rgb=rgb+add*(1.-0.*aa);a=clamp(max(a,aa),0.,1.);
  rgb=min(rgb,vec3(1.));
 }
 rgb=min(rgb,vec3(a)+vec3(.0));
 o=vec4(rgb,a);
}`;
    const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));return o};
    const pr=gl.createProgram();gl.attachShader(pr,sh(gl.VERTEX_SHADER,VS));gl.attachShader(pr,sh(gl.FRAGMENT_SHADER,FS));gl.linkProgram(pr);
    if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(pr));
    const U={};for(const n of ['uSz','uDpr','uBg','uBgB','uC','uE','uL','uBody','uAb','uDisp','uFrame','uGlowB','uGlowA','uRot','uSheen','uLobe','uLobeRot','uRimW','uOrbRing','uSpark','uBloom','uCol','uCol2'])U[n]=gl.getUniformLocation(pr,n);

    // текстуры фона: резкая и размытая (blur 28 в CSS ~ blur(12px) canvas)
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

    // стекло оболочки не нужно — рисуем сами
    ctx.glass.style.display='none';

    // пружины
    const springStepUp=(tms,k,c)=>{ // 0→1 ступень
      if(tms<=0)return 0;const t=tms/1000,z=c/2,wd=Math.sqrt(Math.max(k-z*z,1));return 1-Math.exp(-z*t)*(Math.cos(wd*t)+z/wd*Math.sin(wd*t))};
    const springBump=(tms,k,c)=>{ // 1→0 с колебанием
      return 1-springStepUp(tms,k,c)};

    function txtStyle(x,blurPx,dy){ // x — граница открытия в px от начала текста
      const el=ctx.txt.style,tw=ctx.txt.getBoundingClientRect().width/1; // px в системе stage (scale=1 по умолч.)
      const full=200;
      const edge=x*(full+30)-0;
      const m='linear-gradient(90deg,#000 '+(edge-26).toFixed(1)+'px,transparent '+edge.toFixed(1)+'px)';
      el.webkitMaskImage=el.maskImage=x>=1?'':m;
      el.filter=blurPx<.05?'':'blur('+blurPx.toFixed(2)+'px)';
      el.transform=dy?'translateY('+dy.toFixed(2)+'px)':'';
      el.opacity=x<=0?'0':'1';
    }

    return {
      renderAt(p,dir){
        uploadBg();
        const c=ctx.color,c2=ctx.color2;
        const t=p*(dir==='in'?640:460);
        let e,ab,disp,body,frame,glowB,glowA,sheen=-1,lobe,orbA=1,orbS=1,swirl=0,orbRing=0,rimW,spark=[0,0,0,0],bloom=0,lmul=1,rot=0,tx=1,txb=0,txy=0;
        if(dir==='in'){
          e=E_iris(seg(t,40,560));
          ab=lerp(3,.5,e);disp=lerp(18,3,e);
          body=sstep(40,130,t);
          frame=E_soft(seg(t,120,420));
          glowA=.5*E_out(seg(t,420,640));glowB=22*E_out(seg(t,420,640));
          const sp=sstep(0,70,t-420);
          lmul=1+.02*springBump(t-420,300,22)*sp;
          const su=seg(t,420,640);if(su>0&&su<1)sheen=lerp(-40,ctx.capW+40,su)+ctx.capX;
          lobe=5.2*.06*(1-sstep(0,.7,e))*sstep(0,.04,e);
          rimW=lerp(.5,.2,e);
          rot=t/1000*.4*Math.PI*2;
          // орб
          if(t<60)orbS=lerp(.92,1,E_out(t/60));
          else if(t<80)orbS=1;
          else if(t<360)orbS=lerp(1,.94,E_soft((t-80)/280));
          else orbS=.94+.06*springStepUp(t-360,220,14);
          orbA=E_out(seg(t,0,50));
          swirl=.35*E_soft(seg(t,40,560));
          const ru=seg(t,0,170);orbRing=ru>0&&ru<1?3*Math.sin(Math.PI*Math.sqrt(ru)):0;
          // текст
          const tu=E_soft(seg(t,300+60,640));
          tx=tu;txb=8*(1-tu);txy=4*(1-tu);
        }else{
          e=1-E_close(seg(t,40,400));
          ab=lerp(.5,4,1-e);disp=lerp(3,18,1-e);
          const fo=1-E_io(seg(t,40,300));
          frame=fo;glowA=.5*fo;glowB=22*fo;
          body=1-sstep(360,440,t);
          lobe=0;rimW=lerp(.5,.2,e);
          rot=(1-t/460)*.4*Math.PI*2+Math.PI*.4;
          const ou=seg(t,330,400);orbA=1-E_in(ou);orbS=lerp(1,.9,E_in(ou));
          // текст: clip справа налево
          const tu=E_in(seg(t,0,100));
          tx=1-tu;txb=6*tu;
          // искра
          const su=seg(t,370,460);
          if(su>0){
            const eo=E_out(su);
            spark[0]=6*(1-su);spark[1]=sstep(0,.12,su)*(1-su*.4)*(su<1?1:0);
            const ru=seg(t,370,480);spark[2]=14*E_out(ru)*(ru<1?1:0);spark[3]=(1-ru)*(ru<1?1:0)*sstep(0,.1,ru);
            bloom=.6*(1-su)*sstep(0,.15,su);
            if(su>=1){spark=[0,0,0,0];bloom=0}
          }
        }
        // применить
        gl.viewport(0,0,cv.width,cv.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
        gl.useProgram(pr);
        gl.uniform2f(U.uSz,W,H);gl.uniform1f(U.uDpr,DPR);gl.uniform1i(U.uBg,0);gl.uniform1i(U.uBgB,1);
        gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tBg);gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,tBlur);
        gl.uniform2f(U.uC,ctx.capX+52,ctx.capY+52);
        gl.uniform1f(U.uE,e);gl.uniform1f(U.uL,(ctx.capW-104)*lmul);gl.uniform1f(U.uBody,body);
        gl.uniform1f(U.uAb,ab);gl.uniform1f(U.uDisp,disp);gl.uniform1f(U.uFrame,frame);
        gl.uniform1f(U.uGlowB,glowB);gl.uniform1f(U.uGlowA,glowA);gl.uniform1f(U.uRot,rot);
        gl.uniform1f(U.uSheen,sheen);gl.uniform1f(U.uLobe,lobe);gl.uniform1f(U.uLobeRot,e*1.2);gl.uniform1f(U.uRimW,rimW);
        gl.uniform1f(U.uOrbRing,orbRing);gl.uniform4f(U.uSpark,spark[0],spark[1],spark[2],spark[3]);gl.uniform1f(U.uBloom,bloom);
        gl.uniform3f(U.uCol,c[0],c[1],c[2]);gl.uniform3f(U.uCol2,c2[0],c2[1],c2[2]);
        gl.drawArrays(gl.TRIANGLES,0,3);
        // орб и текст (DOM)
        ctx.orb.style.opacity=orbA;ctx.orb.style.transform='scale('+orbS.toFixed(4)+')';
        ctx.orbSwirl=swirl;
        txtStyle(tx,txb,txy);
        if(dir==='out'&&p>=1){ctx.orb.style.opacity='0';ctx.txt.style.opacity='0'}
      },
      destroy(){cv.remove();ctx.glass.style.display='';const t=ctx.txt.style;t.webkitMaskImage=t.maskImage=t.filter=t.transform=t.opacity='';ctx.orb.style.opacity='';ctx.orb.style.transform=''}
    };
  }
});
