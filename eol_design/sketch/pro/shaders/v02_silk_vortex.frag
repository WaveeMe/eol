// title: Шёлковый вихрь | desc: Три широкие шёлковые ленты-поверхности закручиваются вокруг оси: настоящие нормали и скручивание, анизотропный глянец вдоль ленты, alpha-композитинг по глубине, дальние слои тонут в тумане.
#define PI 3.14159265
#define TAU 6.28318531
#define NSEG 72
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
 return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
vec3 tone(vec3 c,float k){
 float L=dot(c,vec3(.2126,.7152,.0722));
 float Lt=1.-exp(-L*k);
 vec3 o=c*(Lt/max(L,1e-4));
 o=mix(vec3(Lt),o,1.2);
 float mx=max(o.r,max(o.g,o.b));
 o/=max(1.,mx);
 o=mix(o,vec3(Lt),smoothstep(.88,1.,Lt)*.35);
 return clamp(o,0.,1.);
}
float cr2(vec2 a,vec2 b){return a.x*b.y-a.y*b.x;}

// глобальные параметры формы
float gR,gAmp,gT,gW,gKz,gOm,gLv,gDir,gTw;
vec3 gRotA;
vec3 rotG(vec3 v,float ay,float ax){
 float c=cos(ay),s=sin(ay);v=vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z);
 c=cos(ax);s=sin(ax);v=vec3(v.x,c*v.y-s*v.z,s*v.y+c*v.z);return v;
}
vec3 P(float u,float fi){
 float kz=gKz+mod(fi,2.);
 float lat=gAmp*sin(u*kz+fi*2.1+gT*(.45+.17*fi))+(fi-1.)*.08*gAmp;
 float a=u+fi*2.094+gT*gOm*(.7+.25*fi);
 float cl=cos(lat);
 vec3 c=vec3(cos(a)*cl,sin(lat),sin(a)*cl);
 float Rr=gR*(1.+gLv*.22*(vn(vec2(u*1.5+fi*4.,gT*1.7))-.5)*2.);
 return rotG(c*Rr,gT*gOm*.35+fi*.5,.95+.15*sin(gT*.3));
}
vec3 gTo;
vec3 bin(vec3 pr,vec3 c,vec3 nx,float u,float fi){
 vec3 T=normalize(nx-pr);gTo=T;vec3 N=normalize(c);
 vec3 S=normalize(cross(T,N));
 float tau=gTw*sin(u*2.+fi*1.7+gT*.8)+u*.0+1.1*sin(u*3.+fi);
 float w=gW*(.62+.38*sin(u*2.+fi*2.3+gT*.3));
 return w*(cos(tau)*S+sin(tau)*N);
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
 gR=W(.15,.15,.15,.215,.165)*(1.+.14*L)+.02*pulse*uState.w;
 gAmp=W(.35,.45,.6,.62,.7);
 gW=W(.04,.05,.05,.07,.06)*(1.+.3*L)*(1.+.4*pulse*uState.w);
 gKz=W(1.,2.,1.,1.,1.);
 gOm=W(.25,.55,1.5,.8,1.8);
 gTw=W(.9,.8,1.3,1.1,1.5);
 gLv=L;
 gT=uTime;
 float dirS=uState.z-uState.x;
 vec3 acc=mix(clamp(uCol+(uCol-uCol2)*.45,0.,1.3),vec3(1.),.1);
 vec3 voidc=mix(uCol2,vec3(.35,0.,.6),.5);
 vec3 Ld=normalize(vec3(-.45,.6,.65));
 vec3 Hd=normalize(Ld+vec3(0,0,1));
 float bright=W(.45,.6+.3*uLevel,.75,.62+.35*uLevel,.8+.9*pulse);
 vec3 ccol[3];float cz[3];float ca[3];
 float glow=0.;
 for(int i=0;i<3;i++){ccol[i]=vec3(0.);cz[i]=-9.;ca[i]=0.;}
 if(r<.4){
  for(int i=0;i<3;i++){
   float fi=float(i);
   float du=TAU/float(NSEG);
   vec3 Pm=P(-du,fi),P0=P(0.,fi),P1=P(du,fi);
   vec3 B0=bin(Pm,P0,P1,0.,fi);vec3 T0=gTo;
   float bz=-9.,bu=0.,bv=0.;vec3 bn=vec3(0,0,1),bT=vec3(1,0,0);float bw=0.;
   float dmin=9.;
   for(int k=0;k<NSEG;k++){
    float u1=float(k+1)*du;
    vec3 P2=P(u1+du,fi);
    vec3 B1=bin(P0,P1,P2,u1,fi);vec3 T1=gTo;
    vec2 a=p-P0.xy,dq=P1.xy-P0.xy,b0=B0.xy,db=B1.xy-B0.xy;
    // расстояние до осевой линии для свечения
    float tt=clamp(dot(a,dq)/max(dot(dq,dq),1e-8),0.,1.);
    float dc=length(a-dq*tt)-length(mix(B0.xy,B1.xy,tt))*.8;
    dmin=min(dmin,dc);
    float c0=cr2(a,b0),c1=cr2(a,db)-cr2(dq,b0),c2=-cr2(dq,db);
    vec2 ts=vec2(-1.);
    if(abs(c2)<1e-9){ts.x=-c0/(abs(c1)<1e-9?1e-9:c1);}
    else{float D=c1*c1-4.*c2*c0;if(D>=0.){float sq=sqrt(D);ts=vec2((-c1-sq)/(2.*c2),(-c1+sq)/(2.*c2));}}
    for(int j=0;j<2;j++){
     float t=j==0?ts.x:ts.y;
     if(t>=0.&&t<=1.){
      vec2 bb=b0+t*db;
      float v=dot(a-t*dq,bb)/max(dot(bb,bb),1e-9);
      if(abs(v)<1.){
       vec3 B3=mix(B0,B1,t);
       float z=mix(P0.z,P1.z,t)+v*B3.z;
       if(z>bz){bz=z;bu=float(k)*du+t*du;bv=v;bw=length(bb);
        vec3 Tt=normalize(mix(T0,T1,t));bT=Tt;
        vec3 nn=normalize(cross(Tt,B3));bn=nn.z<0.?-nn:nn;}
      }
     }
    }
    Pm=P0;P0=P1;P1=P2;B0=B1;T0=T1;
   }
   glow+=exp(-max(dmin,0.)/(.022+.02*L))*(.55+.45*clamp(bz/gR+.5,0.,1.));
   if(bz>-8.){
    float g=.5+.5*sin(bu*1.+fi*2.2+uTime*.35);
    vec3 base=mix(uCol2*.9,uCol,smoothstep(0.,.65,g));
    base=mix(base,acc,smoothstep(.82,1.,g)*.75);
    if(i==2)base=mix(base,uCol2,.5);
    // освещение
    float nl=dot(bn,Ld);
    float diff=.22+.78*max(nl,0.)+.18*max(-nl,0.);
    float TH=dot(bT,Hd);float sinTH=sqrt(max(1.-TH*TH,0.));
    float nh=max(dot(bn,Hd),0.);
    float spec=pow(sinTH,60.)*smoothstep(.0,.5,nh)*1.1+pow(sinTH,9.)*.16;
    float fres=pow(1.-abs(bn.z),2.);
    // поперечные «складки» света
    float fold=.5+.5*sin(bv*3.+bu*5.+fi);
    float lit=smoothstep(-.35,.85,nl*.85+.35*(fold-.5)+.1);
    vec3 c=mix(voidc*.22,base,lit*lit*(3.-2.*lit))*(.35+.9*diff);
    c+=acc*spec*(.7+.5*bright);
    c+=mix(uCol2,uCol,.6)*fres*.35;
    // бегущие кольца: внутрь (listening) / наружу (speaking)
    float rg=pow(.5+.5*sin(r*34.*PI*.5+uTime*3.*dirS*-1.*-1.*(-1.)*1.),5.)*(uState.x+uState.z)*(.25+.6*uLevel);
    c+=acc*rg*.5;
    // импульс thinking вдоль ленты
    float pu=exp(-pow(fract(bu/TAU-uTime*.45+fi*.33)-.5,2.)*60.);
    c+=acc*pu*uState.y*.9;
    c+=acc*.3*smoothstep(.72,1.,abs(bv));
    float depth=clamp(bz/gR*.5+.5,0.,1.);
    c=mix(voidc*.12,c,mix(.35,1.,depth));
    float aa=clamp((1.-abs(bv))*bw/(px*1.3),0.,1.);
    ccol[i]=c*bright;cz[i]=bz;ca[i]=aa*mix(.78,.9,depth)*(.55+.45*smoothstep(0.,1.,.6+.4*(1.-wI)));
   }
  }
 }
 // сортировка по глубине (3 элемента), композитинг от дальнего к ближнему
 vec3 acc3=vec3(0.);float aA=0.;
 for(int pass=0;pass<3;pass++){
  int bi=-1;float zz=1e9;
  for(int i=0;i<3;i++){ if(cz[i]>-8.&&cz[i]<zz&&ca[i]>=0.){ zz=cz[i];bi=i; } }
  if(bi<0)break;
  vec3 c=bi==0?ccol[0]:(bi==1?ccol[1]:ccol[2]);float a=ca[bi];
  acc3=c*a+acc3*(1.-a);aA=a+aA*(1.-a);
  cz[bi]=9.;
 }
 // свечение (аддитив) и ядро
 float gi=glow*W(.05,.08,.1,.11+.05*uLevel,.16)*(1.-aA*.7);
 vec3 gc=mix(uCol2,uCol,.35)*gi*1.2;
 float coreI=W(.35,.6+1.2*L,.9,.9+1.1*L,1.3+1.4*pulse);
 vec3 core=acc*exp(-r*r*900.)*coreI*.9+acc*exp(-r*r*90.)*coreI*.25+vec3(1.,.97,.9)*exp(-r*r*7000.)*coreI*.5;
 vec3 atm=uCol2*.045*exp(-r*3.)*(.4+.6*act)+uCol2*.03*exp(-r*9.);
 vec3 o=tone(acc3+gc+core*(1.-aA*.6)+atm,1.1);
 o+=(h21(gl_FragCoord.xy+fract(uTime)*91.)-.5)/255.*step(.002,max(o.r,max(o.g,o.b)));
 float al=clamp(max(aA,max(o.r,max(o.g,o.b))),0.,1.);
 fragColor=vec4(o,al);
}
