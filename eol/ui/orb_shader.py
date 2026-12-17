"""Шейдер «Стеклянный шторм» (вариант 1) для оверлея. Сгенерировано из sketch/pro/shaders/v01_glass_storm.frag."""

VERT = r"""#version 330 core
void main(){vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));gl_Position=vec4(p*2.-1.,0.,1.);}
"""

FRAG = r"""#version 330 core
uniform vec2 uRes;
uniform float uTime;
uniform float uLevel;
uniform float uLevelSlow;
uniform vec4 uState;
uniform vec3 uCol;
uniform vec3 uCol2;
uniform float uSeed;
out vec4 fragColor;
// title: Стеклянный шторм | desc: Толстая хрустальная сфера с насыщенной плазмой внутри: янтарно-коралловый шторм с чёрными пустотами, свечение изнутри, двойной fresnel, мягкие блики окна и чистые лучи наружу при речи; при прослушивании потоки идут внутрь.
#define PI 3.14159265
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;mat2 m=mat2(1.6,-1.2,1.2,1.6);for(int i=0;i<5;i++){s+=a*vn(p);p=m*p+7.3;a*=.5;}return s;}
vec2 rot(vec2 p,float a){float c=cos(a),s=sin(a);return vec2(c*p.x-s*p.y,s*p.x+c*p.y);}
// тонмап по яркости с сохранением хромы
vec3 tone(vec3 c,float k){
 float L=dot(c,vec3(.2126,.7152,.0722));
 float Lt=1.-exp(-L*k);
 vec3 o=c*(Lt/max(L,1e-4));
 o=mix(vec3(Lt),o,1.22);
 float mx=max(o.r,max(o.g,o.b));
 o/=max(1.,mx);
 o=mix(o,vec3(Lt),smoothstep(.88,1.,Lt)*.35);
 return clamp(o,0.,1.);
}

// плазма: x=значение, y=жилы
vec2 plasma(vec2 uv,float t,float warp,float swirl,float dirS){
 uv=rot(uv,swirl*(1.-min(length(uv),1.)));
 vec2 q=vec2(fbm(uv*1.5+t*.15),fbm(uv*1.5+5.2-t*.12));
 vec2 q2=vec2(fbm(uv*2.3+warp*q+vec2(1.7,9.2)+t*.08),fbm(uv*2.3+warp*q+vec2(8.3,2.8)-t*.1));
 float f=fbm(uv*1.7+warp*q2+vec2(t*.1));
 // зацикленный радиальный поток: наружу (dirS>0) / внутрь (dirS<0)
 float fl=0.;
 for(int k=0;k<2;k++){
  float ph=fract(uTime*.16*abs(dirS)+float(k)*.5);
  float sc=dirS>0.?mix(1.7,1.,ph):mix(1.,1.7,ph);
  fl+=fbm(uv*sc*2.1+warp*.6*q2+float(k)*3.1)*sin(ph*PI);
 }
 f=mix(f,fl*.9+.06,.4*min(abs(dirS),1.));
 float v=1.-abs(2.*fbm(uv*2.8+warp*.9*q2-t*.07)-1.);
 return vec2(f,pow(v,6.));
}

vec3 palette(float f,vec3 voidc,vec3 acc){
 vec3 c=mix(voidc,uCol2*.62,smoothstep(.05,.45,f));
 c=mix(c,uCol,smoothstep(.45,.8,f));
 c=mix(c,acc*1.1,smoothstep(.82,1.,f)*.8);
 return c;
}

void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 float px=1./m;
 float r=length(p);
 float wI=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);
 float act=1.-wI;
 float L=uLevel*(1.-wI*.9);
 float pulse=pow(.5+.5*sin(uTime*6.*PI),3.);
 float dirS=uState.z-uState.x;
 float R=W(.20,.22,.22,.22,.22)+.012*sin(uTime*1.2)*wI+.095*L*(1.-wI)+.035*pulse*uState.w;
 float d=r-R;
 float s=smoothstep(px*1.2,-px*1.2,d);
 float spd=W(.15,.85,1.25,1.0,2.6);
 float t=uTime*spd;
 float swirl=W(.5,1.3+1.4*uLevelSlow,2.6,1.3+1.3*uLevelSlow,2.);
 float warp=W(1.6,2.3+1.4*uLevel,2.7,2.3+1.4*uLevel,3.2+pulse);
 float bright=W(.45,.72+.68*uLevel,.72+.75*uLevel,.75+.65*uLevel,.9+1.1*pulse);
 float desat=wI*.45;
 vec3 acc=clamp(uCol+(uCol-uCol2)*.4,0.,1.3);
 acc=mix(acc,vec3(1.),.12);
 vec3 voidc=mix(uCol2,vec3(.35,0.,.6),.5)*.1;
 vec3 inside=vec3(0.);
 if(r<R*1.05){
  vec2 pr=p/R;
  float rr=min(length(pr),1.);
  float z=sqrt(max(1.-rr*rr,0.));
  vec3 n=normalize(vec3(pr,z));
  float Fr=pow(1.-z,2.2);
  vec2 uv0=pr+n.xy*(1.-z)*.4;
  float wv=sin(rr*9.+uTime*3.*(uState.x-uState.z));
  uv0*=1.+.12*(uState.x+uState.z)*wv*(.4+.6*uLevel);
  if(uState.w>.01) uv0+=uState.w*.04*vec2(sin(uTime*37.+uv0.y*9.),cos(uTime*41.+uv0.x*9.));
  vec2 pl=plasma(uv0,t,warp,swirl,dirS);
  float f=smoothstep(.3,.85,pl.x);
  f=pow(f,1.9);
  vec3 col=palette(f,voidc,acc);
  col+=mix(uCol2,acc,.6)*pl.y*(.1+.8*smoothstep(.3,.75,f))*.9;
  // хромаб только на кромке
  float edgeM=smoothstep(.72,1.,rr);
  if(edgeM>.01){
   float ca=(.012+.02*uLevel*act+.02*pulse*uState.w)*edgeM;
   vec3 cr=palette(pow(smoothstep(.3,.85,plasma(uv0*(1.+ca),t,warp,swirl,dirS).x),1.9),voidc,acc);
   vec3 cb=palette(pow(smoothstep(.3,.85,plasma(uv0*(1.-ca),t,warp,swirl,dirS).x),1.9),voidc,acc);
   col=vec3(mix(col.r,cr.r,edgeM),col.g,mix(col.b,cb.b,edgeM));
  }
  // задний слой плазмы (глубина)
  vec2 pl2=plasma(uv0*.6+vec2(3.1,1.4)-n.xy*.25,t*.7,warp*.8,-swirl*.5,0.);
  col+=uCol2*pow(pl2.x,3.)*.35*(1.-Fr);
  col*=1.+uState.w*.5*(vn(uv0*6.+uTime*30.)-.5);
  // эмиссия из центра
  float core=exp(-rr*rr*3.)*(.35+.9*uLevel*(uState.x+.6*uState.z)+.25*uState.y*(.5+.5*sin(uTime*7.5)));
  col+=acc*core*.55;
  col+=vec3(1.,.97,.9)*exp(-rr*rr*380.)*(.5+.5*L);
  // thinking: молния-спираль
  float a=atan(p.y,p.x);
  float sector=exp((cos(a-uTime*2.5+rr*5.)-1.)*7.)*smoothstep(1.,.2,rr)*smoothstep(0.,.25,rr);
  col+=acc*sector*uState.y*(.9+.4*sin(uTime*7.5))*(.3+pl.y*1.5);
  col*=bright;
  col*=1.-.7*rr*rr;
  // внутренняя каустика
  vec2 cu=uv0-vec2(0.,-.55)*(1.-z);
  float cs=pow(smoothstep(.55,1.,1.-length(cu*vec2(.9,1.3)-vec2(0.,-.62))),4.)*.4;
  col+=acc*cs*(.3+.5*bright);
  // толстый fresnel цветом uCol2 -> uCol к краю
  float rim=Fr*(.7+.9*uLevel*act+.4*pulse*uState.w)*(.55+.45*smoothstep(-.8,.8,pr.y));
  rim*=mix(1.,1.6,uState.w);
  col+=mix(uCol2,uCol,smoothstep(.4,1.,Fr))*rim*(.6+.8*bright)*1.1;
  // отражённый внутренний ободок (смещён на 3.5% внутрь)
  float ir=exp(-pow((rr-.935)/.018,2.))*(.4+.6*smoothstep(.6,-.8,pr.y+pr.x*.4));
  col+=uCol2*ir*.5*(.4+bright);
  // тонкая яркая кромка
  float edge=exp(-pow((r-R+px)/(px*1.8),2.));
  col+=mix(uCol,acc,.5)*edge*(.5+.5*smoothstep(-.9,.9,pr.y))*(wI*.4+.8);
  // мягкие крупные блики окна
  vec2 w1=rot(pr-vec2(-.34,.46)-.01*uLevel,.436)/vec2(.34,.15);
  float spec1=smoothstep(1.,.0,length(w1));
  spec1*=spec1;
  vec2 w2=rot(pr-vec2(.4,-.5),-.6)/vec2(.22,.07);
  float spec2=smoothstep(1.,.0,length(w2));
  col+=mix(vec3(1.),uCol,.55)*(spec1*.42+spec2*.16)*(1.-.4*rr*rr);
  col=mix(col,vec3(dot(col,vec3(.3,.59,.11))),desat);
  inside=tone(col,1.35);
 }
 inside*=s;
 // halo: узкое + широкое, цвет uCol2/uCol
 float dd=max(d,0.);
 float hn=exp(-dd/(R*(.32+.18*uLevel*act)))*W(.22,.35+.55*uLevel,.32+.65*uLevel,.42+.55*uLevel,.7+.6*pulse);
 float hw=exp(-dd/(R*W(.9,.9+.35*uLevel,1.0+.45*uLevel,1.3+.3*uLevel,1.3)))*W(.04,.08+.16*uLevel,.08+.18*uLevel,.10+.12*uLevel,.14);
 vec3 halo=(mix(uCol2,uCol,.35)*hn*.6+uCol2*hw)*(1.-s)*(1.+uState.w*.5);
 // лучи при речи: гладкий шум по углу, градиент uCol -> uCol2 по длине
 vec2 dir=normalize(p+1e-6);
 float rays=smoothstep(.3,.8,vn(dir*2.6+vec2(uTime*.5,uTime*.3))*.65+vn(dir*5.+vec2(-uTime*.7,3.))*.35);
 rays*=rays;
 float rl=.02+.11*uLevel;
 float rayI=rays*exp(-dd/rl)*smoothstep(0.,.01,dd)*uState.z*(.3+.8*uLevel);
 float gl=clamp(dd/(rl*2.),0.,1.);
 halo+=mix(uCol*1.1,uCol2,gl)*rayI*.85;
 // listening: сходящиеся кольца внутрь
 float ring=pow(.5+.5*sin((dd*26.+uTime*4.0)*PI*.7),3.5)*exp(-dd/.11)*smoothstep(0.,.006,dd)*uState.x*(.35+.85*uLevel);
 halo+=mix(uCol,uCol2,.35)*ring*.85;
 // thinking: расходящиеся пульсирующие кольца
 float tring=pow(.5+.5*sin((dd*20.-uTime*3.6)*PI*.7),3.5)*exp(-dd/.12)*smoothstep(0.,.006,dd)*uState.y*(.3+.8*uLevel);
 halo+=mix(uCol,uCol2,.5)*tring*.80;
 // атмосферная глубина фона (плавно гаснет к краю виджета, без квадратной границы)
 vec3 atm=uCol2*.05*exp(-r*3.)*(.4+.6*act);
 float boxFade=smoothstep(.495,.37,r);
 vec3 o=(inside+tone(halo+atm,1.1))*boxFade;
 o+=(h21(gl_FragCoord.xy+fract(uTime)*91.)-.5)/255.*step(.001,max(o.r,max(o.g,o.b)))*boxFade;
 float al=clamp(max(s,max(o.r,max(o.g,o.b)))*boxFade,0.,1.);
 fragColor=vec4(clamp(o*al,0.,1.),al);
}
"""
