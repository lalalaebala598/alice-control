import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const root = path.resolve(import.meta.dirname, '..');
const catalog = JSON.parse(fs.readFileSync(path.join(root, 'models', 'catalog.json'), 'utf8'));

function readGlb(file) {
  const buffer = fs.readFileSync(file);
  assert.equal(buffer.toString('ascii', 0, 4), 'glTF');
  assert.equal(buffer.readUInt32LE(4), 2);
  assert.equal(buffer.readUInt32LE(8), buffer.length);
  let cursor = 12;
  let json;
  let binaryLength = 0;
  while (cursor + 8 <= buffer.length) {
    const length = buffer.readUInt32LE(cursor);
    const type = buffer.toString('ascii', cursor + 4, cursor + 8);
    const start = cursor + 8;
    if (type === 'JSON') json = JSON.parse(buffer.toString('utf8', start, start + length).trim());
    if (type === 'BIN\0') binaryLength = length;
    cursor = start + length;
  }
  assert.ok(json);
  assert.ok(binaryLength > 0);
  return json;
}

function meshNames(json) { return json.meshes.map((mesh) => mesh.name || ''); }
function transformedBounds(json, meshName) {
  const meshIndex = json.meshes.findIndex((mesh) => mesh.name === meshName);
  assert.ok(meshIndex >= 0, `${meshName} mesh exists`);
  const node = json.nodes.find((item) => item.mesh === meshIndex);
  const accessor = json.accessors[json.meshes[meshIndex].primitives[0].attributes.POSITION];
  const min = accessor.min, max = accessor.max;
  const matrix = node?.matrix || [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  const points = [];
  for (const x of [min[0], max[0]]) for (const y of [min[1], max[1]]) for (const z of [min[2], max[2]]) {
    points.push([
      matrix[0]*x + matrix[4]*y + matrix[8]*z + matrix[12],
      matrix[1]*x + matrix[5]*y + matrix[9]*z + matrix[13],
      matrix[2]*x + matrix[6]*y + matrix[10]*z + matrix[14],
    ]);
  }
  return [0,1,2].map((axis) => [Math.min(...points.map((point) => point[axis])), Math.max(...points.map((point) => point[axis]))]);
}

test('every catalog entry has a distinct, readable GLB asset with usable geometry and materials', () => {
  const hashes = new Set();
  for (const model of catalog) {
    const asset = path.join(root, 'models', 'glb', `${model.slug}.glb`);
    assert.ok(fs.existsSync(asset), `${model.slug} asset exists`);
    const bytes = fs.readFileSync(asset);
    hashes.add(createHash('sha256').update(bytes).digest('hex'));
    const json = readGlb(asset);
    assert.ok(json.meshes.length >= 1, `${model.slug} contains meshes`);
    assert.ok(json.materials.length >= 1, `${model.slug} contains materials`);
    assert.ok(json.materials.some((material) => material.extras?.surface || material.name), `${model.slug} materials are identifiable`);
    for (const mesh of json.meshes) {
      for (const primitive of mesh.primitives) {
        assert.ok(json.accessors[primitive.attributes.POSITION].count > 0, `${model.slug} has vertices`);
        if (primitive.indices !== undefined) assert.ok(json.accessors[primitive.indices].count > 0, `${model.slug} has indices`);
      }
    }
  }
  assert.equal(hashes.size, new Set(catalog.map((model) => model.slug)).size, 'unique model assets are distinct files');
});

test('Midi uses the supplied detailed model with real enclosure, fabric, controls and segmented display geometry', () => {
  const midi = catalog.find((model) => model.slug === 'midi');
  assert.equal(midi.display, 'midi-clock');
  assert.equal(midi.light, 'midi-top-ring');
  assert.match(midi.source, /детализированная 3D-модель/i);
  const json = readGlb(path.join(root, 'models', 'glb', 'midi.glb'));
  const names = meshNames(json);
  assert.ok(names.includes('Continuous woven fabric enclosure'));
  assert.ok(names.includes('Lower polymer foot'));
  assert.ok(names.includes('Cap top touch panel'));
  assert.ok(names.includes('LED front diffuser'));
  assert.ok(names.includes('Clock colon LED'));
  assert.ok(names.some((name) => /^Clock LED 0-\d-\d$/.test(name)));
  assert.ok(json.materials.some((material) => /woven acoustic fabric/i.test(material.name || '')));
  assert.ok(json.images?.length || json.textures?.length, 'woven fabric texture is embedded');
});

test('Midi exposes the five imported fabric color finishes', () => {
  const json = readGlb(path.join(root, 'models', 'glb', 'midi.glb'));
  const fabric = json.materials.find((material) => material.name === 'Warm grey woven acoustic fabric');
  assert.ok(fabric, 'base woven fabric material exists');
  const names = new Set(json.materials.map((material) => material.name));
  for (const suffix of ['black', 'gray', 'orange', 'raspberry', 'emerald']) {
    assert.ok(names.has(`Warm grey woven acoustic fabric_${suffix}`), `${suffix} fabric finish exists`);
  }
});

test('Midi model is normalized to the viewer coordinate system and retains published body proportions', () => {
  const midi = catalog.find((model) => model.slug === 'midi');
  assert.ok(Math.abs((1 / midi.width) - (110 / 96)) < 0.02, 'catalog height-to-width ratio stays within 2% of 110 × 96 mm');
  const json = readGlb(path.join(root, 'models', 'glb', 'midi.glb'));
  const bodyBounds = transformedBounds(json, 'Continuous woven fabric enclosure');
  assert.ok(bodyBounds[1][0] >= 0 && bodyBounds[1][1] > 100, 'model uses Y-up coordinates');
  const frontBounds = transformedBounds(json, 'LED front diffuser');
  assert.ok(frontBounds[2][1] > 40, 'front face points toward positive Z');
});

test('clock geometry agrees with catalog display capabilities', () => {
  for (const model of catalog) {
    const names = meshNames(readGlb(path.join(root, 'models', 'glb', `${model.slug}.glb`)));
    const hasClock = names.some((name) => /^clock-digit-|^matrix-digit-|^Clock LED /.test(name));
    if (model.display === 'none') assert.equal(hasClock, false, `${model.name} has no clock geometry`);
    if (model.display === 'midi-clock') assert.ok(names.some((name) => name.startsWith('Clock LED ')), `${model.name} has its imported LED clock`);
    if (['clock-32', 'clock-36'].includes(model.display)) assert.ok(names.some((name) => name.startsWith('clock-digit-')), `${model.name} has segment clock geometry`);
    if (model.display === 'matrix-clock') assert.ok(names.some((name) => name.startsWith('matrix-digit-')), `${model.name} has matrix clock geometry`);
  }
  assert.equal(catalog.find((model) => model.slug === 'lite-2').display, 'none');
  assert.equal(catalog.find((model) => model.slug === 'lite-2-clock').display, 'clock-36');
  assert.equal(catalog.find((model) => model.slug === 'mini-3').display, 'none');
  assert.equal(catalog.find((model) => model.slug === 'mini-3-clock').display, 'clock-32');
});

test('catalog and GLB directory contain the same number of unique device assets', () => {
  assert.equal(fs.readdirSync(path.join(root, 'models', 'glb')).filter((name) => name.endsWith('.glb')).length, new Set(catalog.map((model) => model.slug)).size);
});

test('first-generation Mini clock and no-display variants reuse the same GLB model', () => {
  const plain = catalog.find((model) => model.slug === 'mini-1' && model.name === 'Яндекс Станция Мини');
  const clock = catalog.find((model) => model.name === 'Яндекс Станция Мини с часами');
  assert.ok(plain && clock);
  assert.equal(clock.slug, plain.slug);
  assert.equal(clock.display, 'none');
});
