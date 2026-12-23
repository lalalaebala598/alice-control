(() => {
  "use strict";
  const stage = document.getElementById("speakerStage");
  const canvas = document.getElementById("audioSphereCanvas");
  if (!stage || !canvas) return;
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) return;

  const cover = document.getElementById("cover");
  const modeLabel = document.getElementById("audioSphereMode");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const state = {
    w: 1, h: 1, dpr: 1,
    palette: [[174,132,220],[92,115,190],[221,147,190]],
    from: [[174,132,220],[92,115,190],[221,147,190]],
    to: [[174,132,220],[92,115,190],[221,147,190]],
    playing: false, alice: "idle", visible: true,
    phase: 0, energy: 0, targetEnergy: 0, last: 0,
    coverKey: "", paletteMix: 1, framePending: false, particles: []
  };
  const clamp = (v,a,b) => Math.max(a,Math.min(b,v));
  const mix = (a,b,t) => a+(b-a)*t;
  const rgba = (c,a) => `rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`;

  function setPalette(next) {
    state.from = state.palette.map(c => c.slice());
    state.to = next.map(c => c.slice());
    state.paletteMix = 0;
  }

  function sampleCover() {
    const key = cover?.currentSrc || cover?.src || "";
    if (!key || key === state.coverKey || !cover.complete || !cover.naturalWidth) return;
    state.coverKey = key;
    try {
      const probe = document.createElement("canvas");
      probe.width = probe.height = 28;
      const p = probe.getContext("2d", { willReadFrequently: true });
      p.drawImage(cover, 0, 0, 28, 28);
      const data = p.getImageData(0, 0, 28, 28).data;
      const buckets = [[0,0,0,0],[0,0,0,0],[0,0,0,0]];
      for (let i=0;i<data.length;i+=4) {
        const r=data[i],g=data[i+1],b=data[i+2],a=data[i+3]/255;
        if(a<.2) continue;
        const max=Math.max(r,g,b), min=Math.min(r,g,b);
        const sat=max ? (max-min)/max : 0;
        const index=sat>.42 ? 0 : (g>b ? 1 : 2);
        const weight=(.28+sat*.9)*a;
        buckets[index][0]+=r*weight; buckets[index][1]+=g*weight;
        buckets[index][2]+=b*weight; buckets[index][3]+=weight;
      }
      const next=buckets.map((v,i)=>v[3] ? v.slice(0,3).map(n=>n/v[3]) : state.to[i]);
      // Keep album colors rich but avoid harsh neon and near-white highlights.
      setPalette(next.map(c => {
        const avg=(c[0]+c[1]+c[2])/3;
        return c.map(v=>clamp(mix(avg,v,1.22)*.88+8,18,232));
      }));
    } catch (_) { /* Protected artwork keeps the previous palette. */ }
  }

  function resize() {
    const rect=stage.getBoundingClientRect();
    state.w=Math.max(1,rect.width); state.h=Math.max(1,rect.height);
    const quality=document.documentElement.dataset.graphicsQuality || "balanced";
    const limit=quality==="economy" ? .65 : quality==="high" ? 1.35 : 1;
    state.dpr=Math.min(window.devicePixelRatio||1,limit);
    canvas.width=Math.round(state.w*state.dpr);
    canvas.height=Math.round(state.h*state.dpr);
    ctx.setTransform(state.dpr,0,0,state.dpr,0,0);
    seedParticles();
  }

  function seedParticles() {
    const count=Math.round(clamp(state.w*state.h/11500,22,72));
    state.particles=Array.from({length:count},(_,i)=>({
      x:((i*0.61803398875)%1)*state.w,
      y:((i*0.754877666)%1)*state.h,
      r:.45+((i*7)%10)/10,
      phase:i*2.399,
      drift:.12+((i*3)%8)/20
    }));
  }

  new ResizeObserver(resize).observe(stage);
  resize();

  function sync() {
    state.playing=stage.classList.contains("is-playing");
    state.alice=stage.classList.contains("is-listening") ? "listening" :
      stage.classList.contains("is-processing") ? "thinking" :
      stage.classList.contains("is-speaking") ? "speaking" : "idle";
    state.visible=!document.querySelector("#page-overview .overview-grid")?.classList.contains("stage-hidden") && !document.hidden;
    state.targetEnergy=state.playing ? 1 : state.alice!=="idle" ? .46 : .1;
    if(modeLabel) modeLabel.textContent=state.alice==="listening" ? "АЛИСА СЛУШАЕТ" :
      state.alice==="thinking" ? "АЛИСА ДУМАЕТ" : state.alice==="speaking" ? "АЛИСА ОТВЕЧАЕТ" :
      state.playing ? "NOW PLAYING" : "AUDIO SPHERE";
    sampleCover();
    scheduleDraw();
  }

  new MutationObserver(sync).observe(stage,{attributes:true,attributeFilter:["class"]});
  if(cover){
    new MutationObserver(sampleCover).observe(cover,{attributes:true,attributeFilter:["src"]});
    cover.addEventListener("load",sampleCover);
  }
  document.addEventListener("visibilitychange",sync);
  sync();

  function scheduleDraw() {
    if(state.framePending || !state.visible) return;
    state.framePending=true;
    requestAnimationFrame(now=>{state.framePending=false;draw(now);});
  }

  function drawBackdrop(cx,cy,r,colors,phase,energy) {
    const {w,h}=state;
    const wash=ctx.createRadialGradient(cx,cy,r*.15,cx,cy,r*2.8);
    wash.addColorStop(0,rgba(colors[0],.17+energy*.09));
    wash.addColorStop(.38,rgba(colors[1],.075));
    wash.addColorStop(1,"rgba(0,0,0,0)");
    ctx.fillStyle=wash;ctx.fillRect(0,0,w,h);

    // Very soft atmospheric beams, deliberately far below the sphere's contrast.
    ctx.save();
    ctx.globalCompositeOperation="screen";
    for(let i=0;i<3;i++){
      const x=cx+Math.sin(phase*.12+i*2.1)*r*1.35;
      const beam=ctx.createLinearGradient(x-r*.65,cy-r*1.8,x+r*.65,cy+r*1.8);
      beam.addColorStop(0,"rgba(255,255,255,0)");
      beam.addColorStop(.5,rgba(colors[i],.025+energy*.018));
      beam.addColorStop(1,"rgba(255,255,255,0)");
      ctx.fillStyle=beam;
      ctx.save();ctx.translate(x,cy);ctx.rotate(-.25+i*.24);ctx.fillRect(-r*.34,-h*.7,r*.68,h*1.4);ctx.restore();
    }
    ctx.restore();

    for(const p of state.particles){
      const drift=phase*p.drift*.035;
      const alpha=.08+.12*(.5+.5*Math.sin(phase*.35+p.phase));
      ctx.beginPath();ctx.arc((p.x+drift*16)%w,p.y+Math.sin(phase*.22+p.phase)*4,p.r,0,Math.PI*2);
      ctx.fillStyle=rgba(colors[Math.floor(p.phase)%3],alpha);ctx.fill();
    }
  }

  function drawSphere(cx,cy,r,colors,phase,energy,motion) {
    ctx.save();
    ctx.globalCompositeOperation="screen";

    // Volumetric bloom and the deep, softly shaded body.
    const bloom=ctx.createRadialGradient(cx,cy,r*.45,cx,cy,r*2.25);
    bloom.addColorStop(0,rgba(colors[0],.2+energy*.12));
    bloom.addColorStop(.5,rgba(colors[1],.1));
    bloom.addColorStop(1,"rgba(0,0,0,0)");
    ctx.fillStyle=bloom;ctx.beginPath();ctx.arc(cx,cy,r*2.25,0,Math.PI*2);ctx.fill();

    const body=ctx.createRadialGradient(cx-r*.34,cy-r*.43,r*.025,cx+r*.08,cy+r*.12,r*1.08);
    body.addColorStop(0,"rgba(255,255,255,.98)");
    body.addColorStop(.075,rgba(colors[0],.98));
    body.addColorStop(.32,rgba(colors[1],.9));
    body.addColorStop(.68,rgba(colors[2],.76));
    body.addColorStop(.9,rgba(colors[1],.55));
    body.addColorStop(1,"rgba(8,8,18,.16)");
    ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.fillStyle=body;ctx.fill();

    // Organic flowing filaments are clipped into the sphere, giving the light real depth.
    ctx.save();
    ctx.beginPath();ctx.arc(cx,cy,r*.985,0,Math.PI*2);ctx.clip();
    for(let layer=0;layer<9;layer++){
      const y=cy-r*.78+layer*r*.195;
      const drift=motion?Math.sin(phase*.42+layer*.83)*r*.11:0;
      const bend=motion?Math.cos(phase*.31+layer*1.17)*r*.16:0;
      ctx.beginPath();
      ctx.moveTo(cx-r*1.15,y+drift);
      ctx.bezierCurveTo(cx-r*.55+bend,y-r*.34,cx+r*.18-bend,y+r*.34,cx+r*1.18,y+drift*.55);
      const ribbon=ctx.createLinearGradient(cx-r,y-r*.25,cx+r,y+r*.25);
      ribbon.addColorStop(0,rgba(colors[(layer+1)%3],0));
      ribbon.addColorStop(.34,rgba(colors[layer%3],.1+energy*.045));
      ribbon.addColorStop(.7,"rgba(255,255,255,.14)");
      ribbon.addColorStop(1,rgba(colors[(layer+2)%3],0));
      ctx.strokeStyle=ribbon;ctx.lineWidth=r*(.045+(layer%3)*.009);ctx.stroke();
    }
    for(let i=0;i<7;i++){
      const t=phase*.18+i*2.399;
      const x=cx+Math.cos(t)*r*.43;
      const y=cy+Math.sin(t*1.17)*r*.56;
      const patch=ctx.createRadialGradient(x,y,0,x,y,r*(.24+(i%3)*.07));
      patch.addColorStop(0,rgba(colors[i%3],.18+energy*.06));
      patch.addColorStop(1,rgba(colors[i%3],0));
      ctx.fillStyle=patch;ctx.fillRect(x-r*.5,y-r*.5,r,r);
    }
    ctx.restore();

    // Glass-like specular reflection and a delicate luminous rim.
    const sheen=ctx.createRadialGradient(cx-r*.38,cy-r*.48,0,cx-r*.28,cy-r*.42,r*.7);
    sheen.addColorStop(0,"rgba(255,255,255,.32)");
    sheen.addColorStop(.18,"rgba(255,255,255,.09)");
    sheen.addColorStop(1,"rgba(255,255,255,0)");
    ctx.beginPath();ctx.arc(cx,cy,r*.985,0,Math.PI*2);ctx.fillStyle=sheen;ctx.fill();

    ctx.beginPath();ctx.arc(cx,cy,r*.995,0,Math.PI*2);
    ctx.strokeStyle="rgba(255,255,255,.23)";ctx.lineWidth=1.15;ctx.stroke();

    // A restrained crescent of light makes the volume read as a polished object.
    ctx.beginPath();ctx.ellipse(cx-r*.025,cy-r*.02,r*.965,r*.965,-.12,-2.36,-.45);
    ctx.strokeStyle="rgba(255,255,255,.2)";ctx.lineWidth=1.1;ctx.stroke();
    ctx.restore();
  }

  function drawOrbit(cx,cy,r,colors,phase,energy,motion) {
    ctx.save();ctx.globalCompositeOperation="screen";
    for(let i=0;i<3;i++){
      const rot=-.42+i*.38+(motion?Math.sin(phase*.12+i)*.035:0);
      ctx.beginPath();ctx.ellipse(cx,cy,r*(1.22+i*.12),r*(.3+i*.045),rot,Math.PI*.08,Math.PI*1.92);
      ctx.strokeStyle=rgba(colors[i],.09+energy*.035);ctx.lineWidth=1;ctx.stroke();
    }
    // A few tiny light nodes, not a distracting dotted halo.
    for(let i=0;i<5;i++){
      const angle=phase*.12+i*Math.PI*2/5;
      const x=cx+Math.cos(angle)*r*1.36;
      const y=cy+Math.sin(angle)*r*.48;
      const glow=ctx.createRadialGradient(x,y,0,x,y,r*.045);
      glow.addColorStop(0,"rgba(255,255,255,.75)");
      glow.addColorStop(1,rgba(colors[i%3],0));
      ctx.fillStyle=glow;ctx.beginPath();ctx.arc(x,y,r*.045,0,Math.PI*2);ctx.fill();
    }
    ctx.restore();
  }

  function draw(now) {
    if(!state.visible || !canvas.isConnected) return;
    const dt=Math.min(.05,(now-(state.last||now))/1000);state.last=now;
    const motion=!reducedMotion.matches;
    state.phase+=dt*(state.playing?1.05:.2);
    state.energy=mix(state.energy,state.targetEnergy,1-Math.exp(-dt*2.8));
    state.paletteMix=Math.min(1,state.paletteMix+dt*.42);
    state.palette=state.to.map((c,i)=>c.map((v,j)=>mix(state.from[i][j],v,state.paletteMix)));
    const {w,h}=state,cx=w*.5,cy=h*.47;
    const base=Math.min(w,h)*.218;
    const pulse=motion?Math.sin(state.phase*1.55)*(.008+state.energy*.014):0;
    const radius=base*(1+pulse+state.energy*.012);
    ctx.clearRect(0,0,w,h);
    drawBackdrop(cx,cy,radius,state.palette,state.phase,state.energy);
    drawOrbit(cx,cy,radius,state.palette,state.phase,state.energy,motion);
    drawSphere(cx,cy,radius,state.palette,state.phase,state.energy,motion);
    if(motion || state.paletteMix<1 || Math.abs(state.energy-state.targetEnergy)>.002) scheduleDraw();
  }

  scheduleDraw();
  if(reducedMotion.addEventListener) reducedMotion.addEventListener("change",scheduleDraw);
})();