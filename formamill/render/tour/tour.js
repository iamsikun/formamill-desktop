"use strict";
/* The walk. One list of actions (ACTIONS) serves the panel, clicks, keys, links, typed words and assistants. */
(() => {
const $ = id => document.getElementById(id), cv = $("c"), D = JSON.parse($("head").textContent);
const gl = D.blobs && window.DecompressionStream && cv.getContext("webgl2", {antialias: true, alpha: false, powerPreference: "high-performance"});
if (!gl) return;                                        // the photos above stay on screen

/* ---------- words ---------- */
const LANG = {"en": 0, "zh": 1, "zh-Hant": 2}[D.language] ?? 0;
const W = Object.fromEntries(Object.entries({
  light: ["Light", "灯光", "燈光"], day: ["Day", "白天", "白天"], evening: ["Evening", "傍晚", "傍晚"], daylight: ["Daylight", "日光", "日光"],
  ceiling: ["Ceiling", "顶灯", "頂燈"], cabinet: ["Cabinets", "柜内灯带", "櫃內燈帶"], reset: ["Reset", "还原", "還原"],
  finish: ["Finishes", "饰面", "飾面"], original: ["Original", "原设计", "原設計"], compare: ["Hold to see the original", "按住查看原设计", "按住查看原設計"],
  place: ["Places", "位置", "位置"], tour: ["Play the tour", "播放漫游", "播放漫遊"], stop: ["Stop", "停止", "停止"],
  photo: ["Sharp photo when you stand still", "停下时显示高清照片", "停下時顯示高清照片"], apart: ["Take apart", "拆开查看", "拆開檢視"],
  note: ["Notes", "备注", "備註"], add: ["Add a note", "添加备注", "新增備註"], write: ["Your note", "写下备注", "寫下備註"],
  pin: ["Click the spot in the room.", "请点击房间中的位置。", "請點選房間中的位置。"], remove: ["Remove note", "删除备注", "刪除備註"],
  send: ["Send my choices", "发送我的选择", "傳送我的選擇"], file: ["This makes a small file to send back. Nothing is ordered.", "会生成一个小文件，发回即可，不会下单。", "會產生一個小檔案，傳回即可，不會下單。"],
  direct: ["Goes to the computer showing this room.", "将发送到展示此房间的电脑。", "將傳送到展示此房間的電腦。"],
  saved: ["Saved. Send the file back to your designer.", "已保存，请将文件发给设计师。", "已儲存，請將檔案傳給設計師。"], sent: ["Sent.", "已发送。", "已傳送。"], failed: ["Not sent. Is the other computer still showing the room?", "未能发送，请确认另一台电脑仍在展示。", "未能傳送，請確認另一台電腦仍在展示。"],
  hide: ["Hide panel", "隐藏面板", "隱藏面板"], show: ["Show panel", "显示面板", "顯示面板"], opening: ["Opening the room…", "正在打开房间…", "正在開啟房間…"],
  hint: ["Drag to look around. Click the floor to walk there.", "拖动环视，点击地面即可走过去。", "拖曳環視，點選地面即可走過去。"],
  say: ["Type “evening”, “walnut” or a place", "输入“傍晚”、饰面或位置名称", "輸入「傍晚」、飾面或位置名稱"],
  unknown: ["This file understands light, finishes, places and “tour”.", "可输入灯光、饰面、位置或“漫游”。", "可輸入燈光、飾面、位置或「漫遊」。"],
  asked: ["Sent to your designer.", "已发给设计师。", "已傳給設計師。"], end: ["End of the tour. Walk wherever you like.", "漫游结束，可自由走动。", "漫遊結束，可自由走動。"],
  sides: ["Before and after", "前后对比", "前後對比"], closer: ["Look closer", "近看", "近看"], original2: ["As designed", "原设计", "原設計"], chosen: ["Your choice", "您的选择", "您的選擇"],
  order: ["Available to order", "可订购", "可訂購"], idea: ["Visual idea only", "仅为效果示意", "僅為效果示意"],
  person: ["Person for scale, 1.70 m", "人物比例，1.70 米", "人物比例，1.70 公尺"], tape: ["Measure", "测量", "測量"], tape1: ["Click two points in the room.", "请点击房间中的两个点。", "請點選房間中的兩個點。"],
  tape2: ["Click the second point.", "请点击第二个点。", "請點選第二個點。"], about: ["For orientation only. Measure on site before ordering.", "仅供参考，下单前请现场测量。", "僅供參考，下單前請現場測量。"],
  sound: ["Quiet room sound", "轻微环境声", "輕微環境聲"], decor: ["Vases, bowls and books are decoration and not included.", "花瓶、碗和书籍仅为装饰，不包含在内。", "花瓶、碗和書籍僅為裝飾，不包含在內。"],
  room: ["The room. Drag to look around, use the arrow keys to walk.", "房间。拖动环视，用方向键走动。", "房間。拖曳環視，用方向鍵走動。"], plan: ["Floor plan", "平面图", "平面圖"],
}).map(([k, v]) => [k, v[LANG]]));

/* ---------- state ---------- */
const G = D.grid, calm = matchMedia("(prefers-reduced-motion:reduce)").matches, phone = matchMedia("(pointer:coarse)").matches;
const DAY = D.moods[0].levels, EVE = (D.moods[1] || D.moods[0]).levels, two = D.moods.length > 1, rad = Math.PI / 180, hyp = Math.hypot;
const HAS = ["daylight", "ceiling", "cabinet"].map(k => "L" + k in D.blobs);
const lerp = (a, b, t) => a + (b - a) * t, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), ease = t => t < .5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
const S = {x: 0, y: 0, z: D.room[2] + 1.55, yaw: 0, pitch: -5, fov: 60, w: [...DAY], fin: D.surfaces.map(() => -1), photo: true, k: 0, place: -1, path: null,
  vx: 0, vy: 0, vyaw: 0, vpitch: 0, keys: new Set, tour: null, hold: false, glow: 0, warm: 0, apart: 0, notes: [], pinning: false, zoom: 60, cut: null, person: null, tape: null, sound: null, ao: !matchMedia("(pointer:coarse)").matches, slow: 0};
let need = true, last = 0, still = 0, ready = false;

/* ---------- shaders ---------- */
const COMMON = `#version 300 es
precision highp float;precision highp sampler2DArray;precision highp sampler2D;
uniform sampler2DArray LM;uniform sampler2D RD,RC,RB,SKY,T,TX,PH0,PH1;uniform vec3 eye,ls,rs,w1,w0a,w0b;uniform float sky,expo,mood,pk;uniform vec3 pe,pf,pr,pu;uniform vec2 has;uniform vec4 at[16];uniform vec3 lo,hi;uniform float win;
/* The view outside is held back only as far as it is too bright, so an evening window is not black. */
float held(float x){return x*min(1.,win/max(x,1e-3));}
vec3 enc(vec3 x){return mix(12.92*x,1.055*pow(max(x,vec3(1e-9)),vec3(1./2.4))-.055,step(.0031308,x));}
vec3 dec(vec3 x){return mix(x/12.92,pow((x+.055)/1.055,vec3(2.4)),step(.04045,x));}
vec3 curve(vec3 x){x*=.72;return (x*(2.51*x+.03))/(x*(2.43*x+.59)+.14);}
vec3 undo(vec3 y){y=min(y,vec3(.985));vec3 a=2.51-2.43*y,b=.03-.59*y,c=-.14*y;return (-b+sqrt(max(b*b-4.*a*c,0.)))/(2.*a)/.72;}
vec2 oct(vec3 d){d/=abs(d.x)+abs(d.y)+abs(d.z);float t=max(-d.z,0.);return (d.xy+vec2(d.x>=0.?t:-t,d.y>=0.?t:-t))*.5+.5;}
vec3 sq(vec3 c){return pow(c,vec3(2.2));}
vec3 hdr(vec3 c){c=min(pow(c,vec3(2.2)),vec3(.98));return c/(1.-c);}
vec3 show(vec3 c){float n=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));return enc(clamp(curve(max(c,0.)),0.,1.))+(n-.5)/255.;}
vec3 skyc(vec3 d,vec3 w){return sq(texture(SKY,oct(d)).rgb)*sky*w.x*expo;}
/* Reflections: the two nearest of 16 small all-round pictures, bent to the walls of the room. One sharp sheet, two soft ones beside it. */
void probe(vec3 p,vec3 r,float level,out vec3 a,out vec3 b,out vec3 c){
  a=b=c=vec3(0);vec3 inv=1./r,q=max((lo-p)*inv,(hi-p)*inv);float t=max(min(q.x,min(q.y,q.z)),.1);vec3 h=p+r*t;float b0=0.,b1=0.;int i0=0,i1=0;
  for(int i=0;i<16;i++){vec3 e=at[i].xyz-p;float g=1./(dot(e,e)*dot(e,e)+.02);if(g>b0){b1=b0;i1=i0;b0=g;i0=i;}else if(g>b1){b1=g;i1=i;}}
  for(int k=0;k<2;k++){int i=k==0?i0:i1;float g=(k==0?b0:b1)/(b0+b1);float e=level<.5?.002:.006;vec2 u=(vec2(i%4,i/4)+clamp(oct(normalize(h-at[i].xyz)),e,1.-e))*.25;u=level<.5?vec2(u.x*.75,u.y):vec2(.75+u.x*.25,(u.y+level-1.)/3.);
    a+=g*hdr(textureLod(RD,u,0.).rgb);b+=g*hdr(textureLod(RC,u,0.).rgb);c+=g*hdr(textureLod(RB,u,0.).rgb);}
  a*=rs.x;b*=rs.y;c*=rs.z;}
/* Where a point of the room lies in the photo taken here. z fades out at the photo's edge. */
vec3 photo(vec3 p){vec3 d=p-pe;float z=dot(d,pf);vec2 q=vec2(dot(d,pr),dot(d,pu))/max(z,1e-4)/vec2(1.3,.78);
  return vec3(vec2(q.x,-q.y)*.5+.5,z>0.?1.-smoothstep(.93,.995,max(abs(q.x),abs(q.y))):0.);}
`;
const MOVE = `uniform sampler2D MV;uniform float apart;vec3 away(float id){if(apart<=0.)return vec3(0);vec4 m=texelFetch(MV,ivec2(int(id*65535.+.5),0),0);return m.xyz*smoothstep(0.,1.,clamp(apart*1.6-m.w*.6,0.,1.));}`;
const VS = `#version 300 es
layout(location=0)in vec4 p;layout(location=1)in vec3 n;layout(location=2)in vec2 u;layout(location=3)in vec2 a;layout(location=4)in vec4 b0;layout(location=5)in vec4 b1;layout(location=6)in vec4 b2;
uniform mat4 m;uniform vec3 plo,psp;uniform vec4 ur;${MOVE}out vec2 U,A;out vec3 W,N;out vec4 X,Y,Z;flat out float I;
void main(){W=plo+p.xyz*psp+away(p.w);N=n;U=ur.xy+u*ur.zw;A=a;X=b0;Y=b1;Z=b2;I=p.w*65535.;gl_Position=m*vec4(W,1);}`;
const FS = COMMON + `in vec2 U,A;in vec3 W,N;in vec4 X,Y,Z;flat in float I;uniform vec4 col;uniform vec3 srf;uniform float cut,idn,glow,txs,lift,apart;uniform vec4 fin;uniform vec2 bmp;uniform sampler2D AO;uniform vec2 aos;uniform int mode;out vec4 o;
float high(vec2 d){return dot(fin.w>2.5?texture(TX,(U+d)*txs).rgb:texture(T,U+d).rgb,vec3(.3,.55,.15));}
/* Relief from the picture itself: light parts stand a little higher. It fades by itself where the picture gets small. */
vec3 rough(vec3 n,out float shade){float h=high(vec2(0)),a=(high(dFdx(U))-h)*bmp.x*3.,b=(high(dFdy(U))-h)*bmp.x*3.;vec3 x=dFdx(W),y=dFdy(W),p=cross(y,n),q=cross(n,x);float d=dot(x,p);
  vec3 g=sign(d)*(a*p+b*q)/max(abs(d),1e-12);g*=min(1.,.4/max(length(g),1e-6));vec3 m=normalize(n-g);shade=1.+.55*(m.z-n.z)-.5*dot(g,g);return m;}
vec3 lit(vec3 al,vec3 f,vec3 w,vec3 l0,vec3 l1,vec3 l2,vec3 s0,vec3 s1,vec3 s2){return (al*(1.-srf.y)*(l0*w.x+l1*w.y+l2*w.z+lift*apart)+f*(s0*w.x+s1*w.y+s2*w.z))*expo;}
void main(){
  vec4 t=col.a>0.?vec4(col.rgb,1):texture(T,U);if(cut>0.&&t.a<.5)discard;
  if(mode==1){float z=length(W-eye)*512.,j=floor(I+.5);o=vec4(idn/255.,floor(z/256.)/255.,mod(z,256.)/255.,1);return;}
  if(mode==2){float j=floor(I+.5);o=vec4(floor(j/256.)/255.,mod(j,256.)/255.,0,1);return;}
  vec3 a0=col.a>0.?col.rgb:dec(t.rgb),a=a0;if(fin.w>2.5)a=dec(texture(TX,U*txs).rgb);else if(fin.w>1.5)a=fin.rgb;else if(fin.w>.5)a=min(a0*fin.rgb,vec3(.88));
  vec3 l0,l1,l2;if(Z.y>.5){l0=X.rgb;l1=vec3(X.a,Y.rg);l2=vec3(Y.ba,Z.r);}else{l0=texture(LM,vec3(A,0)).rgb;l1=texture(LM,vec3(A,1)).rgb;l2=texture(LM,vec3(A,2)).rgb;}
  l0=sq(l0)*ls.x;l1=sq(l1)*ls.y;l2=sq(l2)*ls.z;
  vec3 v=normalize(eye-W),n=normalize(N);float nv=dot(n,v);if(nv<0.){n=-n;nv=-nv;}
  if(bmp.x>0.&&(col.a<=0.||fin.w>2.5)){float k;n=rough(n,k);nv=max(dot(n,v),.02);l0*=k;l1*=k;l2*=k;}
  vec3 r=reflect(-v,n);r+=step(abs(r),vec3(1e-4))*1e-4;
  vec3 s0=vec3(0),s1=s0,s2=s0;float ro=srf.x;if(bmp.y>0.&&(col.a<=0.||fin.w>2.5))ro=clamp(ro+bmp.y*4.*(.5-high(vec2(0))),.03,1.);if(srf.z>0.)probe(W,r,srf.x<.2?0.:srf.x<.36?1.:2.,s0,s1,s2);
  vec4 c0=vec4(-1,-.0275,-.572,.022)*ro+vec4(1,.0425,1.04,-.04);float a4=min(c0.x*c0.x,exp2(-9.28*nv))*c0.x+c0.y;vec2 ab=vec2(-1.04,1.04)*a4+c0.zw;
  vec3 F=mix(vec3(.08*srf.z),a,srf.y)*ab.x+ab.y,F0=mix(vec3(.08*srf.z),a0,srf.y)*ab.x+ab.y,now=lit(a,F,w1,l0,l1,l2,s0,s1,s2);
  vec3 bare=now;if(aos.x>0.){vec2 g=gl_FragCoord.xy*aos;now*=.25*(textureLod(AO,g+aos*vec2(1.5,.5),0.).r+textureLod(AO,g+aos*vec2(-.5,1.5),0.).r+textureLod(AO,g+aos*vec2(-1.5,-.5),0.).r+textureLod(AO,g+aos*vec2(.5,-1.5),0.).r);}
  /* The photo, changed by as much as the walk changed since it was taken. A new wood brings its own grain, so it stays as walked. */
  if(pk>0.&&fin.w<2.5){vec3 q=photo(W);if(q.z>0.){vec3 P=vec3(0);float g=1e-3;
    if(has.x>0.&&mood<1.)P+=(1.-mood)*undo(dec(texture(PH0,q.xy).rgb))*clamp((bare+g)/(lit(a0,F0,w0a,l0,l1,l2,s0,s1,s2)+g),.02,6.);
    if(has.y>0.&&mood>0.)P+=mood*undo(dec(texture(PH1,q.xy).rgb))*clamp((bare+g)/(lit(a0,F0,w0b,l0,l1,l2,s0,s1,s2)+g),.02,6.);
    now=mix(now,P,pk*q.z);}}
  o=vec4(mix(show(now),vec3(.22,.76,.70),glow*.34),1);}`;
const GV = `#version 300 es
layout(location=0)in vec4 p;layout(location=1)in vec4 n;uniform mat4 m;uniform vec3 plo,psp;${MOVE}out vec3 W,N;out float K;void main(){W=plo+p.xyz*psp+away(p.w);N=n.xyz;K=n.w;gl_Position=m*vec4(W,1);}`;
const GF = COMMON + `in vec3 W,N;in float K;out vec4 o;void main(){
  vec3 v=normalize(eye-W),n=normalize(N);float nv=abs(dot(n,v));vec3 r=reflect(-v,n);r+=step(abs(r),vec3(1e-4))*1e-4;
  float F=.017+.983*pow(1.-nv,5.),level=smoothstep(.5,.8,abs(n.z)),Kt=mix(mix(1.,K,.15),K*K*.7,level);F=min(2.*F/(1.+F),mix(.22,.07,level));
  vec3 a,b,c;probe(W,r,0.,a,b,c);vec3 e=curve((a*w1.x+b*w1.y+c*w1.z*.6)*expo*F*.65);e/=1.+1.2*dot(e,vec3(.3,.6,.1));float k=1.-pk*photo(W).z;
  /* On something bright a reflection hardly shows, so what is behind gives way to it. */
  vec3 g=min(enc(clamp(e,0.,1.)),e*1.5);o=vec4(g*k,mix(1.,pow((1.-F*.5)*Kt,.45)*(1.-max(g.r,max(g.g,g.b))),k));}`;
const LV = `#version 300 es
layout(location=0)in vec4 p;uniform mat4 m;out vec3 W;out float K;void main(){W=p.xyz;K=p.w;gl_Position=m*vec4(p.xyz,1);}`;
const LF = COMMON + `in vec3 W;in float K;out vec4 o;void main(){float w=K<1.5?w1.y:w1.z;vec3 c=(K<1.5?vec3(1.,.93,.83):vec3(1.,.86,.68))*w*6.;o=vec4(show(c),1.-pk*photo(W).z);if(o.a<.01)discard;}`;
const BV = `#version 300 es
out vec2 q;void main(){q=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);gl_Position=vec4(q,.99999,1);}`;
const BF = COMMON + `in vec2 q;uniform vec3 fw,rt,up;out vec4 o;void main(){vec3 d=normalize(fw+rt*q.x+up*q.y),c=skyc(d,w1)*min(1.,win/max(w1.x,1e-3));
  if(pk>0.){vec3 f=photo(eye+d*40.);if(f.z>0.){vec3 P=(1.-mood)*undo(dec(texture(PH0,f.xy).rgb))*(has.x>0.?held(w1.x)/max(held(w0a.x),1e-3):0.)+mood*undo(dec(texture(PH1,f.xy).rgb))*(has.y>0.?held(w1.x)/max(held(w0b.x),1e-3):0.);c=mix(c,P,pk*f.z);}}
  o=vec4(show(c),1);}`;
/* Rounded edges: a strip on both sides of each edge that turns from one face to the other. Far away it stays one pixel wide and gets fainter. */
const EV = `#version 300 es
layout(location=0)in vec3 a;layout(location=1)in vec3 b;layout(location=2)in vec4 n1;layout(location=3)in vec3 n2;uniform mat4 m;uniform vec3 plo,psp,eye;uniform float px;out vec3 W,N;out float K;
void main(){int i=gl_VertexID%6;bool one=gl_VertexID<6,far=i==1||i==2||i==4,side=i==2||i==4||i==5;vec3 P=plo+(far?b:a)*psp,p=normalize(n1.xyz),q=normalize(n2),f=one?p:q,g=one?q:p;
  float r=n1.w*127e-4,w=max(r,px*length(P-eye));K=min(1.,r/w);W=P+(side?normalize(dot(f,g)*f-g)*w:vec3(0));N=side?f:normalize(p+q);gl_Position=m*vec4(W+f*2e-4,1);}`;
const EF = COMMON + `in vec3 W,N;in float K;out vec4 o;void main(){vec3 v=normalize(eye-W),n=normalize(N);float nv=dot(n,v);if(nv<.02)discard;vec3 r=reflect(-v,n);r+=step(abs(r),vec3(1e-4))*1e-4;
  vec3 a,b,c;probe(W,r,1.,a,b,c);float F=.045+.955*pow(1.-nv,5.);o=vec4(curve((a*w1.x+b*w1.y+c*w1.z)*expo*F)*K*.8*(1.-pk*photo(W).z),0);}`;
/* Contact shadows: how much of the nearest 14 cm around a point is filled. Half the size of the picture. */
const AV = `#version 300 es
layout(location=0)in vec4 p;uniform mat4 m;uniform vec3 plo,psp;${MOVE}void main(){gl_Position=m*vec4(plo+p.xyz*psp+away(p.w),1);}`;
const AF = `#version 300 es
precision mediump float;out vec4 o;void main(){o=vec4(1);}`;
const OF = `#version 300 es
precision highp float;precision highp sampler2D;in vec2 q;uniform sampler2D DP;uniform vec2 tn;out vec4 o;
vec3 at(vec2 u){float d=textureLod(DP,u,0.).r*2.-1.,z=2.*.06*90./(90.06-d*89.94);return vec3((u*2.-1.)*tn*z,-z);}
void main(){vec2 u=q*.5+.5;vec3 p=at(u);if(p.z<-14.){o=vec4(1);return;}
  vec2 e=1./vec2(textureSize(DP,0));vec3 l=p-at(u-vec2(e.x,0)),r=at(u+vec2(e.x,0))-p,d=p-at(u-vec2(0,e.y)),t=at(u+vec2(0,e.y))-p,n=normalize(cross(abs(l.z)<abs(r.z)?l:r,abs(d.z)<abs(t.z)?d:t));
  float turn=6.283*fract(52.9829189*fract(dot(floor(gl_FragCoord.xy),vec2(.06711056,.00583715)))),R=.14,s=0.,k=.5*R/-p.z;
  for(int i=0;i<12;i++){float a=turn+float(i)*2.399963,f=sqrt((float(i)+.5)/12.);vec3 h=at(u+vec2(cos(a),sin(a))*f*k/tn)-p;float m=length(h);s+=max(dot(h,n)/max(m,1e-4)-.12,0.)*clamp(1.-m/R,0.,1.);}
  o=vec4(vec3(clamp(1.-s*.24,.45,1.)),1);}`;
/* A person for scale, drawn flat: 1.70 m. */
const HV = `#version 300 es
uniform mat4 m;uniform vec3 foot,rt;out vec2 q;out vec3 W;void main(){vec2 c=vec2(gl_VertexID==1||gl_VertexID==2||gl_VertexID==4,gl_VertexID==2||gl_VertexID==4||gl_VertexID==5);q=vec2(c.x-.5,c.y*1.75);W=foot+rt*q.x+vec3(0,0,q.y);gl_Position=m*vec4(W,1);}`;
const HF = `#version 300 es
precision highp float;in vec2 q;in vec3 W;out vec4 o;float bar(vec2 p,vec2 a,vec2 b,float r,float s){vec2 d=b-a;float t=clamp(dot(p-a,d)/dot(d,d),0.,1.);return length(p-a-d*t)-mix(r,s,t);}
float both(float a,float b,float k){float h=clamp(.5+.5*(b-a)/k,0.,1.);return mix(b,a,h)-k*h*(1.-h);}
/* Standing at ease in ordinary clothes: weight on one leg, one arm bent. Parts melt together, so it reads as a person. */
void main(){vec2 p=q-vec2(.01,0);float d=length((p-vec2(.005,1.595))*vec2(1.28,1.))-.108;d=both(d,bar(p,vec2(.005,1.5),vec2(0,1.38),.045,.07),.03);
  float body=bar(p,vec2(-.09,1.33),vec2(-.05,1.02),.085,.09);body=both(body,bar(p,vec2(.09,1.33),vec2(.05,1.02),.085,.09),.06);body=both(body,bar(p,vec2(0,1.0),vec2(0,.86),.135,.145),.06);
  float leg=both(bar(p,vec2(-.065,.86),vec2(-.085,.08),.092,.05),bar(p,vec2(.07,.86),vec2(.125,.08),.09,.05),.02);leg=both(leg,both(bar(p,vec2(-.09,.035),vec2(-.125,.03),.036,.03),bar(p,vec2(.13,.035),vec2(.185,.03),.036,.03),.01),.03);
  float arm=both(bar(p,vec2(-.165,1.33),vec2(-.215,1.07),.052,.043),bar(p,vec2(-.215,1.07),vec2(-.205,.82),.042,.032),.03);arm=min(arm,both(bar(p,vec2(.165,1.33),vec2(.235,1.08),.052,.043),bar(p,vec2(.235,1.08),vec2(.13,.95),.042,.034),.03));
  d=both(d,both(both(body,leg,.05),arm,.025),.03);
  float a=1.-smoothstep(0.,fwidth(d)*1.5,d);if(a<.02)discard;o=vec4(mix(vec3(.30,.33,.35),vec3(.44,.47,.49),smoothstep(0.,1.7,q.y)),a*.92);}`;
const UNITS = ["T", "LM", "RD", "RC", "RB", "SKY", "PH0", "PH1", "TX", "MV", "AO", "DP"], P = {};
function program(v, f) {
  const p = gl.createProgram(), u = {};
  for (const [kind, text] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) {
    const s = gl.createShader(kind);
    gl.shaderSource(s, text); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p));
  for (let i = 0, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i < n; i++) {
    const a = gl.getActiveUniform(p, i).name;
    u[a.replace("[0]", "")] = gl.getUniformLocation(p, a);
  }
  gl.useProgram(p);
  UNITS.forEach((k, i) => u[k] && gl.uniform1i(u[k], i));
  return {p, u};
}

/* ---------- loading ---------- */
const B = D.blobs, tex = [], photos = D.places.map(() => [null, null]), loaded = t => t && t !== "wait";
let rooms, panes, lamps, rims, white, paneCount, sharp = null, small = null;
const samples = {};
async function bytes(id) {
  if (D.files) return new Uint8Array(await (await fetch(D.files[id])).arrayBuffer());
  const raw = atob($(id).textContent), a = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) a[i] = raw.charCodeAt(i);
  $(id).remove();
  return a;
}
const unzip = async a => new Uint8Array(await new Response(new Blob([a]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
function texture(image, unit, {repeat, mips} = {}) {
  const t = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
  if (mips) { gl.generateMipmap(gl.TEXTURE_2D); if (sharp) gl.texParameterf(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 8); }
  else gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  if (!repeat) for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
  return t;
}
async function load() {
  sharp = gl.getExtension("EXT_texture_filter_anisotropic");
  const [zipped, pic] = await Promise.all([bytes("geo"), bytes("pic")]), geo = await unzip(zipped), at = n => geo.subarray(B[n][0], B[n][0] + B[n][1]);
  const picture = name => { const [f, n] = B[name]; return createImageBitmap(new Blob([pic.subarray(f - D.geo, f - D.geo + n)], {type: "image/webp"}), {colorSpaceConversion: "none", premultiplyAlpha: "none"}); };
  P.main = program(VS, FS); P.glass = program(GV, GF); P.lamp = program(LV, LF); P.back = program(BV, BF); P.edge = program(EV, EF); P.deep = program(AV, AF); P.near = program(BV, OF); P.human = program(HV, HF);
  const buffer = d => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); };
  const field = (loc, n, type, norm, stride = 0, off = 0) => { gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, type, norm, stride, off); };
  const index = d => { gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, d, gl.STATIC_DRAW); };
  const layout = () => { const v = gl.createVertexArray(); gl.bindVertexArray(v); return v; };
  rooms = layout();
  buffer(at("p")); field(0, 4, gl.UNSIGNED_SHORT, true); buffer(at("n")); field(1, 3, gl.BYTE, true, 4);
  buffer(at("u")); field(2, 2, gl.UNSIGNED_SHORT, true); buffer(at("a")); field(3, 2, gl.UNSIGNED_SHORT, true);
  buffer(at("b")); for (let i = 0; i < 3; i++) field(4 + i, 4, gl.UNSIGNED_BYTE, true, 12, 4 * i);
  index(at("i"));
  panes = layout(); buffer(at("gp")); field(0, 4, gl.UNSIGNED_SHORT, true); buffer(at("gn")); field(1, 4, gl.BYTE, true); index(at("gi")); paneCount = B.gi[1] / 4;
  lamps = layout(); buffer(at("lp")); field(0, 4, gl.FLOAT, false);
  const quads = []; for (let i = 0; i < D.lamps; i++) quads.push(4 * i, 4 * i + 1, 4 * i + 2, 4 * i, 4 * i + 2, 4 * i + 3);
  index(new Uint32Array(quads));
  rims = layout(); buffer(at("ep")); field(0, 3, gl.UNSIGNED_SHORT, true, 12, 0); field(1, 3, gl.UNSIGNED_SHORT, true, 12, 6); buffer(at("en")); field(2, 4, gl.BYTE, true, 8, 0); field(3, 3, gl.BYTE, true, 8, 4);
  for (let i = 0; i < 4; i++) gl.vertexAttribDivisor(i, 1);
  gl.bindVertexArray(null);
  const names = ["daylight", "ceiling", "cabinet"], stored = await Promise.all(names.map((n, i) => HAS[i] ? picture("L" + n) : null));
  gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, gl.createTexture()); gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 1, gl.RGBA8, ...D.page, 3);
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
  stored.forEach((im, i) => im && gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, i, ...D.page, 1, gl.RGBA, gl.UNSIGNED_BYTE, im));
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D_ARRAY, k, v);
  const dot = () => new ImageData(new Uint8ClampedArray([0, 0, 0, 255]), 1, 1);
  (await Promise.all(names.map((n, i) => HAS[i] ? picture("R" + n) : dot()))).forEach((im, i) => texture(im, 2 + i));
  texture(await picture("sky"), 5); white = texture(dot(), 6);
  for (const unit of [7, 8]) { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, white); }
  gl.activeTexture(gl.TEXTURE9); gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  const moves = D.moves.length ? D.moves : [[0, 0, 0, 0]];
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, moves.length, 1, 0, gl.RGBA, gl.FLOAT, new Float32Array(moves.flat()));
  for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST);
  await Promise.all(Object.keys(B).filter(k => /^t\d+$/.test(k)).map(async k => { const im = await picture(k); const n = +k.slice(1); tex[n] = texture(im, 0, {repeat: true, mips: true}); if (offered.has(n)) { const c = samples[n] = make("canvas", {width: 288, height: 144}), e = Math.min(1, offered.get(n) * im.width / 288); c.getContext("2d").drawImage(im, 0, 0, Math.min(im.width, 288 * e), Math.min(im.height, 144 * e), 0, 0, 288, 144); } im.close(); }));
  cards();
  for (const {p, u} of Object.values(P)) {
    gl.useProgram(p);
    const f3 = (n, v) => u[n] && gl.uniform3f(u[n], ...v), f1 = (n, v) => u[n] && gl.uniform1f(u[n], v);
    f3("plo", D.lo); f3("psp", D.span); f3("ls", D.light); f3("rs", D.probe); f1("sky", D.sky); f1("expo", 2 ** D.stop); f3("w0a", DAY); f3("w0b", EVE);
    f3("lo", D.room.slice(0, 3)); f3("hi", D.room.slice(3)); f1("lift", D.lift); f1("win", D.window);
    if (u.at) gl.uniform4fv(u.at, D.at.flatMap(a => [...a, 0]));
  }
  gl.enable(gl.DEPTH_TEST);
  ready = true;
}
/* Photos are the same pictures the page shows without scripts. Only those near you stay in memory. */
async function develop(i) {
  const m0 = mood();
  for (const m of [0, 1]) {
    if (photos[i][m] || m === 0 && m0 === 1 || m === 1 && m0 === 0) continue;
    const el = document.querySelector(`[data-place="${i}"] img:nth-child(${m + 1})`);
    if (!el) continue;
    photos[i][m] = "wait";
    try { el.loading = "eager"; await el.decode(); photos[i][m] = texture(el, 6 + m); need = true; } catch { photos[i][m] = null; }
  }
  const others = photos.map((_, k) => k).filter(k => k !== i && k !== S.place && photos[k].some(loaded));
  while (others.length > (phone ? 0 : 2)) { const k = others.shift(); photos[k] = photos[k].map(t => { if (loaded(t)) gl.deleteTexture(t); return t === "wait" ? t : null; }); }
}

/* ---------- drawing ---------- */
const dir = (y = S.yaw, p = S.pitch) => [Math.cos(y * rad) * Math.cos(p * rad), Math.sin(y * rad) * Math.cos(p * rad), Math.sin(p * rad)];
const right = (y = S.yaw) => [Math.sin(y * rad), -Math.cos(y * rad), 0], cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const wide = () => cv.clientWidth || 1, tall = () => cv.clientHeight || 1, fov = () => wide() >= tall() ? S.fov : Math.min(74, S.fov * 1.2);
const off = (a, b) => hyp(...a.map((v, i) => HAS[i] ? v - b[i] : 0));
/* 0 uses the day photo, 1 the evening one. Whichever is closer to the light on now needs the least correction. */
const mood = () => { if (!two) return 0; const a = off(S.w, DAY), b = off(S.w, EVE); return a < 1e-3 ? 0 : b < 1e-3 ? 1 : clamp((a / (a + b) - .3) / .4, 0, 1); };
const linear = h => [1, 3, 5].map(i => { const v = parseInt(h.slice(i, i + 2), 16) / 255; return v < .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
function matrix() {
  const f = dir(), r = right(), u = cross(r, f), e = [S.x, S.y, S.z], d = a => -(a[0] * e[0] + a[1] * e[1] + a[2] * e[2]), q = 1 / Math.tan(fov() * rad / 2), a = cv.width / cv.height, n = .06, z = 90;
  const V = [r, u, f.map(x => -x)].map(v => [...v, d(v)]), O = [V[0].map(x => x * q / a), V[1].map(x => x * q), V[2].map((x, i) => x * (z + n) / (n - z) + (i === 3 ? 2 * z * n / (n - z) : 0)), V[2].map(x => -x)], m = [];
  for (let c = 0; c < 4; c++) for (let i = 0; i < 4; i++) m.push(O[i][c]);
  return m;
}
/* Depth once more at half size, then how filled the space near each point is. */
function crevices(M) {
  const w = Math.max(1, cv.width >> 1), h = Math.max(1, cv.height >> 1), flat = (unit, kind, form, type, how) => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, kind, w, h, 0, form, type, null); for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, how); for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); return t; };
  if (!small || small.w !== w || small.h !== h) {
    if (small) { gl.deleteTexture(small.d); gl.deleteTexture(small.c); gl.deleteFramebuffer(small.a); gl.deleteFramebuffer(small.b); }
    small = {w, h, d: flat(11, gl.DEPTH_COMPONENT24, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, gl.NEAREST), c: flat(10, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, gl.LINEAR), a: gl.createFramebuffer(), b: gl.createFramebuffer()};
    gl.bindFramebuffer(gl.FRAMEBUFFER, small.a); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, small.d, 0); gl.drawBuffers([gl.NONE]);
    gl.bindFramebuffer(gl.FRAMEBUFFER, small.b); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, small.c, 0);
  }
  gl.viewport(0, 0, w, h); gl.activeTexture(gl.TEXTURE10); gl.bindTexture(gl.TEXTURE_2D, white);      // never read what is being written
  gl.bindFramebuffer(gl.FRAMEBUFFER, small.a); gl.clear(gl.DEPTH_BUFFER_BIT);
  let {p, u} = P.deep;
  gl.useProgram(p); gl.uniformMatrix4fv(u.m, false, M); gl.uniform1f(u.apart, S.apart); gl.bindVertexArray(rooms); gl.enable(gl.CULL_FACE);
  for (const r of D.rows) if (!r.cut) gl.drawElements(gl.TRIANGLES, r.n, gl.UNSIGNED_INT, 4 * r.f);
  gl.disable(gl.CULL_FACE); gl.bindFramebuffer(gl.FRAMEBUFFER, small.b); ({p, u} = P.near); gl.useProgram(p);
  const q = Math.tan(fov() * rad / 2); gl.uniform2f(u.tn, q * cv.width / cv.height, q);
  gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.enable(gl.DEPTH_TEST);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.activeTexture(gl.TEXTURE10); gl.bindTexture(gl.TEXTURE_2D, small.c);
}
function choice(row) { const t = row.k ? D.surfaces[row.k - 1] : null, n = t && !S.hold ? S.fin[t.id] : -1; return n >= 0 ? t.choices[n] : null; }
function draw(mode = 0) {
  const M = matrix(), dark = !mode && S.ao;
  if (dark) crevices(M);
  if (mode || S.cut === null) return paint(mode, M, dark);
  const held = S.hold, x = Math.round(S.cut * cv.width);  // the same view twice, original at the left
  gl.enable(gl.SCISSOR_TEST);
  gl.scissor(0, 0, x, cv.height); S.hold = true; paint(0, M, dark);
  gl.scissor(x, 0, cv.width - x, cv.height); S.hold = held; paint(0, M, dark);
  gl.disable(gl.SCISSOR_TEST);
}
function paint(mode, M, dark) {
  const spot = D.places[S.place], own = photos[S.place], shown = !mode && S.photo && S.k > 0 && spot && !S.apart && own.some(loaded);
  gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(.45, .42, .38, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  let m = mood();
  if (shown) { if (!loaded(own[1])) m = 0; else if (!loaded(own[0])) m = 1; own.forEach((t, i) => { gl.activeTexture(gl.TEXTURE6 + i); gl.bindTexture(gl.TEXTURE_2D, loaded(t) ? t : white); }); }
  const use = k => {
    const {p, u} = P[k];
    gl.useProgram(p);
    u.m && gl.uniformMatrix4fv(u.m, false, M); u.eye && gl.uniform3f(u.eye, S.x, S.y, S.z); u.w1 && gl.uniform3f(u.w1, ...S.w);
    u.pk && gl.uniform1f(u.pk, shown ? S.k * S.k * (3 - 2 * S.k) : 0); u.mood && gl.uniform1f(u.mood, m); u.apart && gl.uniform1f(u.apart, S.apart);
    if (shown && u.pe) { gl.uniform3f(u.pe, ...spot.eye); gl.uniform3f(u.pf, ...spot.f); gl.uniform3f(u.pr, ...spot.r); gl.uniform3f(u.pu, ...cross(spot.r, spot.f)); u.has && gl.uniform2f(u.has, ...own.map(t => loaded(t) ? 1 : 0)); }
    return u;
  };
  if (!mode) {
    const u = use("back"), f = dir(), r = right(), up = cross(r, f), q = Math.tan(fov() * rad / 2), a = cv.width / cv.height;
    gl.uniform3f(u.fw, ...f); gl.uniform3f(u.rt, ...r.map(x => x * q * a)); gl.uniform3f(u.up, ...up.map(x => x * q));
    gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.enable(gl.DEPTH_TEST);
  }
  const u = use("main");
  gl.uniform1i(u.mode, mode); gl.uniform2f(u.aos, ...(dark ? [1 / cv.width, 1 / cv.height] : [0, 0])); gl.bindVertexArray(rooms); gl.enable(gl.CULL_FACE);
  for (const r of D.rows) {
    const c = mode ? null : choice(r);
    if (r.cut) gl.disable(gl.CULL_FACE);
    gl.uniform4f(u.ur, ...r.u); gl.uniform3f(u.srf, ...(c && c.s || r.s)); gl.uniform2f(u.bmp, ...(mode ? [0, 0] : c && c.b || (c && c.paint ? [0, 0] : r.b || [0, 0]))); gl.uniform1f(u.cut, r.cut || 0); gl.uniform1f(u.idn, r.k || 0); gl.uniform1f(u.glow, r.k && r.k === S.glow ? S.warm : 0);
    if (c && "t" in c) { gl.activeTexture(gl.TEXTURE8); gl.bindTexture(gl.TEXTURE_2D, tex[c.t]); gl.uniform1f(u.txs, r.m / c.m); }
    gl.uniform4f(u.fin, ...(!c ? [0, 0, 0, 0] : "t" in c ? [0, 0, 0, 3] : c.paint ? [...linear(c.paint), 2] : [...c.stain, 1]));
    gl.activeTexture(gl.TEXTURE0);
    if ("t" in r) { gl.bindTexture(gl.TEXTURE_2D, tex[r.t]); gl.uniform4f(u.col, 0, 0, 0, 0); } else gl.uniform4f(u.col, ...r.c, 1);
    gl.drawElements(gl.TRIANGLES, r.n, gl.UNSIGNED_INT, 4 * r.f);
    if (r.cut) gl.enable(gl.CULL_FACE);
  }
  gl.disable(gl.CULL_FACE);
  if (!mode) {
    gl.enable(gl.BLEND); gl.depthMask(false);
    if (D.edges && !S.apart) { const u = use("edge"); gl.uniform1f(u.px, 1.1 * Math.tan(fov() * rad / 2) / cv.height); gl.blendFunc(gl.ONE, gl.ONE); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-1, -6); gl.bindVertexArray(rims); gl.drawArraysInstanced(gl.TRIANGLES, 0, 12, D.edges); gl.disable(gl.POLYGON_OFFSET_FILL); }
    if (S.person) { const u = use("human"), f = dir(Math.atan2(S.person[1] - S.y, S.person[0] - S.x) / rad, 0); gl.uniform3f(u.foot, ...S.person, D.room[2]); gl.uniform3f(u.rt, f[1], -f[0], 0); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(true); gl.bindVertexArray(null); gl.drawArrays(gl.TRIANGLES, 0, 6); gl.depthMask(false); }
    if (D.lamps && !S.apart) { use("lamp"); gl.enable(gl.CULL_FACE); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.bindVertexArray(lamps); gl.drawElements(gl.TRIANGLES, 6 * D.lamps, gl.UNSIGNED_INT, 0); gl.disable(gl.CULL_FACE); }
    if (paneCount) { use("glass"); gl.blendFunc(gl.ONE, gl.SRC_ALPHA); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1, 8); gl.bindVertexArray(panes); gl.drawElements(gl.TRIANGLES, paneCount, gl.UNSIGNED_INT, 0); gl.disable(gl.POLYGON_OFFSET_FILL); }
    gl.depthMask(true); gl.disable(gl.BLEND);
  }
  gl.bindVertexArray(null);
}

/* ---------- the floor: where one can walk ---------- */
const open = new Uint8Array(G.w * G.h);
for (let i = 0; i < open.length; i++) open[i] = parseInt(G.bits.substr((i >> 3) * 2, 2), 16) >> (7 - (i & 7)) & 1;
const cell = (x, y) => [Math.floor((x - G.x) / G.c), Math.floor((y - G.y) / G.c)], middle = k => [G.x + (k % G.w + .5) * G.c, G.y + ((k / G.w | 0) + .5) * G.c];
const free = (x, y) => { const [i, j] = cell(x, y); return i >= 0 && j >= 0 && i < G.w && j < G.h && open[j * G.w + i] === 1; };
const space = new Uint8Array(open.length);              // cells of free floor around each cell, up to 4
for (let k = 0; k < open.length; k++) {
  const i = k % G.w, j = k / G.w | 0;
  let r = 0;
  grow: while (open[k] && r < 4) {
    for (let a = -r - 1; a <= r + 1; a++) for (let b = -r - 1; b <= r + 1; b++) if (i + a < 0 || j + b < 0 || i + a >= G.w || j + b >= G.h || !open[(j + b) * G.w + i + a]) break grow;
    r++;
  }
  space[k] = r;
}
function nearest(x, y) {
  let best = null, d = 1e9;
  for (let k = 0; k < open.length; k++) if (open[k]) { const p = middle(k), q = hyp(p[0] - x, p[1] - y) + (space[k] ? 0 : .15); if (q < d) { d = q; best = p; } }
  return best;
}
function clear(a, b) {
  const n = Math.ceil(hyp(b[0] - a[0], b[1] - a[1]) / .05);
  for (let i = 0; i <= n; i++) { const x = lerp(a[0], b[0], i / n || 0), y = lerp(a[1], b[1], i / n || 0), [p, q] = cell(x, y); if (!free(x, y) || space[q * G.w + p] < 1 && i > 3 && i < n - 3) return false; }
  return true;
}
function route(a, b) {
  if (!free(...a)) a = nearest(...a);
  const [i0, j0] = cell(...a), [i1, j1] = cell(...b), N = open.length, cost = new Float32Array(N).fill(1e9), from = new Int32Array(N).fill(-1), goal = j1 * G.w + i1, heap = [[0, j0 * G.w + i0]];
  const up = () => { let i = heap.length - 1; while (i && heap[i][0] < heap[i - 1 >> 1][0]) { [heap[i], heap[i - 1 >> 1]] = [heap[i - 1 >> 1], heap[i]]; i = i - 1 >> 1; } };
  const pop = () => { const top = heap[0], end = heap.pop(); if (heap.length) { heap[0] = end; for (let i = 0; ;) { let c = 2 * i + 1; if (c >= heap.length) break; if (c + 1 < heap.length && heap[c + 1][0] < heap[c][0]) c++; if (heap[i][0] <= heap[c][0]) break; [heap[i], heap[c]] = [heap[c], heap[i]]; i = c; } } return top; };
  cost[j0 * G.w + i0] = 0;
  while (heap.length) {
    const [, k] = pop();
    if (k === goal) break;
    const i = k % G.w, j = k / G.w | 0;
    for (const [da, db, l] of [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.41], [1, -1, 1.41], [-1, 1, 1.41], [-1, -1, 1.41]]) {
      const x = i + da, y = j + db, q = y * G.w + x;
      if (x < 0 || y < 0 || x >= G.w || y >= G.h || !open[q]) continue;
      const c = cost[k] + l * (1 + [2.2, .8, .25, 0, 0][space[q]]);
      if (c < cost[q] - 1e-4) { cost[q] = c; from[q] = k; heap.push([c + hyp(x - i1, y - j1), q]); up(); }
    }
  }
  if (from[goal] < 0) return null;
  const way = [b];
  for (let k = goal; from[k] >= 0;) { k = from[k]; way.unshift(middle(k)); }
  way[0] = a;
  const out = [way[0]];
  for (let at = 0; at < way.length - 1;) { let n = way.length - 1; while (n > at + 1 && !clear(way[at], way[n])) n--; out.push(way[n]); at = n; }
  return out;
}

/* ---------- moving ---------- */
const turn = a => ((a % 360) + 540) % 360 - 180;
function tell(text, ms = 3500) { const n = $("note"); n.textContent = text || n.textContent; n.style.opacity = text ? 1 : 0; clearTimeout(tell.t); if (text && ms) tell.t = setTimeout(() => n.style.opacity = 0, ms); }
function title() {
  const p = D.places[S.place];
  $("name").textContent = p ? p.label : D.title; $("caption").textContent = p ? p.caption : "";
  [...$("stops").children].forEach((b, i) => { b.classList.toggle("on", i === S.place); b.setAttribute("aria-current", i === S.place); });
}
function arrive(i) { S.place = i; S.k = 0; still = 0; title(); develop(i); need = true; remember(); }
function walk(to, look, place = -1, zoom = 60) {
  S.zoom = zoom;
  const p = route([S.x, S.y], to);
  need = true;
  if (!p || calm) {                                     // behind a closed door, or less movement was asked for
    [S.x, S.y] = to; S.path = null;
    if (look) [S.yaw, S.pitch] = look;
    if (place >= 0) arrive(place); else { S.place = -1; title(); }
    return;
  }
  let len = 0;
  const at = [0];
  for (let i = 1; i < p.length; i++) { len += hyp(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]); at.push(len); }
  S.path = {p, at, len, s: 0, v: 0, look, place, y0: S.yaw, p0: S.pitch}; S.vyaw = S.vpitch = 0;
}
function along(s) {
  const q = S.path;
  let i = 1;
  while (i < q.at.length - 1 && q.at[i] < s) i++;
  const t = clamp((s - q.at[i - 1]) / Math.max(1e-6, q.at[i] - q.at[i - 1]), 0, 1);
  return [lerp(q.p[i - 1][0], q.p[i][0], t), lerp(q.p[i - 1][1], q.p[i][1], t)];
}
function step(dx, dy) {
  if (free(S.x + dx, S.y + dy) || !free(S.x, S.y)) { S.x += dx; S.y += dy; } else if (free(S.x + dx, S.y)) S.x += dx; else if (free(S.x, S.y + dy)) S.y += dy; else return false;
  return true;
}
function follow(dt) {
  const g = S.path, want = Math.min(1.9, Math.sqrt(3 * (g.len - g.s)) + .05);
  g.v += clamp(want - g.v, -3 * dt, 1.6 * dt); g.s = Math.min(g.len, g.s + Math.max(g.v, .05) * dt); [S.x, S.y] = along(g.s);
  if (!g.free) {
    const ahead = along(Math.min(g.len, g.s + .9)), face = hyp(ahead[0] - S.x, ahead[1] - S.y) > .12 ? Math.atan2(ahead[1] - S.y, ahead[0] - S.x) / rad : null;
    const late = g.look ? ease(clamp((g.s - (g.len - 2.6)) / 2.4, 0, 1)) : 0, goal = g.look ? g.look[0] : g.y0, base = face === null || g.len < 1.2 ? g.look ? g.look[0] : S.yaw : face;
    const yaw = base + turn(goal - base) * (g.look ? late : 0), pitch = lerp(-4, g.look ? g.look[1] : g.p0, g.look ? late : 1), s = 1 - Math.exp(-dt * (3 + late * 5));
    S.yaw += turn(yaw - S.yaw) * s; S.pitch += (pitch - S.pitch) * s;
  }
  if (g.s >= g.len - .002) {
    const left = g.look && !g.free ? Math.abs(turn(g.look[0] - S.yaw)) + Math.abs(g.look[1] - S.pitch) : 0;
    if (left < .4) { S.path = null; if (g.look && !g.free) [S.yaw, S.pitch] = g.look; if (g.place >= 0) arrive(g.place); }
  }
  need = true;
}
function tick(t) {
  requestAnimationFrame(tick);
  if (!ready) return;
  const dt = Math.min(.05, (t - last) / 1000 || 0), k = Math.min(phone ? 1.75 : 2, devicePixelRatio || 1), w = Math.round(wide() * k), h = Math.round(tall() * k);
  last = t;
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; need = true; }
  const K = S.keys, a = (K.has("w") || K.has("arrowup")) - (K.has("s") || K.has("arrowdown")), b = K.has("d") - K.has("a");
  if (K.has("arrowleft")) S.vyaw = 60;
  if (K.has("arrowright")) S.vyaw = -60;
  const f = dir(S.yaw, 0), r = right(), q = 1 - Math.exp(-dt * 9);
  S.vx += ((f[0] * a + r[0] * b) * 1.7 - S.vx) * q; S.vy += ((f[1] * a + r[1] * b) * 1.7 - S.vy) * q;
  if (hyp(S.vx, S.vy) > .02) { if (a || b) { S.path = null; S.zoom = 60; } if (!step(S.vx * dt, S.vy * dt)) S.vx = S.vy = 0; need = true; }
  if (!S.down && (Math.abs(S.vyaw) > .5 || Math.abs(S.vpitch) > .5)) { S.yaw += S.vyaw * dt; S.pitch = clamp(S.pitch + S.vpitch * dt, -75, 75); const e = Math.exp(-dt * 5); S.vyaw *= e; S.vpitch *= e; need = true; }
  if (S.path) follow(dt);
  if (S.fov !== S.zoom) { S.fov = calm || Math.abs(S.fov - S.zoom) < .1 ? S.zoom : S.fov + (S.zoom - S.fov) * (1 - Math.exp(-dt * 4)); need = true; }
  if (S.sound) steps(hyp(S.x - S.sound.x, S.y - S.sound.y));
  const p = D.places[S.place], away = p ? hyp(S.x - p.eye[0], S.y - p.eye[1]) : 0, here = p && away < .03 && !S.path;
  if (p && (away > .9 && !S.path || S.path && S.path.place !== S.place && S.path.s > .5 && S.k <= 0)) { S.place = -1; title(); }
  still = here ? still + dt : 0;
  const to = here && still > .08 && S.photo && !S.apart && photos[S.place].some(loaded) ? 1 : 0;
  if (S.k !== to) { S.k = to > S.k ? Math.min(1, S.k + dt / .45) : Math.max(0, S.k - dt / .3); need = true; }
  const warm = S.glow && performance.now() < S.until ? 1 : 0;
  if (S.warm !== warm) { S.warm = warm > S.warm ? Math.min(1, S.warm + dt / .12) : Math.max(0, S.warm - dt / .2); need = true; }
  if (here && S.tour && still > S.tour.wait) next();
  if (!need) { S.busy = 0; return; }
  need = false; draw(); map(); pins(); S.frames = (S.frames || 0) + 1;
  /* A slow computer walks smoothly without contact shadows. Only an unbroken run of frames says anything about speed. */
  S.busy = (S.busy || 0) + 1;
  if (S.ao && S.busy > 5 && document.visibilityState === "visible") { S.slow = S.slow * .95 + dt * .05; if (S.busy > 60 && S.slow > .024) { S.ao = false; need = true; } }
}

/* ---------- pointing ---------- */
let moved = 0, trail = [], asked = 0;
const spot = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
/* What is under a point: finish number, distance, place in the room. */
function what(x, y, part) {
  const k = cv.width / wide(), px = new Uint8Array(4), X = Math.round(x * k), Y = cv.height - Math.round(y * k) - 1, read = m => { draw(m); gl.readPixels(X, Y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); return [...px]; };
  gl.enable(gl.SCISSOR_TEST); gl.scissor(X, Y, 1, 1);
  const one = read(1), two_ = part ? read(2) : [0, 0];
  gl.disable(gl.SCISSOR_TEST); need = true;
  const q = Math.tan(fov() * rad / 2), f = dir(), r = right(), u = cross(r, f), a = (x / wide() * 2 - 1) * q * wide() / tall(), b = (1 - y / tall() * 2) * q, v = [0, 1, 2].map(i => f[i] + r[i] * a + u[i] * b), n = hyp(...v), d = v.map(c => c / n), z = (one[1] * 256 + one[2]) / 512;
  return {id: one[0], z, d, p: [S.x + d[0] * z, S.y + d[1] * z, S.z + d[2] * z], part: two_[0] * 256 + two_[1]};
}
cv.addEventListener("pointerdown", e => { if (S.down && S.down !== e.pointerId) return; cv.setPointerCapture(e.pointerId); S.down = e.pointerId; [S.px, S.py] = [e.clientX, e.clientY]; moved = 0; trail = []; S.vyaw = S.vpitch = 0; });
cv.addEventListener("pointermove", e => {
  if (!S.down) return hover(e);
  if (S.down !== e.pointerId) return;
  const x = e.clientX - S.px, y = e.clientY - S.py, k = fov() / tall();
  [S.px, S.py] = [e.clientX, e.clientY]; moved += Math.abs(x) + Math.abs(y);
  if (moved < 5) return;
  cv.classList.add("drag"); halt(); glow(0);
  if (S.path) S.path.free = true;
  S.yaw += x * k; S.pitch = clamp(S.pitch + y * k, -75, 75); trail.push([e.timeStamp, x * k, y * k]); if (trail.length > 6) trail.shift(); need = true;
});
function release(e) {
  if (S.down !== e.pointerId) return;
  S.down = null; cv.classList.remove("drag");
  if (e.type === "pointerup" && moved < 5) return tap(...spot(e));
  const h = trail.filter(v => e.timeStamp - v[0] < 90);
  if (h.length > 1 && !calm) { const t = Math.max(16, e.timeStamp - h[0][0]) / 1000; S.vyaw = h.reduce((s, v) => s + v[1], 0) / t * .6; S.vpitch = h.reduce((s, v) => s + v[2], 0) / t * .6; }
}
cv.addEventListener("pointerup", release); cv.addEventListener("pointercancel", release);
cv.addEventListener("pointerleave", () => { cv.classList.remove("pick"); glow(0); });
const upright = h => h.p[2] > D.room[2] + .08;          // a click on the floor walks there, even if the floor can change
function hover(e) {
  if (!ready || e.pointerType !== "mouse" || S.path || e.timeStamp - asked < 90 || !D.surfaces.length) return;
  asked = e.timeStamp;
  const h = what(...spot(e)), id = h.id && upright(h) ? h.id : 0;
  cv.classList.toggle("pick", id > 0); glow(id);
}
function tap(x, y) {
  if (!ready) return;
  halt();
  const h = what(x, y, true);
  if (h.z <= .05) return;
  if (S.pinning) { S.pinning = false; cv.classList.remove("pin"); return pinned(h.p); }
  if (S.tape && S.tape.on) return stretch(h.p);
  const part = (D.parts || [])[h.part];
  if (part && part[0]) tell(part.filter(Boolean).join("  ·  "), 5000);
  if (h.id && upright(h) && (h.z < 6 || S.apart)) return focus(h.id);
  if (S.apart || part && part[0]) return;
  if (!upright(h) && h.z < 14) walk(nearest(h.p[0], h.p[1]), null);
  else {
    const back = Math.min(1.7, h.z * .6), q = hyp(h.d[0], h.d[1]) || 1, c = nearest(h.p[0] - h.d[0] / q * back, h.p[1] - h.d[1] / q * back), dx = h.p[0] - c[0], dy = h.p[1] - c[1];
    walk(c, [Math.atan2(dy, dx) / rad, clamp(Math.atan2(h.p[2] - S.z, hyp(dx, dy)) / rad * .7, -35, 25)]);
  }
  tell("", 0);
}

/* ---------- actions ---------- */
const same = (a, b) => off(a, b) < .01;
const ACTIONS = {
  go: {about: "walk to a place", run: ({place}) => { halt(); develop(place); const p = D.places[place]; walk(p.eye.slice(0, 2), [p.yaw, p.pitch], place); }},
  look: {about: "turn to a compass angle and tilt", run: ({yaw, pitch = 0}) => { S.yaw = +yaw; S.pitch = clamp(+pitch, -75, 75); need = true; }},
  light: {about: "set daylight, ceiling and cabinet light, 0 to 3, or a mood", run: ({levels, mood: name}) => { S.w = (name === "evening" ? EVE : name === "day" ? DAY : levels).map(v => clamp(+v || 0, 0, 12)); if (S.place >= 0) develop(S.place); dials(); need = true; remember(); }},
  finish: {about: "change a surface. choice -1 is the original", run: ({surface, choice: n}) => { S.until = 0; S.fin[surface] = clamp(n | 0, -1, D.surfaces[surface].choices.length - 1); skins(); need = true; remember(); }},
  compare: {about: "show the original finishes", run: ({on}) => { S.hold = !!on; need = true; }},
  sides: {about: "show the original at the left and the choices at the right, 0 to 1, or null to stop", run: ({at}) => { S.cut = at === null || at === undefined ? null : clamp(+at, .02, .98); handle(); need = true; }},
  closer: {about: "walk up to a surface and look at it closely", run: ({surface}) => { const t = D.surfaces[surface]; if (!t || !t.at) return; halt(); const [x, y, z, a, b, c] = t.at, up = Math.abs(c) > .7, k = up ? .55 : 1, l = hyp(a, b) || 1, to = up ? nearest(x + (S.x - x) * .2, y + (S.y - y) * .2) : nearest(x + a / l * k, y + b / l * k); walk(to, [Math.atan2(y - to[1], x - to[0]) / rad, clamp(Math.atan2(z - S.z, hyp(x - to[0], y - to[1])) / rad, -75, 60)], -1, 34); tab(null); }},
  person: {about: "stand a 1.70 m person in the room for scale", run: ({on}) => { const f = dir(S.yaw, 0); S.person = on ? nearest(S.x + f[0] * 2.4, S.y + f[1] * 2.4) : null; if ($("human")) $("human").checked = !!S.person; need = true; }},
  measure: {about: "distance between two points in the room, in metres", run: ({from, to}) => { if (!D.measure) return; S.tape = {on: false, p: [from, to]}; need = true; return Math.round(hyp(...from.map((v, i) => v - to[i])) * 1000) / 1000; }},
  sound: {about: "turn quiet room sound on or off", run: ({on}) => hush(on)},
  tour: {about: "start or stop the tour", run: ({on}) => { if (!on) return halt(); S.tour = {i: -1, wait: 3.4}; $("play").textContent = W.stop; if (S.place === 0) S.tour.i = 0; next(); }},
  apart: {about: "take the furniture apart, 0 to 1", run: ({amount}) => { S.apart = D.apart ? clamp(+amount, 0, 1) : 0; if ($("split")) $("split").value = S.apart; need = true; }},
  note: {about: "pin words to a point in the room", run: ({at, text = ""}) => { if (S.notes.length < 20) { S.notes.push({at: at.map(v => Math.round(v * 1000) / 1000), text: String(text).slice(0, 300)}); memos(); need = true; } }},
  send: {about: "send the choices and notes back", run: () => send()},
};
const act = (name, args = {}) => ACTIONS[name].run(args);
function next() { const i = S.tour.i + 1; if (i >= D.places.length) { halt(); return tell(W.end); } const t = S.tour; act("go", {place: i}); S.tour = t; t.i = i; $("play").textContent = W.stop; }
function halt() { if (S.tour) { S.tour = null; $("play").textContent = W.tour; } }
/* A quiet room: soft noise, and a dull step for every stride. Made here, off until someone turns it on. */
function hush(on) {
  if (!on) { if (S.sound) S.sound.c.close(); S.sound = null; return; }
  if (S.sound) return;
  const c = new AudioContext, noise = c.createBuffer(1, c.sampleRate * 4, c.sampleRate), d = noise.getChannelData(0), n = c.createBufferSource(), low = c.createBiquadFilter(), g = c.createGain();
  for (let i = 0, v = 0; i < d.length; i++) { v = (v + .02 * (Math.random() * 2 - 1)) / 1.02; d[i] = v * 3.5 * Math.min(1, i / 4000, (d.length - i) / 4000); }
  n.buffer = noise; n.loop = true; low.type = "lowpass"; low.frequency.value = 420; g.gain.value = .05; n.connect(low).connect(g).connect(c.destination); n.start();
  S.sound = {c, noise, x: S.x, y: S.y, side: 1};
}
function steps(far) {
  if (far < .72) return;
  const {c, noise} = S.sound, n = c.createBufferSource(), low = c.createBiquadFilter(), g = c.createGain(), t = c.currentTime;
  Object.assign(S.sound, {x: S.x, y: S.y, side: -S.sound.side});
  if (far > 2) return;                                   // a jump, not a stride
  n.buffer = noise; low.type = "lowpass"; low.frequency.value = 190 + 30 * S.sound.side; g.gain.setValueAtTime(.0001, t); g.gain.linearRampToValueAtTime(.34, t + .012); g.gain.exponentialRampToValueAtTime(.0001, t + .16);
  n.connect(low).connect(g).connect(c.destination); n.start(t, Math.random() * 3, .2);
}
function stretch(p) {
  const t = S.tape;
  t.p = t.p.length > 1 ? [p] : [...t.p, p]; need = true;
  if (t.p.length < 2) return tell(W.tape2, 0);
  t.on = false; $("tape").classList.remove("on"); cv.classList.remove("pin"); tell(W.about, 6000);
}
/* The state fits in a link, so a view can be sent on a hosted page. */
function remember() {
  if (!location.protocol.startsWith("http")) return;
  history.replaceState(null, "", `#p=${S.place}&l=${S.w.map(v => Math.round(v * 100)).join(",")}&f=${S.fin.join(",")}`);
}
function recall() {
  const q = new URLSearchParams(location.hash.slice(1)), list = k => (q.get(k) || "").split(",").map(Number), l = list("l"), f = list("f"), p = Number(q.get("p") ?? -1);
  if (q.has("l") && l.length === 3 && l.every(Number.isFinite)) S.w = l.map(v => clamp(v / 100, 0, 12));
  if (q.has("f")) D.surfaces.forEach((t, i) => { if (Number.isInteger(f[i])) S.fin[i] = clamp(f[i], -1, t.choices.length - 1); });
  return Number.isInteger(p) && D.places[p] ? p : 0;
}

/* ---------- the panel ---------- */
const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const heading = (text, ...extra) => make("h2", {}, make("span", {textContent: text}), ...extra);
let bars = [];
function buildLight() {
  const box = $("s-light"), back = make("button", {textContent: W.reset, onclick: () => act("light", {mood: "day"})});
  box.append(heading(W.light, back));
  if (two) box.append(make("div", {className: "pair", id: "pair"}, ...["day", "evening"].map(k => make("button", {textContent: W[k], onclick: () => act("light", {mood: k})}))));
  bars = ["daylight", "ceiling", "cabinet"].map((k, i) => {
    if (!HAS[i]) return null;
    const top = Math.max(1.6, DAY[i], EVE[i]) * 1.05, bar = make("input", {type: "range", min: 0, max: 100, step: 1, ariaLabel: W[k]});
    bar.top = top; bar.oninput = () => { const w = [...S.w]; w[i] = (bar.value / 100) ** 2 * top; act("light", {levels: w}); };
    box.append(make("label", {className: "dial"}, W[k], bar));
    return bar;
  });
}
function dials() {
  bars.forEach((b, i) => { if (b && document.activeElement !== b || b && (same(S.w, DAY) || same(S.w, EVE))) b.value = Math.round(Math.sqrt(S.w[i] / b.top) * 100); });
  if (two) [...$("pair").children].forEach((b, i) => { const on = same(S.w, i ? EVE : DAY); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
}
function glow(id) { if (S.glow === id) return; S.glow = id; S.until = performance.now() + 650; document.querySelectorAll(".skin").forEach((e, i) => e.classList.toggle("on", i + 1 === id)); need = true; }
function focus(id) { tab("finish"); glow(id); const e = document.querySelectorAll(".skin")[id - 1]; e.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); clearTimeout(focus.t); focus.t = setTimeout(() => glow(0), 1400); }
function buildFinish() {
  const box = $("s-finish");
  if (!D.surfaces.length) { box.hidden = true; return; }
  box.append(heading(W.finish, make("button", {textContent: W.reset, onclick: () => D.surfaces.forEach(t => act("finish", {surface: t.id, choice: -1}))})));
  for (const t of D.surfaces) {
    const row = make("div", {className: "sw"}, ...[{name: W.original, swatch: t.swatch}, ...t.choices].map((c, i) => {
      const b = make("button", {title: c.name, ariaLabel: `${t.label}: ${c.name}`, onclick: () => act("finish", {surface: t.id, choice: i - 1})});
      b.style.backgroundColor = c.swatch || c.paint || shade(t.swatch, c.stain);
      if ("t" in c) b.dataset.t = c.t;
      return b;
    }));
    const skin = make("div", {className: "skin"}, make("p", {}, make("b", {textContent: t.label, style: "font-weight:500"}), make("span")), make("div", {className: "card", hidden: true}), row, ...(t.at ? [make("button", {className: "closer", textContent: W.closer, onclick: () => act("closer", {surface: t.id})})] : []));
    if (matchMedia("(hover:hover)").matches) { skin.onmouseenter = () => glow(t.id + 1); skin.onmouseleave = () => glow(0); }
    box.append(skin);
  }
  const hold = make("button", {className: "wide-button", textContent: W.compare}), set = on => act("compare", {on});
  hold.onpointerdown = () => set(true); for (const k of ["onpointerup", "onpointerleave", "onpointercancel", "onblur"]) hold[k] = () => set(false);
  hold.onkeydown = e => { if (e.key === " " || e.key === "Enter") set(true); }; hold.onkeyup = () => set(false); hold.oncontextmenu = e => e.preventDefault();
  box.append(hold, make("button", {className: "wide-button", id: "sides", textContent: W.sides, onclick: () => act("sides", {at: S.cut === null ? .5 : null})}));
}
/* Real pictures instead of plain colours on the choices, as soon as they are loaded. */
const offered = new Map(D.surfaces.flatMap(t => t.choices.filter(c => "t" in c).map(c => [c.t, .3 / c.m])));
function cards() { document.querySelectorAll(".sw button[data-t]").forEach(b => { const c = samples[b.dataset.t]; if (c) b.style.background = `url(${c.toDataURL("image/jpeg", .8)}) center/cover`; }); skins(); }
function handle() { const h = $("cut"); h.hidden = S.cut === null; if (S.cut !== null) { h.style.left = S.cut * 100 + "%"; h.setAttribute("aria-valuenow", Math.round(S.cut * 100)); } if ($("sides")) $("sides").classList.toggle("on", S.cut !== null); }
{
  const h = $("cut"), set = e => { const b = cv.getBoundingClientRect(); act("sides", {at: (e.clientX - b.left) / b.width}); };
  h.ariaLabel = W.sides; h.children[0].textContent = W.original2; h.children[1].textContent = W.chosen;
  h.onpointerdown = e => { h.setPointerCapture(e.pointerId); e.preventDefault(); h.focus(); }; h.onpointermove = e => { if (h.hasPointerCapture(e.pointerId)) set(e); };
  h.onkeydown = e => { const d = {ArrowLeft: -.03, ArrowRight: .03}[e.key]; if (d) { act("sides", {at: S.cut + d}); e.preventDefault(); e.stopPropagation(); } if (e.key === "Escape") act("sides", {at: null}); };
}
const shade = (hex, stain) => "#" + linear(hex).map((v, i) => { v = Math.min(1, v * (stain ? stain[i] : 1)); return Math.round(255 * (v < .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055)).toString(16).padStart(2, "0"); }).join("");
function skins() { document.querySelectorAll(".skin").forEach((e, t) => { const n = S.fin[t]; e.querySelector("span").textContent = n < 0 ? W.original : D.surfaces[t].choices[n].name; [...e.querySelector(".sw").children].forEach((b, i) => { b.classList.toggle("on", i === n + 1); b.setAttribute("aria-pressed", i === n + 1); });
  const c = n < 0 ? null : D.surfaces[t].choices[n], card = e.querySelector(".card"), im = c && samples[c.t];
  card.hidden = !im; if (im) { const big = make("canvas", {width: 288, height: 144}); big.getContext("2d").drawImage(im, 0, 0); card.replaceChildren(big, ...("order" in c ? [make("p", {textContent: c.order ? `${W.order}: ${c.order}` : W.idea})] : [])); } }); }
function buildPlaces() {
  const box = $("s-place"), tick = make("input", {type: "checkbox", checked: true, id: "photo", onchange: e => { S.photo = e.target.checked; need = true; }});
  box.append(heading(W.place), make("button", {className: "wide-button", id: "play", textContent: W.tour, style: "margin-top:0", onclick: () => act("tour", {on: !S.tour})}),
    make("div", {id: "stops"}, ...D.places.map((p, i) => make("button", {onclick: () => { act("go", {place: i}); tab(null); }}, make("i", {textContent: i + 1}), p.label))), make("label", {className: "tick"}, tick, W.photo),
    make("label", {className: "tick"}, make("input", {type: "checkbox", id: "human", onchange: e => act("person", {on: e.target.checked})}), W.person),
    make("label", {className: "tick"}, make("input", {type: "checkbox", onchange: e => act("sound", {on: e.target.checked})}), W.sound),
    ...(D.measure ? [make("button", {className: "wide-button", id: "tape", textContent: W.tape, onclick: () => { const on = !(S.tape && S.tape.on); S.tape = on ? {on, p: []} : null; $("tape").classList.toggle("on", on); cv.classList.toggle("pin", on); tab(null); tell(on ? W.tape1 : "", 0); need = true; }})] : []),
    ...(D.decor ? [make("p", {className: "hint", textContent: W.decor})] : []));
  const apart = $("s-apart");
  if (D.apart) apart.append(heading(W.apart), make("input", {type: "range", id: "split", min: 0, max: 1, step: .01, value: 0, ariaLabel: W.apart, oninput: e => act("apart", {amount: e.target.value})})); else apart.hidden = true;
}
function buildNotes() {
  $("s-note").append(heading(W.note), make("div", {id: "notes"}), make("button", {className: "wide-button", id: "add", textContent: W.add, onclick: () => { S.pinning = true; cv.classList.add("pin"); tab(null); tell(W.pin, 0); }}));
  $("foot").append(...(D.note ? [make("p", {textContent: D.note})] : []), make("p", {textContent: D.live ? W.direct : W.file}), make("button", {id: "send", textContent: W.send, onclick: () => act("send")}));
  if (!D.offer) $("foot").hidden = $("s-note").hidden = true;
}
function pinned(p) { tell("", 0); act("note", {at: p}); tab("note"); const all = document.querySelectorAll(".memo input"); all.length && all[all.length - 1].focus(); }
function memos() {
  $("notes").replaceChildren(...S.notes.map((n, i) => make("div", {className: "memo"}, make("b", {textContent: i + 1}), make("input", {value: n.text, maxLength: 300, placeholder: W.write, ariaLabel: `${W.write} ${i + 1}`, oninput: e => n.text = e.target.value}),
    make("button", {textContent: "×", ariaLabel: W.remove, onclick: () => { S.notes.splice(i, 1); memos(); need = true; }}))));
  $("add").disabled = S.notes.length >= 20;
  $("pins").replaceChildren(...S.notes.map((_, i) => make("button", {className: "pin", textContent: i + 1, onclick: () => { tab("note"); document.querySelectorAll(".memo input")[i].focus(); }})));
}
function pins() {
  line();
  const f = dir(), r = right(), u = cross(r, f), q = 1 / Math.tan(fov() * rad / 2);
  [...$("pins").children].forEach((e, i) => { const d = S.notes[i].at.map((v, k) => v - [S.x, S.y, S.z][k]), dot = a => a[0] * d[0] + a[1] * d[1] + a[2] * d[2], z = dot(f); e.hidden = z < .1; if (z >= .1) e.style.transform = `translate(${wide() / 2 + dot(r) / z * q * tall() / 2}px,${tall() / 2 - dot(u) / z * q * tall() / 2}px)`; });
}
/* The tape between two points, cut where it passes behind the viewer. */
function line() {
  const s = $("line"), t = S.tape;
  s.toggleAttribute("hidden", !t || !t.p.length);
  if (!t || !t.p.length) return;
  const f = dir(), r = right(), u = cross(r, f), q = tall() / 2 / Math.tan(fov() * rad / 2), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], own = t.p.map(p => { const d = p.map((v, k) => v - [S.x, S.y, S.z][k]); return [dot(d, r), dot(d, u), dot(d, f)]; });
  if (own.length > 1) for (const [i, j] of [[0, 1], [1, 0]]) if (own[i][2] < .1 && own[j][2] > .1) { const k = (.1 - own[i][2]) / (own[j][2] - own[i][2]); own[i] = own[i].map((v, a) => lerp(v, own[j][a], k)); }
  const at = own.map(o => [wide() / 2 + o[0] / o[2] * q, tall() / 2 - o[1] / o[2] * q]), end = at[at.length - 1], [a, b, c] = s.children;
  if (own.some(o => o[2] < .099)) return s.toggleAttribute("hidden", true);
  for (const [k, v] of Object.entries({x1: at[0][0], y1: at[0][1], x2: end[0], y2: end[1]})) a.setAttribute(k, v);
  b.setAttribute("d", at.map(p => `M${p[0] - 5} ${p[1]}h10M${p[0]} ${p[1] - 5}v10`).join(""));
  c.setAttribute("x", (at[0][0] + end[0]) / 2); c.setAttribute("y", (at[0][1] + end[1]) / 2 - 10);
  c.textContent = t.p.length > 1 ? `≈ ${(Math.round(hyp(...t.p[0].map((v, i) => v - t.p[1][i])) * 100) / 100).toFixed(2)} m` : "";
}
/* On a phone the panel is a sheet with tabs. */
const TABS = ["light", "finish", "place", "note"].filter(k => k === "finish" ? D.surfaces.length : k !== "note" || D.offer);
function tab(name) {
  const p = $("panel"), openNow = name && !(p.dataset.tab === name && tab.toggle);
  tab.toggle = false; p.dataset.tab = openNow ? name : ""; p.classList.toggle("open", !!openNow); $("app").classList.toggle("sheet", !!openNow);
  document.querySelectorAll("[data-tab]").forEach(e => e !== p && e.classList.toggle("on", openNow && e.dataset.tab === name));
  [...$("tabs").children].forEach((b, i) => { b.classList.toggle("on", !!openNow && TABS[i] === name); b.setAttribute("aria-expanded", !!openNow && TABS[i] === name); });
}
function answer() { return {format: "formamill-choices", version: 1, offer: D.offer, choices: {finishes: S.fin}, notes: S.notes.filter(n => n.text.trim()), light: S.w.map(v => Math.round(v * 1000) / 1000), place: S.place}; }
async function post(kind, body) { const r = await fetch(kind, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}); if (!r.ok) throw Error(r.status); }
async function send() {
  const text = JSON.stringify(answer(), null, 1);
  if (D.live) { try { await post("send", answer()); tell(W.sent); } catch { tell(W.failed, 6000); } return; }
  const file = new File([text], "choices.fmchoice.json", {type: "application/json"});
  if (phone && navigator.canShare && navigator.canShare({files: [file]})) { try { await navigator.share({files: [file]}); return; } catch (e) { if (e.name === "AbortError") return; } }
  const a = make("a", {href: URL.createObjectURL(file), download: file.name});
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); tell(W.saved, 7000);
}
/* Typed words. Only names that are in this file, light words and "tour". Anything else goes to the designer, when one is listening. */
const WORDS = {evening: /evening|night|dusk|晚|夜|傍/i, day: /\bday|morning|noon|白天|日间|日間|早/i, tour: /tour|漫游|漫遊|导览|導覽/i, original: /original|reset|as designed|原|还原|還原/i};
async function hear(text) {
  const low = text.toLowerCase().trim();
  if (!low) return;
  let done = false;
  D.surfaces.forEach(t => t.choices.forEach((c, i) => { if (low.includes(c.name.toLowerCase())) { const named = D.surfaces.some(o => low.includes(o.label.toLowerCase())); if (!named || low.includes(t.label.toLowerCase())) { act("finish", {surface: t.id, choice: i}); done = true; } } }));
  const place = D.places.findIndex(p => low.includes(p.label.toLowerCase()));
  if (place >= 0) { act("go", {place}); done = true; } else if (WORDS.tour.test(low)) { act("tour", {on: true}); done = true; }
  if (!done && WORDS.original.test(low)) { D.surfaces.forEach(t => act("finish", {surface: t.id, choice: -1})); done = true; }
  if (two && WORDS.evening.test(low)) { act("light", {mood: "evening"}); done = true; } else if (WORDS.day.test(low)) { act("light", {mood: "day"}); done = true; }
  if (done) return;
  if (!D.live) return tell(W.unknown, 6000);
  try { await post("say", {text: text.slice(0, 200), place: S.place, choices: S.fin}); tell(W.asked); } catch { tell(W.failed, 6000); }
}

/* ---------- the small plan ---------- */
const plan = $("plan"), ink = plan.getContext("2d"), Z = 3, floor = make("canvas", {width: G.w, height: G.h});
plan.width = G.w * Z; plan.height = G.h * Z;
{ const c = floor.getContext("2d"), im = c.createImageData(G.w, G.h); for (let k = 0; k < open.length; k++) im.data.set(open[k] ? [214, 211, 204, 255] : [58, 63, 68, 255], 4 * ((G.h - 1 - (k / G.w | 0)) * G.w + k % G.w)); c.putImageData(im, 0, 0); }
function map() {
  const X = x => (x - G.x) / G.c * Z, Y = y => (G.h - (y - G.y) / G.c) * Z, size = Math.max(plan.width, 180) / 396, a = -S.yaw * rad, h = fov() * rad * .62, disc = (x, y, r, fill, line, w) => { ink.beginPath(); ink.arc(x, y, r * size, 0, 7); ink.fillStyle = fill; ink.fill(); ink.lineWidth = w * size; ink.strokeStyle = line; ink.stroke(); };
  ink.drawImage(floor, 0, 0, plan.width, plan.height);
  D.places.forEach((p, i) => i !== S.place && disc(X(p.eye[0]), Y(p.eye[1]), 9, "#fff", "#4a4f53", 2));
  ink.beginPath(); ink.moveTo(X(S.x), Y(S.y)); ink.arc(X(S.x), Y(S.y), 74 * size, a - h, a + h); ink.fillStyle = "rgba(13,143,132,.45)"; ink.fill();
  disc(X(S.x), Y(S.y), 11, "#0d8f84", "#fff", 3);
}
$("map").onclick = e => {
  halt();
  const r = plan.getBoundingClientRect(), x = G.x + (e.clientX - r.left) / r.width * G.w * G.c, y = G.y + (1 - (e.clientY - r.top) / r.height) * G.h * G.c, i = D.places.findIndex(p => hyp(p.eye[0] - x, p.eye[1] - y) < .5);
  if (i >= 0) act("go", {place: i}); else walk(nearest(x, y), null);
};

/* ---------- start ---------- */
D.places.forEach(p => { p.yaw = Math.atan2(p.way[1], p.way[0]) / rad; p.pitch = Math.atan2(p.way[2], hyp(p.way[0], p.way[1])) / rad; p.f = dir(p.yaw, p.pitch); p.r = right(p.yaw); });
buildLight(); buildFinish(); buildPlaces(); buildNotes();
$("tabs").append(...TABS.map(k => make("button", {textContent: W[k], onclick: () => { tab.toggle = true; tab(k); }})));
$("fold").textContent = W.hide; $("fold").onclick = () => { const w = document.documentElement.classList.toggle("wide"); $("fold").textContent = w ? W.show : W.hide; need = true; };
$("say").placeholder = $("say").ariaLabel = W.say; cv.setAttribute("aria-label", W.room); $("map").ariaLabel = W.plan;
$("ask").onsubmit = e => { e.preventDefault(); const t = $("say").value; $("say").value = ""; $("say").blur(); hear(t); };
addEventListener("keydown", e => {
  if (e.target.matches("input") || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if ("wasd".includes(k) && k.length === 1 || k.startsWith("arrow")) { halt(); S.keys.add(k); e.preventDefault(); } else if (k === "escape") { S.pinning = false; S.tape = null; if ($("tape")) $("tape").classList.remove("on"); act("sides", {at: null}); cv.classList.remove("pin"); tell("", 0); tab(null); halt(); }
});
addEventListener("keyup", e => S.keys.delete(e.key.toLowerCase())); addEventListener("blur", () => S.keys.clear()); addEventListener("resize", () => need = true);
const first = recall(), p0 = D.places[first];
[S.x, S.y] = p0.eye; S.yaw = p0.yaw; S.pitch = p0.pitch; S.place = first;
$("hero").src = document.querySelector(`[data-place="${first}"] img`).src;
document.documentElement.classList.add("live");
title(); dials(); skins(); tell(W.opening, 0);
load().then(async () => { await develop(first); S.k = photos[first].some(loaded) ? 1 : 0; requestAnimationFrame(tick); requestAnimationFrame(() => { $("hero").style.opacity = 0; tell(W.hint, 6000); }); })
  .catch(e => { console.error(e); document.documentElement.classList.remove("live"); });
/* For assistants: what can be done here, and doing it. The same list the panel uses. */
window.formamill = {
  describe: () => ({title: D.title, places: D.places.map((p, i) => ({place: i, name: p.label, caption: p.caption})), surfaces: D.surfaces.map(t => ({surface: t.id, name: t.label, choices: t.choices.map(c => c.name)})), actions: Object.fromEntries(Object.entries(ACTIONS).map(([k, a]) => [k, a.about]))}),
  state: () => ({ready, x: S.x, y: S.y, yaw: S.yaw, pitch: S.pitch, place: S.place, light: S.w, finishes: S.fin, notes: S.notes, glow: S.warm, photo: S.k, apart: S.apart, walking: !!S.path, tour: !!S.tour, frames: S.frames, fov: S.fov, sides: S.cut, person: S.person, shadows: S.ao}),
  act, answer,
};
})();
