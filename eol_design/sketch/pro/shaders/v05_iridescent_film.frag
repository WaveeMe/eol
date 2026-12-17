// title: Радужная плёнка | desc: Мыльный пузырь с физической тонкоплёночной интерференцией: толщина от завихрённого fbm, цвета в палитре состояния (янтарь-коралл-золото / бирюза-кобальт-мята), fresnel от прозрачного центра к яркому краю, софтбоксы-отражения, внутренняя задняя стенка и пузырьки вокруг.
#define PI 3.14159265
#define TAU 6.28318531
float W(float i,float l,float t,float s,float a){float wi=clamp(1.-uState.x-uState.y-uState.z-uState.w,0.,1.);return wi*i+uState.x*l+uState.y*t+uState.z*s+uState.w*a;}
float h11(float x){return fract(sin(x*127.1+311.7)*43758.5453);}
float h21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;mat2 m=mat2(1.6,-1.2,1.2,1.6);for(int i=0;i<5;i++){s+=a*vn(p);p=m*p+7.3;a*=.5;}return s;}
vec2 rot(vec2 p,float a){float c=cos(a),s=sin(a);return vec2(c*p.x-s*p.y,s*p.x+c*p.y);}
vec3 tone(vec3 c,float k){
 float L=dot(c,vec3(.2126,.7152,.0722));
 float Lt=1.-exp(-L*k);
 vec3 o=c*(Lt/max(L,1e-4));
 o=mix(vec3(Lt),o,1.2);
 float mx=max(o.r,max(o.g,o.b));
 o/=max(1.,mx);
 o=mix(o,vec3(Lt),smoothstep(.88,1.,Lt)*.3);
 return clamp(o,0.,1.);
}
vec3 gA,gDarkC;
// интерференция: толщина в нм, cosθ
vec3 film(float dnm,float cosT){
 float ph=2.*1.33*dnm*cosT;
 vec3 I=.5-.5*cos(TAU*ph/vec3(650.,550.,450.));
 vec3 w=pow(I,vec3(2.2));
 float sw=w.r+w.g+w.b;
 return (w.r*uCol*1.2+w.g*gA+w.b*uCol2*1.3)/(sw+.12)*(.6+.4*min(sw,1.));
}
float thick(vec2 pr,float t,float L,float dirS){
 float rr=length(pr);
 vec2 u=rot(pr,(1.8*(1.-min(rr,1.))+.5)*(.6+.4*sin(t*.2))+t*.06);
 u.y+=t*.03;
 vec2 q=vec2(fbm(u*1.5+t*.05),fbm(u*1.5+4.3-t*.04));
 float f=fbm(u*1.9+2.2*q+vec2(0.,t*.03));
 float d=450.+620.*(f-.5)*(1.+.6*L)-120.*pr.y;
 d+=55.*sin(rr*9.-dirS*uTime*2.2)*(.4+.8*L)*abs(dirS);
 return d;
}
float box(vec2 d,vec2 hs,float soft){vec2 q=abs(d)-hs;return 1.-smoothstep(-soft,soft,max(q.x,q.y));}
float env(vec3 rd,float pulse){
 float e=0.;
 e+=box(rd.xy-vec2(-.38,.52),vec2(.26,.11),.12)*1.0;
 e+=box(rd.xy-vec2(.62,-.1),vec2(.07,.36),.1)*.7;
 e+=box(rd.xy-vec2(.0,-.7),vec2(.3,.05),.12)*.35;
 e+=smoothstep(.2,1.,rd.y)*.12;
 return e*(1.+.5*pulse);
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
 gA=mix(clamp(uCol+(uCol-uCol2)*.45,0.,1.3),vec3(1.),.08);
 float R=W(.185,.19,.2,.205,.2)*(1.+.01*sin(uTime*.9))+.01*L+.012*pulse*uState.w;
 float t=uTime*W(.3,.7,1.1,1.0,2.2);
 float bright=W(.55,.85+.4*uLevel,.95,.9+.5*uLevel,1.+.9*pulse);
 vec3 col=vec3(0.);float alpha=0.;
 float d=r-R;
 float s=smoothstep(px*1.2,-px*1.2,d);
 if(r<R*1.03){
  vec2 pr=p/R;
  float rr=min(length(pr),1.);
  float z=sqrt(max(1.-rr*rr,0.));
  vec3 n=normalize(vec3(pr,z));
  // лёгкая деформация нормали (форма остаётся кругом)
  vec2 nw=(vec2(fbm(pr*2.5+t*.1),fbm(pr*2.5+9.+t*.09))-.5)*.05*(1.+L);
  n=normalize(n+vec3(nw,0.));
  float cz=max(n.z,.02);
  float F=.16+.84*pow(1.-cz,3.);
  // передняя стенка
  float dn=thick(pr,t,L,dirS);
  vec3 fc=film(dn,cz);
  vec3 rd=reflect(vec3(0,0,-1),n);
  float e=env(rd,pulse*uState.w);
  vec3 front=fc*F*(.4+3.*e)*1.25;
  // «тело» плёнки: слабая видимая интерференция по всему шару
  front+=fc*.13*(.3+.7*rr*rr);
  // задняя стенка (видна сквозь)
  vec2 pb=rot(-pr*.92,1.4);
  float db=thick(pb+vec2(2.7,1.1),t*.8+4.,L,-dirS);
  vec3 bc=film(db,cz);
  vec3 rd2=reflect(vec3(0,0,-1),vec3(-n.xy,n.z));
  float e2=env(vec3(-rd2.x,-rd2.y,rd2.z)*vec3(1,1,1),0.);
  vec3 back=bc*(.05+.4*e2)*(.35+.65*F)*.7;
  // тёмное ядро с subsurface-свечением
  float core=exp(-rr*rr*4.)*(.05+.5*uLevel*(uState.x+.7*uState.z)+.12*uState.y*(.5+.5*sin(uTime*7.5))+.15*uState.w*pulse);
  vec3 coreC=mix(uCol2,gA,.5)*core;
  coreC+=vec3(1.,.97,.9)*exp(-rr*rr*500.)*.35*(.4+L);
  // яркая кромка
  float edge=exp(-pow((rr-.995)/.012,2.))*.45;
  vec3 edgeC=fc*edge*(.6+.5*smoothstep(-.9,.9,pr.y))+mix(uCol,gA,.5)*exp(-pow((rr-.995)/.03,2.))*.18;
  col=(front*1.5+back*1.3+coreC+edgeC)*bright;
  col*=1.+uState.w*.5*(vn(pr*7.+uTime*30.)-.5);
  vec3 sh=uCol2/max(max(uCol2.r,uCol2.g),uCol2.b)+.08;
  col*=mix(sh,vec3(1.),smoothstep(.05,.7,dot(col,vec3(.33))));
  alpha=s;
 }
 float dd=max(d,0.);
 float hn=exp(-dd/(R*.35))*W(.1,.15,.2,.25+.15*uLevel,.4+.3*pulse);
 float hw=exp(-dd/(R*1.3))*W(.025,.04,.05,.07+.03*uLevel,.09);
 vec3 halo=(mix(uCol2,uCol,.3)*hn+uCol2*hw)*step(R,r)*(1.+.4*uState.w);
 // пузырьки вокруг
 vec3 bub=vec3(0.);
 for(int i=0;i<24;i++){
  float fi=float(i);
  float a=h11(fi*3.1+uSeed)*TAU+uTime*(.02+.035*h11(fi))*(h11(fi+9.)>.5?1.:-1.)+dirS*uTime*0.;
  float rad=R*1.28+h11(fi*7.7)*.18+.01*sin(uTime*.4+fi);
  rad+=dirS*.02*sin(uTime*.7+fi);
  vec2 c=vec2(cos(a),sin(a))*rad;
  float sz=.007+.017*h11(fi*5.3);
  vec2 q=(p-c)/sz;
  float qr=length(q);
  if(qr<1.15){
   float zb=sqrt(max(1.-qr*qr,0.));
   vec3 nb=normalize(vec3(q,zb));
   float Fb=.05+.95*pow(1.-max(nb.z,.02),3.);
   vec3 fcb=film(300.+380.*h11(fi*1.3)+90.*nb.y+40.*sin(uTime*.5+fi),max(nb.z,.1));
   vec3 rb=reflect(vec3(0,0,-1),nb);
   float eb=env(rb,0.);
   float ab=smoothstep(1.,.92,qr);
   bub+=fcb*(Fb*(.5+1.8*eb)+.05)*ab*(.45+.55*act)*.8;
  }
 }
 vec3 atm=uCol2*.045*exp(-r*3.)*(.4+.6*act);
 vec3 o=tone(col+halo+bub+atm,1.4);
 o+=(h21(gl_FragCoord.xy+fract(uTime)*91.)-.5)/255.*step(.002,max(o.r,max(o.g,o.b)));
 float al=clamp(max(alpha*max(o.r,max(o.g,o.b))*1.3,max(o.r,max(o.g,o.b))*(1.-alpha)),0.,1.);
 al=max(al,min(alpha,max(o.r,max(o.g,o.b))));
 fragColor=vec4(o,al);
}
