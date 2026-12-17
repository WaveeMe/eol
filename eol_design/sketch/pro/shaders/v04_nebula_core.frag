// title: Туманность-ядро | desc: Объёмный шар из светящегося дыма: raymarch с single-scatter от ядра в центре, фазой Хеньи-Гринстейна, разным поглощением по каналам (закатный градиент), спиральные рукава и тёмная пыль, боке-частицы вокруг.
#define PI 3.14159265
#define TAU 6.28318531
#define NST 44
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h11(float x){return fract(sin(x*127.1+311.7)*43758.5453);}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float h31(vec3 p3){p3=fract(p3*.1031);p3+=dot(p3,p3.zyx+31.32);return fract((p3.x+p3.y)*p3.z);}
float n3(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);
 return mix(mix(mix(h31(i),h31(i+vec3(1,0,0)),f.x),mix(h31(i+vec3(0,1,0)),h31(i+vec3(1,1,0)),f.x),f.y),
            mix(mix(h31(i+vec3(0,0,1)),h31(i+vec3(1,0,1)),f.x),mix(h31(i+vec3(0,1,1)),h31(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm3(vec3 p,int oct){float s=0.,a=.5;for(int i=0;i<5;i++){if(i>=oct)break;s+=a*n3(p);p=p*2.03+vec3(1.7,9.2,3.1);a*=.5;}return s;}
vec2 rot(vec2 p,float a){float c=cos(a),s=sin(a);return vec2(c*p.x-s*p.y,s*p.x+c*p.y);}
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
float hg(float c,float g){return (1.-g*g)/pow(1.+g*g-2.*g*c,1.5)/12.566;}

float gt,gSw,gDir,gBoost;
float dens(vec3 pos,int oct){
 float rr3=length(pos);
 float rr=length(pos.xy);
 vec3 q=pos;
 q.xy=rot(q.xy,gSw/(rr+.3)+gt*.12);
 float nz=n3(vec3(q.xy*2.2,gt*.1))-.5;
 float arms=.5+.5*sin(atan(q.y,q.x)*3.-log(rr+.06)*5.+gDir*gt*1.2+nz*5.);
 vec3 k=vec3(q.xy*3.2,q.z*3.2+gt*.08);
 float d=fbm3(k+1.3*(vec3(fbm3(k*.8+3.,2),fbm3(k*.8+7.,2),fbm3(k*.8+1.,2))-.5)*gBoost,oct+1);
 d*=mix(.7,1.3,arms);
 if(oct>2){float dust=fbm3(k*2.3+9.,2);d*=1.-.75*smoothstep(.5,.72,dust);}
 d=max(d-.36,0.)*2.4;
 float env=smoothstep(1.,.78,rr3);
 return d*env;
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
 float R=W(.185,.19,.205,.215,.205)*(1.+.05*L)+.012*pulse*uState.w;
 gt=uTime*W(.35,.8,1.5,1.1,2.5);
 gSw=W(1.,1.6+L,2.6,1.4+L,2.2);
 gDir=W(0.,-1.,.6,1.,2.);
 gBoost=W(.6,1.+.6*L,1.6,1.2+.8*L,2.);
 vec3 acc=mix(clamp(uCol+(uCol-uCol2)*.45,0.,1.3),vec3(1.),.1);
 vec3 sig=(.05+.4*(1.-clamp(uCol2,0.,1.)))*W(.8,1.,.9,1.,1.1);
 float bright=W(.5,.75+.5*uLevel,.9,.85+.55*uLevel,1.+1.2*pulse);
 vec3 col=vec3(0.);
 float alpha=0.;
 float rr=r/R;
 if(rr<1.02){
  float zh=sqrt(max(1.-rr*rr,0.));
  vec2 pxy=p/R;
  float dt=2.*zh/float(NST);
  vec3 T=vec3(1.);
  vec3 S=vec3(0.);
  float jit=h21(gl_FragCoord.xy+fract(uTime)*17.);
  vec3 lightc=mix(vec3(1.),acc,.35)*(1.1+1.4*L*(uState.x+.7*uState.z)+.3*pulse*uState.w);
  for(int i=0;i<NST;i++){
   float z=zh-(float(i)+jit)*dt;
   vec3 pos=vec3(pxy,z);
   float d=dens(pos,3);
   float rr3=length(pos);
   // эмиссия ядра
   S+=T*acc*exp(-rr3*rr3*16.)*dt*1.1;
   if(d>.002){
    // теневой луч к центру
    float tau=0.;
    for(int j=1;j<=3;j++){tau+=dens(pos*(1.-float(j)*.25),2);}
    tau*=rr3*.28*3.;
    vec3 Tl=exp(-sig*tau*1.4)*exp(-tau*.9);
    float cs=pos.z/max(rr3,1e-3);
    float ph=.35+hg(cs,.4)*7.;
    // цвет in-scatter: глубокий (дальний от ядра) уходит в uCol2
    vec3 alb=mix(uCol,mix(uCol,uCol2,.45),smoothstep(.3,1.,rr3));
    vec3 sc=lightc*Tl*alb*ph;
    float ext=d*3.2;
    S+=T*sc*d*dt*2.3;
    T*=exp(-sig*ext*dt);
   }
  }
  col=S*bright;
  col+=acc*smoothstep(.4,1.3,dot(col,vec3(.33)))*.35*smoothstep(1.,.9,rr);
  // крошечное белое ядро и тонкий rim
  col+=vec3(1.,.97,.9)*exp(-pxy.x*pxy.x*600.-pxy.y*pxy.y*600.)*(.5+.5*L);
  float rim=exp(-pow((rr-.985)/.03,2.))*(.35+.4*smoothstep(-.8,.9,pxy.y));
  col+=mix(uCol2,uCol,.5)*rim*.55*bright;
  float cov=smoothstep(1.,.985,rr);
  col*=cov;
  alpha=cov*(1.-dot(T,vec3(.333)));
  alpha=max(alpha,cov*.0);
 }
 float dd=max(r-R,0.);
 float hn=exp(-dd/(R*.35))*W(.1,.16,.2,.26+.16*uLevel,.4+.3*pulse);
 float hw=exp(-dd/(R*1.3))*W(.025,.04,.05,.07+.03*uLevel,.09);
 vec3 halo=(mix(uCol2,uCol,.3)*hn+uCol2*hw)*step(R,r)*(1.+.4*uState.w);
 // боке-частицы
 vec3 bok=vec3(0.);
 for(int i=0;i<24;i++){
  float fi=float(i);
  float a=h11(fi*3.1+uSeed)*TAU+uTime*(.03+.04*h11(fi))*(h11(fi+9.)>.5?1.:-1.);
  float rad=R*1.22+h11(fi*7.7)*.17+.012*sin(uTime*.5+fi);
  vec2 c=vec2(cos(a),sin(a))*rad;
  float z=h11(fi*5.3);
  float sz=.006+.018*abs(z-.4)*1.6;
  float dd2=length(p-c);
  float disc=smoothstep(sz,sz*(.55+.4*(1.-abs(z-.4))),dd2)*(.35+.65*smoothstep(sz*.6,sz,dd2));
  disc/= (1.+sz*70.);
  bok+=mix(uCol2,acc,h11(fi*2.2))*disc*(.05+.12*h11(fi*1.9))*(.4+.6*act)*(.7+.6*L);
 }
 vec3 atm=uCol2*.045*exp(-r*3.)*(.4+.6*act);
 vec3 o=tone(col+halo+bok+atm,1.5);
 o+=(h21(gl_FragCoord.xy+fract(uTime)*91.)-.5)/255.*step(.002,max(o.r,max(o.g,o.b)));
 float al=clamp(max(alpha,max(o.r,max(o.g,o.b))),0.,1.);
 fragColor=vec4(o,al);
}
