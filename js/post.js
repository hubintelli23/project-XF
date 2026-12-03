/* XF 신스에테르0 — post.js : 발광(블룸) 후처리  (v0.6.6)
 * 장면을 화면 대신 텍스처에 그린 뒤 → 밝은 부분만 뽑기 → 1/2 · 1/4 · 1/8 크기로 줄이며 흐리기 → 원래 화면에 더하기.
 * WebGL2 에서는 안티에일리어싱(MSAA)도 유지. XF.Post.strength 0 이면 꺼짐. */
(function(){
'use strict';
const XF=window.XF=window.XF||{};
const VQ=`attribute vec2 aQ; varying vec2 vT; void main(){ vT=aQ*.5+.5; gl_Position=vec4(aQ,0.,1.); }`;
const F_BRIGHT=`precision mediump float; varying vec2 vT; uniform sampler2D uS; uniform vec2 uPx; uniform float uTh;
void main(){ vec3 c=vec3(0.);
 c+=texture2D(uS,vT+uPx*vec2(-.5,-.5)).rgb; c+=texture2D(uS,vT+uPx*vec2(.5,-.5)).rgb; c+=texture2D(uS,vT+uPx*vec2(-.5,.5)).rgb; c+=texture2D(uS,vT+uPx*vec2(.5,.5)).rgb; c*=.25;
 float l=max(c.r,max(c.g,c.b)); float k=clamp((l-uTh)/(1.-uTh+1e-3),0.,1.); k=k*k*(3.-2.*k);
 gl_FragColor=vec4(c*k,1.); }`;
const F_BLUR=`precision mediump float; varying vec2 vT; uniform sampler2D uS; uniform vec2 uD;
void main(){ vec3 c=texture2D(uS,vT).rgb*.2270;
 c+=(texture2D(uS,vT+uD*1.3846).rgb+texture2D(uS,vT-uD*1.3846).rgb)*.3162;
 c+=(texture2D(uS,vT+uD*3.2308).rgb+texture2D(uS,vT-uD*3.2308).rgb)*.0703;
 gl_FragColor=vec4(c,1.); }`;
const F_COMP=`precision mediump float; varying vec2 vT; uniform sampler2D uS; uniform sampler2D uB1; uniform sampler2D uB2; uniform sampler2D uB3; uniform float uK;
void main(){ vec3 s=texture2D(uS,vT).rgb; vec3 b=texture2D(uB1,vT).rgb*.3+texture2D(uB2,vT).rgb*.4+texture2D(uB3,vT).rgb*.5;
 vec3 c=s+b*uK; c=c/(1.+max(c-1.,0.)*.5);   // 넘치는 밝기 부드럽게
 gl_FragColor=vec4(c,1.); }`;

class Post{
  constructor(R){
    this.R=R; const gl=this.gl=R.gl; this.strength=1; this.threshold=.75; this.ok=false;
    try{
      const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));return o;};
      const pr=(fs,names)=>{const p=gl.createProgram();gl.attachShader(p,sh(gl.VERTEX_SHADER,VQ));gl.attachShader(p,sh(gl.FRAGMENT_SHADER,fs));gl.bindAttribLocation(p,0,'aQ');gl.linkProgram(p);
        const u={};names.forEach(n=>u[n]=gl.getUniformLocation(p,n));return {p,u};};
      this.pB=pr(F_BRIGHT,['uS','uPx','uTh']); this.pL=pr(F_BLUR,['uS','uD']); this.pC=pr(F_COMP,['uS','uB1','uB2','uB3','uK']);
      this.q=gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER,this.q); gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
      this.w=0; this.h=0; this.ok=true;
    }catch(e){ console.warn('XF 블룸 사용 불가',e); }
  }
  tex(w,h){ const gl=this.gl,t=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,t);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,w,h,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    const f=gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER,f); gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);
    return {t,f,w,h}; }
  free(){ const gl=this.gl; for(const o of (this.all||[])){ if(o.t)gl.deleteTexture(o.t); if(o.f)gl.deleteFramebuffer(o.f); if(o.rb)gl.deleteRenderbuffer(o.rb); if(o.rbc)gl.deleteRenderbuffer(o.rbc); } this.all=[]; }
  setup(w,h){
    const gl=this.gl; this.free(); this.w=w; this.h=h;
    this.scene=this.tex(w,h);
    const R=this.R, samples=R.gl2?Math.min(4,gl.getParameter(gl.MAX_SAMPLES)):0;
    if(samples>1){ // MSAA 렌더버퍼 → scene 텍스처로 복사
      const f=gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER,f);
      const rbc=gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER,rbc); gl.renderbufferStorageMultisample(gl.RENDERBUFFER,samples,gl.RGBA8,w,h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.RENDERBUFFER,rbc);
      const rb=gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER,rb); gl.renderbufferStorageMultisample(gl.RENDERBUFFER,samples,gl.DEPTH_COMPONENT24,w,h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,rb);
      this.ms={f,rb,rbc};
    } else {
      this.ms=null; gl.bindFramebuffer(gl.FRAMEBUFFER,this.scene.f);
      const rb=gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER,rb); gl.renderbufferStorage(gl.RENDERBUFFER,gl.DEPTH_COMPONENT16,w,h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,rb); this.scene.rb=rb;
    }
    const L=[]; let lw=w,lh=h;
    for(let i=0;i<3;i++){ lw=Math.max(1,lw>>1); lh=Math.max(1,lh>>1); L.push([this.tex(lw,lh),this.tex(lw,lh)]); }
    this.lv=L; this.all=[this.scene,...L.flat()]; if(this.ms) this.all.push(this.ms);
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);
    this.ok=gl.checkFramebufferStatus?true:true;
  }
  active(){ return this.ok&&this.strength>0; }
  begin(){ // flush 의 첫 그리기 전에
    if(!this.active()) return;
    const gl=this.gl,c=this.R.canvas; if(c.width!==this.w||c.height!==this.h) this.setup(c.width,c.height);
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.ms?this.ms.f:this.scene.f); gl.viewport(0,0,this.w,this.h);
  }
  pass(P,dst,bindings){ const gl=this.gl; gl.useProgram(P.p); gl.bindFramebuffer(gl.FRAMEBUFFER,dst?dst.f:null);
    gl.viewport(0,0,dst?dst.w:this.w,dst?dst.h:this.h); bindings(P.u); gl.drawArrays(gl.TRIANGLE_STRIP,0,4); }
  end(){
    if(!this.active()) return;
    const gl=this.gl,R=this.R;
    if(this.ms){ gl.bindFramebuffer(gl.READ_FRAMEBUFFER,this.ms.f); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,this.scene.f);
      gl.blitFramebuffer(0,0,this.w,this.h,0,0,this.w,this.h,gl.COLOR_BUFFER_BIT,gl.NEAREST); gl.bindFramebuffer(gl.READ_FRAMEBUFFER,null); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,null); }
    if(R.gl2) gl.bindVertexArray(null);
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.depthMask(false);
    gl.bindBuffer(gl.ARRAY_BUFFER,this.q); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
    for(let i=1;i<8;i++) gl.disableVertexAttribArray(i);
    gl.activeTexture(gl.TEXTURE0);
    const tx=(u,t,unit)=>{ gl.activeTexture(gl.TEXTURE0+unit); gl.bindTexture(gl.TEXTURE_2D,t); gl.uniform1i(u,unit); };
    let src=this.scene;
    this.lv.forEach((lv,i)=>{
      const [a,b]=lv;
      if(i===0){ this.pass(this.pB,a,u=>{ tx(u.uS,src.t,0); gl.uniform2f(u.uPx,1/src.w,1/src.h); gl.uniform1f(u.uTh,this.threshold); });
        // 선택 발광: 이펙트(블렌더 이펙트)는 밝기와 상관없이 발광 버퍼에 한 번 더 그림
        if(this.onGlow){ gl.bindFramebuffer(gl.FRAMEBUFFER,a.f); gl.viewport(0,0,a.w,a.h); this.onGlow();
          if(R.gl2) gl.bindVertexArray(null);
          gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.depthMask(false);
          gl.bindBuffer(gl.ARRAY_BUFFER,this.q); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0); for(let k=1;k<8;k++) gl.disableVertexAttribArray(k); } }
      else this.pass(this.pL,a,u=>{ tx(u.uS,src.t,0); gl.uniform2f(u.uD,0,0); });     // 축소 복사
      this.pass(this.pL,b,u=>{ tx(u.uS,a.t,0); gl.uniform2f(u.uD,1/a.w,0); });
      this.pass(this.pL,a,u=>{ tx(u.uS,b.t,0); gl.uniform2f(u.uD,0,1/a.h); });
      src=a;
    });
    this.pass(this.pC,null,u=>{ tx(u.uS,this.scene.t,0); tx(u.uB1,this.lv[0][0].t,1); tx(u.uB2,this.lv[1][0].t,2); tx(u.uB3,this.lv[2][0].t,3); gl.uniform1f(u.uK,this.strength); });
    for(let i=3;i>=0;i--){ gl.activeTexture(gl.TEXTURE0+i); gl.bindTexture(gl.TEXTURE_2D,null); }
    // 기본 렌더러 상태 복구
    gl.useProgram(R.prog); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.enableVertexAttribArray(R.aP); gl.enableVertexAttribArray(R.aN);
  }
}
XF.Post=Post;
})();
