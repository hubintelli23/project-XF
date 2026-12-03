/* XF 신스에테르0 — blenderfx.js : 블렌더에서 만든 이펙트 재생 (v0.6.5)
 * fx/xf_fx.json (tools/fx2web 으로 .blend + FBX 에서 변환) 을 읽어,
 * 블렌더 셰이더 노드를 옮긴 셰이더 + 노드 키 애니메이션 + 파티클(컬렉션 인스턴스)로 이펙트를 그린다.
 * WebGL2 에서는 블렌더와 같은 해시(무늬 일치), WebGL1 에서는 실수 해시로 대체한 셰이더를 쓴다. */
(function(){
'use strict';
const XF = window.XF = window.XF || {};
const URL_FX = 'fx/xf_fx.json?v=0.6.8';

/* 행동 → 이펙트. harm 은 하모닉 싱크로 중(캐릭터 공통)일 때 우선.
 * delay: 행동 시작 후 몇 초 뒤, follow: 캐릭터를 따라감, speed: 재생 속도 */
const ATK = (p)=>({
  c1:{id:p+'_c1', follow:1, speed:1.25}, c2:{id:p+'_c2', follow:1, speed:1.25}, c3:{id:p+'_c3', follow:1, speed:1.1},
  c4:{id:p+'_c4', delay:.1, follow:1}, heavy:{id:p+'_heavy', delay:.08, follow:1}, air:{id:p+'_air', follow:1, speed:1.2},
  plungeLand:{id:p+'_plunge'} });
const MAP = {
  synthe: Object.assign(ATK('synthe'), { skill1:{id:'synthe_skill1'}, skill2:{id:'synthe_skill2'}, ult:{id:'synthe_ult'} }),
  zero:   Object.assign(ATK('zero'),   { skill1:{id:'zero_skill1'},   skill2:{id:'zero_skill2', flip:{dur:.62,dir:1,hop:.8}},   ult:{id:'zero_ult'} }),
  harm:   Object.assign(ATK('harm'),   { harmo:{id:'harm_skill'}, origin:{id:'harm_ult'} })
};

let R=null, gl=null, data=null, ready=false, failed=false, GL2=false, EXT={};
const progs={}, meshes={}, texs={}, live=[], pending=[];
XF.BFX = { status:'off', map:MAP, live, samples:4, glow:.8 };
try{ const g=localStorage.getItem('xf_fx_glow'); if(g!==null) XF.BFX.glow=+g; }catch(e){}
try{ const q=localStorage.getItem('xf_fx_samples'); if(q) XF.BFX.samples=Math.max(1,Math.min(4,+q)); else if(/Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)) XF.BFX.samples=2; }catch(e){}

/* ---------- 셰이더 ---------- */
const DEFS=`
#define float2 vec2
#define float3 vec3
#define float4 vec4
#define int3 ivec3
#define lerp mix
#define frac fract
#define atan2(y,x) atan(y,x)
float saturate(float x){return clamp(x,0.0,1.0);} vec2 saturate(vec2 x){return clamp(x,0.0,1.0);}
vec3 saturate(vec3 x){return clamp(x,0.0,1.0);} vec4 saturate(vec4 x){return clamp(x,0.0,1.0);}
`;
const VS2=`#version 300 es
in vec3 aP; in vec3 aN; in vec2 aUV;
uniform mat4 uVP; uniform mat4 uM;
out vec2 vUV; out vec3 vO; out vec3 vON; out vec3 vWN; out vec3 vWP;
void main(){ vec4 w=uM*vec4(aP,1.0); vWP=w.xyz; vUV=aUV; vO=aP; vON=aN; vWN=mat3(uM)*aN; gl_Position=uVP*w; }`;
const VS1=`attribute vec3 aP; attribute vec3 aN; attribute vec2 aUV;
uniform mat4 uVP; uniform mat4 uM;
varying vec2 vUV; varying vec3 vO; varying vec3 vON; varying vec3 vWN; varying vec3 vWP;
void main(){ vec4 w=uM*vec4(aP,1.0); vWP=w.xyz; vUV=aUV; vO=aP; vON=aN; vWN=mat3(uM[0].xyz,uM[1].xyz,uM[2].xyz)*aN; gl_Position=uVP*w; }`;
function fragSrc(m){
  const uni=m.props.map(p=>p.vec?'uniform vec4 '+p.name+';':'uniform float '+p.name+';').join('\n')
    + '\n' + m.tex.map((t,i)=>'uniform sampler2D _T'+i+';').join('\n');
  const head = GL2
    ? '#version 300 es\nprecision highp float; precision highp int;\n'+DEFS+'#define asuint floatBitsToUint\n#define fmod(a,b) ((a)-(b)*trunc((a)/(b)))\n#define tex2D texture\n#define DERIV 1\n'
    : (EXT.deriv?'#extension GL_OES_standard_derivatives : enable\n#define DERIV 1\n':'')
      + '#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n'+DEFS
      + '#define fmod(a,b) ((a)-(b)*(sign((a)/(b))*floor(abs((a)/(b)))))\n#define tex2D texture2D\n';
  const io = GL2 ? 'in vec2 vUV; in vec3 vO; in vec3 vON; in vec3 vWN; in vec3 vWP;\nout vec4 fragColor;\n'
                 : 'varying vec2 vUV; varying vec3 vO; varying vec3 vON; varying vec3 vWN; varying vec3 vWP;\n';
  return head + (GL2?data.lib:data.lib1) + `
uniform vec3 uCam; uniform int uSS; uniform float uIntensity; uniform float uSoft; uniform float uFade; uniform vec3 uGenLoc; uniform vec3 uGenSize;
${uni}
${io}
XFC xf_eval(float3 IN_UV, float3 IN_OBJ, float3 IN_NRM, float3 IN_GEN, float NDV){
  ${m.body}
  return RESULT;
}
vec2 xf_ofs(int i){ if(i==0) return vec2(-0.125,-0.375); if(i==1) return vec2(0.375,-0.125); if(i==2) return vec2(0.125,0.375); return vec2(-0.375,0.125); }
void main(){
  float3 IN_NRM = normalize(vON);
  float3 N = normalize(vWN) * (gl_FrontFacing ? 1.0 : -1.0);
  float3 V = normalize(uCam - vWP);
  float NDV = dot(N, V);
  // 블렌더처럼 한 픽셀 안 여러 지점을 계산해 평균 (잔점 · 반짝임 제거)
#ifdef DERIV
  vec2 uvx = dFdx(vUV), uvy = dFdy(vUV); vec3 ox = dFdx(vO), oy = dFdy(vO);
#else
  vec2 uvx = vec2(0.0), uvy = vec2(0.0); vec3 ox = vec3(0.0), oy = vec3(0.0);
#endif
  vec3 e = vec3(0.0); float al = 0.0; float n = 0.0;
  for (int i = 0; i < 4; i++) {
    if (i >= uSS) break;
    vec2 o = uSS > 1 ? xf_ofs(i) : vec2(0.0);
    vec2 uv = vUV + uvx * o.x + uvy * o.y; vec3 op = vO + ox * o.x + oy * o.y;
    XFC c = xf_eval(float3(uv, 0.0), op, IN_NRM, (op - (uGenLoc - uGenSize)) / max(2.0 * uGenSize, vec3(1e-6)), NDV);
    e += c.e; al += c.a; n += 1.0;
  }
  vec3 col = e / n * uIntensity;
  if (uSoft > 0.5) col = 1.0 - exp(-max(col, 0.0));
  float a = saturate(al / n);
  ${GL2?'fragColor':'gl_FragColor'} = vec4(col * uFade, a * uFade);
}`;
}
function compile(name){
  const m=data.materials[name];
  const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);return o;};
  const vs=sh(gl.VERTEX_SHADER,GL2?VS2:VS1), fs=sh(gl.FRAGMENT_SHADER,fragSrc(m));
  const p=gl.createProgram(); gl.attachShader(p,vs); gl.attachShader(p,fs);
  gl.bindAttribLocation(p,0,'aP'); gl.bindAttribLocation(p,1,'aN'); gl.bindAttribLocation(p,2,'aUV'); gl.linkProgram(p);
  return progs[name]={prog:p, m, ok:null, vs, fs, u:{}};
}
function finish(P){
  if(P.ok!==null) return P.ok;
  if(!gl.getProgramParameter(P.prog,gl.LINK_STATUS)){
    console.warn('XF 이펙트 셰이더 오류', P.m&&P.m.name, gl.getShaderInfoLog(P.fs)||gl.getProgramInfoLog(P.prog)); P.ok=false; return false; }
  const u=n=>gl.getUniformLocation(P.prog,n);
  ['uVP','uM','uCam','uSS','uIntensity','uSoft','uFade','uGenLoc','uGenSize'].forEach(n=>P.u[n]=u(n));
  P.props=P.m.props.map(p=>({p, loc:u(p.name)})); P.tl=P.m.tex.map((t,i)=>u('_T'+i));
  P.ok=true; return true;
}

/* ---------- 메시 · 텍스처 ---------- */
const dec=(b,T)=>{ const s=atob(b), a=new Uint8Array(s.length); for(let i=0;i<s.length;i++)a[i]=s.charCodeAt(i); return new T(a.buffer); };
function buildMesh(o){
  if(o.i32&&!GL2&&!EXT.u32) return null;
  if(GL2) gl.bindVertexArray(null);   // 다른 메시의 VAO 에 버퍼가 묶이지 않게
  const mk=(arr,target)=>{ const b=gl.createBuffer(); gl.bindBuffer(target,b); gl.bufferData(target,arr,gl.STATIC_DRAW); return b; };
  const m={ p:mk(dec(o.P,Float32Array),gl.ARRAY_BUFFER), n:mk(dec(o.N,Float32Array),gl.ARRAY_BUFFER), uv:mk(dec(o.UV,Float32Array),gl.ARRAY_BUFFER),
    ib:mk(dec(o.I,o.i32?Uint32Array:Uint16Array),gl.ELEMENT_ARRAY_BUFFER), count:o.ni, type:o.i32?gl.UNSIGNED_INT:gl.UNSIGNED_SHORT, vao:null };
  if(GL2){ m.vao=gl.createVertexArray(); gl.bindVertexArray(m.vao); bindAttrs(m); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,m.ib); gl.bindVertexArray(null); }
  return m;
}
function bindAttrs(m){
  gl.bindBuffer(gl.ARRAY_BUFFER,m.p); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
  gl.bindBuffer(gl.ARRAY_BUFFER,m.n); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1,3,gl.FLOAT,false,0,0);
  gl.bindBuffer(gl.ARRAY_BUFFER,m.uv); gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2,2,gl.FLOAT,false,0,0);
}
function drawMesh(m){
  if(GL2){ gl.bindVertexArray(m.vao); }
  else { bindAttrs(m); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,m.ib); }
  gl.drawElements(gl.TRIANGLES,m.count,m.type,0);
}
function meshOf(key,o){ if(!(key in meshes)) meshes[key]=buildMesh(o); return meshes[key]; }
function texture(name){
  if(texs[name]) return texs[name];
  const t=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,t);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([255,255,255,255])); texs[name]=t;
  const f=data.textures[name]; if(!f) return t;
  const img=new Image(); img.onload=()=>{ gl.bindTexture(gl.TEXTURE_2D,t); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
    const pot=!(img.width&(img.width-1))&&!(img.height&(img.height-1));
    if(GL2||pot){ gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR); }
    else { gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE); } };
  img.src='fx/'+f; return t;
}

/* ---------- 블렌더 F-커브 ---------- */
function evalCurve(keys,f){
  const n=keys.length; if(!n) return 0;
  if(f<=keys[0][0]) return keys[0][1]; if(f>=keys[n-1][0]) return keys[n-1][1];
  let i=0; while(i<n-2&&keys[i+1][0]<f) i++;
  const a=keys[i], b=keys[i+1];
  if(a[6]===0) return a[1];
  if(a[6]===1) return a[1]+(b[1]-a[1])*(f-a[0])/Math.max(b[0]-a[0],1e-9);
  const x0=a[0],x1=a[4],x2=b[2],x3=b[0], y0=a[1],y1=a[5],y2=b[3],y3=b[1];
  let lo=0,hi=1,u=.5;
  for(let k=0;k<22;k++){ u=(lo+hi)/2; const m=1-u; const x=m*m*m*x0+3*m*m*u*x1+3*m*u*u*x2+u*u*u*x3; if(x<f)lo=u; else hi=u; }
  const m=1-u; return m*m*m*y0+3*m*m*u*y1+3*m*u*u*y2+u*u*u*y3;
}

/* ---------- 재생 ---------- */
function placeM(it){  // 블렌더 (x,y,z) → 게임 (-x, z, y) · Y축 회전 · 위치
  const c=Math.cos(it.yaw), s=Math.sin(it.yaw), k=it.scale;
  return new Float32Array([-c*k,0,s*k,0, s*k,0,c*k,0, 0,k,0,0, it.x,it.y,it.z,1]);
}
function play(id,o){
  o=o||{}; if(failed) return null;
  if(!ready){ pending.push([id,o]); return null; }
  const e=data.effects[id]; if(!e) return null;
  const it={id, e, t:-(o.delay||0), speed:o.speed||1, x:o.x||0, y:(o.y||0)+.03, z:o.z||0, yaw:o.yaw||0, scale:o.scale||1, follow:o.follow||null};
  live.push(it); return it;
}
function update(dt){
  for(let i=live.length-1;i>=0;i--){ const it=live[i]; it.t+=dt*it.speed;
    if(it.follow){ const f=it.follow; it.x=f.x; it.y=f.y+.03; it.z=f.z; }
    if(it.t>it.e.dur+.05) live.splice(i,1); }
}
const M1=new Float32Array(16), M2=new Float32Array(16);
let cur=null;
function useMat(name, frame, fade){
  const P=progs[name]; if(!P||!finish(P)) return null;
  if(cur!==P){ gl.useProgram(P.prog); cur=P; gl.uniformMatrix4fv(P.u.uVP,false,R.vp); gl.uniform3fv(P.u.uCam,R.camPos);
    gl.uniform1i(P.u.uSS,glowPass?1:XF.BFX.samples); gl.uniform1f(P.u.uIntensity,glowPass?1.15*XF.BFX.glow:1.15); gl.uniform1f(P.u.uSoft,1);
    gl.uniform3fv(P.u.uGenLoc,P.m.genLoc); gl.uniform3fv(P.u.uGenSize,P.m.genSize.map(v=>v||1));
    P.tl.forEach((l,i)=>{ gl.activeTexture(gl.TEXTURE0+i); gl.bindTexture(gl.TEXTURE_2D,texture(P.m.tex[i])); gl.uniform1i(l,i); }); }
  gl.uniform1f(P.u.uFade,Math.max(0,fade));
  for(const pp of P.props){ const p=pp.p; if(!pp.loc) continue;
    if(p.vec){ const v=(p.def||[0,0,0,1]).slice(); while(v.length<4)v.push(1); for(const c in p.curves) v[+c]=evalCurve(p.curves[c].keys,frame); gl.uniform4fv(pp.loc,v); }
    else gl.uniform1f(pp.loc, p.curves['0']?evalCurve(p.curves['0'].keys,frame):(+p.def||0)); }
  return P;
}
let glowPass=false;
function draw(glow){
  if(!ready||!live.length) return;
  glowPass=!!glow;
  gl.enable(gl.BLEND); gl.depthMask(false); gl.disable(gl.CULL_FACE);
  if(glow){ gl.blendFunc(gl.ONE,gl.ONE); gl.disable(gl.DEPTH_TEST); } else { gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA); gl.enable(gl.DEPTH_TEST); }
  cur=null;
  for(const it of live){
    if(it.t<0) continue;
    const e=it.e, frame=e.start+it.t*data.fps, place=placeM(it);
    const fade=Math.min(1,(e.dur-it.t)/.12+.0001);
    e.objects.forEach((o,oi)=>{
      const P=useMat(o.mat,frame,fade); if(!P) return;
      const mesh=meshOf(e.name+'|'+oi,o); if(!mesh) return;
      if(!o._m) o._m=new Float32Array(o.m);
      const k=o.nm>1?Math.max(0,Math.min(o.nm-1,Math.round(frame-Math.floor(e.start)))):0;
      XF.m4.mul(M1,place,o._m.subarray(k*16,k*16+16)); gl.uniformMatrix4fv(P.u.uM,false,M1);
      drawMesh(mesh);
    });
    // 파티클 (컬렉션 인스턴스)
    (e.particles||[]).forEach((ps,pi)=>{
      const g=ps.grav, fps=data.fps;
      for(let i=0;i<ps.birth.length;i++){
        if(frame<ps.birth[i]||frame>=ps.death[i]) continue;
        const t=(frame-ps.birth[i])/fps;
        const px=ps.p[i*3]+ps.v[i*3]*t+.5*g[0]*t*t, py=ps.p[i*3+1]+ps.v[i*3+1]*t+.5*g[1]*t*t, pz=ps.p[i*3+2]+ps.v[i*3+2]*t+.5*g[2]*t*t;
        const r=ps.r, b=i*9;
        ps.protos.forEach((pr,k)=>{
          if(ps.obj[i]>=0&&pr.obj!==ps.obj[i]) return;
          const P=useMat(pr.mat,frame,fade); if(!P) return;
          const mesh=meshOf(e.name+'|p'+pi+'|'+k,pr); if(!mesh) return;
          // M2 = [입자 회전·크기] * [오브젝트 회전·크기]
          const q=pr.r;
          for(let c=0;c<3;c++) for(let rr=0;rr<3;rr++) M2[c*4+rr]=r[b+rr]*q[c*3]+r[b+3+rr]*q[c*3+1]+r[b+6+rr]*q[c*3+2];
          M2[3]=M2[7]=M2[11]=0; M2[12]=px; M2[13]=py; M2[14]=pz; M2[15]=1;
          XF.m4.mul(M1,place,M2); gl.uniformMatrix4fv(P.u.uM,false,M1);
          drawMesh(mesh);
        });
      }
    });
  }
  if(GL2) gl.bindVertexArray(null);
  else gl.disableVertexAttribArray(2);
  gl.useProgram(R.prog); gl.bindBuffer(gl.ARRAY_BUFFER,null); gl.enableVertexAttribArray(R.aP); gl.enableVertexAttribArray(R.aN);
  gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(true);
}

/* ---------- 게임 연결 ---------- */
function pick(set,P,type){
  if(!set) return null; let key=type;
  // 액티브 1 = 엘프(아르카나) 진영 스킬, 액티브 2 = 사이보그(오버로드) 진영 스킬, 궁극기 = R
  const sk=XF.SKILLS&&XF.SKILLS[type];
  if(set.skill1&&P.load&&(type===P.load.q||type===P.load.e)&&sk) key=sk.side==='elf'?'skill1':'skill2';
  else if(set.skill1&&P.load&&type===P.load.r) key='ult';
  const m=set[key]; return m&&data.effects[m.id]?m:null;
}
function onAct(P,type){
  if(!ready) return false;
  const m=((P.harmT>0||P.burst==='harm')&&pick(MAP.harm,P,type))||pick(MAP[P.char],P,type); if(!m) return false;
  // 스킬(Q · E · 궁극기 · 하모닉 스킬)은 공중제비를 돌며 사용
  // 공중제비(덤블링)는 제로의 액티브 2 에서만
  if(XF.Game&&XF.Game.flip&&m.flip) XF.Game.flip(m.flip.dur,m.flip.dir,m.flip.hop);
  play(m.id,{x:P.x,y:P.y,z:P.z,yaw:P.yaw,delay:m.delay||0,speed:m.speed||1,follow:m.follow?P:null});
  return true;
}

function load(renderer){
  R=renderer; gl=R.gl; GL2=!!R.gl2;
  if(!GL2){ EXT.deriv=gl.getExtension('OES_standard_derivatives'); EXT.u32=gl.getExtension('OES_element_index_uint'); if(!EXT.deriv) XF.BFX.samples=1; }
  XF.BFX.status='loading'; XF.BFX.gl=GL2?'webgl2':'webgl1';
  fetch(URL_FX).then(r=>{ if(!r.ok) throw new Error(r.status); return r.json(); }).then(j=>{
    data=j; for(const n in data.materials){ data.materials[n].name=n; compile(n); }
    const ext=gl.getExtension('KHR_parallel_shader_compile');
    const wait=()=>{ const all=Object.values(progs); if(ext&&all.some(P=>!gl.getProgramParameter(P.prog,ext.COMPLETION_STATUS_KHR))) return setTimeout(wait,50);
      let bad=0; for(const P of all) if(!finish(P)) bad++;
      ready=true; XF.BFX.status=bad?'ok (셰이더 오류 '+bad+')':'ok';
      for(const [id,o] of pending.splice(0)) play(id,o); };
    wait();
  }).catch(e=>{ failed=true; XF.BFX.status='none'; console.info('XF: 블렌더 이펙트 없음 ('+e.message+')'); });
  const prev=R.afterFx; R.afterFx=()=>{ if(prev)prev(); draw(); };
  if(R.post) R.post.onGlow=()=>{ if(XF.BFX.glow>0) draw(true); };
}
Object.assign(XF.BFX,{load,play,update,onAct,evalCurve,get ready(){return ready;}});
})();
