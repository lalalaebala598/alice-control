import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const catalog = JSON.parse(fs.readFileSync(path.join(root, 'models', 'catalog.json'), 'utf8'));
const output = path.join(root, 'models', 'glb');
fs.mkdirSync(output, { recursive: true });

const materialDefs = [
  { name: 'Acoustic fabric', baseColorFactor: [0.34, 0.30, 0.40, 1], roughnessFactor: 0.92, extras: { surface: 'fabric' } },
  { name: 'Soft touch polymer', baseColorFactor: [0.32, 0.29, 0.38, 1], roughnessFactor: 0.52, extras: { surface: 'plastic' } },
  { name: 'Control panel', baseColorFactor: [0.055, 0.045, 0.075, 1], roughnessFactor: 0.24, metallicFactor: 0.15, extras: { surface: 'panel' } },
  { name: 'Dark glass display', baseColorFactor: [0.012, 0.012, 0.022, 1], roughnessFactor: 0.13, metallicFactor: 0.18, extras: { surface: 'display' } },
  { name: 'Light diffuser', baseColorFactor: [0.66, 0.34, 0.98, 1], emissiveFactor: [0.30, 0.045, 0.65], roughnessFactor: 0.28, extras: { surface: 'light' } },
  { name: 'Display pixels', baseColorFactor: [0.80, 0.60, 1, 1], emissiveFactor: [0.45, 0.20, 0.85], roughnessFactor: 0.32, extras: { surface: 'pixel' } },
  { name: 'Camera lens', baseColorFactor: [0.04, 0.05, 0.09, 1], metallicFactor: 0.7, roughnessFactor: 0.12, extras: { surface: 'lens' } },
  { name: 'Top control print', baseColorFactor: [0.72, 0.66, 0.79, 1], roughnessFactor: 0.38, extras: { surface: 'panel' } },
];

function makeMesh(name, material, positions, uvs, indices) {
  const normals = new Array(positions.length).fill(0);
  for (let i = 0; i < indices.length; i += 3) {
    const ia = indices[i] * 3, ib = indices[i + 1] * 3, ic = indices[i + 2] * 3;
    const ax = positions[ib] - positions[ia], ay = positions[ib + 1] - positions[ia + 1], az = positions[ib + 2] - positions[ia + 2];
    const bx = positions[ic] - positions[ia], by = positions[ic + 1] - positions[ia + 1], bz = positions[ic + 2] - positions[ia + 2];
    const nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
    for (const id of [ia, ib, ic]) { normals[id] += nx; normals[id + 1] += ny; normals[id + 2] += nz; }
  }
  for (let i = 0; i < normals.length; i += 3) {
    const length = Math.hypot(normals[i], normals[i + 1], normals[i + 2]) || 1;
    normals[i] /= length; normals[i + 1] /= length; normals[i + 2] /= length;
  }
  return { name, material, positions, normals, uvs, indices };
}

function ringBody(name, material, width, depth, height, exponent, options = {}) {
  const segments = 96, rows = 40, p = [], uv = [], idx = [];
  const rounded = exponent;
  for (let row = 0; row <= rows; row++) {
    const t = row / rows;
    const y = -height / 2 + t * height;
    const edge = Math.min(t, 1 - t);
    const cap = Math.min(1, edge * 7);
    const capEase = cap * cap * (3 - 2 * cap);
    const shoulder = options.orb ? 0.88 + 0.12 * Math.sin(Math.PI * t) : 1;
    const taper = options.taper ? 0.96 + 0.04 * Math.sin(Math.PI * t) : 1;
    const scale = (0.88 + 0.12 * capEase) * shoulder * taper;
    for (let s = 0; s <= segments; s++) {
      const a = (s / segments) * Math.PI * 2;
      const c = Math.cos(a), sn = Math.sin(a);
      const x = Math.sign(c) * Math.pow(Math.abs(c), 2 / rounded) * width * 0.5 * scale;
      const z = Math.sign(sn) * Math.pow(Math.abs(sn), 2 / rounded) * depth * 0.5 * scale;
      p.push(x, y, z); uv.push(s / segments * 10, t * 5);
    }
  }
  for (let row = 0; row < rows; row++) for (let s = 0; s < segments; s++) {
    const a = row * (segments + 1) + s, b = a + 1, d = (row + 1) * (segments + 1) + s, c = d + 1;
    idx.push(a, d, b, b, d, c);
  }
  // Closed caps keep the mesh watertight and let the top plate sit cleanly.
  for (const top of [false, true]) {
    const row = top ? rows : 0, center = p.length / 3;
    const centerY = top ? height / 2 : -height / 2;
    p.push(0, centerY, 0); uv.push(0.5, 0.5);
    for (let s = 0; s < segments; s++) {
      const edgeA = row * (segments + 1) + s, edgeB = edgeA + 1;
      idx.push(center, top ? edgeB : edgeA, top ? edgeA : edgeB);
    }
  }
  return makeMesh(name, material, p, uv, idx);
}

function torus(name, material, radius, tube, y, segments = 72, sides = 10) {
  const p = [], uv = [], idx = [];
  for (let i = 0; i <= segments; i++) {
    const a = (i / segments) * Math.PI * 2;
    for (let j = 0; j <= sides; j++) {
      const b = (j / sides) * Math.PI * 2;
      const r = radius + tube * Math.cos(b);
      p.push(r * Math.cos(a), y + tube * Math.sin(b), r * Math.sin(a));
      uv.push(i / segments, j / sides);
    }
  }
  for (let i = 0; i < segments; i++) for (let j = 0; j < sides; j++) {
    const a = i * (sides + 1) + j, b = a + sides + 1;
    idx.push(a, a + 1, b, a + 1, b + 1, b);
  }
  return makeMesh(name, material, p, uv, idx);
}

function squircleLoop(name, material, width, depth, y, exponent = 5, tube = 0.018, segments = 160, sides = 8) {
  const p = [], uv = [], idx = [];
  for (let i = 0; i <= segments; i++) {
    const a = i / segments * Math.PI * 2;
    const c = Math.cos(a), s = Math.sin(a);
    const x = Math.sign(c) * Math.pow(Math.abs(c), 2 / exponent) * width * 0.5;
    const z = Math.sign(s) * Math.pow(Math.abs(s), 2 / exponent) * depth * 0.5;
    const nx = Math.sign(c) * Math.pow(Math.abs(c), 2 / exponent);
    const nz = Math.sign(s) * Math.pow(Math.abs(s), 2 / exponent);
    const nl = Math.hypot(nx, nz) || 1;
    for (let j = 0; j <= sides; j++) {
      const b = j / sides * Math.PI * 2;
      const radial = Math.cos(b) * tube;
      p.push(x + nx / nl * radial, y + Math.sin(b) * tube, z + nz / nl * radial);
      uv.push(i / segments, j / sides);
    }
  }
  for (let i = 0; i < segments; i++) for (let j = 0; j < sides; j++) {
    const a = i * (sides + 1) + j, b = a + sides + 1;
    idx.push(a, a + 1, b, a + 1, b + 1, b);
  }
  return makeMesh(name, material, p, uv, idx);
}

function verticalLoop(name, material, rx, ry, cx, cy, cz, tube, segments = 56, sides = 8) {
  const p = [], uv = [], idx = [];
  for (let i=0;i<=segments;i++) {
    const a=i/segments*Math.PI*2;
    for (let j=0;j<=sides;j++) {
      const b=j/sides*Math.PI*2;
      const ring=1+tube*Math.cos(b);
      p.push(cx+rx*ring*Math.cos(a),cy+ry*ring*Math.sin(a),cz+tube*Math.sin(b));
      uv.push(i/segments,j/sides);
    }
  }
  for (let i=0;i<segments;i++) for (let j=0;j<sides;j++) {
    const a=i*(sides+1)+j,b=a+sides+1;
    idx.push(a,a+1,b,a+1,b+1,b);
  }
  return makeMesh(name,material,p,uv,idx);
}

function roundedPanel(name, material, width, height, depth, cx, cy, cz, exponent = 5, segments = 48) {
  const p = [], uv = [], idx = [];
  const r = depth / 2;
  // A rounded front and rear face, joined around the edge.
  for (const zSign of [-1, 1]) {
    const base = p.length / 3;
    p.push(cx, cy, cz + zSign * r); uv.push(0.5, 0.5);
    for (let i = 0; i < segments; i++) {
      const a = i / segments * Math.PI * 2, c = Math.cos(a), s = Math.sin(a);
      p.push(cx + Math.sign(c) * Math.pow(Math.abs(c), 2 / exponent) * width / 2,
        cy + Math.sign(s) * Math.pow(Math.abs(s), 2 / exponent) * height / 2, cz + zSign * r);
      uv.push(0.5 + c * 0.5, 0.5 + s * 0.5);
    }
    for (let i = 0; i < segments; i++) idx.push(base, base + i + 1, base + ((i + 1) % segments) + 1);
  }
  const start = p.length / 3 - 2 * (segments + 1);
  for (let i = 0; i < segments; i++) {
    const a = start + 1 + i, b = start + 1 + (i + 1) % segments, c = start + segments + 2 + (i + 1) % segments, d = start + segments + 2 + i;
    idx.push(a, d, b, b, d, c);
  }
  return makeMesh(name, material, p, uv, idx);
}

function box(name, material, w, h, d, x, y, z) {
  const p = [], uv = [], idx = [];
  const faces = [
    [[0,0,1],[[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]]],
    [[0,0,-1],[[1,-1,-1],[-1,-1,-1],[-1,1,-1],[1,1,-1]]],
    [[0,1,0],[[-1,1,1],[1,1,1],[1,1,-1],[-1,1,-1]]],
    [[0,-1,0],[[-1,-1,-1],[1,-1,-1],[1,-1,1],[-1,-1,1]]],
    [[1,0,0],[[1,-1,1],[1,-1,-1],[1,1,-1],[1,1,1]]],
    [[-1,0,0],[[-1,-1,-1],[-1,-1,1],[-1,1,1],[-1,1,-1]]],
  ];
  for (const [, corners] of faces) {
    const base = p.length / 3;
    for (const [a,b,c] of corners) { p.push(x+a*w/2, y+b*h/2, z+c*d/2); uv.push((a+1)/2,(b+1)/2); }
    idx.push(base,base+1,base+2,base,base+2,base+3);
  }
  return makeMesh(name, material, p, uv, idx);
}

function addTopAliceEmblem(meshes, bodyW, bodyD, y, ring = false) {
  const size = Math.min(bodyW, bodyD) * 0.29;
  const points = [[0,size*0.52],[-size*0.48,-size*0.38],[size*0.48,-size*0.38],[0,size*0.52]];
  for (let i=0;i<3;i++) {
    const [x0,z0] = points[i], [x1,z1] = points[i+1];
    const dx = x1-x0, dz = z1-z0, length = Math.hypot(dx,dz);
    const ux = dx/length, uz = dz/length;
    const mesh = box(`Alice top emblem segment ${i+1}`, 4, length, size*0.065, size*0.085, 0, 0, 0);
    const centerX = (x0+x1)*0.5, centerZ = (z0+z1)*0.5;
    for (let j=0;j<mesh.positions.length;j+=3) {
      const x=mesh.positions[j], py=mesh.positions[j+1], z=mesh.positions[j+2];
      mesh.positions[j]=centerX+x*ux-z*uz;
      mesh.positions[j+1]=y+py;
      mesh.positions[j+2]=centerZ+x*uz+z*ux;
    }
    for (let j=0;j<mesh.normals.length;j+=3) {
      const x=mesh.normals[j], py=mesh.normals[j+1], z=mesh.normals[j+2];
      mesh.normals[j]=x*ux-z*uz;
      mesh.normals[j+1]=py;
      mesh.normals[j+2]=x*uz+z*ux;
    }
    meshes.push(mesh);
  }
  if (ring) meshes.push(torus('Top Alice light halo', 4, Math.min(bodyW,bodyD)*0.24, size*0.025, y));
}

function addSevenSegmentClock(meshes, config, bodyW, bodyD, bodyH, scale = 1, centerYOverride = null) {
  const midi = config.display === 'midi-clock';
  const z = bodyD * 0.5 + 0.018;
  const panelW = bodyW * (midi ? 0.82 : 0.58) * scale;
  const panelH = bodyH * (midi ? 0.20 : 0.14) * scale;
  const cy = centerYOverride === null ? bodyH * (midi ? 0.04 : 0.035) : centerYOverride;
  meshes.push(roundedPanel(midi ? 'Midi LED clock bezel' : 'LED clock bezel', 3, panelW, panelH, 0.028, 0, cy, z, 5));
  const digitW = panelW * 0.15, digitH = panelH * 0.64, thickness = digitH * 0.145;
  const gap = panelW * 0.018, colonWidth = panelW * 0.035, colonGap = panelW * 0.018;
  const total = digitW * 4 + gap * 3 + colonWidth + colonGap * 2;
  const start = -total * 0.5, step = digitW + gap;
  const halfH = (digitH - thickness * 3) * 0.5;
  const faceZ = z + 0.034;
  for (let digit = 0; digit < 4; digit++) {
    const x = start + digitW * 0.5 + digit * step + (digit >= 2 ? colonWidth + colonGap * 2 : 0);
    const topY = cy + digitH * 0.5 - thickness * 0.5;
    const bottomY = cy - digitH * 0.5 + thickness * 0.5;
    const leftX = x - digitW * 0.5 + thickness * 0.5;
    const rightX = x + digitW * 0.5 - thickness * 0.5;
    const bars = [
      ['a', digitW - thickness * 2, thickness, x, topY],
      ['g', digitW - thickness * 2, thickness, x, cy],
      ['d', digitW - thickness * 2, thickness, x, bottomY],
      ['f', thickness, halfH, leftX, cy + digitH * 0.25],
      ['b', thickness, halfH, rightX, cy + digitH * 0.25],
      ['e', thickness, halfH, leftX, cy - digitH * 0.25],
      ['c', thickness, halfH, rightX, cy - digitH * 0.25],
    ];
    for (const [segment, w, h, bx, by] of bars) {
      meshes.push(roundedPanel(`clock-digit-${digit}-seg-${segment}`, 5, w, h, 0.01, bx, by, faceZ, 4, 20));
    }
  }
  const colonX = start + digitW * 2 + gap + colonGap + colonWidth * 0.5;
  const dot = Math.max(0.012, digitH * 0.12);
  meshes.push(roundedPanel('clock-colon-0', 5, dot, dot, 0.01, colonX, cy + digitH * 0.20, faceZ, 4, 20));
  meshes.push(roundedPanel('clock-colon-1', 5, dot, dot, 0.01, colonX, cy - digitH * 0.20, faceZ, 4, 20));
  if (midi) {
    // The remaining 15 of Midi's 45 display segments form a small animated
    // emotion/music glyph beside the clock.
    const pitchX = panelW * 0.018, pitchY = panelH * 0.095;
    const pixelW = panelW * 0.011, pixelH = panelH * 0.060;
    const faceX = -panelW * 0.43;
    for (let row = 0; row < 3; row++) for (let col = 0; col < 5; col++) {
      meshes.push(roundedPanel(`midi-emotion-pixel-${row}-${col}`, 5, pixelW, pixelH, 0.009,
        faceX + (col - 2) * pitchX, cy + (1 - row) * pitchY, faceZ, 5, 12));
    }
  }
}

const matrixDigits = [
  ['111','101','101','101','111'], ['010','110','010','010','111'],
  ['111','001','111','100','111'], ['111','001','111','001','111'],
  ['101','101','111','001','001'], ['111','100','111','001','111'],
  ['111','100','111','101','111'], ['111','001','010','010','010'],
  ['111','101','111','101','111'], ['111','101','111','001','111'],
];

function addMatrixClock(meshes, bodyW, bodyD, bodyH, widthRatio, heightRatio, centerY) {
  const z = bodyD * 0.5 + 0.018;
  const panelW = bodyW * widthRatio, panelH = bodyH * heightRatio;
  meshes.push(roundedPanel('Matrix clock bezel', 3, panelW, panelH, 0.03, 0, centerY, z, 5, 64));
  const pitchX = panelW / 23, pitchY = panelH / 7;
  const pxW = pitchX * 0.58, pxH = pitchY * 0.60, faceZ = z + 0.036;
  const startX = -pitchX * 10.1;
  for (let digit = 0; digit < 4; digit++) {
    for (let row = 0; row < 5; row++) for (let col = 0; col < 3; col++) {
      const x = startX + digit * pitchX * 5 + col * pitchX;
      const y = centerY + pitchY * (2 - row);
      meshes.push(roundedPanel(`matrix-digit-${digit}-pixel-${row}-${col}`, 5, pxW, pxH, 0.009, x, y, faceZ, 5, 12));
    }
  }
  const colonX = startX + pitchX * 16.4;
  meshes.push(roundedPanel('matrix-colon-0', 5, pxW, pxH, 0.009, colonX, centerY + pitchY, faceZ, 5, 12));
  meshes.push(roundedPanel('matrix-colon-1', 5, pxW, pxH, 0.009, colonX, centerY - pitchY, faceZ, 5, 12));
}

function addDisplay(meshes, config, bodyW, bodyD, bodyH) {
  const z = bodyD * 0.5 + 0.018;
  if (config.display === 'screen') {
    const screenW = bodyW * 0.70, screenH = bodyH * 0.48, screenY = bodyH * 0.10;
    meshes.push(roundedPanel('Touch display bezel', 2, screenW * 1.04, screenH * 1.04, 0.04, 0, screenY, z, 7, 64));
    meshes.push(roundedPanel('Touch display', 3, screenW, screenH, 0.025, 0, screenY, z + 0.012, 7, 64));
    meshes.push(box('Camera bezel', 2, bodyW * 0.12, bodyW * 0.07, 0.035, 0, bodyH * 0.39, z + 0.042));
    meshes.push(box('Camera lens', 6, bodyW * 0.035, bodyW * 0.035, 0.01, 0, bodyH * 0.39, z + 0.065));
    addSevenSegmentClock(meshes, { display: 'clock' }, screenW * 0.70, bodyD, screenH * 0.78, 0.82, screenY);
    return;
  }
  if (config.display === 'matrix-clock') {
    addMatrixClock(meshes, bodyW, bodyD, bodyH, config.slug === 'max' ? 0.50 : 0.46, config.slug === 'max' ? 0.18 : 0.19, bodyH * 0.14);
    return;
  }
  if (['clock-32', 'clock-36', 'midi-clock'].includes(config.display)) {
    addSevenSegmentClock(meshes, config, bodyW, bodyD, bodyH);
    return;
  }
  if (config.display === 'pixel') {
    const panelW = bodyW * 0.32, panelH = bodyH * 0.055, cy = bodyH * 0.34;
    meshes.push(roundedPanel('Status light window', 3, panelW, panelH, 0.02, 0, cy, z, 4, 40));
    for (let i = 0; i < 9; i++) {
      const px = (i - 4) * panelW / 11;
      meshes.push(roundedPanel(`Status pixel ${i + 1}`, 5, panelW / 18, panelH * 0.20, 0.009, px, cy, z + 0.031, 5, 12));
    }
  }
}

function createStation(config) {
  const h = 2.0, w = config.width * h, d = config.depth * h;
  const meshes = [];
  const bodyMat = config.fabric ? 0 : 1;
  let bodyH = h, bodyW = w, bodyD = d, bodyY = 0;
  let exponent = 2.2, options = {};
  switch (config.shape) {
    case 'puck': bodyH = config.body_height || 1.16; exponent = 2.25; break;
    case 'puck-tall': bodyH = 1.34; exponent = 2.25; break;
    case 'orb': bodyH = 1.78; exponent = 3.25; options.orb = true; break;
    case 'rounded-orb': bodyH = 1.76; exponent = 3.4; options.orb = true; break;
    case 'soft-square': exponent = 4.2; options.taper = true; break;
    case 'wide-tower': bodyH = 2.60; exponent = 2.7; break;
    case 'duo-screen': bodyH = 0.45; bodyY = -1.15; exponent = 6.5; break;
    case 'portable': bodyH = 2.0; exponent = 3.0; options.taper = true; break;
    case 'tower': exponent = 2.4; break;
  }
  const body = ringBody('Main acoustic enclosure', bodyMat, bodyW, bodyD, bodyH, exponent, options);
  if (bodyY) for (let i=1;i<body.positions.length;i+=3) body.positions[i] += bodyY;
  meshes.push(body);
  if (config.fabric && config.shape !== 'duo-screen') {
    const foot = ringBody('Rubber acoustic foot', 2, bodyW * 0.82, bodyD * 0.82, Math.min(0.08, bodyH * 0.055), exponent);
    const footY = bodyY - bodyH * 0.5 + 0.025;
    for (let i=1;i<foot.positions.length;i+=3) foot.positions[i] += footY;
    meshes.push(foot);
    meshes.push(squircleLoop('Lower fabric seam', 2, bodyW * 0.89, bodyD * 0.89, bodyY - bodyH * 0.5 + 0.12, exponent, 0.008, 120, 6));
  }
  if (config.shape === 'duo-screen') {
    const screenH = 2.20, screenW = w * 0.88, screenD = d * 0.72;
    meshes.push(ringBody('Display housing', 2, screenW, screenD, screenH, 6.0, { taper: true }));
    const neck = ringBody('Display stand', 2, screenW * 0.20, screenD * 0.34, 0.72, 4.0);
    for (let i=1;i<neck.positions.length;i+=3) neck.positions[i] -= 0.84;
    meshes.push(neck);
    addDisplay(meshes, config, screenW, screenD, screenH);
    return meshes;
  }
  if (config.display) {
    addDisplay(meshes, config, bodyW, bodyD, bodyH);
    if (bodyY) for (const mesh of meshes.slice(1)) for (let i=1;i<mesh.positions.length;i+=3) mesh.positions[i] += bodyY;
  }
  if (config.shape === 'wide-tower') {
    for (let side=-1;side<=1;side+=2) {
      const centerX = side * (bodyW * 0.5 + 0.018), centerY = -bodyH * 0.25;
      const radiator = roundedPanel(`Passive radiator ${side+2}`, 3, bodyH * 0.26, bodyH * 0.32, 0.028, 0, centerY, 0, 3.2, 64);
      const rim = verticalLoop(`Radiator rim ${side+2}`, 2, bodyH * 0.115, bodyH * 0.15, 0, centerY, 0, 0.014, 72, 8);
      for (const detail of [radiator, rim]) {
        for (let i=0;i<detail.positions.length;i+=3) {
          const x = detail.positions[i], z = detail.positions[i+2];
          detail.positions[i] = centerX + side * z;
          detail.positions[i+2] = x;
        }
        for (let i=0;i<detail.normals.length;i+=3) {
          const x = detail.normals[i], z = detail.normals[i+2];
          detail.normals[i] = side * z;
          detail.normals[i+2] = x;
        }
        meshes.push(detail);
      }
    }
  }
  if (config.shape !== 'duo-screen') {
    const portY = bodyY - bodyH * 0.31;
    meshes.push(roundedPanel('Rear power socket', 2, bodyW * 0.13, bodyH * 0.043, 0.018, 0, portY, -bodyD * 0.5 - 0.009, 5, 28));
    meshes.push(roundedPanel('Rear reset button', 2, bodyW * 0.035, bodyH * 0.018, 0.012, bodyW * 0.13, portY, -bodyD * 0.5 - 0.01, 5, 20));
  }
  if (config.light === 'ring') meshes.push(squircleLoop('Animated ambient light ring', 4, bodyW * 0.88, bodyD * 0.88, -bodyH * 0.43, exponent, 0.026, 144, 10));
  if (config.light === 'midi-top-ring' || config.light === 'top-perimeter') meshes.push(squircleLoop('Animated top perimeter light', 4, bodyW * 0.89, bodyD * 0.89, bodyH * 0.5 + (config.slug === 'midi' ? 0.045 : 0.025), exponent, 0.014));
  if (config.light === 'top') meshes.push(torus('Top status light', 4, Math.min(bodyW, bodyD) * 0.37, 0.018, bodyH * 0.49));
  if (config.light === 'ambient-back') {
    for (let i=0;i<12;i++) {
      const x = (i - 5.5) * bodyW * 0.068;
      const y = bodyY + bodyH * 0.28 + Math.cos((i - 5.5) / 5.5 * Math.PI) * bodyH * 0.045;
      meshes.push(roundedPanel(`Ambient rear emitter ${i+1}`, 4, bodyW * 0.043, bodyH * 0.034, 0.014, x, y, -bodyD * 0.5 - 0.012, 5, 16));
    }
  }
  // A recessed top plate with three tactile/soft-touch controls.
  const topY = bodyY + bodyH * 0.5 + 0.012;
  if (config.slug === 'midi') {
    const plate = ringBody('Midi glossy top touch panel', 2, bodyW * 0.97, bodyD * 0.97, 0.038, exponent);
    for (let i=1;i<plate.positions.length;i+=3) plate.positions[i] += topY;
    meshes.push(plate);
    const buttonY = topY + 0.029;
    // Volume minus and plus are printed on the glass touch surface.
    meshes.push(box('Midi volume minus', 7, bodyW*0.045, 0.012, bodyD*0.018, -bodyW*0.24, buttonY, 0));
    meshes.push(box('Midi volume plus horizontal', 7, bodyW*0.045, 0.012, bodyD*0.018, bodyW*0.24, buttonY, 0));
    meshes.push(box('Midi volume plus vertical', 7, bodyW*0.018, 0.012, bodyD*0.045, bodyW*0.24, buttonY, 0));
    addTopAliceEmblem(meshes, bodyW * 0.70, bodyD * 0.70, buttonY + 0.006);
    for (let i=0;i<4;i++) {
      const x = (i % 2 ? 1 : -1) * bodyW * 0.34;
      const z = (i < 2 ? 1 : -1) * bodyD * 0.33;
      const aperture = torus(`Midi microphone aperture ${i+1}`, 6, bodyW*0.010, bodyW*0.003, buttonY - 0.004, 20, 6);
      for (let j=0;j<aperture.positions.length;j+=3) { aperture.positions[j] += x; aperture.positions[j+2] += z; }
      meshes.push(aperture);
    }
  } else {
    meshes.push(ringBody('Top control surface', 2, bodyW * 0.72, bodyD * 0.72, 0.024, exponent));
    for (let i=1;i<meshes.at(-1).positions.length;i+=3) meshes.at(-1).positions[i] += topY;
  }
  if (['puck','puck-tall','soft-square','rounded-orb'].includes(config.shape)) {
    for (let i=-1;i<=1;i++) {
      const control = roundedPanel(`Touch control ${i+2}`, 2, bodyW * 0.06, bodyD * 0.06, 0.012, 0, 0, 0, 5, 28);
      for (let j=0;j<control.positions.length;j+=3) {
        const x = control.positions[j], y = control.positions[j+1], z = control.positions[j+2];
        control.positions[j] = x + i * bodyW * 0.14;
        control.positions[j+1] = topY + z + 0.015;
        control.positions[j+2] = y;
      }
      for (let j=0;j<control.normals.length;j+=3) {
        const x = control.normals[j], y = control.normals[j+1], z = control.normals[j+2];
        control.normals[j+1] = z; control.normals[j+2] = y;
      }
      meshes.push(control);
    }
  }
  if (config.light === 'alice-top' || config.light === 'alice-ring') {
    addTopAliceEmblem(meshes, bodyW * 0.72, bodyD * 0.72, topY + 0.018, config.light === 'alice-ring');
  }
  if (config.shape === 'portable') {
    meshes.push(verticalLoop('Removable carry loop',0,bodyW*0.24,bodyH*0.10,0,bodyH*0.51,0,0.027));
    meshes.push(box('Strap anchor',2,bodyW*0.14,0.08,0.08,0,bodyH*0.47,bodyD*0.20));
  }
  return meshes;
}

function makeGlb(meshes, slug) {
  const binaryParts = [], bufferViews = [], accessors = [], gltfMeshes = [];
  let byteOffset = 0;
  function appendTyped(array, componentType, type, target, minMax = false) {
    while (byteOffset % 4) { binaryParts.push(Buffer.from([0])); byteOffset++; }
    const bytes = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
    const index = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset, byteLength: bytes.length, ...(target ? { target } : {}) });
    binaryParts.push(bytes); byteOffset += bytes.length;
    const accessor = { bufferView: index, componentType, count: array.length / ({SCALAR:1,VEC2:2,VEC3:3}[type]), type };
    if (minMax) {
      const size = {VEC2:2,VEC3:3}[type], min = new Array(size).fill(Infinity), max = new Array(size).fill(-Infinity);
      for (let i=0;i<array.length;i+=size) for (let j=0;j<size;j++) { min[j]=Math.min(min[j],array[i+j]); max[j]=Math.max(max[j],array[i+j]); }
      accessor.min=min; accessor.max=max;
    }
    const accessorIndex = accessors.length; accessors.push(accessor); return accessorIndex;
  }
  for (const mesh of meshes) {
    const pos = appendTyped(new Float32Array(mesh.positions),5126,'VEC3',34962,true);
    const nor = appendTyped(new Float32Array(mesh.normals),5126,'VEC3',34962);
    const uv = appendTyped(new Float32Array(mesh.uvs),5126,'VEC2',34962);
    const max = Math.max(...mesh.indices);
    const ind = appendTyped(max < 65535 ? new Uint16Array(mesh.indices) : new Uint32Array(mesh.indices), max < 65535 ? 5123 : 5125, 'SCALAR',34963);
    gltfMeshes.push({ name: mesh.name, primitives: [{ attributes:{ POSITION:pos, NORMAL:nor, TEXCOORD_0:uv }, indices:ind, material:mesh.material, mode:4 }] });
  }
  const bin = Buffer.concat(binaryParts);
  const materials = materialDefs.map(({name,baseColorFactor,roughnessFactor,metallicFactor,emissiveFactor,extras}) => ({
    name,
    pbrMetallicRoughness: { baseColorFactor, roughnessFactor, metallicFactor: metallicFactor ?? 0 },
    ...(emissiveFactor ? { emissiveFactor } : {}),
    extras,
  }));
  const doc = { asset:{version:'2.0',generator:'Alice Control original model builder'},scene:0,scenes:[{nodes:gltfMeshes.map((_,i)=>i)}],nodes:gltfMeshes.map((m,i)=>({name:m.name,mesh:i})),meshes:gltfMeshes,materials,accessors,bufferViews,buffers:[{byteLength:bin.length}] };
  let json = Buffer.from(JSON.stringify(doc)); while (json.length % 4) json = Buffer.concat([json,Buffer.from([0x20])]);
  const binPadded = bin.length % 4 ? Buffer.concat([bin,Buffer.alloc(4-bin.length%4)]) : bin;
  const total = 12 + 8 + json.length + 8 + binPadded.length;
  const header = Buffer.alloc(12); header.write('glTF',0); header.writeUInt32LE(2,4); header.writeUInt32LE(total,8);
  const jsonHeader = Buffer.alloc(8); jsonHeader.writeUInt32LE(json.length,0); jsonHeader.write('JSON',4);
  const binHeader = Buffer.alloc(8); binHeader.writeUInt32LE(binPadded.length,0); binHeader.write('BIN\0',4);
  return Buffer.concat([header,jsonHeader,json,binHeader,binPadded]);
}

for (const config of catalog) {
  // These three models are faithful user-supplied GLBs. Keep them intact when
  // rebuilding the remaining built-in catalog models.
  if (['mini-1', 'lite-1', 'midi'].includes(config.slug) && fs.existsSync(path.join(output, `${config.slug}.glb`))) {
    console.log(`${config.slug}.glb kept (imported model)`);
    continue;
  }
  const asset = makeGlb(createStation(config), config.slug);
  fs.writeFileSync(path.join(output, `${config.slug}.glb`), asset);
  console.log(`${config.slug}.glb ${asset.length} bytes`);
}
