// The twin's wildfire (twin/web/fire-sim.js) run headless over PangeAI's H3 hexes, on the real ground
// (the pipeline's DGM, twin/cache/potsdam/dem.bin), from several fire starts: residents reached today,
// in the 2031 design, and in the 2031 design with the sprinkler line wet (scripts/26_sprinklers.py).
// Writes data/projects/fire_sim.json; scripts/26_sprinklers.py cites it.
//
//   node scripts/fire_compare.mjs [--web twin/web] [--runs 10]
import fs from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const arg = (k, d) => { const i = process.argv.indexOf('--' + k); return i >= 0 ? process.argv[i + 1] : d; };
const web = path.resolve(ROOT, arg('web', 'twin/web'));
const runs = +arg('runs', 10);
const { parseHexGrid } = await import(pathToFileURL(path.join(web, 'hex-grid.js')));
const { FireSim } = await import(pathToFileURL(path.join(web, 'fire-sim.js')));

const buf = b => b.buffer.slice(b.byteOffset, b.byteOffset + b.length);
const hex = parseHexGrid(buf(fs.readFileSync(path.join(ROOT, 'twin/web/data/potsdam/hex.bin'))));
const wet = JSON.parse(fs.readFileSync(path.join(ROOT, arg('sprinklers', 'twin/web/data/potsdam/sprinklers.json')))).wet_h3;
const people = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/derived/people_hex10.json')));

// ground: cache/<city>/dem.bin is 5 f64 (x0, z0, cell, nx, nz) then the f32 grid, in the twin's frame
const dv = new DataView(buf(fs.readFileSync(path.join(ROOT, 'twin/cache/potsdam/dem.bin'))));
const [x0, z0, cell, nx, nz] = [0, 1, 2, 3, 4].map(k => dv.getFloat64(8 * k, true));
const at = (i, j) => (i < 0 || j < 0 || i >= nx || j >= nz ? NaN : dv.getFloat32(40 + 4 * (j * nx + i), true));
const ground = (x, z) => at(Math.round((x - x0) / cell), Math.round((z - z0) / cell));

const idx = new Map();
for (let i = 0; i < hex.n; i++) idx.set(hex.h3[i].toString(16), i);
function run(seed, design, sprinklers) {
  const s = new FireSim(hex, ground);
  if (sprinklers) s.setWet(wet);
  s.setDesign(design);
  s.setOn(true, true, seed);
  let ticks = 0;
  do { s.step(); ticks++; } while (s.burning > 0 && ticks < 5000);
  let reached = 0;
  for (const [id, v] of Object.entries(design ? people.y2031 : people.today)) {
    const k = idx.get(id);
    if (k !== undefined && s.state[k] === 255) reached += v;
  }
  return { reached: Math.round(reached), burnt: s.burnt, ticks, held: s.held };
}
const rows = [];
for (let k = 0; k < runs; k++) {
  const seed = 2026 + k;
  rows.push({ seed, today: run(seed, false, false), design: run(seed, true, false), sprinklers: run(seed, true, true) });
  const r = rows.at(-1);
  console.log(seed, r.today.reached, r.design.reached, r.sprinklers.reached);
}
const mean = key => Math.round(rows.reduce((a, r) => a + r[key].reached, 0) / rows.length);
const out = {
  step: `scripts/fire_compare.mjs: twin/web/fire-sim.js from ${runs} seeded fire starts on the DGM; residents of each hex burnt out (data/derived/people_hex10.json), mean over the starts`,
  wet_hexes: wet.length, runs: rows,
  mean: { today: mean('today'), design: mean('design'), sprinklers: mean('sprinklers') },
};
fs.writeFileSync(path.join(ROOT, 'data/projects/fire_sim.json'), JSON.stringify(out, null, 1));
console.log('mean', out.mean, `→ ${(100 * (1 - out.mean.sprinklers / out.mean.design)).toFixed(0)}% fewer with the sprinklers`);
