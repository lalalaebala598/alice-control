import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
if (fs.existsSync(path.join(root, 'assets', 'alice-control-user-icon.marker'))) {
  console.log('Kept the supplied Alice Control icon.');
  process.exit(0);
}
const size = 256;
const crcTable = new Uint32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
  crcTable[n] = c >>> 0;
}
function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = crcTable[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}
function chunk(name, data) {
  const type = Buffer.from(name);
  const payload = Buffer.concat([type, data]);
  const header = Buffer.alloc(4); header.writeUInt32BE(data.length);
  const footer = Buffer.alloc(4); footer.writeUInt32BE(crc32(payload));
  return Buffer.concat([header, payload, footer]);
}
function roundedRectDistance(x, y, halfW, halfH, radius) {
  const qx = Math.abs(x) - halfW + radius;
  const qy = Math.abs(y) - halfH + radius;
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - radius;
}
function smooth(a, b, x) { const t=Math.max(0,Math.min(1,(x-a)/(b-a))); return t*t*(3-2*t); }
function mix(a,b,t) { return a*(1-t)+b*t; }
const bars = [
  {x:-48,h:35,c:[164,112,219]}, {x:-24,h:66,c:[193,147,239]},
  {x:0,h:98,c:[239,223,255]}, {x:24,h:66,c:[193,147,239]}, {x:48,h:35,c:[164,112,219]},
];
const raw = Buffer.alloc(size * (size * 4 + 1));
for (let y = 0; y < size; y++) {
  const row = y * (size * 4 + 1); raw[row] = 0;
  for (let x = 0; x < size; x++) {
    const px=x+0.5-size/2, py=y+0.5-size/2;
    const round=roundedRectDistance(px,py,119,119,57);
    const alpha=1-smooth(-1.3,1.3,round);
    const radial=Math.max(0,1-Math.hypot(px+16,py+5)/185);
    let color=[mix(10,55,radial),mix(7,28,radial),mix(16,77,radial)];
    const bloom=Math.exp(-((px+32)**2/(95**2)+(py+12)**2/(110**2)))*0.52;
    color=[color[0]+87*bloom,color[1]+39*bloom,color[2]+134*bloom];
    for (const bar of bars) {
      const d=roundedRectDistance(px-bar.x,py,5,bar.h/2+5,6);
      const halo=Math.exp(-Math.max(0,d)*0.065)*0.38;
      color=[color[0]+bar.c[0]/255*75*halo,color[1]+bar.c[1]/255*65*halo,color[2]+bar.c[2]/255*90*halo];
      const body=1-smooth(-1.2,1.2,d);
      color=[mix(color[0],bar.c[0],body),mix(color[1],bar.c[1],body),mix(color[2],bar.c[2],body)];
    }
    const edge=1-smooth(-2.2,0.8,Math.abs(round));
    color=[mix(color[0],187,edge*.16),mix(color[1],151,edge*.16),mix(color[2],226,edge*.17)];
    const i=row+1+x*4;
    raw[i]=Math.max(0,Math.min(255,Math.round(color[0])));
    raw[i+1]=Math.max(0,Math.min(255,Math.round(color[1])));
    raw[i+2]=Math.max(0,Math.min(255,Math.round(color[2])));
    raw[i+3]=Math.round(alpha*255);
  }
}
const ihdr=Buffer.alloc(13); ihdr.writeUInt32BE(size,0); ihdr.writeUInt32BE(size,4); ihdr[8]=8; ihdr[9]=6;
const png=Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw,{level:9})),chunk('IEND',Buffer.alloc(0))]);
const directory=Buffer.alloc(22); directory.writeUInt16LE(0,0); directory.writeUInt16LE(1,2); directory.writeUInt16LE(1,4);
directory[6]=0; directory[7]=0; directory[8]=0; directory[9]=0; directory.writeUInt16LE(1,10); directory.writeUInt16LE(32,12); directory.writeUInt32LE(png.length,14); directory.writeUInt32LE(22,18);
fs.writeFileSync(path.join(root,'assets','alice-control.ico'),Buffer.concat([directory,png]));
fs.writeFileSync(path.join(root,'assets','alice-control-icon.png'),png);
console.log(`Created Windows icon (${png.length} byte PNG frame).`);
