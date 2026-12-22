(() => {
"use strict";
const root=document.documentElement;
const cache=new Map();
const neutral=["#554d65","#292536","#8a8295"];
let activeKey="", lastSignature="";
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const hex=(r,g,b)=>"#"+[r,g,b].map(v=>Math.round(v).toString(16).padStart(2,"0")).join("");
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
function extract(image){
 const canvas=document.createElement("canvas");canvas.width=72;canvas.height=72;
 const ctx=canvas.getContext("2d",{willReadFrequently:true});if(!ctx)return neutral;
 ctx.drawImage(image,0,0,72,72);
 const pixels=ctx.getImageData(0,0,72,72).data,buckets=new Map();
 for(let i=0;i<pixels.length;i+=16){
  const alpha=pixels[i+3];if(alpha<145)continue;
  const r=pixels[i],g=pixels[i+1],b=pixels[i+2],hi=Math.max(r,g,b),lo=Math.min(r,g,b);
  const sat=hi?(hi-lo)/hi:0,lum=(r*.2126+g*.7152+b*.0722)/255;
  const key=[r>>4,g>>4,b>>4].join(":");
  const v=buckets.get(key)||{r:0,g:0,b:0,n:0,sat:0,lum:0};
  v.r+=r;v.g+=g;v.b+=b;v.n++;v.sat+=sat;v.lum+=lum;buckets.set(key,v);
 }
 const all=[...buckets.values()].map(v=>({rgb:[v.r/v.n,v.g/v.n,v.b/v.n],n:v.n,sat:v.sat/v.n,lum:v.lum/v.n}));
 if(!all.length)return neutral;
 const chromatic=all.filter(v=>v.sat>.12&&v.lum>.045&&v.lum<.97);
 const candidates=(chromatic.length>=2?chromatic:all).sort((a,b)=>{
  const score=v=>v.n*(.58+v.sat*1.8)*(.48+Math.sin(Math.PI*clamp(v.lum,.04,.96))*.52);
  return score(b)-score(a);
 });
 const chosen=[candidates[0]];
 while(chosen.length<4){
  let best=null,score=-1;
  for(const candidate of candidates){
   if(chosen.includes(candidate))continue;
   const separation=Math.min(...chosen.map(c=>distance(c.rgb,candidate.rgb)));
   const value=separation*Math.sqrt(candidate.n+1)*(.5+candidate.sat*1.4);
   if(value>score){best=candidate;score=value;}
  }
  if(!best)break;chosen.push(best);
 }
 const palette=chosen.map((v,index)=>{
  let [r,g,b]=v.rgb;
  const lift=index===0?1.06:.98;
  if(v.sat<.1){r=r*.98+index*2;g=g*.99+index*1.5;b=b*1.02+index*2.5;}
  return hex(clamp(r*lift,0,255),clamp(g*lift,0,255),clamp(b*lift,0,255));
 });
 while(palette.length<4)palette.push(palette[palette.length-1]||neutral[0]);
 return palette;
}
function apply(colors,key){
 const palette=colors?.length>=3?colors:neutral;
 if(key&&key===activeKey)return;
 activeKey=key||"";
 // Registered color properties interpolate natively, avoiding JS animation loops.
 root.style.setProperty("--ambient-a",palette[0]);
 root.style.setProperty("--ambient-b",palette[1]||palette[0]);
 root.style.setProperty("--ambient-c",palette[2]||palette[0]);
 root.style.setProperty("--ambient-d",palette[3]||palette[1]||palette[0]);
 root.style.setProperty("--cover-accent",palette[0]);
 root.style.setProperty("--ambient-key",key||"neutral");
 root.dataset.ambientPalette=key?"artwork":"neutral";
 root.classList.toggle("has-ambient-artwork",!!key);
 document.querySelectorAll(".cover-art").forEach(frame=>frame.classList.toggle("has-image",!!frame.querySelector("img")?.naturalWidth));
}
function analyze(img){
 if(!img?.complete||!img.naturalWidth)return;
 const key=img.dataset.coverData||img.currentSrc||img.src||"";
 if(!key||key===activeKey)return;
 if(cache.has(key)){apply(cache.get(key),key);return;}
 try{
  const colors=extract(img);cache.set(key,colors);
  if(cache.size>120)cache.delete(cache.keys().next().value);
  apply(colors,key);
 }catch(error){
  // Cross-origin artwork without CORS is not readable; retain the last valid palette.
  root.dataset.ambientAnalysis="unavailable";
 }
}
function bind(img){
 if(img.dataset.ambientBound==="1")return;
 img.dataset.ambientBound="1";
 img.addEventListener("load",()=>analyze(img),{passive:true});
 img.addEventListener("error",()=>{if(img.id==="cover")apply(neutral,"");},{passive:true});
 if(img.complete&&img.naturalWidth)analyze(img);
}
function scan(){
 document.querySelectorAll("#cover,#musicCover,#miniPlayerCover").forEach(bind);
 const candidates=["cover","musicCover","miniPlayerCover"].map(id=>document.getElementById(id)).filter(Boolean);
 const loaded=candidates.find(img=>img.complete&&img.naturalWidth);
 if(loaded)analyze(loaded);
}
function observe(){
 scan();
 new MutationObserver(records=>{
  let needsScan=false;
  for(const record of records){
   if(record.type==="attributes"&&record.target.matches?.("#cover,#musicCover,#miniPlayerCover")){
    const img=record.target;needsScan=true;
    if(img.complete&&img.naturalWidth)analyze(img);
    else if(!img.getAttribute("src")&&img.id==="cover")apply(neutral,"");
   }
   for(const node of record.addedNodes||[]){
    if(node.nodeType!==1)continue;
    if(node.matches?.("#cover,#musicCover,#miniPlayerCover")){bind(node);needsScan=true;}
    const images=node.querySelectorAll?.("#cover,#musicCover,#miniPlayerCover");
    if(images?.length){images.forEach(bind);needsScan=true;}
   }
  }
  if(needsScan)scan();
 }).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:["src"]});
 const reduced=matchMedia?.("(prefers-reduced-motion: reduce)");
 if(reduced){root.classList.toggle("ambient-reduced-motion",reduced.matches);reduced.addEventListener?.("change",e=>root.classList.toggle("ambient-reduced-motion",e.matches));}
}
function trackMotion(){
 const title=document.getElementById("trackTitle");
 if(!title)return;
 new MutationObserver(()=>{
  const signature=title.textContent+"|"+(document.getElementById("trackArtist")?.textContent||"");
  if(signature===lastSignature)return;
  lastSignature=signature;
  document.querySelectorAll(".now-playing,.music-now-playing,.global-mini-player").forEach(node=>{
   node.classList.remove("track-changing");void node.offsetWidth;node.classList.add("track-changing");
  });
 }).observe(title,{childList:true,characterData:true,subtree:true});
 document.addEventListener("click",event=>{
  const button=event.target.closest("[data-playback],#miniPlayPause,#playPause,[data-music-toggle]");
  if(!button||button.disabled)return;
  button.classList.remove("control-tap");void button.offsetWidth;button.classList.add("control-tap");
  setTimeout(()=>button.classList.remove("control-tap"),380);
 },true);
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",()=>{observe();trackMotion();},{once:true});
else{observe();trackMotion();}
window.AliceAmbientLighting=Object.freeze({reset:()=>apply(neutral,""),analyze,clearCache:()=>cache.clear(),get cacheSize(){return cache.size;}});
})();