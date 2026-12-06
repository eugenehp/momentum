// The ground, off the page: holds the terrain grid, fetches and decodes its tiles, meshes a tile
// at the detail the page asks for, and drapes the land / water / park polygons on it. Meshes go
// straight to the render worker when there is a port to it (gfx.js worker mode), else back to the
// page. The page keeps only the tile list and which tiles are in (for its level-of-detail choice).
//
//   { op: 'init', meta?, dir, version, gz, imagery? }  meta: terrain.json, or none (polygons only);
//                                                 imagery: basemap.json's (pipeline basemap)
//   { op: 'fetch', order }                        -> { op: 'tile', k } per tile, then { op: 'all' }
//   { op: 'mesh', k, step, id, sat?, node?, texNode?, hidden? } -> { op: 'mesh', id, k, step, empty, spec? }
//                                                 node: a quadtree node of tile k ({ id, i0, j0, nx, nz }
//                                                 in grid cells; default the whole tile, id = k).
//                                                 sat: textured with texNode's image ('tex:<id>'; default
//                                                 node's own), which covers node: uv into its part
//   { op: 'imagery', id, k, level } / { op: 'imagery', id, node, px }
//                                                 -> the image to the renderer (setTexture), then
//                                                 { op: 'imagery', id, ok }: a level of the tile's
//                                                 own images, or `node` fetched from the WMS at px
//   { op: 'imagerySet', tiles }                   the tiles' own images come from this list from now on
//   { op: 'polys', jobs: [{ name, url, minY, sub, mat, id, gz? }] } -> { op: 'polys', found, ms, specs? }
//   { op: 'port', port }
//   { op: 'canals', url, hexUrl, on, minWidth, depth } -> carves the streets at least minWidth m wide
//                                                 into the terrain as canals depth m deep (canals.js), or
//                                                 removes them; draws them ('poly:canals') and hands them to
//                                                 the flood fluid, then { op: 'canals', tiles, stats }:
//                                                 the tiles to mesh again
//                                                 (gates?, residual?: as for 'drainage')
//   { op: 'canalStats', url, minWidth }            -> { op: 'canalStats', minWidth, ways, km, kmBySource }
//   { op: 'drainage', gates?, residual? }          gates 'auto' | 'closed' | 'open' where canals meet a river;
//                                                 residual: a receding flood leaves what cannot run off

import { Terrain, drape, subdivide, loadPolys } from './terrain.js';
import { setDataVersion, dataUrl, fetchBin } from './dataurl.js';
import { FloodSim } from './flood-sim.js';
import { FireSim } from './fire-sim.js';
import { parseHexGrid, hexLocator } from './hex-grid.js';
import { parseStreets, selectStreets, carve, hexCanals, canalRibbons } from './canals.js';

// PangeAI's H3 hexes (hex.bin), shared by the water and the fire; read once the terrain is all in
let hexGrid = null;
const hexes = url => (hexGrid ||= allTiles.then(() => fetchBin(url, gz)).then(parseHexGrid));

let T = null, port = null, gz = false, imagery = null, dir = '';
let initDone;
const inited = new Promise(r => { initDone = r; });   // init sets gz: data fetched before it waits
const PART_VERTS = 100000;

const buffersOf = spec => (spec.parts || [spec]).flatMap(q => [q.pos, q.nrm, q.idx, q.uv]).filter(Boolean).map(a => a.buffer);
/** Hand a finished mesh to the renderer: straight to the render worker, or back to the page. */
function send(id, spec, reply) {
  if (port) { port.postMessage({ op: 'addMesh', args: [id, spec] }, buffersOf(spec)); postMessage(reply); }
  else postMessage({ ...reply, spec }, buffersOf(spec));
}

self.onmessage = async ({ data: d }) => {
  if (d.op === 'port') { port = d.port; return; }
  if (d.op === 'init') {
    setDataVersion(d.version); gz = d.gz; imagery = d.imagery || null; dir = d.dir;
    initDone();
    if (d.meta) {
      T = new Terrain(d.meta, new Uint16Array(d.meta.nx * d.meta.nz).fill(d.meta.nodata));
      T.dir = d.dir; T.gz = gz;
      T.onTile = k => postMessage({ op: 'tile', k });
    } else tilesIn?.();
    return;
  }
  if (d.op === 'flood') { flood(d); return; }
  if (d.op === 'fire') { fire(d); return; }
  if (d.op === 'canals') { canals(d); return; }
  if (d.op === 'canalStats') { canalStats(d); return; }
  if (d.op === 'drainage') { setDrainage(d); return; }
  if (d.op === 'fetch') { await T.fetchTiles(d.order); tilesIn(); postMessage({ op: 'all' }); return; }
  if (d.op === 'mesh') {
    const m = T.tileMesh(d.node || T.meta.tiles[d.k], d.step);
    if (!m.idx.length) { postMessage({ op: 'mesh', id: d.id, k: d.k, step: d.step, empty: true }); return; }
    const sat = d.sat && imagery?.tiles[d.k];
    const n = d.node, tn = d.texNode;
    if (sat && n && tn && tn.id !== n.id) {
      const su = (n.nx - 1) / (tn.nx - 1), sv = (n.nz - 1) / (tn.nz - 1), ou = (n.i0 - tn.i0) / (tn.nx - 1), ov = (n.j0 - tn.j0) / (tn.nz - 1);
      for (let i = 0; i < m.uv.length; i += 2) { m.uv[i] = ou + m.uv[i] * su; m.uv[i + 1] = ov + m.uv[i + 1] * sv; }
    }
    send(d.id, { mat: sat ? `tex:${tn?.id ?? n?.id ?? d.k}` : 'terrain', pos: m.pos, nrm: m.nrm, idx: m.idx, uv: sat ? m.uv : undefined, position: [m.origin[0], 0, m.origin[1]], hidden: !!d.hidden },
      { op: 'mesh', id: d.id, k: d.k, step: d.step });
    return;
  }
  // another set of tile images for the basemap (the aerial photos, or a bonus-model layer); the WMS stays
  if (d.op === 'imagerySet') { if (imagery) imagery = { ...imagery, tiles: d.tiles }; return; }
  if (d.op === 'imagery') {
    let ok = false;
    try {
      const r = await fetch(d.node ? wmsUrl(d.node, d.px) : dataUrl(dir + imagery.tiles[d.k][d.level].file));
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const bmp = await createImageBitmap(await r.blob());
      const c = new OffscreenCanvas(bmp.width, bmp.height), g = c.getContext('2d');
      g.drawImage(bmp, 0, 0);
      bmp.close();
      // row 0 is the tile's northern edge, which is uv v = 0 (terrain.js tileMesh)
      const px = new Uint8Array(g.getImageData(0, 0, c.width, c.height).data.buffer);
      hillshade(px, c.width, c.height, d.node || T.meta.tiles[d.k]);
      const args = [String(d.id), c.width, c.height, px];
      if (port) port.postMessage({ op: 'setTexture', args }, [px.buffer]);
      else postMessage({ op: 'texture', args }, [px.buffer]);
      ok = true;
    } catch { /* the tile keeps what it had */ }
    postMessage({ op: 'imagery', id: d.id, ok });
    return;
  }
  if (d.op === 'polys') {
    const t0 = performance.now(), found = {};
    for (const j of d.jobs) {
      let poly = null;
      try { poly = await loadPolys(j.url, j.gz ?? gz); } catch { }   // gz: false for blob meshes made in the page
      found[j.name] = !!poly;
      if (!poly?.idx.length || (j.name === 'land' && T)) continue;   // land only where there is no DEM
      const p = j.sub && T ? subdivide(poly.xz, poly.idx, T.cell * 4) : poly;
      const m = drape(p, T, 0, j.minY);
      send(j.id, { mat: j.mat, hidden: !!j.hidden, parts: splitIndexed(m.pos, m.nrm, m.idx) }, { op: 'part', id: j.id });
    }
    postMessage({ op: 'polys', found, ms: performance.now() - t0 });
  }
};

// The photos are drawn unlit (render-core.js), so hills would look flat: shade them from the
// terrain, as the Map ground is (GROUND_FRAGMENT's light and strength), relief a little steeper.
const SHADE = 0.6, SHADE_Z = 1.6, LIGHT = (l => l.map(v => v / Math.hypot(...l)))([-0.55, 0.75, 0.62]);
/** Multiply an RGBA image covering grid rect n ({ i0, j0, nx, nz }) by the terrain's hillshade. */
function hillshade(px, W, H, n) {
  const C = T.cell, at = (i, j) => { const h = T.at(i, j); return Number.isNaN(h) ? null : h; };
  const flat = Math.min(1.15, 0.55 + 0.6 * LIGHT[1]);
  const S = new Float32Array(n.nx * n.nz);
  for (let b = 0; b < n.nz; b++) for (let a = 0; a < n.nx; a++) {
    const i = n.i0 + a, j = n.j0 + b, h = at(i, j) ?? 0;
    const hx = ((at(i + 1, j) ?? h) - (at(i - 1, j) ?? h)) * SHADE_Z, hz = ((at(i, j + 1) ?? h) - (at(i, j - 1) ?? h)) * SHADE_Z;
    const l = Math.hypot(hx, 2 * C, hz);
    const s = (-hx * LIGHT[0] + 2 * C * LIGHT[1] - hz * LIGHT[2]) / l;
    S[b * n.nx + a] = 1 - SHADE + SHADE * Math.min(1.15, Math.max(0, 0.55 + 0.6 * s)) / flat;
  }
  for (let y = 0; y < H; y++) {
    const fj = (y + 0.5) / H * (n.nz - 1), j = Math.min(n.nz - 2, fj | 0), v = fj - j;
    for (let x = 0; x < W; x++) {
      const fi = (x + 0.5) / W * (n.nx - 1), i = Math.min(n.nx - 2, fi | 0), u = fi - i, k = j * n.nx + i;
      const f = (S[k] * (1 - u) + S[k + 1] * u) * (1 - v) + (S[k + n.nx] * (1 - u) + S[k + n.nx + 1] * u) * v;
      const o = (y * W + x) * 4;
      px[o] = Math.min(255, px[o] * f); px[o + 1] = Math.min(255, px[o + 1] * f); px[o + 2] = Math.min(255, px[o + 2] * f);
    }
  }
}

/** WMS GetMap for a quadtree node: its vertices' extent, north-up, the long side `px` pixels. */
function wmsUrl(n, px) {
  const w = imagery.wms, C = T.cell;
  const x0 = T.x0 + n.i0 * C, z0 = T.z0 + n.j0 * C, x1 = x0 + (n.nx - 1) * C, z1 = z0 + (n.nz - 1) * C;
  const lon = x => w.lon0 + x * w.lonPerM, lat = z => w.lat0 - z * w.latPerM;
  const s = px / Math.max(x1 - x0, z1 - z0);
  const W = Math.max(1, Math.round((x1 - x0) * s)), H = Math.max(1, Math.round((z1 - z0) * s));
  return `${w.url}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=${w.layer}&STYLES=&CRS=EPSG:4326` +
    `&BBOX=${lat(z1)},${lon(x0)},${lat(z0)},${lon(x1)}&WIDTH=${W}&HEIGHT=${H}&FORMAT=image/jpeg`;
}

/**
 * An indexed mesh in pieces of at most PART_VERTS vertices (triangles in order, each piece with
 * the vertices it uses): the renderer adds pieces a few a frame (render-core.js).
 */
function splitIndexed(pos, nrm, idx) {
  const parts = [], map = new Int32Array(pos.length / 3).fill(-1);
  let tri = 0;
  while (tri * 3 < idx.length) {
    const used = [], out = [];
    for (; tri * 3 < idx.length; tri++) {
      let fresh = 0;
      for (let c = 0; c < 3; c++) if (map[idx[tri * 3 + c]] < 0) fresh++;
      if (used.length + fresh > PART_VERTS && out.length) break;
      for (let c = 0; c < 3; c++) {
        const v = idx[tri * 3 + c];
        if (map[v] < 0) { map[v] = used.length; used.push(v); }
        out.push(map[v]);
      }
    }
    const P = new Float32Array(used.length * 3), N = new Float32Array(used.length * 3);
    used.forEach((v, i) => { P.set(pos.subarray(v * 3, v * 3 + 3), i * 3); N.set(nrm.subarray(v * 3, v * 3 + 3), i * 3); map[v] = -1; });
    parts.push({ pos: P, nrm: N, idx: Uint32Array.from(out) });
  }
  return parts;
}

// ---------- flood water (flood-sim.js): { op: 'flood', url, scenario: 0 | 1 | 2 | -1 } ----------
// Steps the fluid ~15 times a second while it moves and sends the wet cells as one mesh.
const FLOOD_ID = 'flood:water';
const SIM_PER_TICK = 1.0;    // seconds of simulated time per tick (15 s a second): the water takes ~10-15 s to spread
const SETTLED = 400;         // seconds of simulated time after which a flood has settled
let floodSim = null, floodTimer = 0, tilesIn;
// the fluids read the ground as surveyed: the carved canals reach the flood through setCanals
const surveyed = (x, z) => T ? T.sample(x, z, true) : 0;
// with canals, a second fluid runs the same flood without them (same gates, same residual water
// rule), for the comparison in the panel
let baseSim = null, canalHex = null, drainage = { gates: 'auto', residual: false }, gateKey = '';
const allTiles = new Promise(r => { tilesIn = r; });   // the fluid reads the ground once: wait for all of it
/** The fluid (made once, with the canals and drainage as they are), and the comparison fluid. */
function fluid(url) {
  return floodSim ||= hexes(url).then(h => {
    const sim = new FloodSim(h, surveyed);
    sim.configure({ canals: canalHex, ...drainage });
    if (canalHex) { baseSim = new FloodSim(h, surveyed); baseSim.configure({ canals: null, ...drainage }); }
    return sim;
  });
}
async function flood(d) {
  const sim = await fluid(d.url);
  sim.setScenario(d.scenario);
  baseSim?.setScenario(d.scenario);
  if (!floodTimer) tick();
}
/** A fluid's own end: a flood settles after SETTLED; a receding one once dry and no hex is drawn any more
 *  (a drawn hex stays until HIDE, under WET: stopping at wet 0 left its last mesh on screen), or (residual water) still. */
const finished = s => s.scenario >= 0 ? s.t > SETTLED : s.residual ? s.settled : s.wet === 0 && !s.drawn;
async function tick() {
  const sim = await floodSim;
  sim.step(SIM_PER_TICK);
  baseSim?.step(SIM_PER_TICK);
  const m = sim.mesh();
  if (!m.idx.length) {   // nothing wet: one degenerate triangle replaces the last mesh
    m.pos = new Float32Array(9); m.nrm = new Float32Array([0, 1, 0, 0, 1, 0, 0, 1, 0]); m.idx = new Uint32Array([0, 1, 2]);
  }
  // one mesh, not pieces: the renderer swaps a whole mesh in one upload, so the water never flickers
  send(FLOOD_ID, { mat: 'floodWater', pos: m.pos, nrm: m.nrm, idx: m.idx }, { op: 'part', id: FLOOD_ID });
  sendGates(sim);
  const done = finished(sim) && (!baseSim || finished(baseSim));
  postMessage({
    op: 'flood', wet: sim.wet, t: sim.t, done, scenario: sim.scenario, land: sim.land, residual: sim.residual,
    ...(sim.hasCanals ? {
      canalWater: sim.canalWater, canalCap: sim.canalCap, baseLand: baseSim?.land ?? null,
      gates: sim.gates.length, gatesOpen: sim.gateOpen.reduce((a, v) => a + v, 0), gateMode: sim.gateMode,
      released: sim.released, intake: sim.intake,
    } : {}),
  });
  postDamage(sim, done);
  floodTimer = done ? 0 : setTimeout(tick, 66);
}
// ---------- live damage (damage.js): the state per hex, a few times a second ----------
// { op: 'floodDepth', depth, base?, scenario, done }: water standing on the land per hex (m; the
// canals' share and the rivers themselves left out), and the same without canals when they are on.
// { op: 'fireState', state, done }: 0 unburnt, 1..7 burning, 255 burnt out, per hex.
const DAMAGE_EVERY = 4;      // ticks between two posts (~0.25 s of flood, 0.4 s of fire)
let damageTick = 0, fireDamageTick = 0;
// While a flood is on, only its own land counts (the hexes JRC's flood reaches, as FloodSim.measure
// does): the thin fringe that seeps past them and drains away is the fluid's, not the flood's.
function landDepth(s) {
  const { n, source } = s.h, d = s.d, cap = s.cap, out = new Float32Array(n);
  const target = s.scenario >= 0 ? s.h.depth[s.scenario] : null;
  for (let i = 0; i < n; i++) {
    if (source[i] || (target && !(target[i] > 0))) continue;
    const v = cap ? d[i] - cap[i] : d[i];
    out[i] = v > 0 ? v : 0;
  }
  return out;
}
function postDamage(sim, done) {
  if (!done && damageTick++ % DAMAGE_EVERY) return;
  const depth = landDepth(sim), base = baseSim ? landDepth(baseSim) : null;
  postMessage({ op: 'floodDepth', depth, base, scenario: sim.scenario, done }, base ? [depth.buffer, base.buffer] : [depth.buffer]);
}
function postFire(sim, done, off = false) {
  if (!done && fireDamageTick++ % DAMAGE_EVERY) return;
  const state = off ? null : sim.state.slice();
  postMessage({ op: 'fireState', state, done }, state ? [state.buffer] : []);
}
/** The gates on the map, open and shut, sent again only when one changes. */
function sendGates(sim) {
  const key = sim.gates.length ? `${sim.gates.length}:${sim.gateOpen.join('')}` : '';
  if (key === gateKey) return;
  gateKey = key;
  const g = sim.gateMeshes((x, z) => { const y = T?.sample(x, z); return Number.isFinite(y) ? y : 0; });
  for (const [id, mat, mesh] of [['gates:open', 'gateOpen', g.open], ['gates:shut', 'gateShut', g.shut]]) {
    const x = mesh.idx.length ? mesh : EMPTY();
    send(id, { mat, pos: x.pos, nrm: x.nrm, idx: x.idx }, { op: 'part', id });
  }
}
/** Restart the ticks if the fluid had stopped but has something to do again. */
function wake(sim) { if (!floodTimer && !finished(sim)) tick(); }

// ---------- wildfire spread (fire-sim.js): { op: 'fire', url, on } ----------
let fireSim = null, fireTimer = 0;
const EMPTY = () => ({ pos: new Float32Array(9), nrm: new Float32Array([0, 1, 0, 0, 1, 0, 0, 1, 0]), idx: new Uint32Array([0, 1, 2]) });
function sendFire(m) {
  for (const [id, mat, mesh] of [['fire:burning', 'fireBurning', m.burning], ['fire:burnt', 'fireBurnt', m.burnt]]) {
    const x = mesh.idx.length ? mesh : EMPTY();
    send(id, { mat, pos: x.pos, nrm: x.nrm, idx: x.idx }, { op: 'part', id });   // whole: no flicker
  }
}
async function fire(d) {
  fireSim ||= hexes(d.url).then(async h => {
    const sim = new FireSim(h, surveyed);
    // the sprinklers' wet hexes (scripts/26_sprinklers.py), when the city has them
    if (d.sprinklers) sim.setWet(await fetch(d.sprinklers).then(r => (r.ok ? r.json() : null)).then(j => j?.wet_h3).catch(() => null));
    return sim;
  });
  const sim = await fireSim;
  const redesign = !!d.design !== !!sim.design;
  sim.setDesign(d.design);
  sim.setOn(d.on, d.on && redesign);   // the city changed under a burning fire: light it afresh
  if (!d.on) { clearTimeout(fireTimer); fireTimer = 0; sendFire({ burning: EMPTY(), burnt: EMPTY() }); postMessage({ op: 'fire', burning: 0, burnt: 0, homes: 0, done: true }); postFire(sim, true, true); return; }
  if (!fireTimer) fireTick();
}
async function fireTick() {
  const sim = await fireSim;
  sim.step();
  sendFire(sim.meshes());
  const done = sim.burning === 0;
  postMessage({ op: 'fire', burning: sim.burning, burnt: sim.burnt, homes: sim.homesReached, held: sim.design ? sim.held : 0, wet: sim.design ? sim.wetHexes : 0, done });
  postFire(sim, done);
  fireTimer = done || !sim.on ? 0 : setTimeout(fireTick, 100);
}

// ---------- streets into canals (canals.js) ----------
let streetsP = null, canalSeq = 0;
const streets = url => (streetsP ||= inited.then(() => fetchBin(url, gz)).then(parseStreets));
async function canalStats(d) {
  try {
    const sel = selectStreets(await streets(d.url), d.minWidth);
    postMessage({ op: 'canalStats', minWidth: d.minWidth, ways: sel.ways.length, km: sel.km, kmBySource: sel.kmBySource });
  } catch (e) { postMessage({ op: 'canalStats', minWidth: d.minWidth, error: String(e) }); }
}
async function canals(d) {
  const seq = ++canalSeq;
  let S, hex;
  try {
    [S] = await Promise.all([streets(d.url), allTiles]);
    hex = await hexes(d.hexUrl);
  } catch (e) { postMessage({ op: 'canals', tiles: [], error: String(e) }); return; }
  if (seq !== canalSeq) return;   // a newer request came in while this one waited
  if (!T) { postMessage({ op: 'canals', tiles: [], error: 'no terrain' }); return; }
  const sel = d.on ? selectStreets(S, d.minWidth) : { ways: [], km: 0, kmBySource: [0, 0, 0] };
  const c = carve(T, S, sel.ways, d.depth);
  canalHex = sel.ways.length ? { ...hexCanals(hex, hexLocator(hex), T, S, sel.ways), depth: d.depth } : null;
  // the layer: the canals as drawn ground
  const m = sel.ways.length ? canalRibbons(S, sel.ways, T) : EMPTY();
  send('poly:canals', { mat: 'canal', parts: m.idx.length ? splitIndexed(m.pos, m.nrm, m.idx) : [EMPTY()] }, { op: 'part', id: 'poly:canals' });
  // the flood finds them: both fluids start again, the one with canals and the one without
  if (d.gates || d.residual !== undefined) drainage = { gates: d.gates || drainage.gates, residual: d.residual ?? drainage.residual };
  const fresh = !floodSim;
  const sim = await fluid(d.hexUrl);
  if (!fresh) {
    sim.configure({ canals: canalHex, ...drainage });
    if (canalHex) { baseSim ||= new FloodSim(hex, surveyed); baseSim.configure({ canals: null, ...drainage }); baseSim.reset(); baseSim.setScenario(sim.scenario); }
    else baseSim = null;
  }
  sendGates(sim);
  wake(sim);
  const V = canalHex ? canalHex.V.reduce((a, v) => a + v, 0) : 0;
  postMessage({
    op: 'canals', tiles: c.tiles,
    stats: { on: !!d.on, minWidth: d.minWidth, depth: d.depth, ways: sel.ways.length, km: sel.km, kmBySource: sel.kmBySource,
      volume: c.volume, area: c.area, volumeInHexes: V, gates: sim.gates.length },
  });
}
// { op: 'drainage', gates?, residual? }: the gates and the residual water rule change on the running fluids
async function setDrainage(d) {
  drainage = { gates: d.gates || drainage.gates, residual: d.residual ?? drainage.residual };
  if (!floodSim) return;
  const sim = await floodSim;
  sim.configure(drainage);
  baseSim?.configure(drainage);
  sendGates(sim);
  wake(sim);
}
