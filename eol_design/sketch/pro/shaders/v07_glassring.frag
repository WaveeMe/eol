// title: Стеклянное кольцо | desc: Массивное хрустальное кольцо с преломлением, дисперсией, студийными бликами и бегущим внутри стекла светом.
#define TAU 6.28318530718
float hash12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
 return mix(mix(hash12(i),hash12(i+vec2(1,0)),f.x),mix(hash12(i+vec2(0,1)),hash12(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
float wrapA(float x){return x-TAU*floor(x/TAU+.5);}
float gOm,gBandK,gHead,gThink,gLvl,gT,gDim,gSpeak,gAl,gListen;

// «ветер» внутри стекла: поле света в точке q
float field(vec2 q,float ofs){
 float r=length(q),th=atan(q.y,q.x);
 float ph=th+2.*r+gOm*gT+ofs;
 float f=fbm(vec2(cos(ph),sin(ph))*1.6+r*7.-gT*.12);
 float bands=pow(.5+.5*sin(6.*th+gOm*gT*2.+3.*f),6.)*1.5;
 float rb=pow(.5+.5*sin(TAU*(r*9.)-gT*gOm*3.),3.);
 float L=f*.55+bands*gBandK+rb*.2;
 float w=wrapA(th-gHead);
 L+=gThink*(exp(-w*w*4.)*3.+.4*exp(-pow(wrapA(th-gHead+3.14159),2.)*4.));
 return L;
}
vec3 env(vec3 d){
 vec2 c1=d.xy-vec2(-.55,.5),c2=d.xy-vec2(.55,-.45);
 float s1=smoothstep(.26,.1,abs(c1.x))*smoothstep(.55,.3,abs(c1.y));
 float s2=smoothstep(.2,.08,abs(c2.y))*smoothstep(.6,.35,abs(c2.x));
 vec3 sb=(s1*1.5+s2*1.0)*mix(vec3(1.),uCol*.8+.2,.65);
 // тёмный градиент студии + два цветных источника
 vec3 grad=mix(uCol2*.10,uCol*.02,d.y*.5+.5);
 float p1=exp(-dot(d.xy-vec2(.7,.55),d.xy-vec2(.7,.55))*9.);
 float p2=exp(-dot(d.xy-vec2(-.75,-.5),d.xy-vec2(-.75,-.5))*9.);
 return sb+grad+uCol2*p1*.9+uCol*p2*.7;
}
void main(){
 float m=min(uRes.x,uRes.y);
 vec2 p=(gl_FragCoord.xy-.5*uRes)/m;
 vec4 s=uState;
 gT=uTime;gLvl=uLevel;
 float act=clamp(s.x+s.y+s.z+s.w,0.,1.),idle=1.-act;
 float pulse=exp(-fract(uTime*2.2)*5.);
 float pulse5=exp(-fract(uTime*2.4)*5.);
 gOm=.15*idle+.5*(1.-idle)+(-.5)*s.x+.4*s.z; // listening: по часовой
 gOm=mix(gOm,.9,s.y);
 gThink=s.y;gHead=uTime*2.;
 gBandK=mix(.9,.35+1.6*uLevel,s.x);gBandK=mix(gBandK,1.,1.-s.x);
 float dim=mix(1.,.35,idle);
 // наклон
 float tilt=.28+.08*sin(uTime*.2)+.15*s.y*sin(uTime*.7);
 vec2 pe=vec2(p.x,p.y/cos(tilt*.3));
 float r=length(pe),th=atan(pe.y,pe.x);
 float breath=1.+.01*sin(uTime*.7)*idle;
 float a=.06*breath*(1.+.18*uLevel*(1.+.5*s.z));
 float Rc=.30+.012*uLevelSlow+.01*pulse*s.w;
 float d=r-Rc;
 float ad=abs(d);
 float aa=1.2/m;
 float mask=smoothstep(a+aa,a-aa,ad);
 vec2 rad=pe/max(r,1e-4);
 float h=sqrt(max(a*a-d*d,0.));
 vec3 n=normalize(vec3(d/a*rad,h/a));
 vec3 V=vec3(0,0,-1);
 float disp=.012*(.6+uLevel)*(1.+.6*s.y)*(1.+2.*s.w*pulse);
 // свет сквозь стекло: преломление, по каналам разные IOR
 vec3 inside=vec3(0);
 float iors[3];iors[0]=1./1.43;iors[1]=1./1.45;iors[2]=1./1.47;
 for(int c=0;c<3;c++){
  vec3 rf=refract(V,n,iors[c]);
  vec2 q=pe+rf.xy*a*1.6;
  float L=field(q,float(c)*.12);
  inside[c]=L;
 }
 vec3 tint=mix(uCol,vec3(1.),.0);
 vec3 glassLight=inside*vec3(mix(uCol.r,uCol2.r,.0),mix(uCol.g,uCol2.g,.0),mix(uCol.b,uCol2.b,.0));
 // горячие точки в uCol2
 float hotp=pow(max(inside.g-.9,0.),1.5);
 inside=mix(vec3((inside.r+inside.g+inside.b)/3.),inside,.35);
 inside=pow(inside,vec3(1.7))*1.3;
 glassLight=inside*uCol*.85+uCol2*hotp*.5+inside*uCol2*.12;
 float thick=h*2.;
 vec3 absorb=exp(-thick*(1.-clamp(uCol,0.,1.))*1.8);
 glassLight*=mix(vec3(1.),absorb*1.5,.8);
 float lightGain=dim*(1.+3.*s.w*pulse5+0.)*(1.-.0);
 lightGain*=mix(1.,.15+4.*pulse5,s.w);
 glassLight*=lightGain;
 // френель и окружение
 float F=pow(1.-n.z,4.);
 vec3 R=reflect(V,n);
 vec3 envc=env(R)*(.04+.96*F);
 // радужная кайма на краю
 float edge=smoothstep(.55,1.,1.-n.z);
 vec3 rain=.5+.5*cos(TAU*(vec3(0.,.33,.67)+th/TAU*1.5+n.z*1.4));
 rain=mix(rain,uCol,.62);
 vec3 dispC=rain*edge*(.28+.5*disp/.012*.4)*dim*mix(1.,.6,s.z);
 // спекуляр
 vec3 Hd1=normalize(normalize(vec3(-.5,.6,-.6))+vec3(0,0,-1)*-1.);
 // V направлена в сцену; свет сверху-слева-спереди
 vec3 Lv1=normalize(vec3(-.45,.6,.65)),Lv2=normalize(vec3(.5,-.5,.6));
 vec3 Vv=vec3(0,0,1);
 float sp=pow(max(dot(n,normalize(Lv1+Vv)),0.),180.)*3.+pow(max(dot(n,normalize(Lv2+Vv)),0.),120.)*1.8;
 vec3 glass=uCol*.05+glassLight+envc*1.1+dispC+sp*mix(vec3(1.),uCol*.7+.3,.3);
 // тёмный глубокий центр тубы для объёма: слегка затеняем середину
 glass*=.55+.45*smoothstep(0.,1.,1.-n.z*.6);
 glass+=uCol2*pow(1.-n.z,2.5)*.5*dim+mix(uCol2,uCol,.4)*pow(1.-n.z,7.)*1.1*dim;
 vec3 col=glass*mask;
 float al=mask*.22;
 // каустика внутри диска
 float rc=Rc-a-.03-.05*uLevel*s.x;
 float cd=abs(r-rc);
 float caus=pow(max(0.,1.-cd/.02),3.)*(.5+.5*sin(th*3.+uTime*.6));
 caus*=smoothstep(Rc-a,Rc-a-.02,r)*mix(.35,1.,act)*(1.+1.5*s.x*uLevel)*(.3+.7*mix(1.,pulse5+.1,s.w));
 col+=uCol2*caus*1.2;
 // линза внутри кольца
 float inD=1.-smoothstep(Rc-a-.15,Rc-a,r);
 col+=uCol2*.06*smoothstep(Rc-a,Rc-a-.2,r)*dim*(r<Rc-a?1.:0.);
 // искра в центре
 float sr=.012+.03*uLevel*s.x+.004*sin(uTime*1.3);
 float sparkI=mix(.25,1.,act)*(1.+1.5*s.x*uLevel+s.w*pulse5*3.);
 float rr=length(p);
 col+=uCol2*.8*exp(-rr*rr/(sr*sr*1.6))*sparkI;
 col+=mix(uCol2,vec3(1.,.9,.7),.55)*.5*exp(-rr*rr/(sr*sr*.25))*sparkI;
 // лучи-звезда 6 штук при listening
 float ray=0.;
 for(int i=0;i<3;i++){
  float ang=float(i)*TAU/6.+.3;
  vec2 dr=vec2(cos(ang),sin(ang));
  float dd=abs(dot(p,vec2(-dr.y,dr.x)));
  ray+=exp(-dd/.0015)*exp(-abs(dot(p,dr))/(.04+.05*uLevel));
 }
 col+=mix(uCol2,vec3(1.),.25)*ray*.5*(s.x*uLevel*1.5+s.z*uLevel*.7);
 // внешнее свечение
 float dist=max(ad-a,0.);
 float outer=exp(-dist*16.)*.2*(mix(1.,.4,idle));
 float inner=exp(-max(Rc-a-r,0.)*16.)*.06;
 float outerGlow=outer*(1.+s.z*(1.2*uLevel*2.2))*(r>Rc?1.:0.7)*(1.-mask);
 col+=uCol*outerGlow*(.3+.7*(1.+4.*s.w*pulse5)*mix(1.,.3,s.w*(1.-pulse5)));
 col+=uCol*inner*(1.-mask)*dim*(r<Rc-a?1.:0.);
 // стеклянные волны при speaking
 float ph=fract(uTime*.9);
 for(int i=0;i<2;i++){
  float p2=fract(ph+float(i)*.5);
  float rw=Rc+a+.12*p2;
  float wv=exp(-pow((r-rw)/.0035,2.))*(1.-p2)*(1.-p2);
  col+=mix(uCol,uCol2,p2)*1.1*wv*s.z*(.5+uLevel);
 }
 // alarm: волна от удара
 float pw=exp(-pow((r-(.1+.35*(1.-pulse5)))/.006,2.))*pulse5;
 col+=uCol*pw*1.2*s.w;
 // зерно, тон-маппинг

 float Lm=dot(col,vec3(.2126,.7152,.0722));
 col=mix(col,vec3(Lm),smoothstep(1.4,3.5,Lm)*.3);
 col*=(1.-exp(-Lm*1.4))/max(Lm,1e-4);
 col/=max(1.,max(col.r,max(col.g,col.b)));
 col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,1.2);

 float g=(hash12(gl_FragCoord.xy+fract(uTime)*77.)-.5)*.015;
 float mx=max(col.r,max(col.g,col.b));
 col+=g*clamp(mx*6.,0.,1.);
 col=max(col,0.);
 al=clamp(max(al,max(col.r,max(col.g,col.b))),0.,1.);
 col=min(col,vec3(al));
 fragColor=vec4(col,al);
}
