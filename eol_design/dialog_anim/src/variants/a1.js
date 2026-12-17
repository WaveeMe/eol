(window.EOL_VARIANTS=window.EOL_VARIANTS||[]).push({
  id:'a1', title:'Ветряная нить',
  desc:'Две световые нити огибают капсулу от верха орба, стекло заливается следом конической волной, на встрече — хлопок-ripple и рамка с свечением; текст проявляется по ветру посимвольно.',
  qt:'Низкий риск: QPainterPath + trimmed()/QPainterPathStroker, clip по сектору, один blur-слой glow; лента переменной толщины — предрендеренная текстура-градиент с маской.',
  cost:'СРЕДНЯЯ: только 2D-штрихи и клип, один blur-слой; пик — перерисовка прозрачного окна ~460×104 @60 fps.',
  inMs:760, outMs:540,
  mount(ctx){
    /* ---- easing ---- */
    const bez=(x1,y1,x2,y2)=>{const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
      return x=>{if(x<=0)return 0;if(x>=1)return 1;let t=x;for(let i=0;i<8;i++){const e=((ax*t+bx)*t+cx)*t-x;if(Math.abs(e)<1e-5)break;const d=(3*ax*t+2*bx)*t+cx;if(Math.abs(d)<1e-6)break;t-=e/d}
        return((ay*t+by)*t+cy)*t}};
    const E_out=bez(.16,1,.3,1),E_io=bez(.65,0,.35,1),E_in=bez(.55,0,.8,.2),E_soft=bez(.25,.8,.25,1),E_thr=bez(.45,.05,.2,1);
    const cl=(x,a=0,b=1)=>x<a?a:x>b?b:x, lerp=(a,b,t)=>a+(b-a)*t, seg=(t,a,b)=>cl((t-a)/(b-a));
    const sstep=(a,b,x)=>{const t=cl((x-a)/(b-a));return t*t*(3-2*t)};

    /* ---- геометрия капсулы (координаты капсулы, 300x104) ---- */
    const CW=ctx.capW,CH=ctx.capH,R=CH/2,Lh=CW-2*R,ARC=Math.PI*R;
    const P=2*Lh+2*ARC, HALF=P/2, CX=R, CY=R;           // CX,CY — центр орба
    // d — длина дуги по часовой от S=(R,0) (верх орба)
    function pt(d){
      d=((d%P)+P)%P;
      if(d<Lh)return{x:R+d,y:0,nx:0,ny:-1};
      d-=Lh;
      if(d<ARC){const a=-Math.PI/2+d/R;return{x:R+Lh+R*Math.cos(a),y:R+R*Math.sin(a),nx:Math.cos(a),ny:Math.sin(a)}}
      d-=ARC;
      if(d<Lh)return{x:R+Lh-d,y:CH,nx:0,ny:1};
      d-=Lh;
      const a=Math.PI/2+d/R;return{x:R+R*Math.cos(a),y:R+R*Math.sin(a),nx:Math.cos(a),ny:Math.sin(a)};
    }
    const capPath=new Path2D();
    capPath.moveTo(R,0);capPath.lineTo(R+Lh,0);capPath.arc(R+Lh,R,R,-Math.PI/2,Math.PI/2);capPath.lineTo(R,CH);capPath.arc(R,R,R,Math.PI/2,Math.PI*1.5);capPath.closePath();

    /* ---- слои ---- */
    const DPR=2;
    const cv=document.createElement('canvas');cv.width=ctx.W*DPR;cv.height=ctx.H*DPR;
    cv.style.cssText='position:absolute;left:0;top:0;width:'+ctx.W+'px;height:'+ctx.H+'px;z-index:4;pointer-events:none';
    ctx.stage.appendChild(cv);const g=cv.getContext('2d');
    const glow=document.createElement('div');
    glow.style.cssText='position:absolute;inset:0;border-radius:'+R+'px;pointer-events:none';
    ctx.capsule.insertBefore(glow,ctx.glass);

    const rgb=(c,a,m)=>'rgba('+Math.round(c[0]*255*(m||1))+','+Math.round(c[1]*255*(m||1))+','+Math.round(c[2]*255*(m||1))+','+a+')';
    const mixc=(a,b,t)=>[lerp(a[0],b[0],t),lerp(a[1],b[1],t),lerp(a[2],b[2],t)];

    const rad2deg=180/Math.PI;
    function wedgeMask(s,disc){
      // коническая маска вокруг центра орба: от «головы B» через S до «головы A»
      let m='';
      const dA=s*HALF;
      if(s>0.0005){
        const A=pt(dA),B=pt(P-dA);
        let tA=Math.atan2(A.x-CX,-(A.y-CY))*rad2deg; if(tA<0)tA+=360; if(tA>200&&dA<Lh*.5)tA-=360;
        let tB=Math.atan2(B.x-CX,-(B.y-CY))*rad2deg; if(tB>0)tB-=360;
        const span=tA-tB;
        if(s>=.9995||span>=359)m='';
        else{
          const soft=Math.min(9,span/2-.01);
          const from=((tB%360)+360)%360;
          m='conic-gradient(from '+from.toFixed(2)+'deg at '+CX+'px '+CY+'px,transparent 0deg,#000 '+soft.toFixed(2)+'deg,#000 '+(span-soft).toFixed(2)+'deg,transparent '+span.toFixed(2)+'deg,transparent 360deg)';
        }
      }else m='';
      if(m===''&&s<.0005)m=null; // пусто
      return m;
    }
    function setMask(m){
      const st=ctx.glass.style;
      if(m===''){st.webkitMaskImage=st.maskImage='';}
      else{st.webkitMaskImage=st.maskImage=m;}
    }

    /* ---- нить ---- */
    function drawThread(s,k,rimA,wob,c,c2){
      // s: прогресс нити 0..1; k: затухание головы/хвоста (0 яркие .. 1 погасли); rimA: альфа рамки в canvas
      const dh=s*HALF; if(dh<=0.01)return;
      k=1-(1-k)*sstep(0,.07,s);
      const L=.22*P, dt=Math.max(0,dh-L);
      g.lineCap='round';g.lineJoin='round';
      // статичная рамка за хвостом (обе стороны)
      if(dt>0.5&&rimA>0.003){
        g.globalCompositeOperation='source-over';
        g.strokeStyle=rgb(c,.9*rimA);g.lineWidth=1.5;
        for(const sd of [1,-1]){
          g.beginPath();
          const n=Math.max(2,Math.ceil(dt/5));
          for(let i=0;i<=n;i++){const d=dt*i/n;const q=pt(sd>0?d:P-d);if(i)g.lineTo(q.x,q.y);else g.moveTo(q.x,q.y)}
          g.stroke();
        }
      }
      if(k>=.999)return;
      g.globalCompositeOperation='lighter';
      const N=56,amp=2.5*(1-s);
      for(const sd of [1,-1]){
        const pts=[];
        for(let i=0;i<=N;i++){
          const f=i/N;                       // 0 хвост .. 1 голова
          const d=lerp(dt,dh,f);
          const q=pt(sd>0?d:P-d);
          const off=amp*sstep(0,.6,f)*Math.sin(Math.PI*2*2.2*d/P*sd-s*7);
          pts.push({x:q.x+q.nx*off,y:q.y+q.ny*off,f});
        }
        for(let pass=0;pass<2;pass++){
          for(let i=0;i<N;i++){
            const f=(pts[i].f+pts[i+1].f)/2;
            const w=lerp(2,6,Math.pow(f,1.5));
            let col=mixc(c2,c,f);col=mixc(col,[1,1,1],sstep(.8,1,f)*.9);
            const al=Math.pow(f,1.3)*(1-k);
            g.strokeStyle=rgb(col,pass?al:al*.22);
            g.lineWidth=pass?w:w*3.4;
            g.beginPath();g.moveTo(pts[i].x,pts[i].y);g.lineTo(pts[i+1].x,pts[i+1].y);g.stroke();
          }
        }
        // искра головы
        const h=pts[N];
        const rg=g.createRadialGradient(h.x,h.y,0,h.x,h.y,11);
        rg.addColorStop(0,'rgba(255,255,255,'+(.8*(1-k))+')');rg.addColorStop(.4,rgb(c,.35*(1-k)));rg.addColorStop(1,rgb(c,0));
        g.fillStyle=rg;g.beginPath();g.arc(h.x,h.y,11,0,7);g.fill();
      }
    }
    // кант на фронте заливки: радиальная линия от орба к голове
    function drawFront(sf,al,c){
      if(sf<=.01||sf>=.99||al<=0)return;
      g.save();g.clip(capPath);g.globalCompositeOperation='lighter';g.lineCap='butt';
      for(const sd of [1,-1]){
        const q=pt(sd>0?sf*HALF:P-sf*HALF);
        const dx=q.x-CX,dy=q.y-CY,l=Math.hypot(dx,dy)||1,ex=CX+dx/l*(l+30),ey=CY+dy/l*(l+30);
        const gr=g.createLinearGradient(CX,CY,ex,ey);
        gr.addColorStop(0,'rgba(255,255,255,0)');gr.addColorStop(.55,'rgba(255,255,255,0)');gr.addColorStop(.9,rgb(c,.16*al,1.2));gr.addColorStop(1,'rgba(255,255,255,'+(.12*al)+')');
        g.strokeStyle=gr;g.lineWidth=12;g.beginPath();g.moveTo(CX,CY);g.lineTo(ex,ey);g.stroke();
      }
      g.restore();
    }

    /* ---- текст ---- */
    function textIn(t){
      const ch=ctx.chars(),n=ch.length;if(!n)return;
      const step=Math.min(22,280/Math.max(1,n-1));
      for(let i=0;i<n;i++){
        const e=E_out(seg(t,360+i*step,360+i*step+260));
        const st=ch[i].style;st.opacity=e;
        st.transform=e>=1?'':'translateX('+(14*(1-e)).toFixed(2)+'px)';
        st.filter=e>=1?'':'blur('+(6*(1-e)).toFixed(2)+'px)';
      }
    }
    function textOut(t){
      const ch=ctx.chars(),n=ch.length;if(!n)return;
      for(let i=0;i<n;i++){
        const e=E_in(seg(t,(n-1-i)*8,(n-1-i)*8+70));
        const st=ch[i].style;st.opacity=1-e;
        st.transform='translateX('+(-10*e).toFixed(2)+'px)';
        st.filter=e<=0?'':'blur('+(4*e).toFixed(2)+'px)';
      }
    }

    function bump(tms){ // пружина k=260,c=16: бугор 1→1.06→1
      if(tms<=0)return 0;const t=tms/1000;return .126*Math.exp(-8*t)*Math.sin(14*t);
    }

    function setGlow(g01,c){
      const b=24*g01,a=.55*g01;
      glow.style.boxShadow=g01<=0.001?'none':'0 0 '+b.toFixed(1)+'px '+rgb(c,a)+', 0 0 '+(b*.4).toFixed(1)+'px '+rgb(c,a*.6);
    }
    function textClear(){for(const s of ctx.chars()){s.style.opacity='';s.style.transform='';s.style.filter=''}}

    return {
      renderAt(p,dir){
        const c=ctx.color,c2=ctx.color2;
        const t=p*(dir==='in'?760:540);
        g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,cv.width,cv.height);
        g.setTransform(DPR,0,0,DPR,ctx.capX*DPR,ctx.capY*DPR);
        ctx.setGlow(0,0);
        const gs=ctx.glass.style,os=ctx.orb.style;
        let sThread,sFill,kFade,rimA,borderA,glowV,fillOp,orbA,orbS,swirl,disc=false;
        if(dir==='in'){
          sThread=E_thr(seg(t,80,520));
          sFill=E_thr(seg(t-120,80,520)); // заливка отстаёт на 120 мс
          kFade=E_soft(seg(t,520,640));
          const cross=E_soft(seg(t,520,760));
          rimA=1-cross;borderA=cross*.9;
          glowV=E_out(seg(t,520,760));
          fillOp=E_soft(seg(t,200,620));
          orbA=E_out(seg(t,0,80));orbS=lerp(.9,1,orbA)+bump(t-520);
          swirl=1.3*Math.sin(Math.PI*cl((t-40)/560))*(sThread>0?1:0);
          g.save();
          drawThread(sThread,kFade,rimA,0,c,c2);
          drawFront(sFill,fillOp,c);
          // вдох ободка орба
          const bu=seg(t,0,170);if(bu>0&&bu<1){g.globalCompositeOperation='lighter';g.strokeStyle=rgb(c,.6*(1-bu));g.lineWidth=2;g.beginPath();g.arc(CX,CY,lerp(38,45,E_out(bu)),0,7);g.stroke()}
          // хлопок встречи
          const ru=seg(t,520,760);
          if(ru>0&&ru<1){const M=pt(HALF);g.globalCompositeOperation='lighter';g.strokeStyle=rgb(mixc(c,[1,1,1],.5),.5*(1-ru)*(1-ru));g.lineWidth=2.2;g.beginPath();g.arc(M.x,M.y,lerp(2,34,E_out(ru)),0,7);g.stroke();
            g.strokeStyle=rgb(c,.25*(1-ru)*(1-ru));g.lineWidth=5;g.beginPath();g.arc(M.x,M.y,lerp(2,34,E_out(ru)),0,7);g.stroke()}
          g.restore();
          textIn(t);
        }else{
          const so=1-E_io(seg(t,60,460));
          sThread=so;sFill=so;
          kFade=1-E_soft(seg(t,30,170));
          const cr=seg(t,0,70);rimA=cr;borderA=.9*(1-cr);
          glowV=1-E_out(seg(t,0,300));
          fillOp=1;
          const du=E_in(seg(t,380,540));
          orbA=1-du;orbS=lerp(1,.88,du);swirl=0;
          disc=true;
          g.save();
          // рамка-нить сворачивается к орбу
          drawThread(sThread,kFade,rimA,0,c,c2);
          // диск R=42 + гаснущий ободок
          const dA=sstep(280,400,t);
          if(dA>0){
            const sc=lerp(1,.88,du),al=(1-du)*dA;
            g.globalCompositeOperation='source-over';g.strokeStyle=rgb(c,.85*al);g.lineWidth=1.5;
            g.beginPath();g.arc(CX,CY,42*sc,0,7);g.stroke();
          }
          const eu=seg(t,400,540);
          if(eu>0&&eu<1){g.globalCompositeOperation='lighter';g.strokeStyle=rgb(c,.35*(1-eu));g.lineWidth=1.5;g.beginPath();g.arc(CX,CY,lerp(42,58,E_out(eu)),0,7);g.stroke()}
          g.restore();
          textOut(t);
          fillOp=1;
          gs.opacity=String(1-du);
          gs.transformOrigin=CX+'px '+CY+'px';
          gs.transform='scale('+lerp(1,.88,du).toFixed(4)+')';
        }
        // стекло
        if(dir==='in'){gs.opacity=String(fillOp);gs.transform='';}
        // маска заливки
        let m=wedgeMask(sFill,false);
        if(dir==='out'){
          const dm='radial-gradient(circle at '+CX+'px '+CY+'px,#000 41px,transparent 42.5px)';
          m=(m===''||m===null)?(m===''?'':dm):m+','+dm;
        }
        if(m===null){gs.visibility='hidden'}else{gs.visibility='';setMask(m)}
        ctx.setFrameAlpha(borderA);
        // собственный glow (не режется маской)
        setGlow(glowV,c);
        // орб
        os.opacity=String(orbA);os.transform='scale('+orbS.toFixed(4)+')';
        ctx.orbSwirl=swirl;
        if(dir==='in'&&p>=1){gs.visibility='';setMask('');textClear();}
        if(dir==='out'&&p>=1){gs.visibility='hidden';for(const s of ctx.chars())s.style.opacity='0';glow.style.boxShadow='none'}
      },
      destroy(){cv.remove();glow.remove();for(const s of ctx.chars()){s.style.opacity='';s.style.transform='';s.style.filter=''}}
    };
  }
});
