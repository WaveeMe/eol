// title: Нити ветра | desc: Сотни тончайших светящихся нитей закручиваются вокруг яркого ядра в четыре слоя, по ним бегут искры.
#define PI 3.14159265
#define TAU 6.28318531
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h11(float x){return fract(sin(x*127.1+311.7)*43758.5453);}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;mat2 m=mat2(1.6,-1.2,1.2,1.6);for(int i=0;i<4;i++){s+=a*vn(p);p=m*p+3.7;a*=.5;}return s;}

vec3 tone(vec3 c,float k){
 float L=dot(c,vec3(.2126,.7152,.0722));
 float Lt=1.-exp(-L*k);
 vec3 o=c*(Lt/max(L,1e-4));
 o=mix(vec3(Lt),o,1.25);
 float mx=max(o.r,max(o.g,o.b));
 o/=max(1.,mx);
 o=mix(o,vec3(Lt),smoothstep(.88,1.,Lt)*.35);
 return clamp(o,0.,1.);
}

void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 float px=1./m;
 float r=length(p);
 float a=atan(p.y,p.x);
 float at=a/TAU;
 float wI=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);
 float act=1.-wI;
 float L=uLevel*(1.-.9*wI);
 float pulse=pow(.5+.5*sin(uTime*6.*PI),3.);
 float eyePulse=.5+.5*sin(uTime*(W(.5,1.,1.5,1.2,3.)*TAU*.5));
 // параметры состояния
 float Rm=W(.215,.17,.235,.285,.245)+.05*L+.01*pulse*uState.w;
 float A=W(.15,.5+1.1*uLevel,.9,.7+1.5*uLevel,1.3+1.5*pulse);
 float twistK=W(1.,1.,2.,1.,1.4)*(1.+.5*uLevelSlow);
 float bright=W(.38,.6+.5*uLevel,.9,.75+.8*uLevel,.9+.9*pulse);
 float sdir=W(0.,1.,0.,-1.,-2.5);   // +1 искры внутрь
 float spinK=W(0.,0.,1.,0.,0.);
 float layersOn=W(.55,1.,1.,1.,1.);
 float t=uTime;
 vec3 acc=mix(clamp(uCol+(uCol-uCol2)*.45,0.,1.3),vec3(1.),.1);
 vec3 hotc=acc;
 vec3 col=vec3(0.);
 float ca=.00015*(1.+L*2.+pulse*uState.w*2.)*smoothstep(.15,.26,r);
 // маска плотности
 float ang=fbm(vec2(cos(a),sin(a))*1.7+t*.05+uSeed);
 float Rl=Rm*(.82+.34*ang);
 float mr=smoothstep(.045,.13,r)*(1.-smoothstep(Rl*.55,Rl,r))*(.35+1.3*smoothstep(.2,.8,ang+.3*fbm(p*4.+t*.1)));

 mr=max(mr,0.);
 // дымка
 col+=uCol2*.05*smoothstep(Rm,Rm*.3,r)*(.5+.5*act);
 if(r<.42){
 for(int l=0;l<4;l++){
  float fl=float(l);
  float K=(l==0)?40.:((l==1)?60.:((l==2)?90.:140.));
  float lb=(l==0)?1.:((l==1)?.7:((l==2)?.5:.35));
  float sg=(mod(fl,2.)<.5)?1.:-1.;
  float vis=(l<2)?1.:layersOn;
  // вращение по состоянию (разные направления)
  float om=spinK*(1.+.5*fl)*sg*(.6)+sg*.03*act;
  // деформация (cartesian, без шва)
  vec2 pp=p*(1.+.025*fl*(.5+L));
  vec2 q=pp*(3.5+fl*.7)+vec2(fl*5.3,fl*2.1)+vec2(t*.3,-t*.23)*sg;
  float wp=(fbm(q+vec2(0.,t*.2))-.5);
  float wp2=(fbm(q*1.9+7.1-t*.15)-.5)*.5;
  float swirl=sg*twistK*.05*(1./(r+.1)-2.)*(1.+.25*fl)+ (wp+wp2)*A*.05;
  swirl+=sg*.01*pulse*uState.w*A;
  float turns=at+swirl+om*t*.3;
  vec3 line=vec3(0.),sparkAcc=vec3(0.);
  for(int c=0;c<3;c++){
   float Phi=K*(turns+(float(c)-1.)*ca);
   // два варианта: K и 2K (для распада прядей)
   float P1=Phi,P2=2.*Phi;
   float g1=min(fwidth(P1),fwidth(fract(P1+.5)));
   float g2=min(fwidth(P2),fwidth(fract(P2+.5)));
   g1=max(g1,1e-4);g2=max(g2,1e-4);
   float thick=.5+.25*L;
   // линия центрирована на fract=.5 -> d=|fract-.5|/g, нужен (.5-d) как расстояние до центра
   // расстояние от центра линии (линия на fract=0)
   float cl1=min(fract(P1),1.-fract(P1))/g1;
   float cl2=min(fract(P2),1.-fract(P2))/g2;
   float w1=clamp(thick-cl1+.7,0.,1.)*1.;
   float w2=clamp(thick*.85-cl2+.7,0.,1.);
   float bl=1.+(3.-fl)*.0;
   float gl1=exp(-cl1/3.5)*.16;
   float gl2=exp(-cl2/3.)*.1;
   float outer=smoothstep(.2,.26,r)*step(.5,W(0.,0.,0.,1.,0.)+.0)*1.0;
   float mixB=smoothstep(.19,.25,r)*uState.z*smoothstep(.35,.6,vn(p*14.+fl*3.));
   float lv=mix(w1+gl1,(w2+gl2)*.8,mixB);
   // id нити
   float id=mod(floor(P1+.5),K);
   float hs=h11(id+fl*91.);
   float spark=pow(.5+.5*sin(r*25.*(1.-spinK)+sdir*t*4.+hs*TAU+spinK*(6.*a*sg*1.0-t*4.*sg)),8.);
   float tier=h11(id*3.3+fl*17.);
   float hero=step(.95,tier);
   float mid=step(.85,tier)*(1.-hero);
   float lvl=mix(mix(.1,.6,mid),2.6,hero);
   float lit=(lvl*.55+1.3*spark*(.4+.6*lvl))*(1.+hero*.4);
   lv+=hero*exp(-cl1/(8.+10.*lvl))*.35;
   float hh=h11(id*1.7+fl);
   vec3 tc=hh<.5?mix(uCol2,uCol,hh*2.):mix(uCol,acc,(hh-.5)*1.1);
   tc=mix(tc,hotc,hero*.6);
   vec3 contrib=tc*lv*lit;
   // каждая компонента канала c — только её канал
   sparkAcc[c]=contrib[c];
  }
  col+=sparkAcc*lb*vis;
 }
 }
 col*=mr*bright*.8;
 // глаз и ядро
 float eyeI=W(.35+.2*eyePulse,.6+1.2*L,.9+.4*eyePulse,.9+1.2*L,1.3+1.5*pulse);
 col*=smoothstep(.02,.045,r);
 float ring=exp(-pow((r-.036)/.003,2.));
 float peak=exp(-pow(r/.007,2.));
 col+=acc*ring*eyeI*1.1+vec3(1.,.96,.9)*peak*(.5+.5*eyeI)+acc*exp(-r*22.)*.28*eyeI+uCol*exp(-r*9.)*.08*eyeI;
 // halo
 float hw=W(.09,.09,.11,.15,.13);
 float hI=exp(-max(r-Rm,0.)/hw)*W(.05,.09,.1,.16+.06*L,.2+.15*pulse)*smoothstep(0.,.12,r);
 col+=mix(uCol2,uCol,.4)*hI*.6+uCol2*exp(-r*3.2)*.05*(.4+.6*act);
 // ударное кольцо тревоги
 float rr=fract(t*3.)*.3;
 col+=uCol*exp(-pow((r-rr)/.008,2.))*uState.w*(1.-rr/.3)*.5;
 col=tone(col,1.5);
 col+=(h21(gl_FragCoord.xy+fract(t)*77.)-.5)/255.*2.*step(.002,max(col.r,max(col.g,col.b)));
 col=max(col,0.);
 float al=clamp(max(col.r,max(col.g,col.b))*1.15,0.,1.);
 fragColor=vec4(col,al);
}
