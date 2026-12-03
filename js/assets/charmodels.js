/* XF 신스에테르0 — charmodels.js : 실제 캐릭터 모델(GLB) 교체
 * models/<아바타 id>.glb 가 있으면 도형 캐릭터 대신 그 모델을 그린다. (텍스처 포함 GLB, 뼈 22개 — tools/vrm2web.py 로 VRM 에서 변환)
 * 게임 로직 · 자세 · 무기 · 판정은 기존 도형 리그가 그대로 계산하고, 매 프레임 그 자세를 모델 뼈에 옮긴다 (관절 방향 맞추기).
 * 무기는 도형 무기를 그대로 손에 들고, 몸 도형만 숨긴다. 파일을 못 읽으면 도형 캐릭터 그대로. */
(function(){
'use strict';
const XF = window.XF = window.XF || {};
const FILES = { synthe:'models/synthe.glb?v=0.6.2', zero:'models/zero.glb?v=0.6.2' };

/* ---------- 쿼터니언 ---------- */
const Q = {
  mul(a,b){ return [a[3]*b[0]+a[0]*b[3]+a[1]*b[2]-a[2]*b[1], a[3]*b[1]-a[0]*b[2]+a[1]*b[3]+a[2]*b[0], a[3]*b[2]+a[0]*b[1]-a[1]*b[0]+a[2]*b[3], a[3]*b[3]-a[0]*b[0]-a[1]*b[1]-a[2]*b[2]]; },
  inv(q){ return [-q[0],-q[1],-q[2],q[3]]; },
  rot(q,v){ const x=q[0],y=q[1],z=q[2],w=q[3]; const tx=2*(y*v[2]-z*v[1]), ty=2*(z*v[0]-x*v[2]), tz=2*(x*v[1]-y*v[0]);
    return [v[0]+w*tx+(y*tz-z*ty), v[1]+w*ty+(z*tx-x*tz), v[2]+w*tz+(x*ty-y*tx)]; },
  norm(q){ const l=Math.hypot(q[0],q[1],q[2],q[3])||1; return [q[0]/l,q[1]/l,q[2]/l,q[3]/l]; },
  fromTo(a,b){ const la=Math.hypot(...a)||1, lb=Math.hypot(...b)||1; const ax=a[0]/la,ay=a[1]/la,az=a[2]/la,bx=b[0]/lb,by=b[1]/lb,bz=b[2]/lb;
    const d=ax*bx+ay*by+az*bz; if(d<-.9999){ let px=0,py=-az,pz=ay; if(Math.abs(ax)<.1&&Math.abs(az)<.1){px=-ay;py=ax;pz=0;} return Q.norm([px,py,pz,0]); }
    return Q.norm([ay*bz-az*by, az*bx-ax*bz, ax*by-ay*bx, 1+d]); },
  fromM(m){ // 열 우선 4x4 의 회전 부분 (스케일 제거)
    const sx=Math.hypot(m[0],m[1],m[2])||1, sy=Math.hypot(m[4],m[5],m[6])||1, sz=Math.hypot(m[8],m[9],m[10])||1;
    const a=m[0]/sx,b=m[4]/sy,c=m[8]/sz,d=m[1]/sx,e=m[5]/sy,f=m[9]/sz,g=m[2]/sx,h=m[6]/sy,i=m[10]/sz; const t=a+e+i;
    if(t>0){const s=Math.sqrt(t+1)*2;return Q.norm([(h-f)/s,(c-g)/s,(d-b)/s,s/4]);}
    if(a>e&&a>i){const s=Math.sqrt(1+a-e-i)*2;return Q.norm([s/4,(b+d)/s,(c+g)/s,(h-f)/s]);}
    if(e>i){const s=Math.sqrt(1+e-a-i)*2;return Q.norm([(b+d)/s,s/4,(f+h)/s,(c-g)/s]);}
    const s=Math.sqrt(1+i-a-e)*2;return Q.norm([(c+g)/s,(f+h)/s,s/4,(d-b)/s]); },
  toM(o,q,p,s){ const x=q[0],y=q[1],z=q[2],w=q[3];
    o[0]=(1-2*(y*y+z*z))*s;o[1]=2*(x*y+z*w)*s;o[2]=2*(x*z-y*w)*s;o[3]=0;
    o[4]=2*(x*y-z*w)*s;o[5]=(1-2*(x*x+z*z))*s;o[6]=2*(y*z+x*w)*s;o[7]=0;
    o[8]=2*(x*z+y*w)*s;o[9]=2*(y*z-x*w)*s;o[10]=(1-2*(x*x+y*y))*s;o[11]=0;
    o[12]=p[0];o[13]=p[1];o[14]=p[2];o[15]=1; return o; }
};
const mtx=(m,v)=>[m[0]*v[0]+m[4]*v[1]+m[8]*v[2]+m[12], m[1]*v[0]+m[5]*v[1]+m[9]*v[2]+m[13], m[2]*v[0]+m[6]*v[1]+m[10]*v[2]+m[14]];
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]];

/* ---------- GLB 읽기 ---------- */
const CT={5121:Uint8Array,5123:Uint16Array,5125:Uint32Array,5126:Float32Array}, NC={SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16};
function parseGLB(buf){
  const dv=new DataView(buf); if(dv.getUint32(0,true)!==0x46546C67) throw new Error('GLB 아님');
  const jl=dv.getUint32(12,true); const json=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,20,jl)));
  const binOff=20+jl+8; const bin=buf.slice(binOff, binOff+dv.getUint32(20+jl,true));
  const acc=i=>{ const a=json.accessors[i], v=json.bufferViews[a.bufferView], T=CT[a.componentType];
    return new T(bin.slice((v.byteOffset||0)+(a.byteOffset||0), (v.byteOffset||0)+(a.byteOffset||0)+a.count*NC[a.type]*T.BYTES_PER_ELEMENT)); };
  const view=i=>{ const v=json.bufferViews[i]; return new Uint8Array(bin,(v.byteOffset||0),v.byteLength); };
  return {json,acc,view};
}

/* ---------- 셰이더 (스키닝 · 툰) ---------- */
const MAXJ=24;
const VS=`attribute vec3 aP;attribute vec3 aN;attribute vec2 aUV;attribute vec4 aJ;attribute vec4 aW;
uniform mat4 uVP;uniform mat4 uJ[${MAXJ}];varying vec3 vN;varying vec3 vW;varying vec2 vUV;
void main(){mat4 s=uJ[int(aJ.x)]*aW.x+uJ[int(aJ.y)]*aW.y+uJ[int(aJ.z)]*aW.z+uJ[int(aJ.w)]*aW.w;
vec4 w=s*vec4(aP,1.);vW=w.xyz;vN=mat3(s)*aN;vUV=aUV;gl_Position=uVP*w;}`;
const FS=`precision mediump float;varying vec3 vN;varying vec3 vW;varying vec2 vUV;
uniform sampler2D uTex;uniform vec4 uBase;uniform vec3 uShade;uniform float uCut;uniform float uAlpha;
uniform vec3 uL;uniform vec3 uCam;uniform vec3 uFogC;uniform float uFogD;
uniform vec3 uPLp[8];uniform vec3 uPLc[8];uniform float uPLr[8];
uniform vec4 uTint;uniform vec3 uEmit;
void main(){
 vec4 tc=texture2D(uTex,vUV)*uBase; if(tc.a<uCut)discard;
 vec3 n=normalize(vN);if(!gl_FrontFacing)n=-n;
 if(uTint.w>1.5){gl_FragColor=vec4(uTint.rgb,uAlpha*tc.a);return;}
 vec3 L=normalize(uL);float ndl=dot(n,L)*.5+.5;float toon=smoothstep(.42,.56,ndl);
 vec3 lit=mix(uShade,vec3(1.),toon);
 float amb=.62+.38*(n.y*.5+.5);
 vec3 col=tc.rgb*lit*amb;
 for(int i=0;i<8;i++){vec3 d=uPLp[i]-vW;float l=length(d);float r=uPLr[i];if(r>0.){float at=max(1.-l/r,0.);at*=at;col+=tc.rgb*uPLc[i]*at*max(dot(n,d/l),0.)*.9;}}
 vec3 vv=normalize(uCam-vW);float rim=pow(1.-max(dot(n,vv),0.),4.);col+=rim*.12*vec3(.55,.7,.95);
 if(uTint.w>.5)col=mix(col,uTint.rgb,.55);
 col+=uEmit;
 float dist=length(uCam-vW);float f=1.-exp(-pow(dist*uFogD,2.));col=mix(col,uFogC,clamp(f,0.,1.));
 gl_FragColor=vec4(col,tc.a*uAlpha);
}`;

let prog=null, loc=null, whiteTex=null;
function initGL(R){
  if(prog) return; const gl=R.gl;
  const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));return o;};
  prog=gl.createProgram();gl.attachShader(prog,sh(gl.VERTEX_SHADER,VS));gl.attachShader(prog,sh(gl.FRAGMENT_SHADER,FS));
  gl.bindAttribLocation(prog,0,'aP'); gl.linkProgram(prog);
  if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(prog));
  loc={a:{}};['aP','aN','aUV','aJ','aW'].forEach(n=>loc.a[n]=gl.getAttribLocation(prog,n));
  ['uVP','uJ','uTex','uBase','uShade','uCut','uAlpha','uL','uCam','uFogC','uFogD','uPLp','uPLc','uPLr','uTint','uEmit'].forEach(n=>loc[n]=gl.getUniformLocation(prog,n));
  whiteTex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,whiteTex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([255,255,255,255]));
  // 렌더러에 패스 연결: 불투명 다음 · 가산 패스 안
  R.afterOpaque=()=>drawQueue(R,false);
  R.afterAdd=()=>drawQueue(R,true);
}

/* ---------- 모델 ---------- */
class Model{
  constructor(R,glb){
    const gl=R.gl,{json,acc,view}=glb; this.ready=false;
    // 뼈
    const skin=json.skins[0]; this.joints=skin.joints.map(ni=>{const n=json.nodes[ni];return {name:n.name,node:ni,t:n.translation||[0,0,0],r:n.rotation||[0,0,0,1],parent:-1};});
    const idxOf={}; skin.joints.forEach((ni,i)=>idxOf[ni]=i);
    json.nodes.forEach((n,ni)=>(n.children||[]).forEach(c=>{ if(idxOf[c]!==undefined) this.joints[idxOf[c]].parent=idxOf[ni]!==undefined?idxOf[ni]:-1; }));
    this.ibm=acc(skin.inverseBindMatrices); this.byName={}; this.joints.forEach((j,i)=>this.byName[j.name]=i);
    // 텍스처
    this.tex=(json.textures||[]).map(()=>whiteTex);
    (json.textures||[]).forEach((t,ti)=>{ const im=json.images[t.source]; const blob=new Blob([view(im.bufferView)],{type:im.mimeType});
      const img=new Image(); img.onload=()=>{ const tx=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,tx);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false); gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img);
        const pot=(img.width&(img.width-1))===0&&(img.height&(img.height-1))===0;
        if(pot){gl.generateMipmap(gl.TEXTURE_2D);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.REPEAT);}
        else{gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);}
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR); this.tex[ti]=tx; URL.revokeObjectURL(img.src); };
      img.src=URL.createObjectURL(blob); });
    // 메시
    const uint32=R.gl2||gl.getExtension('OES_element_index_uint');
    this.prims=[];
    for(const p of json.meshes[0].primitives){
      const a=p.attributes, mt=json.materials[p.material]||{}, pbr=mt.pbrMetallicRoughness||{};
      const buf=(arr)=>{const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,arr,gl.STATIC_DRAW);return b;};
      const ix=acc(p.indices); if(ix instanceof Uint32Array&&!uint32) continue;
      const ib=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,ib);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,ix,gl.STATIC_DRAW);
      this.prims.push({ p:buf(acc(a.POSITION)), n:buf(acc(a.NORMAL)), uv:buf(acc(a.TEXCOORD_0)), j:buf(acc(a.JOINTS_0)), w:buf(acc(a.WEIGHTS_0)),
        ib, count:ix.length, itype:ix instanceof Uint32Array?gl.UNSIGNED_INT:gl.UNSIGNED_SHORT,
        tex:pbr.baseColorTexture?pbr.baseColorTexture.index:-1, base:pbr.baseColorFactor||[1,1,1,1],
        shade:(mt.extras&&mt.extras.shade)||[.75,.7,.75], cut:mt.alphaMode==='MASK'?(mt.alphaCutoff!==undefined?mt.alphaCutoff:.5):(mt.alphaMode==='BLEND'?.02:-1),
        blend:mt.alphaMode==='BLEND' });
    }
    this.prims.sort((x,y)=>(x.blend?1:0)-(y.blend?1:0));
    // 기본 자세(모델 공간) 월드
    this.restW=this.world(this.joints.map(j=>j.r), null);
    this.ready=true;
  }
  world(locR, hipsT){ // 반환: [{p,r}] 모델 공간
    const out=new Array(this.joints.length);
    for(let i=0;i<this.joints.length;i++){ const j=this.joints[i]; const t=(i===this.hips&&hipsT)?hipsT:j.t;
      if(j.parent<0) out[i]={p:t.slice(),r:locR[i].slice()};
      else{ const P=out[j.parent]; const pp=Q.rot(P.r,t); out[i]={p:[P.p[0]+pp[0],P.p[1]+pp[1],P.p[2]+pp[2]], r:Q.mul(P.r,locR[i])}; } }
    return out;   // 뼈 순서는 부모가 먼저 (vrm2web 출력 순서)
  }
}

/* ---------- 리그 ↔ 모델 연결 ---------- */
const models={}, waiting=[];
class Instance{
  constructor(model,rig){
    this.m=model; this.rig=rig; const J=n=>model.byName[n];
    model.hips=J('hips');
    this.idx={hips:J('hips'),spine:J('spine'),neck:J('neck'),head:J('head'),
      uArm:[J('leftUpperArm'),J('rightUpperArm')], lArm:[J('leftLowerArm'),J('rightLowerArm')], hand:[J('leftHand'),J('rightHand')],
      uLeg:[J('leftUpperLeg'),J('rightUpperLeg')], lLeg:[J('leftLowerLeg'),J('rightLowerLeg')], foot:[J('leftFoot'),J('rightFoot')]};
    const rw=model.restW, hipsY=rw[this.idx.hips].p[1];
    this.baseScale=(rig.st.hip||1)/Math.max(.01,hipsY);
    // 좌우 짝: 모델 왼팔이 있는 x 부호와 같은 쪽의 도형 팔
    const mLeftX=rw[this.idx.uArm[0]].p[0], rLX=rig.armL.sh.p[0];
    const same=Math.sign(mLeftX)===Math.sign(rLX);
    this.arm=same?[rig.armL,rig.armR]:[rig.armR,rig.armL]; this.leg=same?[rig.legL,rig.legR]:[rig.legR,rig.legL];
    this.pal=new Float32Array(MAXJ*16); this.tmp=new Float32Array(16);
    // 도형 몸 숨기기 (무기는 남김)
    const keep=new Set(); const mark=n=>{keep.add(n);n.kids.forEach(mark);}; if(rig.weapon) mark(rig.weapon);
    const hide=n=>{ if(n.mesh&&!keep.has(n)) n.hideMesh=true; n.kids.forEach(hide); }; hide(rig.root);
    rig.root.post=(R)=>this.draw(R);
  }
  draw(R){
    const m=this.m, rig=this.rig, I=this.idx; if(!m.ready) return;
    const RM=rig.root.M; const rootQ=Q.fromM(RM), rootP=[RM[12],RM[13],RM[14]], rs=Math.hypot(RM[0],RM[1],RM[2])||1;
    const sc=this.baseScale*rs, iq=Q.inv(rootQ);
    const toModel=p=>{const d=Q.rot(iq,sub(p,rootP));return [d[0]/sc,d[1]/sc,d[2]/sc];};
    const jp=n=>toModel([n.M[12],n.M[13],n.M[14]]), jq=n=>Q.mul(iq,Q.fromM(n.M));
    const loc=m.joints.map(j=>j.r.slice()); let hipsT=null; let W=m.world(loc,null);
    const setWorldRot=(i,q)=>{ const p=m.joints[i].parent; loc[i]=p<0?q:Q.mul(Q.inv(W[p].r),q); W=m.world(loc,hipsT); };
    // 몸통: 기본 자세 대비 회전량
    hipsT=jp(rig.hips); W=m.world(loc,hipsT);
    setWorldRot(I.hips, Q.mul(jq(rig.hips), m.restW[I.hips].r));
    if(I.spine!==undefined) setWorldRot(I.spine, Q.mul(jq(rig.spine), m.restW[I.spine].r));
    if(I.neck!==undefined) setWorldRot(I.neck, Q.mul(jq(rig.neck), m.restW[I.neck].r));
    if(I.head!==undefined) setWorldRot(I.head, Q.mul(jq(rig.headN), m.restW[I.head].r));
    // 팔 · 다리: 관절 방향 맞추기
    const aim=(b,child,from,to)=>{ if(b===undefined||child===undefined) return; const cur=sub(W[child].p,W[b].p), want=sub(to,from);
      setWorldRot(b, Q.mul(Q.fromTo(cur,want), W[b].r)); };
    for(let s=0;s<2;s++){
      const a=this.arm[s], l=this.leg[s];
      aim(I.uArm[s],I.lArm[s], jp(a.sh),jp(a.el));
      aim(I.lArm[s],I.hand[s], jp(a.el),jp(a.hand));
      const ank=toModel(mtx(l.kn.M,[0,-.43*(rig.st.legLen||1),0]));
      aim(I.uLeg[s],I.lLeg[s], jp(l.hp),jp(l.kn));
      aim(I.lLeg[s],I.foot[s], jp(l.kn),ank);
    }
    // 팔레트 = 루트 * 뼈(모델 공간) * 역바인드
    const root=Q.toM(new Float32Array(16),rootQ,rootP,sc), jm=this.tmp, out=this.pal, t2=new Float32Array(16);
    for(let i=0;i<m.joints.length&&i<MAXJ;i++){ Q.toM(jm,W[i].r,W[i].p,1); XF.m4.mul(t2,root,jm); XF.m4.mul(jm,t2,m.ibm.subarray(i*16,i*16+16)); out.set(jm,i*16); }
    const ov=R.ovr; R.skinQ=R.skinQ||[];
    R.skinQ.push({m, pal:out.slice(0), add:!!(ov&&ov.o&&ov.o.add), tint:ov&&ov.c?ov.c:null, alpha:ov&&ov.o&&ov.o.a!==undefined?Math.min(1,ov.o.a):1, emit:ov&&ov.o&&ov.o.e?ov.o.e:null});
  }
}
function drawQueue(R,addPass){
  const q=R.skinQ; if(!q||!q.length) return;
  const items=q.filter(x=>x.add===addPass); if(!items.length){ if(addPass) q.length=0; return; }
  const gl=R.gl; gl.useProgram(prog);
  gl.uniformMatrix4fv(loc.uVP,false,R.vp); gl.uniform3fv(loc.uL,R.lightDir); gl.uniform3fv(loc.uCam,R.camPos); gl.uniform3fv(loc.uFogC,R.fogColor); gl.uniform1f(loc.uFogD,R.fogDen);
  gl.uniform3fv(loc.uPLp,R.plp); gl.uniform3fv(loc.uPLc,R.plc); gl.uniform1fv(loc.uPLr,R.plr);
  gl.activeTexture(gl.TEXTURE0); gl.uniform1i(loc.uTex,0);
  const A=loc.a; for(const k in A) if(A[k]>=0) gl.enableVertexAttribArray(A[k]);
  for(const it of items){
    gl.uniformMatrix4fv(loc.uJ,false,it.pal);
    gl.uniform4f(loc.uTint, it.tint?it.tint[0]:0, it.tint?it.tint[1]:0, it.tint?it.tint[2]:0, addPass?2:(it.tint?1:0));
    gl.uniform3fv(loc.uEmit, it.emit||[0,0,0]);
    for(const p of it.m.prims){
      const blend=addPass||p.blend||it.alpha<1;
      if(!addPass){ if(blend){gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);gl.depthMask(false);} else {gl.disable(gl.BLEND);gl.depthMask(true);} }
      gl.uniform1f(loc.uAlpha,it.alpha); gl.uniform4fv(loc.uBase,p.base); gl.uniform3fv(loc.uShade,p.shade); gl.uniform1f(loc.uCut,p.cut);
      gl.bindTexture(gl.TEXTURE_2D,p.tex>=0?it.m.tex[p.tex]:whiteTex);
      gl.bindBuffer(gl.ARRAY_BUFFER,p.p);gl.vertexAttribPointer(A.aP,3,gl.FLOAT,false,0,0);
      if(A.aN>=0){gl.bindBuffer(gl.ARRAY_BUFFER,p.n);gl.vertexAttribPointer(A.aN,3,gl.FLOAT,false,0,0);}
      if(A.aUV>=0){gl.bindBuffer(gl.ARRAY_BUFFER,p.uv);gl.vertexAttribPointer(A.aUV,2,gl.FLOAT,false,0,0);}
      if(A.aJ>=0){gl.bindBuffer(gl.ARRAY_BUFFER,p.j);gl.vertexAttribPointer(A.aJ,4,gl.UNSIGNED_BYTE,false,0,0);}
      if(A.aW>=0){gl.bindBuffer(gl.ARRAY_BUFFER,p.w);gl.vertexAttribPointer(A.aW,4,gl.FLOAT,false,0,0);}
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,p.ib); gl.drawElements(gl.TRIANGLES,p.count,p.itype,0);
    }
  }
  for(const k in A) if(A[k]>=0) gl.disableVertexAttribArray(A[k]);
  if(addPass) q.length=0;
  // 기본 렌더러 상태로 복귀
  gl.useProgram(R.prog); gl.enableVertexAttribArray(R.aP); gl.enableVertexAttribArray(R.aN);
  if(!addPass){ gl.disable(gl.BLEND); gl.depthMask(true); }
}

XF.CharModels={
  status:{},
  attach(rig,id){ const m=models[id]; if(m&&m.ready){ rig.model=new Instance(m,rig); } else if(FILES[id]) waiting.push([rig,id]); },
  load(R){
    try{ initGL(R); }catch(e){ console.warn('XF 캐릭터 모델 셰이더 실패 — 도형 캐릭터 사용',e); return; }
    for(const id in FILES){
      this.status[id]='loading';
      fetch(FILES[id]).then(r=>{ if(!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
        .then(buf=>{ models[id]=new Model(R,parseGLB(buf)); this.status[id]='ok';
          for(let i=waiting.length-1;i>=0;i--) if(waiting[i][1]===id){ const rg=waiting[i][0]; waiting.splice(i,1); rg.model=new Instance(models[id],rg); } })
        .catch(e=>{ this.status[id]='none'; console.info('XF: '+id+' 모델 없음 — 도형 캐릭터 사용 ('+e.message+')'); });
    }
  }
};
})();
