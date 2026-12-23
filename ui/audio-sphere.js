(() => {
  "use strict";
  const stage = document.getElementById("speakerStage");
  const canvas = document.getElementById("audioSphereCanvas");
  if (!stage || !canvas) return;
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) return;

  const cover = document.getElementById("cover");
  const title = document.getElementById("trackTitle");
  const modeLabel = document.getElementById("audioSphereMode");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const state = { w: 1, h: 1, dpr: 1, colors: [[174,132,220],[92,115,190],[221,147,190]], playing: false, alice: "idle", visible: true, phase: 0, energy: 0, targetEnergy: 0, last: 0, coverKey: "", framePending: false };
  const clamp = (v,a,b) => Math.max(a,Math.min(b,v));
  const mix = (a,b,t) => a+(b-a)*t;
  const rgba = (c,a) => `rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`;

  function sampleCover() {
    const key = cover?.currentSrc || cover?.src || "";
    if (!key || key === state.coverKey || !cover.complete || !cover.naturalWidth) return;
    state.coverKey = key;
    try {
      const probe = document.createElement("canvas");
      probe.width = probe.height = 24;
      const p = probe.getContext("2d", { willReadFrequently: true });
      p.drawImage(cover, 0, 0, 24, 24);
      const data = p.getImageData(0, 0, 24, 24).data;
      const buckets = [[0,0,0,0],[0,0,0,0],[0,0,0,0]];
      for (let i=0;i<data.length;i+=4) {
        const r=data[i],g=data[i+1],b=data[i+2],a=data[i+3]/255;
        if(a<.2) continue;
        const max=Math.max(r,g,b), min=Math.min(r,g,b);
        const sat=max ? (max-min)/max : 0;
        const index=sat>.48 ? 0 : (g>b ? 1 : 2);
        const weight=(.35+sat)*a;
        buckets[index][0]+=r*weight; buckets[index][1]+=g*weight; buckets[index][2]+=b*weight; buckets[index][3]+=weight;
      }
      const next=buckets.map((v,i)=>v[3] ? v.slice(0,3).map(n=>n/v[3]) : state.colors[i]);
      state.colors=next.map((c,i)=>c.map((n,j)=>mix(state.colors[i][j],n,.72)));
    } catch (_) { /* A cross-origin or protected cover simply keeps the current palette. */ }
  }

  function resize() {
    const rect=stage.getBoundingClientRect();
    state.w=Math.max(1,rect.width); state.h=Math.max(1,rect.height);
    const quality=document.documentElement.dataset.graphicsQuality || "balanced";
    const qualityLimit=quality==="economy" ? .65 : quality==="high" ? 1.15 : .85;
    state.dpr=Math.min(window.devicePixelRatio||1,qualityLimit);
    canvas.width=Math.round(state.w*state.dpr);
    canvas.height=Math.round(state.h*state.dpr);
    ctx.setTransform(state.dpr,0,0,state.dpr,0,0);
  }
  new ResizeObserver(resize).observe(stage);
  resize();

  function sync() {
    state.playing=stage.classList.contains("is-playing");
    state.alice=stage.classList.contains("is-listening") ? "listening" :
      stage.classList.contains("is-processing") ? "thinking" :
      stage.classList.contains("is-speaking") ? "speaking" : "idle";
    state.visible=!document.querySelector("#page-overview .overview-grid")?.classList.contains("stage-hidden") && !document.hidden;
    state.targetEnergy=state.playing ? 1 : state.alice!=="idle" ? .48 : .12;
    if(modeLabel) modeLabel.textContent=state.alice==="listening" ? "АЛИСА СЛУШАЕТ" :
      state.alice==="thinking" ? "АЛИСА ДУМАЕТ" : state.alice==="speaking" ? "АЛИСА ОТВЕЧАЕТ" :
      state.playing ? "AUDIO SPHERE · LIVE" : "AUDIO SPHERE · IDLE";
    sampleCover();
    scheduleDraw();
  }
  const visibilityButton=document.getElementById("stageVisibilityToggle");
  if(visibilityButton)new MutationObserver(sync).observe(visibilityButton,{attributes:true,attributeFilter:["aria-pressed"]});
  new MutationObserver(sync).observe(stage,{attributes:true,attributeFilter:["class"]});
  if(cover){new MutationObserver(sampleCover).observe(cover,{attributes:true,attributeFilter:["src"]});cover.addEventListener("load",sampleCover);}
  if(title)new MutationObserver(sampleCover).observe(title,{childList:true,subtree:true,characterData:true});
  document.addEventListener("visibilitychange",()=>{sync();});
  sync();

  function scheduleDraw() {
    if(state.framePending || !state.visible) return;
    state.framePending=true;
    requestAnimationFrame((now)=>{state.framePending=false;draw(now);});
  }

  function draw(now) {
    if(!state.visible || !canvas.isConnected) return;
    const dt=Math.min(.05,(now-(state.last||now))/1000); state.last=now;
    const motion=!reducedMotion.matches;
    state.phase += dt*(state.playing?1.12:.22);
    state.energy=mix(state.energy,state.targetEnergy,1-Math.exp(-dt*3.2));
    const {w,h}=state, cx=w*.5, cy=h*.47, base=Math.min(w,h)*(.235+state.energy*.012);
    ctx.clearRect(0,0,w,h);
    const [a,b,c]=state.colors;
    const glow=ctx.createRadialGradient(cx,cy,base*.05,cx,cy,base*2.15);
    glow.addColorStop(0,rgba(a,.16+state.energy*.1)); glow.addColorStop(.42,rgba(b,.085)); glow.addColorStop(1,"rgba(0,0,0,0)");
    ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);

    const pulse=motion ? Math.sin(state.phase*2.15)*(.018+state.energy*.027) : 0;
    const radius=base*(1+pulse);
    const orb=ctx.createRadialGradient(cx-radius*.35,cy-radius*.42,radius*.04,cx,cy,radius);
    orb.addColorStop(0,"rgba(255,255,255,.96)");
    orb.addColorStop(.12,rgba(a,.94)); orb.addColorStop(.48,rgba(b,.78)); orb.addColorStop(.78,rgba(c,.42)); orb.addColorStop(1,rgba(b,.02));
    ctx.save();ctx.globalCompositeOperation="screen";
    ctx.beginPath();ctx.arc(cx,cy,radius,0,Math.PI*2);ctx.fillStyle=orb;ctx.fill();
    ctx.restore();

    for(let ring=0;ring<4;ring++){
      const r=radius*(1.12+ring*.18)+(motion?Math.sin(state.phase*1.35+ring*1.1)*radius*.018:0);
      ctx.beginPath();ctx.ellipse(cx,cy,r,r*(.27+ring*.035),-.28+ring*.18,0,Math.PI*2);
      ctx.strokeStyle=rgba(state.colors[ring%3],.22-ring*.035);ctx.lineWidth=1+state.energy*.55;ctx.stroke();
    }
    const count=72;
    for(let i=0;i<count;i++){
      const t=i/count*Math.PI*2;
      const wave=motion?Math.sin(t*5+state.phase*2.8)*(.025+state.energy*.085):0;
      const r=radius*(1.35+wave);
      const x=cx+Math.cos(t)*r, y=cy+Math.sin(t)*r*.74;
      const alpha=.24+(.5+.5*Math.sin(t*7+state.phase))*0.36;
      ctx.beginPath();ctx.arc(x,y,1+(i%5===0?1.1:0)+state.energy*.5,0,Math.PI*2);
      ctx.fillStyle=rgba(state.colors[i%3],alpha);ctx.fill();
    }
    const bars=56;
    for(let i=0;i<bars;i++){
      const t=i/bars*Math.PI*2;
      const amp=motion ? (.025+.5*state.energy*Math.pow(.5+.5*Math.sin(i*1.73+state.phase*4),2)) : .025;
      const r1=radius*1.52, r2=r1+radius*amp;
      ctx.beginPath();ctx.moveTo(cx+Math.cos(t)*r1,cy+Math.sin(t)*r1*.74);
      ctx.lineTo(cx+Math.cos(t)*r2,cy+Math.sin(t)*r2*.74);
      ctx.strokeStyle=rgba(state.colors[i%3],.18+state.energy*.5);ctx.lineWidth=i%4===0?2:1;ctx.stroke();
    }
    ctx.beginPath();ctx.arc(cx,cy,radius*1.02,0,Math.PI*2);
    ctx.strokeStyle="rgba(255,255,255,.12)";ctx.lineWidth=1;ctx.stroke();
    if(motion || state.playing) scheduleDraw();
    else state.last=now;
  }
  scheduleDraw();
  if(reducedMotion.addEventListener) reducedMotion.addEventListener("change",scheduleDraw);
})();