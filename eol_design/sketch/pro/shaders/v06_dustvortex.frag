// title: Пылевой вихрь | desc: Тысячи светящихся пылинок в трёх слоях параллакса закручены вокруг тёмного глаза бури, с боке, анаморфными бликами и ударными кольцами.
#define TAU 6.28318530718
#define PI 3.14159265359
float gT,gK,gW0,gDrift,gDens,gBri,gReye,gR,gPulse,gLv,gSpark;
vec4 gS;
vec3 hash32(vec2 p){vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));p3+=dot(p3,p3.yxz+33.33);return fract((p3.xxy+p3.yzz)*p3.zyx);}
float hash12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
 return mix(mix(hash12(i),hash12(i+vec2(1,0)),f.x),mix(hash12(i+vec2(0,1)),hash12(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
float wrapA(float x){return x-TAU*floor(x/TAU+.5);}

// возвращает (обычный, горячий) вклад слоя в точке p
vec2 layer(vec2 p,int L){
 float Lf=float(L);
 float M=L==0?22.:(L==1?55.:105.);
 float r=length(p),a=atan(p.y,p.x);
 float spd=abs(gDrift),dir=gDrift>=0.?1.:-1.;
 vec2 res=vec2(0);
 float pxr=1.1/min(uRes.x,uRes.y);
 for(int q=0;q<2;q++){
  float cyc=spd*gT/0.35+.5*float(q)+Lf*.17;
  float cid=floor(cyc),f=fract(cyc);
  float wgt=sin(PI*f);wgt*=wgt;
  float rc=r+dir*f*.35;
  float ring=floor(rc*M);
  float rq=max((ring+.5)/M,.02);
  float nc=max(floor(TAU*rq*M*.9),6.);
  float ang=a+gK*log(rq+.02)-gW0/(.15+rq)*gT;
  float cx=ang/TAU*nc;
  float id=floor(cx);
  vec2 fr=vec2(fract(cx)-.5,fract(rc*M)-.5);
  vec2 cs=vec2(TAU*max(r,.03)/nc,1./M);
  vec3 h=hash32(vec2(mod(id,nc)+ring*91.7,ring*3.1+cid*7.3+Lf*17.+uSeed));
  vec3 h2=hash32(vec2(h.x*57.1+id,h.y*33.7+ring)+4.4);
  vec2 d=(fr-(h.xy-.5)*.4)*cs;
  float cm=min(cs.x,cs.y);
  float rr=length(p);
  // плотность / рукава
  float aw=a+gK*log(r+.02)-gW0/(.15+r)*gT;
  float arms=.5+.5*cos(3.*aw);
  float rad=gR;
  float disk=(1.-smoothstep(.12,rad,r))*smoothstep(gReye,gReye+.05,r);
  disk=mix(disk,1.,0.0);
  float dens=gDens*(disk*mix(.3,1.,arms)+.16*arms*smoothstep(.12,.3,r))*(1.-smoothstep(.43,.495,r))*smoothstep(gReye,gReye+.05,r);
  float pres=step(h2.z,dens*(L==0?.5:1.));
  float b=pow(h2.y,3.6)*3.6+.06;
  float flick=.6+.4*sin(gT*(1.+3.*h.x)+TAU*h.y);
  float hot=step(.94,h2.y);
  float v,vh=0.;
  if(L==0){ // боке: диск с кольцевым профилем
   float rd=cm*mix(.14,.27,h2.x);
   float dd=length(d);
   float disc=smoothstep(rd,rd*.8,dd);
   float ringp=smoothstep(rd*.55,rd,dd)*smoothstep(rd,rd*.85,dd);
   v=(disc*.3+ringp*.9)*(b+.5)*.5*flick*1.7;
  }else{
   float rd=max(cm*mix(.05,.16,pow(h2.x,3.)),pxr*.75);
   float g=exp(-dot(d,d)/(rd*rd));
   v=g*b*flick*(L==2?.8:1.);
   if(hot>0.){
    vh=g*1.1*flick*(1.+gSpark);
    vec2 e=d/(rd*1.0);
    vh+=.3*(exp(-abs(d.x)/(rd*.25))*exp(-abs(d.y)/(rd*6.))+exp(-abs(d.y)/(rd*.25))*exp(-abs(d.x)/(rd*6.)))*exp(-dot(d,d)/(cm*cm*.18));
   }
  }
  // комета (thinking) и ударные кольца
  float phi=a+gK*log(rq+.02);
  float tt=wrapA(phi-gT*2.2);
  float comet=tt<0.?exp(tt*3.2):exp(-tt*28.);
  float cm2=1.+gS.y*4.*comet;
  float ph=fract(gT*(gS.w>.5?2.5:1.4));
  float ringR=.1+.3*ph;
  float wave=exp(-pow((rr-ringR)/.03,2.))*(1.-ph);
  float wm=1.+(gS.z*(.4+1.6*gLv)+gS.w*1.5)*2.5*wave;
  v*=pres*cm2*wm;vh*=pres*cm2*wm;
  res+=wgt*vec2(v,vh);
 }
 return res;
}

void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p0=(gl_FragCoord.xy-.5*uRes)/m;
 vec4 s=uState;gS=s;
 float act=clamp(s.x+s.y+s.z+s.w,0.,1.);
 float idle=1.-act;
 gT=uTime;gLv=uLevel;
 float pulseT=fract(uTime*2.5);
 float pulse=exp(-pulseT*6.);
 gPulse=pulse;
 float breath=1.+.015*sin(uTime*.8)*idle;
 vec2 p=p0/breath;
 float r=length(p),a=atan(p.y,p.x);
 gK=mix(3.,3.+2.5*uLevelSlow,s.x);gK=mix(gK,6.,s.y);
 gW0=.35;
 gW0=mix(gW0,.08,idle);gW0=mix(gW0,.9,s.y);gW0*=1.-.7*s.w;
 gDrift=.06*s.x-.09*s.z;
 gDens=mix(1.,.45,idle)*(1.+.8*s.z+.3*s.w);
 float bri=mix(1.,.5,idle);
 gSpark=s.x*uLevel*3.;
 gReye=mix(.07,.06,idle);gReye+=.015*uLevel*s.x+.02*uLevel*s.z;
 gR=.44*(1.-.10*uLevelSlow*s.x+.18*uLevel*s.z+.06*pulse*s.w);
 float pwr=1.+gS.w*pulse*0.;
 // хроматическая аберрация
 float ca=.0022*(.5+uLevel)*(1.+3.*s.w*pulse);
 vec3 nrm=vec3(0),hotb=vec3(0);
 for(int c=0;c<3;c++){
  float sc=1.+ca*float(c-1)*2.*.5;
  vec2 q=p*sc;
  vec2 tot=vec2(0);
  for(int L=0;L<3;L++){
   vec2 lv=layer(q,L);
   // джиттер при alarm не нужен на уровне сетки; слой 2 тусклее
   tot+=lv;
  }
  nrm[c]=tot.x;hotb[c]=tot.y;
 }

 vec3 cT=pow(mix(uCol2,uCol,smoothstep(.03,.24,r)),vec3(1.15));
 vec3 cHot=mix(uCol,vec3(1.),.15);
 vec3 col=(nrm*cT*1.7+hotb*cHot*1.2)*bri;
 col+=nrm*uCol*vec3(.8,.9,1.1)*.05*bri;
 float aw=a+gK*log(r+.02)-gW0/(.15+r)*gT;
 float arms=.5+.5*cos(3.*aw);
 float disk=(1.-smoothstep(.12,gR,r))*smoothstep(gReye,gReye+.05,r);
 float haze=fbm(vec2(cos(aw),sin(aw))*1.5+r*4.+gT*.05);
 float hz=haze*disk*pow(arms,2.)*.16*(1.+.5*s.z)*bri;
 col+=pow(cT,vec3(1.2))*hz;
 float tt=wrapA(a+gK*log(r+.02)-gT*2.2);
 col+=mix(uCol2,vec3(1.),.15)*(tt<0.?exp(tt*3.2):exp(-tt*28.))*disk*s.y*.4*smoothstep(.1,.2,r);
 // ядро: слушаю = яркое ядро; говорю = тёмный глаз + горячие кольца
 float core=.7+1.6*uLevel*s.x;
 core=mix(core,1.,1.-s.x);
 core*=mix(1.,.5,idle);
 core*=1.+s.z*.6*uLevel;
 core+=s.w*pulse*2.5;
 core*=1.+s.y*.4*sin(uTime*7.5);
 float blobW=clamp(s.x+.35*idle+.4*s.y+.3*s.w,0.,1.);
 float rEye=gReye+.012;
 vec3 hotc=mix(mix(uCol2,uCol,.5),vec3(1.,.88,.62),.35);
 vec3 cc=uCol2*exp(-r*r/.006)*.38*core*blobW;
 cc+=mix(uCol2,vec3(1.),.45)*exp(-r*r/.0005)*.9*core*blobW;
 float ringE=exp(-pow((r-rEye)/.0055,2.));
 float ringO=exp(-pow((r-rEye-.05)/.0035,2.));
 float ringW=(1.-blobW)*.9+.1*blobW;
 cc+=hotc*ringE*(1.1+.6*uLevel)*core*ringW*smoothstep(0.,.02,r);
 cc+=mix(uCol2,uCol,.5)*ringO*.5*core*ringW;
 cc+=mix(uCol2,vec3(1.,.9,.8),.5)*exp(-r*r/.00004)*1.2*core*ringW;
 cc+=uCol2*.06*exp(-pow((r-rEye+.02)/.03,2.))*ringW*core;
 col+=cc;
 col+=uCol*exp(-max(r-gR,0.)*14.)*.02*smoothstep(gR-.2,gR,r)*bri;
 // ударные кольца: асимметричный профиль, градиент цвета
 for(int i=0;i<2;i++){
  float phw=fract(uTime*(s.w>.5?2.5:1.0)+float(i)*.5);
  float d=r-(.11+.33*phw);
  float prof=d>0.?exp(-d/.003):exp(d/.014);
  col+=mix(uCol2,uCol,phw)*prof*(1.-phw)*(1.-phw)*(s.z*(.35+.7*uLevel)+s.w*.9*pulse)*smoothstep(.1,.2,r)*1.0;
 }
 col*=1.-smoothstep(.45,.5,r);
 // тонмап по яркости с сохранением хромы
 float Lm=dot(col,vec3(.2126,.7152,.0722));
 col=mix(col,vec3(Lm),smoothstep(1.4,3.5,Lm)*.3);
 float Lo=1.-exp(-Lm*1.5);
 col*=Lo/max(Lm,1e-4);
 col/=max(1.,max(col.r,max(col.g,col.b)));
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,1.15);
 col=max(col,0.);
 float g=(hash12(gl_FragCoord.xy+fract(uTime)*91.)-.5)*.02;
 col+=g*clamp(max(col.r,max(col.g,col.b))*5.,0.,1.);
 col=max(col,0.);
 float al=clamp(max(col.r,max(col.g,col.b)),0.,1.);
 fragColor=vec4(col,al);
}
