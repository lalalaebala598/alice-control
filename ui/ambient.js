(() => {
"use strict";
const root=document.documentElement, cache=new Map(), neutral=["#806b98","#51445f","#a18aaf"];
let activeKey="";
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const hex=(r,g,b)=>"#"+[r,g,b].map(v=>Math.round(v).toString(16).padStart(2,"0")).join("");
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
function extract(image){
 const c=document.createElement("canvas");c.width=64;c.height=64;
 const x=c.getContext("2d",{willReadFrequently:true});if(!x)return neutral;
 x.drawImage(image,0,0,64,64);const p=x.getImageData(0,0,64,64).data,buckets=new Map();
 for(let i=0;i<p.length;i+=16){if(p[i+3]<165)continue;const r=p[i],g=p[i+1],b=p[i+2],hi=Math.max(r,g,b),lo=Math.min(r,g,b),sat=hi?(hi-lo)/hi:0;if(hi<24||(hi>248&&sat<.08))continue;
 const k=[r>>3,g>>3,b>>3].join(":"),v=buckets.get(k)||{r:0,g:0,b:0,n:0,score:0};v.r+=r;v.g+=g;v.b+=b;v.n++;v.score+=.65+sat*.7;buckets.set(k,v);}
 const candidates=[...buckets.values()].map(v=>({color:[v.r/v.n,v.g/v.n,v.b/v.n],score:v.score,count:v.n})).sort((a,b)=>b.score-a.score);
 if(!candidates.length)return neutral;const selected=[candidates[0]];
 while(selected.length<3){let best=null,bestScore=-1;for(const item of candidates){if(selected.includes(item))continue;const separation=Math.min(...selected.map(s=>dist(item.color,s.color)));const score=separation*Math.sqrt(item.count+1)*(.55+.45*item.score/candidates[0].score);if(score>bestScore){best=item;bestScore=score;}}if(!best)break;selected.push(best);}
 return selected.map(v=>hex(clamp(v.color[0]*.82+18,0,255),clamp(v.color[1]*.82+18,0,255),clamp(v.color[2]*.82+18,0,255)));
}
function apply(colors,key){if(key&&key===activeKey)return;activeKey=key||"";const v=colors?.length>=3?colors:neutral;root.style.setProperty("--ambient-a",v[0]);root.style.setProperty("--ambient-b",v[1]);root.style.setProperty("--ambient-c",v[2]);root.style.setProperty("--cover-accent",v[0]);root.dataset.ambientPalette=key?"artwork":"neutral";}
function analyze(img){if(!img?.complete||!img.naturalWidth)return;const key=img.dataset.coverData||img.currentSrc||img.src||"";if(!key||key===activeKey)return;if(cache.has(key)){apply(cache.get(key),key);return;}try{const colors=extract(img);cache.set(key,colors);if(cache.size>80)cache.delete(cache.keys().next().value);apply(colors,key);}catch{apply(neutral,"");}}
function bind(img){if(img.dataset.ambientBound==="1")return;img.dataset.ambientBound="1";img.addEventListener("load",()=>analyze(img),{passive:true});img.addEventListener("error",()=>{if(img.id==="cover")apply(neutral,"");},{passive:true});if(img.complete&&img.naturalWidth)analyze(img);}
function scan(){document.querySelectorAll("#cover,#musicCover,#miniPlayerCover").forEach(bind);const img=document.getElementById("cover");if(img?.complete&&img.naturalWidth)analyze(img);}
function start(){scan();new MutationObserver(records=>{let changed=false;for(const record of records){if(record.type==="attributes"&&record.target.matches?.("#cover,#musicCover,#miniPlayerCover")){if(record.target.complete&&record.target.naturalWidth)analyze(record.target);else if(record.target.id==="cover"&&!record.target.getAttribute("src"))apply(neutral,"");changed=true;}for(const node of record.addedNodes||[]){if(node.nodeType!==1)continue;if(node.matches?.("#cover,#musicCover,#miniPlayerCover"))bind(node);node.querySelectorAll?.("#cover,#musicCover,#miniPlayerCover").forEach(bind);}}if(changed)scan();}).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:["src"]});
 const media=window.matchMedia?.("(prefers-reduced-motion: reduce)");if(media){root.classList.toggle("ambient-reduced-motion",media.matches);media.addEventListener?.("change",e=>root.classList.toggle("ambient-reduced-motion",e.matches));}}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start,{once:true});else start();
window.AliceAmbientLighting=Object.freeze({reset:()=>apply(neutral,""),analyze});
})();