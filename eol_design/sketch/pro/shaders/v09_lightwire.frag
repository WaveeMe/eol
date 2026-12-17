// title: Световая проволока | desc: Сфера из тончайших неоновых нитей, закрученных веретеном, с бегущими бусинами света, глубиной резкости и RGB-каймой.
#define TAU 6.28318530718
#define PI 3.14159265359
float h12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
mat3 gM2;
float gT,gTw,gLv,gLvS,gPx,gThin,gDir,gSpeedMul,gScan,gPulse,gIdle,gBead;
vec4 gS;
mat3 gM;
float tw_g[3];
float om_g[3];
mat3 rotX(float a){float c=cos(a),s=sin(a);return mat3(1,0,0,0,c,s,0,-s,c);}
mat3 rotY(float a){float c=cos(a),s=sin(a);return mat3(c,0,-s,0,1,0,s,0,c);}
// u-координата нити g в точке P3 (локальные координаты сферы радиуса R)
float ufn(vec3 P3,float R,int g,out float phi,out float lam){
 vec3 L=transpose(gM)*P3;
 phi=asin(clamp(L.y/R,-1.,1.));
 lam=atan(L.z,L.x);
 float f=float(g);
 float u=(lam-tw_g[g]*phi-om_g[g]*cos(phi)*gT)*12./TAU+f/3.;
 u+=gLv*.25*sin(6.*phi+f*2.+gT*10.);
 return u;
}
float wrap12(float x){return x-12.*floor(x/12.+.5);}
vec3 wire(vec2 p,float R,float widthK,float outerMode,float innerMode){
 float r=length(p);
 vec3 res=vec3(0);
 if(r>=R)return res;
 float z=sqrt(R*R-r*r);
 vec2 e=vec2(gPx,0.);
 for(int hm=0;hm<2;hm++){
  float sgn=hm==0?1.:-1.;
  float zr=z*sgn;
  vec3 P3=vec3(p,zr);
  vec3 P3x=vec3(p+e.xy,sgn*sqrt(max(R*R-dot(p+e.xy,p+e.xy),0.)));
  vec3 P3y=vec3(p+e.yx,sgn*sqrt(max(R*R-dot(p+e.yx,p+e.yx),0.)));
  float depth=zr/R;
  vec3 mx=vec3(0),sm=vec3(0);
  for(int g=0;g<3;g++){
   float phi,lam,a1,b1,a2,b2;
   float u=ufn(P3,R,g,phi,lam);
   float ux=ufn(P3x,R,g,a1,b1);
   float uy=ufn(P3y,R,g,a2,b2);
   float gl=length(vec2(wrap12(ux-u),wrap12(uy-u)));
   gl=max(gl,1e-3);
   float id=floor(u);
   float fu=fract(u)-.5;
   float dpx=abs(fu)/gl;
   float d=dpx*gPx;
   float hid=h12(vec2(mod(id,12.)+float(g)*13.+innerMode*29.,3.7));
   float hero=step(.78,h12(vec2(mod(id,12.)+float(g)*13.,9.1)+innerMode*5.));
   float back=depth<0.?1.:0.;
   float w=.0014*widthK*(1.+.8*gLv)*mix(.7,1.5,hero)*mix(1.,.72,back)*mix(.85,1.15,smoothstep(.2,1.,depth));
   if(outerMode>.5)w*=.7;
   w=max(w,.75*gPx);
   float soft=mix(1.,1.7,smoothstep(.7,1.,depth));
   float core=exp(-d*d/(w*w*soft));
   float glow=exp(-d/.008)*.10;
   float tt=phi/PI+.5;
   float pos0=abs(phi)/(PI*.5);
   float base=.55+.45*cos(TAU*(tt*3.-.5*gT*gSpeedMul)+hid*6.);
   float c=fract(hid+gDir*gT*gBead);
   float bead=exp(-pow((pos0-c)/.07,2.))*sin(PI*c);
   float bead2=exp(-pow((pos0-fract(hid*3.1+gDir*gT*gBead*.7+.4))/.07,2.))*.6;
   float scan=gScan*exp(-pow(phi-sin(gT*1.3)*1.2,2.)*18.)*2.;
   float br=base*.65*mix(.38,1.15,hero)+bead*mix(1.2,3.8,hero)+bead2*1.2+scan;
   br*=1.+gPulse;
   // структура яркости: слушаю — ярче к полюсу (центру), говорю — ярче к ободу
   br*=mix(1.,mix(.55,1.7,pos0*pos0),gS.x)*mix(1.,mix(1.6,.55,pos0),gS.z);
   float pf=smoothstep(1.5,1.12,abs(phi));
   vec3 colN=mix(uCol,uCol2,pow(abs(sin(phi)),3.)*.6);
   if(innerMode>.5)colN=mix(uCol2,uCol,.2);
   float dimBack=mix(1.,.4,back);
   colN=mix(colN,colN*vec3(.8,.95,1.1),back*.5);
   vec3 hotc=mix(colN,vec3(1.,.9,.7),.5);
   float groupW=g==2?mix(1.,.25,gIdle):(g==1?mix(1.,.6,gIdle):1.);
   vec3 c0=colN*(core*.9+glow*.8)*br+hotc*core*bead*1.6;
   c0*=smoothstep(0.,.22,abs(depth))*dimBack*groupW*(outerMode>.5?.5:1.)*pf*(innerMode>.5?.75:1.);
   mx=max(mx,c0);sm+=c0;
  }
  res+=mx+(sm-mx)*1.5;
 }
 return res;
}
void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 vec4 s=uState;gS=s;
 float act=clamp(s.x+s.y+s.z+s.w,0.,1.);
 gIdle=1.-act;
 gT=uTime;gLv=uLevel;gLvS=uLevelSlow;gPx=1./m;
 float pulse=exp(-fract(uTime*2.5)*5.);
 gPulse=s.w*(4.*pulse-.8);
 gScan=s.y;

 gDir=mix(1.,-1.,s.z);gDir=mix(gDir,1.,s.x);
 gBead=mix(.10,.2,act)+.22*s.z-.04*s.x;
 gSpeedMul=mix(.3,1.,act)*(1.+.8*s.z-.4*s.x);
 float spin=uTime*.12*mix(.3,1.,act)*(1.+.7*s.z-.5*s.x)+s.w*pulse*.3+s.w*floor(uTime*2.5)*.3;
 float tilt=mix(.35,.62,s.z)+s.x*(1.12-.35);
 spin+=s.y*uTime*.8;tilt+=s.y*(sin(uTime*.5)*.5);
 gM=rotX(tilt)*rotY(spin);
 mat3 gMo=gM;
 mat3 gM2l=rotX(tilt*.8+.5)*rotY(-spin*1.8+1.);
 float twist=1.6+1.2*uLevelSlow*s.x+s.w*(pulse>.3?.5:-.5);
 float om=.25*mix(.3,1.,act)*(1.-.5*s.w);
 for(int k=0;k<3;k++){tw_g[k]=twist;om_g[k]=om;}
 tw_g[1]=mix(twist,-twist*.8,s.y);tw_g[2]=mix(twist,twist*1.7,s.y);
 om_g[1]=mix(om,-om*3.,s.y);om_g[2]=mix(om,om*2.,s.y);
 float R=.31*(1.+.012*sin(uTime*.8)*gIdle);
 R*=1.-.10*uLevelSlow*s.x;
 R*=1.+.06*uLevel*s.z;
 R*=1.+.04*pulse*s.w;
 float ca0=.0012*(.5+uLevel)*(1.+2.*s.w*pulse);
 vec2 rd=normalize(p+1e-5);
 float rl=length(p);
 float ca=ca0*smoothstep(.5*R,R*1.05,rl);
 vec3 col=vec3(0);
 float gb=mix(1.,.4,gIdle)*(.6+1.4*uLevelSlow);
 gb=mix(gb,1.2,.35*s.y);
 gb=mix(gb,.35+4.*pulse,s.w);
 float twI[3];float omI[3];
 for(int k=0;k<3;k++){twI[k]=-tw_g[k]*.9;omI[k]=-om_g[k]*1.5;}
 for(int c=0;c<3;c++){
  vec2 q=p-rd*ca*float(c-1);
  vec3 w=wire(q,R,1.+2.*s.w*pulse,0.,0.);
  if(s.z>.01){w+=wire(q,R*1.17,1.,1.,0.)*s.z*(.3+.6*uLevel);}
  // внутренний шар: другой цвет, обратное вращение
  gM=gM2l;
  float t0[3],o0[3];for(int k=0;k<3;k++){t0[k]=tw_g[k];o0[k]=om_g[k];tw_g[k]=twI[k];om_g[k]=omI[k];}
  w+=wire(q,R*.42,.8,0.,1.)*(.5+.35*uLevel);
  gM=gMo;for(int k=0;k<3;k++){tw_g[k]=t0[k];om_g[k]=o0[k];}
  col[c]=w[c];
 }
 col*=gb;
 float r=length(p);
 // центр: тёмное ядро, яркая точка, короткая ось
 float eyeD=exp(-pow(r/(.03+.006*s.x),2.));
 col*=1.-.75*eyeD*(.4+.6*(s.x+s.z));
 float ax=exp(-pow(p.x/.0014,2.))*smoothstep(.05,.03,abs(p.y))*(1.-s.x);
 float ctr=exp(-r*r/.00008);
 float fl=.3*mix(.5,1.,act)+s.x*uLevel*1.3+s.z*uLevel*.5+s.w*pulse*2.;
 col+=mix(uCol2,vec3(1.,.9,.75),.45)*(ax*.5+ctr*.9)*fl;
 col+=uCol2*exp(-r*r/.0016)*.1*fl;
 float ringE=exp(-pow((r-.034)/.0035,2.))*(.2+.5*s.x+.4*s.z)*mix(.4,1.,act);
 col+=mix(uCol,uCol2,.5)*ringE*(.6+uLevel);
 col+=uCol*.4*exp(-max(r-R,0.)*14.)*.08*gb*smoothstep(R*.8,R,r)*mix(1.,.5,gIdle);
 col*=1.-smoothstep(.44,.5,r);
 float Lm=dot(col,vec3(.2126,.7152,.0722));
 col=mix(col,vec3(Lm),smoothstep(1.4,3.5,Lm)*.3);
 col*=(1.-exp(-Lm*1.4))/max(Lm,1e-4);
 col/=max(1.,max(col.r,max(col.g,col.b)));
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,1.2);
 float g=(h12(gl_FragCoord.xy+fract(uTime)*37.)-.5)*.012;
 col+=g*clamp(max(col.r,max(col.g,col.b))*6.,0.,1.);
 col=max(col,0.);
 float al=clamp(max(col.r,max(col.g,col.b)),0.,1.);
 fragColor=vec4(col,al);
}
