import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const outputRoot = path.resolve(projectRoot, '..', '..', '..', 'outputs');
fs.mkdirSync(outputRoot, { recursive: true });

const materialDefs = [
  { name: 'Yandex light gray acoustic textile', color: [0.80, 0.82, 0.84, 1], roughness: 0.94, surface: 'fabric', texture: 'fabric', normalTexture: 'fabricNormal' },
  { name: 'Soft graphite polymer', color: [0.045, 0.047, 0.054, 1], roughness: 0.57, surface: 'plastic' },
  { name: 'Matte gray touch surface', color: [0.28, 0.30, 0.35, 1], roughness: 0.38, metallic: 0.02, surface: 'panel' },
  { name: 'Display pixels glowing', color: [0.92, 0.90, 1, 1], emissive: [0.68, 0.61, 0.92], roughness: 0.28, surface: 'pixel' },
  { name: 'Display pixels unlit beneath textile', color: [0.72, 0.73, 0.74, 1], roughness: 0.90, surface: 'pixel' },
  { name: 'Touch panel glyphs', color: [0.71, 0.70, 0.76, 1], roughness: 0.48, surface: 'panel' },
  { name: 'Microphone aperture', color: [0.008, 0.010, 0.015, 1], roughness: 0.32, surface: 'plastic' },
  { name: 'Top contour LED', color: [1, 1, 1, 1], emissive: [0.9, 0.9, 0.9], roughness: 0.24, surface: 'light', vertexColors: true },
];

const meshes = [];

function computeNormals(positions, indices) {
  const normals = new Float32Array(positions.length);
  for (let i = 0; i < indices.length; i += 3) {
    const ia = indices[i] * 3, ib = indices[i + 1] * 3, ic = indices[i + 2] * 3;
    const ax = positions[ib] - positions[ia], ay = positions[ib + 1] - positions[ia + 1], az = positions[ib + 2] - positions[ia + 2];
    const bx = positions[ic] - positions[ia], by = positions[ic + 1] - positions[ia + 1], bz = positions[ic + 2] - positions[ia + 2];
    const nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
    for (const id of [ia, ib, ic]) { normals[id] += nx; normals[id + 1] += ny; normals[id + 2] += nz; }
  }
  for (let i = 0; i < normals.length; i += 3) {
    const len = Math.hypot(normals[i], normals[i + 1], normals[i + 2]) || 1;
    normals[i] /= len; normals[i + 1] /= len; normals[i + 2] /= len;
  }
  return normals;
}

function addMesh(name, material, positions, uvs, indices, colors = null) {
  const p = positions instanceof Float32Array ? positions : new Float32Array(positions);
  const ix = indices instanceof Uint32Array ? indices : new Uint32Array(indices);
  meshes.push({ name, material, positions: p, normals: computeNormals(p, ix), uvs: new Float32Array(uvs), indices: ix, colors: colors ? new Float32Array(colors) : null });
}

function superPoint(angle, width, depth, exponent, cx = 0, cz = 0, direction = 1) {
  const c = Math.cos(angle), s = Math.sin(angle) * direction;
  return [cx + Math.sign(c) * Math.pow(Math.abs(c), 2 / exponent) * width * 0.5,
    cz + Math.sign(s) * Math.pow(Math.abs(s), 2 / exponent) * depth * 0.5];
}

function makeFabricShell() {
  const width = 0.096, depth = 0.096, bottom = -0.0525, top = 0.0525;
  const rows = 88, segments = 160, exponent = 3.75;
  const p = [], uv = [], idx = [];
  const smooth = (t) => t * t * (3 - 2 * t);
  for (let row = 0; row <= rows; row++) {
    const t = row / rows, y = bottom + t * (top - bottom);
    const bottomRound = 0.76 + 0.24 * smooth(Math.min(1, t / 0.22));
    const topTuck = 0.965 + 0.035 * smooth(Math.min(1, (1 - t) / 0.08));
    const shoulder = Math.min(bottomRound, topTuck);
    for (let s = 0; s <= segments; s++) {
      const a = s / segments * Math.PI * 2;
      const [x0, z0] = superPoint(a, width, depth, exponent);
      const x = x0 * shoulder;
      let z = z0 * shoulder;
      // Recess the 45 tiny LED elements into the fabric; the real model has no
      // dark display window, only the light shining through its woven front.
      if (z > depth * 0.34) {
        const rectEdge = Math.max(Math.abs(x) / 0.0415, Math.abs(y) / 0.0140);
        const pocket = 1 - smooth(Math.max(0, Math.min(1, (rectEdge - 0.88) / 0.20)));
        z -= 0.00155 * pocket;
      }
      p.push(x, y, z);
      uv.push(s / segments * 4, t * 2);
    }
  }
  for (let row = 0; row < rows; row++) for (let s = 0; s < segments; s++) {
    const a = row * (segments + 1) + s, b = a + 1, d = (row + 1) * (segments + 1) + s, c = d + 1;
    idx.push(a, d, b, b, d, c);
  }
  for (const isTop of [false, true]) {
    const row = isTop ? rows : 0, center = p.length / 3;
    p.push(0, isTop ? top : bottom, 0); uv.push(0.5, 0.5);
    for (let s = 0; s < segments; s++) {
      const a = row * (segments + 1) + s, b = a + 1;
      idx.push(center, isTop ? b : a, isTop ? a : b);
    }
  }
  addMesh('Main 96 mm woven fabric enclosure', 0, p, uv, idx);
}

function makeHorizontalSuperSolid(name, material, width, depth, bottom, top, exponent = 4, bevel = 0.0015, cx = 0, cz = 0) {
  const segments = 96;
  const edgeScale = 1 - Math.min(0.17, bevel / Math.min(width, depth) * 0.9);
  const layers = [
    [bottom, edgeScale], [bottom + bevel, 1], [top - bevel, 1], [top, edgeScale],
  ];
  const p = [], uv = [], idx = [];
  for (const [y, scale] of layers) for (let s = 0; s <= segments; s++) {
    const angle = s / segments * Math.PI * 2;
    const [x, z] = superPoint(angle, width * scale, depth * scale, exponent, cx, cz, -1);
    p.push(x, y, z); uv.push((x / width) + 0.5, (z / depth) + 0.5);
  }
  const ring = segments + 1;
  for (let layer = 0; layer < layers.length - 1; layer++) for (let s = 0; s < segments; s++) {
    const a = layer * ring + s, b = a + 1, d = (layer + 1) * ring + s, c = d + 1;
    idx.push(a, b, d, b, c, d);
  }
  const topCenter = p.length / 3; p.push(cx, top, cz); uv.push(0.5, 0.5);
  const topRing = (layers.length - 1) * ring;
  for (let s = 0; s < segments; s++) idx.push(topCenter, topRing + s, topRing + s + 1);
  const bottomCenter = p.length / 3; p.push(cx, bottom, cz); uv.push(0.5, 0.5);
  for (let s = 0; s < segments; s++) idx.push(bottomCenter, s + 1, s);
  addMesh(name, material, p, uv, idx);
}

function makeFrontPanel(name, material, width, height, depth, cx, cy, cz, exponent = 6, segments = 64) {
  const bevel = Math.min(depth * 0.28, width * 0.012, height * 0.12);
  const scales = [0.93, 1, 1, 0.93];
  const zs = [cz - depth / 2, cz - depth / 2 + bevel, cz + depth / 2 - bevel, cz + depth / 2];
  const p = [], uv = [], idx = [];
  for (let layer = 0; layer < zs.length; layer++) for (let s = 0; s <= segments; s++) {
    const angle = s / segments * Math.PI * 2, c = Math.cos(angle), sn = Math.sin(angle);
    const x = Math.sign(c) * Math.pow(Math.abs(c), 2 / exponent) * width * 0.5 * scales[layer];
    const y = Math.sign(sn) * Math.pow(Math.abs(sn), 2 / exponent) * height * 0.5 * scales[layer];
    p.push(cx + x, cy + y, zs[layer]); uv.push(0.5 + x / width, 0.5 + y / height);
  }
  const ring = segments + 1;
  for (let layer = 0; layer < zs.length - 1; layer++) for (let s = 0; s < segments; s++) {
    const a = layer * ring + s, b = a + 1, d = (layer + 1) * ring + s, c = d + 1;
    idx.push(a, b, d, b, c, d);
  }
  const backCenter = p.length / 3; p.push(cx, cy, zs[0]); uv.push(0.5, 0.5);
  for (let s = 0; s < segments; s++) idx.push(backCenter, s + 1, s);
  const frontCenter = p.length / 3; p.push(cx, cy, zs.at(-1)); uv.push(0.5, 0.5);
  const frontOffset = (zs.length - 1) * ring;
  for (let s = 0; s < segments; s++) idx.push(frontCenter, frontOffset + s, frontOffset + s + 1);
  addMesh(name, material, p, uv, idx);
}

function makeFrontDots(name, material, dots, radius = 0.00046, depth = 0.00014) {
  const p = [], uv = [], idx = [], sides = 14;
  for (const [cx, cy, cz] of dots) {
    const base = p.length / 3, ring = sides + 1;
    for (const z of [cz - depth / 2, cz + depth / 2]) for (let s = 0; s <= sides; s++) {
      const a = s / sides * Math.PI * 2, x = Math.cos(a), y = Math.sin(a);
      p.push(cx + x * radius, cy + y * radius, z); uv.push(0.5 + x * 0.5, 0.5 + y * 0.5);
    }
    const front = base + ring;
    for (let s = 0; s < sides; s++) {
      const a = base + s, b = a + 1, d = front + s, c = d + 1;
      idx.push(a, b, d, b, c, d);
    }
    const backCenter = p.length / 3; p.push(cx, cy, cz - depth / 2); uv.push(0.5, 0.5);
    for (let s = 0; s < sides; s++) idx.push(backCenter, base + s + 1, base + s);
    const frontCenter = p.length / 3; p.push(cx, cy, cz + depth / 2); uv.push(0.5, 0.5);
    for (let s = 0; s < sides; s++) idx.push(frontCenter, front + s, front + s + 1);
  }
  addMesh(name, material, p, uv, idx);
}

function makeTopLine(name, material, x1, z1, x2, z2, y, thickness = 0.0013, height = 0.00022) {
  const length = Math.hypot(x2 - x1, z2 - z1), angle = Math.atan2(z2 - z1, x2 - x1);
  makeHorizontalSuperSolid(name, material, length, thickness, y - height / 2, y + height / 2, 8, Math.min(height / 2, thickness * 0.15), (x1 + x2) / 2, (z1 + z2) / 2);
  const mesh = meshes.at(-1);
  const c = Math.cos(angle), s = Math.sin(angle), cx = (x1 + x2) / 2, cz = (z1 + z2) / 2;
  for (let i = 0; i < mesh.positions.length; i += 3) {
    const x = mesh.positions[i] - cx, z = mesh.positions[i + 2] - cz;
    mesh.positions[i] = cx + x * c - z * s;
    mesh.positions[i + 2] = cz + x * s + z * c;
  }
  mesh.normals = computeNormals(mesh.positions, mesh.indices);
}

function makeTopCylinder(name, material, radius, height, x, z, y, segments = 24) {
  const p = [], uv = [], idx = [];
  for (const level of [-1, 1]) for (let s = 0; s <= segments; s++) {
    const angle = s / segments * Math.PI * 2;
    p.push(x + radius * Math.cos(angle), y + level * height / 2, z + radius * Math.sin(angle)); uv.push(s / segments, (level + 1) / 2);
  }
  const ring = segments + 1;
  for (let s = 0; s < segments; s++) {
    idx.push(s, ring + s, s + 1, s + 1, ring + s, ring + s + 1);
  }
  const topCenter = p.length / 3; p.push(x, y + height / 2, z); uv.push(0.5, 0.5);
  for (let s = 0; s < segments; s++) idx.push(topCenter, ring + s + 1, ring + s);
  const bottomCenter = p.length / 3; p.push(x, y - height / 2, z); uv.push(0.5, 0.5);
  for (let s = 0; s < segments; s++) idx.push(bottomCenter, s, s + 1);
  addMesh(name, material, p, uv, idx);
}

function makeRoundedLoop(name, material, width, depth, y, exponent, radius, segments = 288, sides = 10) {
  const p = [], uv = [], colors = [], idx = [];
  for (let i = 0; i <= segments; i++) {
    const a = i / segments * Math.PI * 2;
    const [x, z] = superPoint(a, width, depth, exponent);
    const [nx0, nz0] = superPoint(a, 2, 2, Math.max(2.2, exponent - 0.3));
    const nl = Math.hypot(nx0, nz0) || 1, nx = nx0 / nl, nz = nz0 / nl;
    const hue = 0.77 + 0.08 * Math.sin(i / segments * Math.PI * 2);
    const k = Math.floor(hue * 6), f = hue * 6 - k, q = 1 - f;
    const rgb = [[1,f,0],[q,1,0],[0,1,f],[0,q,1],[f,0,1],[1,0,q]][k % 6];
    for (let j = 0; j <= sides; j++) {
      const b = j / sides * Math.PI * 2, radial = radius * Math.cos(b);
      p.push(x + nx * radial, y + radius * Math.sin(b), z + nz * radial); uv.push(i / segments, j / sides);
      colors.push(...rgb.map((v) => 0.50 + v * 0.50));
    }
  }
  for (let i = 0; i < segments; i++) for (let j = 0; j < sides; j++) {
    const a = i * (sides + 1) + j, b = a + sides + 1;
    idx.push(a, a + 1, b, a + 1, b + 1, b);
  }
  addMesh(name, material, p, uv, idx, colors);
}

function makeDisplay() {
  const panelY = 0.0005;
  const digitW = 0.0086, digitH = 0.0142, thickness = 0.00135, gap = 0.00205;
  const colonW = 0.0014, colonGap = 0.00155;
  const start = -0.0086, step = digitW + gap;
  const centerY = panelY, faceZ = 0.04686;
  const time = [1, 3, 0, 6]; // The reference photo shows 13:06; Alice Control replaces this with the live time.
  const on = (n, seg) => ({
    0: 'abcdef', 1: 'bc', 2: 'abdeg', 3: 'abcdg', 4: 'bcfg',
    5: 'acdfg', 6: 'acdefg', 7: 'abc', 8: 'abcdefg', 9: 'abcdfg',
  }[n] || '').includes(seg);
  const line = (cx, cy, length, count, vertical) => Array.from({ length: count }, (_, i) => {
    const offset = (i / (count - 1) - 0.5) * length;
    return [cx + (vertical ? 0 : offset), cy + (vertical ? offset : 0), faceZ];
  });
  for (let d = 0; d < 4; d++) {
    const x = start + digitW * 0.5 + d * step + (d >= 2 ? colonW + colonGap * 2 : 0);
    const yTop = centerY + digitH * 0.5 - thickness * 0.5;
    const yBottom = centerY - digitH * 0.5 + thickness * 0.5;
    const left = x - digitW * 0.5 + thickness * 0.5, right = x + digitW * 0.5 - thickness * 0.5;
    const half = (digitH - thickness * 3) * 0.5;
    const bars = [
      ['a', line(x, yTop, 0.0061, 5, false)], ['g', line(x, centerY, 0.0061, 5, false)],
      ['d', line(x, yBottom, 0.0061, 5, false)], ['f', line(left, centerY + digitH * 0.25, 0.0050, 4, true)],
      ['b', line(right, centerY + digitH * 0.25, 0.0050, 4, true)], ['e', line(left, centerY - digitH * 0.25, 0.0050, 4, true)],
      ['c', line(right, centerY - digitH * 0.25, 0.0050, 4, true)],
    ];
    for (const [segment, dots] of bars) makeFrontDots(`clock-digit-${d}-seg-${segment}`, on(time[d], segment) ? 3 : 4, dots);
  }
  const colonX = start + digitW * 2 + gap + colonGap + colonW * 0.5;
  makeFrontDots('clock-colon-0', 3, [[colonX, centerY + digitH * 0.22, faceZ]], 0.00048);
  makeFrontDots('clock-colon-1', 3, [[colonX, centerY - digitH * 0.22, faceZ]], 0.00048);
  const smile = ['10001', '00000', '01110'];
  for (let row = 0; row < 3; row++) for (let col = 0; col < 5; col++) {
    const lit = smile[row][col] === '1';
    makeFrontDots(`midi-emotion-pixel-${row}-${col}`, lit ? 3 : 4,
      [[-0.027 + (col - 2) * 0.00205, panelY + (1 - row) * 0.0024, faceZ]], 0.00043);
  }
}

function makeRearPort() {
  makeFrontPanel('Rear USB-C port bezel', 1, 0.0125, 0.0062, 0.0015, 0, -0.0415, -0.04720, 4, 36);
  makeFrontPanel('Rear USB-C socket opening', 7, 0.0088, 0.0028, 0.00032, 0, -0.0415, -0.04780, 4, 32);
  makeFrontPanel('Rear microphone mute button', 1, 0.014, 0.0054, 0.0015, 0, 0.035, -0.04720, 5, 40);
  makeFrontPanel('Rear microphone mute button face', 2, 0.0105, 0.0025, 0.00034, 0, 0.035, -0.04782, 6, 32);
  makeFrontPanel('Rear reset pinhole', 7, 0.0017, 0.0017, 0.0003, 0.021, -0.0415, -0.04782, 5, 20);
}

function makeModel() {
  makeFabricShell();
  makeHorizontalSuperSolid('Rounded black underside and rubber foot', 1, 0.083, 0.083, -0.055, -0.0497, 3.9, 0.0020);
  makeHorizontalSuperSolid('Upper black cap lip', 1, 0.095, 0.095, 0.0512, 0.0543, 4.2, 0.0015);
  makeRoundedLoop('Animated top perimeter light', 8, 0.0938, 0.0938, 0.0504, 4.0, 0.00115, 320, 10);
  makeHorizontalSuperSolid('Gray satin touch-control plate', 2, 0.0920, 0.0920, 0.0531, 0.05485, 4.2, 0.0015);

  // The real Midi has four small microphone holes and minus/plus touch marks;
  // there is no Alice triangle printed in the middle of this top panel.
  for (const x of [-0.014, 0.014]) for (const z of [-0.010, 0.010]) {
    makeTopCylinder(`Top microphone aperture ${x < 0 ? 'L' : 'R'}${z < 0 ? 'B' : 'F'}`, 7, 0.0010, 0.00018, x, z, 0.05477, 28);
  }
  const iconY = 0.05488;
  makeTopLine('Touch volume minus icon', 6, -0.029, -0.0005, -0.023, -0.0005, iconY, 0.0012, 0.00012);
  makeTopLine('Touch volume plus horizontal icon', 6, 0.023, -0.0005, 0.029, -0.0005, iconY, 0.0012, 0.00012);
  makeTopLine('Touch volume plus vertical icon', 6, 0.026, -0.0035, 0.026, 0.0025, iconY, 0.0012, 0.00012);

  makeDisplay();
  makeRearPort();
}

function crc32(data) {
  let c = 0xffffffff;
  for (const byte of data) {
    c ^= byte;
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ ((c & 1) ? 0xedb88320 : 0);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, payload) {
  const name = Buffer.from(type, 'ascii'), length = Buffer.alloc(4), checksum = Buffer.alloc(4);
  length.writeUInt32BE(payload.length); checksum.writeUInt32BE(crc32(Buffer.concat([name, payload])));
  return Buffer.concat([length, name, payload, checksum]);
}

function makePng(width, height, pixels) {
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y++) {
    const row = y * (width * 4 + 1); raw[row] = 0;
    for (let x = 0; x < width; x++) {
      const i = row + 1 + x * 4, rgba = pixels(x, y);
      raw[i] = rgba[0]; raw[i + 1] = rgba[1]; raw[i + 2] = rgba[2]; raw[i + 3] = 255;
    }
  }
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4); ihdr[8] = 8; ihdr[9] = 6;
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]), pngChunk('IHDR', ihdr), pngChunk('IDAT', zlib.deflateSync(raw, { level: 9 })), pngChunk('IEND', Buffer.alloc(0))]);
}

function makeFabricTextures() {
  const size = 256;
  const weave = (x, y) => {
    const warp = Math.cos((x + 0.55 * Math.sin(y / 8 * Math.PI * 2)) / 8 * Math.PI * 2);
    const weft = Math.cos((y + 0.50 * Math.sin(x / 8 * Math.PI * 2)) / 8 * Math.PI * 2);
    const cross = (Math.sin((x + y) * 0.72) + Math.cos((x - y) * 0.61)) * 0.55;
    return 0.5 + warp * 0.22 + weft * 0.20 + cross * 0.035;
  };
  const color = makePng(size, size, (x, y) => {
    const grain = weave(x, y), noise = ((x * 29 + y * 17 + x * y * 3) % 9) - 4;
    const value = Math.max(0, Math.min(255, 180 + (grain - 0.5) * 23 + noise));
    return [value * 0.99, value, Math.min(255, value * 1.035)];
  });
  const normal = makePng(size, size, (x, y) => {
    const dx = (weave((x + 1) % size, y) - weave((x + size - 1) % size, y)) * 38;
    const dy = (weave(x, (y + 1) % size) - weave(x, (y + size - 1) % size)) * 38;
    return [Math.max(0, Math.min(255, 128 - dx)), Math.max(0, Math.min(255, 128 - dy)), 252];
  });
  return { color, normal };
}

function glbBuffer() {
  const parts = [], bufferViews = [], accessors = [], gltfMeshes = [];
  let byteOffset = 0;
  const align = () => { while (byteOffset % 4) { parts.push(Buffer.from([0])); byteOffset++; } };
  function appendTyped(array, componentType, type, target, minMax = false) {
    align();
    const bytes = Buffer.from(array.buffer, array.byteOffset, array.byteLength), viewIndex = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset, byteLength: bytes.length, ...(target ? { target } : {}) });
    parts.push(bytes); byteOffset += bytes.length;
    const width = { SCALAR: 1, VEC2: 2, VEC3: 3 }[type];
    const accessor = { bufferView: viewIndex, componentType, count: array.length / width, type };
    if (minMax) {
      const min = new Array(width).fill(Infinity), max = new Array(width).fill(-Infinity);
      for (let i = 0; i < array.length; i += width) for (let j = 0; j < width; j++) { min[j] = Math.min(min[j], array[i + j]); max[j] = Math.max(max[j], array[i + j]); }
      accessor.min = min; accessor.max = max;
    }
    accessors.push(accessor); return accessors.length - 1;
  }
  for (const mesh of meshes) {
    const attributes = {
      POSITION: appendTyped(mesh.positions, 5126, 'VEC3', 34962, true),
      NORMAL: appendTyped(mesh.normals, 5126, 'VEC3', 34962),
      TEXCOORD_0: appendTyped(mesh.uvs, 5126, 'VEC2', 34962),
    };
    if (mesh.colors) attributes.COLOR_0 = appendTyped(mesh.colors, 5126, 'VEC3', 34962);
    const max = Math.max(...mesh.indices), indices = max < 65535 ? new Uint16Array(mesh.indices) : mesh.indices;
    const indexAccessor = appendTyped(indices, max < 65535 ? 5123 : 5125, 'SCALAR', 34963);
    gltfMeshes.push({ name: mesh.name, primitives: [{ attributes, indices: indexAccessor, material: mesh.material, mode: 4 }] });
  }
  const textures = makeFabricTextures();
  const imageView = (data) => {
    align(); const index = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset, byteLength: data.length }); parts.push(data); byteOffset += data.length;
    return index;
  };
  const colorImageView = imageView(textures.color), normalImageView = imageView(textures.normal);
  const binary = Buffer.concat(parts);
  const materialIndex = Object.fromEntries(materialDefs.map((m, i) => [m.name, i]));
  const images = [
    { name: 'Fine gray woven acoustic fabric', bufferView: colorImageView, mimeType: 'image/png' },
    { name: 'Subtle woven fabric surface normals', bufferView: normalImageView, mimeType: 'image/png' },
  ];
  const gltfMaterials = materialDefs.map((m) => ({
    name: m.name,
    pbrMetallicRoughness: { baseColorFactor: m.color, metallicFactor: m.metallic ?? 0, roughnessFactor: m.roughness, ...(m.texture ? { baseColorTexture: { index: 0 } } : {}) },
    ...(m.emissive ? { emissiveFactor: m.emissive } : {}),
    ...(m.normalTexture ? { normalTexture: { index: 1, scale: 0.22 } } : {}),
    extras: { surface: m.surface },
  }));
  const gltfMeshesWithMaterial = gltfMeshes.map((mesh, i) => ({ ...mesh, primitives: mesh.primitives.map((primitive) => ({ ...primitive, material: meshes[i].material })) }));
  const nodes = gltfMeshesWithMaterial.map((m, i) => ({ name: m.name, mesh: i }));
  const doc = {
    asset: { version: '2.0', generator: 'Alice Control Midi model builder', extras: { description: 'Reference-matched parametric 3D reconstruction of the gray Yandex Station Midi from user photos; 96 × 96 × 110 mm. Not a factory CAD/scan.' } },
    scene: 0, scenes: [{ name: 'Yandex Station Midi — gray', nodes: nodes.map((_, i) => i) }], nodes, meshes: gltfMeshesWithMaterial,
    materials: gltfMaterials, textures: [{ sampler: 0, source: 0 }, { sampler: 0, source: 1 }],
    samplers: [{ wrapS: 10497, wrapT: 10497, magFilter: 9729, minFilter: 9729 }], images,
    accessors, bufferViews, buffers: [{ byteLength: binary.length }],
  };
  let json = Buffer.from(JSON.stringify(doc)); while (json.length % 4) json = Buffer.concat([json, Buffer.from([0x20])]);
  const binaryPadded = binary.length % 4 ? Buffer.concat([binary, Buffer.alloc(4 - binary.length % 4)]) : binary;
  const total = 12 + 8 + json.length + 8 + binaryPadded.length;
  const header = Buffer.alloc(12); header.write('glTF', 0); header.writeUInt32LE(2, 4); header.writeUInt32LE(total, 8);
  const jsonHeader = Buffer.alloc(8); jsonHeader.writeUInt32LE(json.length, 0); jsonHeader.write('JSON', 4);
  const binHeader = Buffer.alloc(8); binHeader.writeUInt32LE(binaryPadded.length, 0); binHeader.write('BIN\0', 4);
  return Buffer.concat([header, jsonHeader, json, binHeader, binaryPadded]);
}

makeModel();
const model = glbBuffer();
const outPath = path.join(outputRoot, 'AliceControl_Яндекс_Станция_Миди.glb');
fs.writeFileSync(outPath, model);
const appModelPath = path.join(projectRoot, 'models', 'glb', 'midi.glb');
fs.mkdirSync(path.dirname(appModelPath), { recursive: true });
fs.writeFileSync(appModelPath, model);
console.log(`Created ${outPath} and updated ${appModelPath} (${model.length} bytes; ${meshes.length} detailed meshes)`);
