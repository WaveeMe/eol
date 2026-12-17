/* B5 «Жалюзи ветра»: N ламелей поворачиваются вокруг вертикальной оси (перспектива d=600), каскад слева направо,
   блик по граням, орб/текст видны только сквозь проекции ламелей (clip-path = объединение проекций), финальная склейка и контур. */
(function(){
 const clamp=(x,a,b)=>Math.min(b===undefined?1:b,Math.max(a===undefined?0:a,x));
 const sstep=(a,b,x)=>{const t=clamp((x-a)/(b-a));return t*t*(3-2*t)};
 function bez(x1,y1,x2,y2){
  const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
  const X=t=>((ax*t+bx)*t+cx)*t,Y=t=>((ay*t+by)*t+cy)*t,dX=t=>(3*ax*t+2*bx)*t+cx;
  return x=>{x=clamp(x);let t=x;for(let i=0;i<8;i++){const e=X(t)-x;if(Math.abs(e)<1e-5)break;const d=dX(t);if(Math.abs(d)<1e-6)break;t-=e/d}
   let lo=0,hi=1;if(t<0||t>1){t=x;for(let i=0;i<24;i++){X(t)<x?lo=t:hi=t;t=(lo+hi)/2}}return Y(clamp(t))};
 }
 const rotIn=bez(.34,1.3,.5,1),rotOut=bez(.55,0,.8,.3),easeText=bez(.22,1,.36,1),frameE=bez(.65,0,.35,1);
 const easeOut3=x=>1-Math.pow(1-clamp(x),3);
 function spring(t,k,c){const w0=Math.sqrt(k),z=c/(2*w0);if(t<=0)return 0;
  if(z<1){const wd=w0*Math.sqrt(1-z*z);return 1-Math.exp(-z*w0*t)*(Math.cos(wd*t)+z*w0/wd*Math.sin(wd*t))}
  return 1-Math.exp(-w0*t)*(1+w0*t)}
 const IN=700,OUT=480,D=600,DEG=Math.PI/180;
 const css=(c,a)=>'rgba('+Math.round(c[0]*255)+','+Math.round(c[1]*255)+','+Math.round(c[2]*255)+','+a+')';

 (window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'b5',title:'Жалюзи ветра',
  desc:'Капсула собирается из ~15 стеклянных ламелей: каскад поворота вокруг вертикальной оси с перспективой и мягким овершутом, блик бежит по граням, орб и текст выглядывают из-под раскрывшихся ламелей, в конце зазоры склеиваются и по периметру рисуется рамка.',
  qt:'Предпочтительно QQuick/Qt3D или QOpenGLWidget с N квадами и общим шейдером; в QWidget-варианте — N вертикальных срезов предрендеренной капсулы (QPixmap), каждый рисуется QPainter + QTransform (rotate Qt::YAxis, перспектива). Один progress (QVariantAnimation), угол каждой ламели считается по смещению stagger; орб — отдельный слой (OutBack/пружина), текст — слой выше.',
  cost:'Средняя: геометрия тривиальна, основное — backdrop-blur стекла и прозрачность 23 слоёв (overdraw ×2–3). QPixmap-вариант на CPU при ~104×460 px укладывается в ~4 мс/кадр, GL-вариант <1.5 мс. Легко деградирует (слить ламели в 8, затем fade).',
  inMs:IN,outMs:OUT,
  mount(ctx){
   const stage=ctx.stage,cap=ctx.capsule,glass=ctx.glass,orb=ctx.orb,txt=ctx.txt;
   const PX=2,SW=ctx.W,SH=ctx.H;
   const fc=document.createElement('canvas');fc.width=SW*PX;fc.height=SH*PX;
   fc.style.cssText='position:absolute;left:0;top:0;width:'+SW+'px;height:'+SH+'px;z-index:4;pointer-events:none';
   stage.appendChild(fc);const g=fc.getContext('2d');
   const brad=()=>{const r=parseFloat(getComputedStyle(glass).borderTopLeftRadius);return isFinite(r)?r:cap.offsetHeight/2};
   function rr(c,x,y,w,h,r){r=Math.min(r,w/2,h/2);c.beginPath();c.moveTo(x+r,y);c.arcTo(x+w,y,x+w,y+h,r);c.arcTo(x+w,y+h,x,y+h,r);c.arcTo(x,y+h,x,y,r);c.arcTo(x,y,x+w,y,r);c.closePath()}
   function cleanChars(){for(const s of ctx.chars()){s.style.opacity='';s.style.filter='';s.style.transform=''}}
   function cleanAll(){glass.style.clipPath='';orb.style.clipPath='';txt.style.clipPath='';orb.style.transform='';orb.style.opacity='';ctx.orbSwirl=0;cleanChars()}
   // проекция ламели i: углы в координатах капсулы. M — вертикальный запас (для свечения), ext — горизонтальный у крайних
   function poly(i,N,cw,ch,ang,gap,M,ext){
    const w=cw/N,th=ang*DEG,c=Math.cos(th),s=Math.sin(th),cxm=(i+.5)*w,hw=w/2-gap/2;
    const pts=[];
    for(const e of [-1,1]){
     let x=cxm+e*hw*c; if(ext){const k=Math.pow(Math.max(0,c),3)*ext;if(i===0&&e<0)x-=k;if(i===N-1&&e>0)x+=k}
     const z=e*(w/2)*s,sc=D/(D+z);
     pts.push([cw/2+(x-cw/2)*sc,ch/2+(-ch/2-M)*sc]);
    }
    for(const e of [1,-1]){
     let x=cxm+e*hw*c; if(ext){const k=Math.pow(Math.max(0,c),3)*ext;if(i===0&&e<0)x-=k;if(i===N-1&&e>0)x+=k}
     const z=e*(w/2)*s,sc=D/(D+z);
     pts.push([cw/2+(x-cw/2)*sc,ch/2+(ch/2+M)*sc]);
    }
    let a=0;for(let k=0;k<4;k++){const p=pts[k],q=pts[(k+1)%4];a+=p[0]*q[1]-q[0]*p[1]}
    if(a<0)pts.reverse();
    return pts;
   }
   const pathStr=(P,fx)=>P.map(pts=>pts.map((p,k)=>(k?'L':'M')+fx(p).map(v=>v.toFixed(2)).join(' ')).join('')+'Z').join('');
   return {
    renderAt(p,dir,c){
     const cw=cap.offsetWidth,ch=cap.offsetHeight,cx=cap.offsetLeft,cy=cap.offsetTop;
     const N=clamp(Math.round(cw/20),8,23);
     const t=dir==='in'?p*IN:p*OUT;
     const ang=new Array(N);let merge,gap,glowK,hidden=false,atRest=dir==='in'&&p>=1;
     let orbS,orbOp,swirl=0,front=0;
     const L=ctx.chars();
     if(dir==='in'){
      for(let i=0;i<N;i++){const u=(t-i*260/N)/360;ang[i]=u<=0?90:90*(1-rotIn(u))}
      merge=sstep(420,700,t);gap=1.5*(1-merge);
      glowK=easeOut3((t-300)/400);
      const sp=spring((t-120)/1000,220,16);const sv=1+(sp-1)*(1-sstep(.7,1,p));
      orbS=t<120?.6:.6+.4*sv;orbOp=clamp((t-120)/80);swirl=.21*(1-easeOut3((t-120)/360));
      if(t<=0)hidden=true;
     }else{
      for(let i=0;i<N;i++){const k=N-1-i;const u=(t-k*200/N)/280;ang[i]=90*rotOut(u)}
      merge=1-sstep(0,80,t);gap=1.5*(1-merge);
      glowK=1-sstep(60,380,t);
      const u=clamp((t-240)/200);orbS=1-.3*u*u;orbOp=1-u*u;
      if(p>=1)hidden=true;
     }
     cap.style.visibility=hidden?'hidden':'';
     g.setTransform(PX,0,0,PX,0,0);g.clearRect(0,0,SW,SH);
     if(hidden){cleanAll();ctx.setGlow(0,0);return}
     // свечение и рамка
     if(atRest){ctx.setGlow(24,.55);ctx.setFrameAlpha(.9)}else{ctx.setGlow(24*glowK,.55*glowK);ctx.setFrameAlpha(dir==='in'?.9*sstep(.85,1,(t-420)/280):.9*merge)}
     // орб
     const oxl=orb.offsetLeft+orb.offsetWidth/2,oyl=orb.offsetTop+orb.offsetHeight/2;
     if(atRest){orb.style.transform='';orb.style.opacity='';ctx.orbSwirl=0}
     else{orb.style.transform='scale('+orbS.toFixed(4)+')';orb.style.opacity=orbOp.toFixed(3);ctx.orbSwirl=swirl;
      if(dir==='out')ctx.orbSwirl=0}
     // клипы
     if(atRest){glass.style.clipPath='';orb.style.clipPath='';txt.style.clipPath='';cleanChars()}
     else{
      const Pg=[],Pf=[];
      for(let i=0;i<N;i++){Pg.push(poly(i,N,cw,ch,ang[i],gap,40,40));Pf.push(poly(i,N,cw,ch,ang[i],gap,0,0))}
      glass.style.clipPath="path('"+pathStr(Pg,q=>q)+"')";
      const tl=txt.offsetLeft,tt=txt.offsetTop;
      txt.style.clipPath="path('"+pathStr(Pf,q=>[q[0]-tl,q[1]-tt])+"')";
      const hw=orb.offsetWidth/2,hh=orb.offsetHeight/2;
      orb.style.clipPath="path('"+pathStr(Pf,q=>[(q[0]-oxl)/orbS+hw,(q[1]-oyl)/orbS+hh])+"')";
      // оверлей: грани ламелей
      const col=ctx.color;
      g.save();rr(g,cx,cy,cw,ch,brad());g.clip();
      for(let i=0;i<N;i++){
       const P=Pf[i],a=Math.abs(ang[i]);
       let x0=1e9,x1=-1e9;for(const q of P){x0=Math.min(x0,q[0]);x1=Math.max(x1,q[0])}
       x0+=cx;x1+=cx;
       const fa=.62*sstep(0,40,a);
       g.beginPath();P.forEach((q,k)=>k?g.lineTo(q[0]+cx,q[1]+cy):g.moveTo(q[0]+cx,q[1]+cy));g.closePath();
       if(x1-x0>.2){
        const gr=g.createLinearGradient(x0,0,x1,0);
        gr.addColorStop(0,'rgba(60,76,120,'+fa*.9+')');gr.addColorStop(.5,'rgba(16,22,44,'+fa+')');gr.addColorStop(1,'rgba(44,60,96,'+fa*.9+')');
        g.fillStyle=gr;g.fill();
        // блик: узкая полоса, максимум при угле ~35°
        const I=Math.exp(-Math.pow((a-35)/22,2))*sstep(0,12,a);
        if(I>.02){
         const u=.22+.56*clamp(1-a/80),hwid=.3;
         const sg=g.createLinearGradient(x0,0,x1,0);
         sg.addColorStop(clamp(u-hwid),'rgba(255,247,230,0)');sg.addColorStop(clamp(u),'rgba(255,247,230,'+(.6*I)+')');sg.addColorStop(clamp(u+hwid),'rgba(255,247,230,0)');
         g.fillStyle=sg;g.fill();
        }
       }
       g.lineWidth=1;g.strokeStyle=css(col,.32*(1-merge)*(1-sstep(72,90,a)));g.stroke();
       // кромка на ребре (почти edge-on) — тонкая светлая линия
       
      }
      g.restore();
      // контур по периметру (in: 420..700)
      if(dir==='in'&&t>420){
       const r=Math.min(brad(),ch/2,cw/2),Lp=2*(cw-2*r)+2*(ch-2*r)+2*Math.PI*r;
       const q=frameE((t-420)/280);
       g.save();g.translate(cx,cy);
       g.beginPath();g.moveTo(cw/2,0);g.lineTo(cw-r,0);g.arcTo(cw,0,cw,r,r);g.lineTo(cw,ch-r);g.arcTo(cw,ch,cw-r,ch,r);g.lineTo(r,ch);g.arcTo(0,ch,0,ch-r,r);g.lineTo(0,r);g.arcTo(0,0,r,0,r);g.lineTo(cw/2,0);
       g.setLineDash([Lp*q,Lp]);g.lineWidth=1.5;g.strokeStyle=css(col,.9*(1-sstep(.85,1,q)));g.shadowColor=css(col,.9);g.shadowBlur=10;g.stroke();g.restore();
      }
     }
     // текст
     if(!atRest&&L.length){
      const n=L.length;
      if(dir==='in'){
       const stag=Math.min(14,240/Math.max(1,n-1)),dur=Math.max(160,700-300-stag*(n-1));
       for(let j=0;j<n;j++){const e=easeText((t-300-j*stag)/dur),s=L[j].style;
        s.opacity=e.toFixed(3);s.filter=e<.999?'blur('+(4*(1-e)).toFixed(2)+'px)':'';s.transform='translateX('+(10*(1-e)).toFixed(2)+'px)'}
      }else{
       const e=clamp(t/120);for(const ch_ of L){const s=ch_.style;s.opacity=(1-e).toFixed(3);s.filter='';s.transform='translateX('+(-6*e).toFixed(2)+'px)'}
      }
     }
    },
    destroy(){cleanAll();fc.remove()}
   };
  }
 });
})();
