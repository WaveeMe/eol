// title: Шёлковая сфера | desc: Тёмная стеклянная сфера, по поверхности которой текут тонкие светящиеся шёлковые струи (LIC по кривым потока). Слушаю — струи вихрем стекаются к центру, говорю — расходятся к краю; контровой свет и Френель по ободу.
#define TAU 6.28318530718
float h13(vec3 p){p=fract(p*.1031);p+=dot(p,p.zyx+31.32);return fract((p.x+p.y)*p.z);}
float vn3(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
 return mix(mix(mix(h13(i),h13(i+vec3(1,0,0)),f.x),mix(h13(i+vec3(0,1,0)),h13(i+vec3(1,1,0)),f.x),f.y),
            mix(mix(h13(i+vec3(0,0,1)),h13(i+vec3(1,0,1)),f.x),mix(h13(i+vec3(0,1,1)),h13(i+vec3(1,1,1)),f.x),f.y),f.z);}
float h12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float gT,gA,gS,gP,gFlow;
// градиент потоковой функции (суммa синусоид по сфере)
vec3 gradPsi(vec3 N){
 vec3 g=vec3(0);
 g+=vec3(2.1,1.3,-2.6)*cos(dot(N,vec3(2.1,1.3,-2.6))+gT*.31*gFlow+1.0);
 g+=vec3(-1.7,3.2,1.1)*cos(dot(N,vec3(-1.7,3.2,1.1))-gT*.23*gFlow+2.3)*.9;
 g+=vec3(3.4,-.8,2.2)*cos(dot(N,vec3(3.4,-.8,2.2))+gT*.37*gFlow+4.1)*.8;
 g+=vec3(-.9,-3.0,-3.1)*cos(dot(N,vec3(-.9,-3.0,-3.1))-gT*.29*gFlow+.2)*.7;
 g+=vec3(4.6,2.4,-1.2)*cos(dot(N,vec3(4.6,2.4,-1.2))+gT*.41*gFlow+5.5)*.5;
 return g*.26;
}
vec3 flowDir(vec3 N){
 vec3 ez=vec3(0,0,1);
 vec3 v=gA*cross(N,gradPsi(N))+gS*cross(N,ez)+gP*(ez-N*N.z);
 return v/max(length(v),1e-4);
}
float tex(vec3 P){return smoothstep(.25,.75,vn3(P*26.)*.65+vn3(P*52.+7.)*.35);}
// LIC: бегущие по линиям потока импульсы
float lic(vec3 N0,float tph){
 const int ST=18;
 float h=.016;
 float acc=tex(N0),wsum=1.;
 for(int sgn=0;sgn<2;sgn++){
  float sg=sgn==0?1.:-1.;
  vec3 P=N0;
  for(int i=1;i<=ST;i++){
   vec3 v=flowDir(P);
   // 2-й порядок (средняя точка)
   vec3 Pm=normalize(P+v*h*.5*sg);
   P=normalize(P+flowDir(Pm)*h*sg);
   float s=float(i)*h*sg;
   float w=exp(-float(i*i)/150.);
   float pulse=.5+.5*cos(TAU*(s*.8-tph));
   acc+=w*tex(P)*(.45+.55*pulse);
   wsum+=w;
  }
 }
 return acc/wsum;
}
void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 vec4 s=uState;
 float act=clamp(s.x+s.y+s.z+s.w,0.,1.),idle=1.-act;
 gT=uTime;
 float pulse=exp(-fract(uTime*2.4)*5.);
 // параметры потока по состояниям
 gA=mix(.55,.5,act)*(1.+.8*s.y);
 gS=.12*idle+.45*s.x-.25*s.z+1.2*s.y+.2*s.w;
 gP=1.1*s.x-1.15*s.z;
 gFlow=mix(.4,1.,act)+1.5*s.y;
 float R=.31*(1.+.035*uLevel*(s.x+s.z)+.05*pulse*s.w+.008*sin(uTime*.8)*idle);
 float rr=length(p)/R;
 float aa=1.5/(R*m);
 float body=smoothstep(1.+aa,1.-aa,rr);
 vec3 col=vec3(0);
 float dim=mix(.45,1.,act);
 vec3 cA=pow(uCol,vec3(1.1)),cB=pow(uCol2,vec3(1.1));
 vec3 N=vec3(p/R,sqrt(max(1.-rr*rr,0.)));
 float nz=N.z;
 if(rr<1.+aa){
  vec3 Ns=normalize(vec3(N.xy,max(nz,.0)));
  // скорость пульсов: наружу/внутрь согласуется со знаком потока
  float tph=uTime*(.35+.5*act+.7*uLevel*(s.x+s.z))*(1.+1.3*s.y);
  float L=lic(Ns,tph);
  // контраст: тонкие яркие струи на тёмном
  float ln=smoothstep(.40,.60,L);
  ln=pow(ln,1.6);
  float fres=pow(1.-nz,3.2);
  // цветовой градиент: центр — uCol, к ободу — uCol2
  vec3 base=mix(cA,cB,smoothstep(.05,.95,1.-nz));
  vec3 hot=mix(base,vec3(1.,.9,.75),.25);
  // освещение: ключ сверху-слева, контровой справа-снизу
  float lam=max(dot(Ns,normalize(vec3(-.5,.6,.65))),0.);
  float back=pow(max(dot(Ns,normalize(vec3(.75,-.55,.2))),0.),1.5);
  float lit=.35+.65*lam;
  // тёмная глубина тела
  vec3 body_c=cA*.012+cB*.02*fres;
  body_c*=.4+.6*lam;
  // струи
  float amp=(1.8+1.1*uLevel*(s.x+s.z)+.6*s.y)*dim;
  amp*=mix(1.,.45+3.*pulse,s.w);
  float radP=mix(1.35-.7*rr,.3+1.1*smoothstep(.1,.85,rr),s.z);
  radP=mix(radP,1.,s.y+idle*.5);
  vec3 lines=mix(mix(base,cB,.35*smoothstep(.5,.0,ln)),hot,pow(ln,3.))*ln*amp*lit*(.8+1.6*fres)*radP;
  // подповерхностное свечение у края + Френель-обод
  vec3 sss=(cB*pow(1.-nz,2.2)*.22+cA*.035*nz*nz)*dim*(.5+.8*lam);
  vec3 rim=cB*fres*(.35+1.6*back)*dim*1.15;
  rim+=mix(cB,vec3(1.),.3)*pow(1.-nz,9.)*.9*dim;
  // блик
  vec3 H=normalize(normalize(vec3(-.5,.6,.65))+vec3(0,0,1));
  float sp=pow(max(dot(Ns,H),0.),1400.)*.8+pow(max(dot(Ns,normalize(vec3(.6,-.45,.5)+vec3(0,0,1))),0.),900.)*.25;
  // центр сходимости (полюс)
  float rc=length(p);
  float eye=exp(-rc*rc/.0004)*1.4*(.4+.6*act)*(1.-.55*s.z)*(1.+.7*uLevel*(s.x+s.z)+s.w*pulse*2.);
  float eyeHalo=exp(-rc*rc/.004)*.5*act*(1.-.8*s.z)*(1.+uLevel*(s.x+s.z));
  vec3 c=body_c+lines+sss+rim+sp*mix(vec3(1.),cB,.35)*dim;
  c+=mix(cA,vec3(1.),.35)*eye+cA*eyeHalo;
  // тёмный глаз-кольцо вокруг центра
  float ring=exp(-pow((rc-.032)/.004,2.))*.7*act;
  c+=mix(cB,cA,.5)*ring*(.6+uLevel);
  col=c*body;
 }
 // внешнее свечение/контровой свет за краем
 float d=max(rr-1.,0.);
 col+=cB*exp(-d*R*m/22.)*.03*dim*(1.-body)*(1.+.8*uLevel*s.z);
 col+=cB*exp(-d*R*m/6.)*.05*dim*(1.-body)*step(1.,rr);
 // тонмап по яркости с сохранением хромы
 float Lm=dot(col,vec3(.2126,.7152,.0722));
 col=mix(col,vec3(Lm),smoothstep(1.4,3.5,Lm)*.3);
 col*=(1.-exp(-Lm*1.5))/max(Lm,1e-4);
 col/=max(1.,max(col.r,max(col.g,col.b)));
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,1.18);
 float g=(h12(gl_FragCoord.xy+fract(uTime)*61.)-.5)*.012;
 col+=g*clamp(max(col.r,max(col.g,col.b))*6.,0.,1.);
 col=max(col,0.);
 float al=clamp(max(col.r,max(col.g,col.b)),0.,1.);
 fragColor=vec4(col,al);
}
