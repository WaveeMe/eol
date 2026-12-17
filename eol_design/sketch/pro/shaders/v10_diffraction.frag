// title: Дифракционная печать | desc: Гильош из сотен тончайших линий с муаром, спиралью и радужной дифракцией, анаморфный блик и лучи как у телескопа.
#define TAU 6.28318530718
float h12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float wrapA(float x){return x-TAU*floor(x/TAU+.5);}
vec3 spec(float h){return mix(vec3(1.),.5+.5*cos(TAU*(h+vec3(0.,.33,.67))),.55);}
float gT,gPx,gA,gPhase,gSgn,gWaveSp,gDim,gThink,gBright,gPulse,gLv,gRot,gN,gR,gWk,gRad,gWidth,gDens;
vec4 gS;
const float R0=.05;
float cov(float dpx,float wpx){return clamp(wpx*.5-dpx+.5,0.,1.);}
// три семейства линий -> (A,B,S)
vec3 fam(vec2 p){
 float r=length(p),th=atan(p.y,p.x);
 float Rr=gR;
 float rn=clamp((r-R0)/(Rr-R0),0.,1.);
 float lnum=16.;
 float dl=(Rr-R0)/lnum;
 // A: концентрические, с волнами
 float nA=3.,nB=5.,nC=8.;
 float mod1=gA*.3*(sin(nA*th+2.*r*10.-gT*.9)+sin(nB*th+2.*r*10.+gT*1.3)*.8+sin(nC*th+2.*r*10.-gT*1.7)*.6);
 float rm=r+mod1;
 float rnm=clamp((rm-R0)/(Rr-R0),0.,1.);
 float uA=lnum*pow(rnm,mix(1.,.85,gS.x));
 float fA=fract(uA)-.5;
 vec2 gu=vec2(dFdx(uA),dFdy(uA));
 float gl=max(length(gu),1e-3);
 float lA=cov(abs(fA)/gl,gWidth);
 float idA=floor(uA);
 lA*=.75+.25*h12(vec2(idA,1.3));
 // B: гильош, эксцентричные кольца с модуляцией
 float dB=dl*1.04;
 float k0=floor((r-R0)/dB);
 float best=1e3;
 float nn=7.+2.*sin(gT*.5)*gThink;
 float nf=floor(nn),nfr=nn-nf;
 for(int i=-1;i<=1;i++){
  float k=clamp(k0+float(i),0.,lnum-1.);
  vec2 ck=.012*vec2(cos(k*.35+gT*gRot),sin(k*.35+gT*gRot));
  vec2 q=p-ck;
  float rk=length(q),tk=atan(q.y,q.x);
  float modk=gA*.6*mix(sin(nf*tk+k*.37),sin((nf+1.)*tk+k*.37),nfr);
  float dd=abs(rk+modk-(R0+(k+.5)*dB));
  best=min(best,dd);
 }
 float lB=cov(best/gPx,gWidth);
 // S: спираль Архимеда, 3 захода
 float Ds=dl*3.;
 float uS=r/Ds-3.*(th+gT*gRad)/TAU;
 float gS_=sqrt(1./(Ds*Ds)+pow(3./(TAU*max(r,.02)),2.))*gPx;
 float lS=cov(abs(fract(uS)-.5)/max(gS_,1e-3),gWidth*.9);
 return vec3(lA,lB,lS);
}
void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 vec4 s=uState;gS=s;
 float act=clamp(s.x+s.y+s.z+s.w,0.,1.),idle=1.-act;
 gT=uTime;gLv=uLevel;gPx=1./m;
 float pulse=exp(-fract(uTime*2.5)*6.);
 gThink=s.y;
 gA=(.002+.008*uLevelSlow*(1.-idle))*(1.+.4*uLevel+.5*gS.z);
 gA=mix(gA,.002,idle);
 gA=mix(gA,.008*pulse+.0015,s.w);
 gRot=mix(.5,.35,idle)+.0;
 gRad=.2*(1.+3.*s.y)*mix(1.,.3,idle);
 gR=.36*(1.+.06*uLevel*s.z);
 gWidth=2.2;
 float r=length(p),th=atan(p.y,p.x);
 // CA
 float ca=.0006*(.5+uLevel)*(1.+2.*s.w*pulse)*smoothstep(.1,.36,r);
 vec2 rd=p/max(r,1e-4);
 vec3 fA,fB,fS;
 vec3 lA,lB,lS;
 for(int c=0;c<3;c++){
  vec3 f=fam(p-rd*ca*float(c-1));
  lA[c]=f.x;lB[c]=f.y;lS[c]=f.z;
 }
 // яркость и волны
 float sp=mix(.1,1.,act);
 float dirv=s.x*1.-s.z*1.;
 if(act<.01)dirv=1.;
 float ph=gT*sp*(.8*s.x+1.1*s.z+.5*s.y+.5*s.w+.3*idle)*dirv;
 float wave=pow(.5+.5*cos(TAU*(r*5.-ph*.6)),3.);
 float tt=wrapA(gT*1.8-th);
 float sector=tt>0.?exp(-tt*6.):exp(tt*45.);
 float rn=clamp((r-R0)/(gR-R0),0.,1.);
 float fade=smoothstep(gR+.004,gR-.02,r)*smoothstep(R0,R0+.03,r);
 float listenK=mix(1.,mix(1.5,.4,smoothstep(.1,.36,r)),s.x);
 float speakK=mix(1.,mix(.55,1.45,rn),s.z);
 float bright=mix(1.,.35,idle);
 bright=mix(bright,.15+3.*pulse,s.w);
 float lvlB=1.+.5*uLevel*(1.-idle);
 float wI=.06+1.5*wave*(.4+.6*lvlB);
 vec3 lineC=mix(uCol,uCol2,smoothstep(.2,.95,rn)*.8);
 vec3 colA=lineC;
 vec3 colB=mix(uCol2,uCol,.3);
 vec3 col=vec3(0);
 col+=lA*colA*wI*(1.+2.2*sector*s.y);
 col+=lB*colB*(.1+.9*wave)*.8*(1.+2.*sector*s.y);
 col+=lS*mix(uCol,uCol2,.5)*.5*(.1+.9*wave)*(1.+2.*sector*s.y);
 vec3 inter=lA*lB;
 col+=inter*mix(uCol2,vec3(1.,.9,.75),.35)*.8*(.3+wave);
 col+=lineC*.07*(.2+wave)*(.5+.5*rn);
 col*=fade*bright*listenK*speakK;
 // яркий тонкий внешний обод
 float rimL=exp(-pow((r-gR)/.0028,2.))*(.35+.5*act+.6*uLevel*s.z)*bright;
 col+=mix(uCol,uCol2,.6)*rimL;
 col+=uCol2*exp(-max(r-gR,0.)*40.)*.05*bright*smoothstep(gR-.05,gR,r);
 // ударное кольцо (speaking)
 float shockP=fract(uTime*1.1);
 float shR=.1+.36*shockP;
 float sh=exp(-pow((r-shR)/(.0035+.003*shockP),2.))*(1.-shockP)*(1.-shockP);
 col+=mix(uCol,vec3(1.),.35)*sh*s.z*(.3+1.5*uLevel);
 // alarm: волна
 float ap=1.-pulse;
 col+=uCol*exp(-pow((r-(.06+.36*ap))/.004,2.))*pulse*s.w*1.5;

 // ядро: тёмный глаз + яркое кольцо + маленькая звезда
 float coreK=mix(1.+.1*sin(uTime*.9),1.,act)*mix(.5,1.,act)*(1.+1.0*uLevel*(s.x+s.z)+s.w*pulse*3.);
 col*=smoothstep(.034,.062,r)*.9+.1;
 float eyeR=.05;
 col+=mix(uCol2,vec3(1.,.88,.7),.3)*exp(-pow((r-eyeR)/.0035,2.))*coreK*.9;
 col+=uCol*exp(-pow((r-eyeR)/.02,2.))*.08*coreK;
 col+=mix(uCol2,vec3(1.,.92,.8),.6)*exp(-r*r/.00003)*coreK*1.1;
 float rayK=mix(.25,1.,act)*(.4+uLevel*(1.1*s.x+1.0*s.z)+.3*(s.y+s.w)+.3*s.w*pulse);
 float lenK=1.+1.0*uLevel*s.z+s.w*pulse*.8;
 float rot=.03*uTime+.4*s.y*uTime;
 float rays=0.;
 for(int i=0;i<2;i++){
  float ang=rot+float(i)*TAU/4.;
  vec2 dr=vec2(cos(ang),sin(ang));
  float along=abs(dot(p,dr)),perp=abs(dot(p,vec2(-dr.y,dr.x)));
  float L=.11*lenK;
  float wd=max(.0008+.0015*along,1.1*gPx);
  rays+=exp(-perp/wd)*exp(-along/L)*smoothstep(0.,.012,along)*smoothstep(.04,.07,along)*.3;
 }
 col+=mix(vec3(1.),uCol2,.4)*rays*.35*rayK;
 // единственный горизонтальный анаморфный флэр
 float fl=exp(-abs(p.y)*260.)*exp(-abs(p.x)*(5.5-2.*s.z*uLevel));
 col+=uCol2*fl*(.25+uLevel*(.7+1.4*s.z))*mix(.4,1.,act)*smoothstep(.05,.12,abs(p.x)+.02);
 col*=1.-smoothstep(.43,.49,r);

 float Lm=dot(col,vec3(.2126,.7152,.0722));
 col=mix(col,vec3(Lm),smoothstep(1.4,3.5,Lm)*.3);
 col*=(1.-exp(-Lm*1.5))/max(Lm,1e-4);
 col/=max(1.,max(col.r,max(col.g,col.b)));
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,1.2);

 float gr=(h12(gl_FragCoord.xy+fract(uTime)*53.)-.5)*.015;
 col+=gr*clamp(max(col.r,max(col.g,col.b))*6.,0.,1.);
 col=max(col,0.);
 float al=clamp(max(col.r,max(col.g,col.b)),0.,1.);
 fragColor=vec4(col,al);
}
