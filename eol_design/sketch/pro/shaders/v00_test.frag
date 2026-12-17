// title: Тест | desc: проверка стенда
void main(){
 vec2 p=(gl_FragCoord.xy*2.-uRes)/min(uRes.x,uRes.y);
 float d=abs(length(p)-.5-.1*uLevel);
 float g=.01/d;
 vec3 c=mix(uCol,uCol2,.5+.5*sin(uTime+atan(p.y,p.x)))*g;
 fragColor=vec4(c,clamp(g,0.,1.));
}
