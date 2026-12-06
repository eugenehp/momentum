// Flood water as a fluid: a shallow-water "virtual pipes" solver (O'Brien & Hodgins 1995; Mei,
// Decaudin & Hu 2007) on the 50 m flood grid the pipeline writes (flood.bin, see
// crates/pipeline/src/hazards.rs flood_grid). Water rises out of the permanent rivers and lakes,
// flows over the terrain the twin draws, and advances into a cell only where JRC's flood of the
// chosen return period reaches, settling at JRC's depth there; anywhere else it drains away. So the
// motion is the fluid's and the extent and depths are the scored data's.
//
// Runs in the ground worker (terrain-worker.js), which holds the terrain: `ground(x, z)` is the
// height the twin draws there.

const G = 9.81;
const WET = 0.03;          // m: shallower water is not drawn
const SOURCE_RISE = 2.0;   // m above the ground a river or lake cell rises to while a flood is on
const RAMP = 60;           // s of simulated time for the sources to rise
const PULL = 0.05;         // 1/s: how fast a reached cell fills toward JRC's depth
const REACH = 0.3;         // m: a neighbour this deep lets the water into a cell
const DRAIN = 0.35;        // 1/s: how fast water leaves cells the flood does not reach
const LAKE_CUT = 0.8;      // how far the drawn flood reaches from a cell into a neighbouring lake cell

export function parseFloodGrid(buf) {
  const dv = new DataView(buf);
  if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'FLD1') throw new Error('flood.bin: bad magic');
  const w = dv.getUint32(4, true), h = dv.getUint32(8, true), n = w * h;
  const f = k => dv.getFloat32(12 + 4 * k, true);
  const at = 28;
  return {
    w, h, x0: f(0), z0: f(1), dx: f(2), dz: f(3),
    depth: [0, 1, 2].map(k => new Float32Array(buf.slice(at + k * n * 4, at + (k + 1) * n * 4))),
    source: new Uint8Array(buf, at + 3 * n * 4, n),
  };
}

export class FloodSim {
  constructor(grid, ground) {
    this.g = grid;
    const { w, h, x0, z0, dx, dz } = grid, n = w * h;
    this.b = new Float32Array(n);                 // ground height at cell centres
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const y = ground(x0 + i * dx, z0 + j * dz);
      this.b[j * w + i] = Number.isFinite(y) ? y : 0;
    }
    this.d = new Float32Array(n);                 // water depth
    this.fl = new Float32Array(n); this.fr = new Float32Array(n);   // outflow per face, m³/s
    this.ft = new Float32Array(n); this.fb = new Float32Array(n);
    this.scenario = -1;                           // 0, 1, 2: 1-in-10, 100, 500; -1 off (water drains)
    this.t = 0;
    this.wet = 0;
  }
  setScenario(k) { if (k !== this.scenario) { this.scenario = k; this.t = 0; } }

  /** Advance by dt seconds of simulated time (sub-stepped for stability). */
  step(dt) {
    const { w, h, dx, dz, source } = this.g, n = w * h;
    const { b, d, fl, fr, ft, fb } = this;
    const target = this.scenario >= 0 ? this.g.depth[this.scenario] : null;
    const area = dx * dz, sub = Math.max(1, Math.ceil(dt / 0.5)), s = dt / sub;
    for (let it = 0; it < sub; it++) {
      this.t += s;
      // sources: rivers and lakes rise while a flood is on
      if (target) {
        const lift = SOURCE_RISE * Math.min(1, this.t / RAMP);
        for (let k = 0; k < n; k++) if (source[k] && d[k] < lift) d[k] = lift;
      }
      // pipes: flux from each cell to its four neighbours, driven by the difference in surface
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        const k = j * w + i, sk = b[k] + d[k];
        fl[k] = i > 0 ? Math.max(0, fl[k] + s * G * dz * (sk - b[k - 1] - d[k - 1]) / dx) : 0;
        fr[k] = i < w - 1 ? Math.max(0, fr[k] + s * G * dz * (sk - b[k + 1] - d[k + 1]) / dx) : 0;
        ft[k] = j > 0 ? Math.max(0, ft[k] + s * G * dx * (sk - b[k - w] - d[k - w]) / dz) : 0;
        fb[k] = j < h - 1 ? Math.max(0, fb[k] + s * G * dx * (sk - b[k + w] - d[k + w]) / dz) : 0;
        const out = (fl[k] + fr[k] + ft[k] + fb[k]) * s;
        if (out > d[k] * area) {                  // never send more than the cell holds
          const c = out > 0 ? d[k] * area / out : 0;
          fl[k] *= c; fr[k] *= c; ft[k] *= c; fb[k] *= c;
        }
      }
      let wet = 0;
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        const k = j * w + i;
        const inflow = (i > 0 ? fr[k - 1] : 0) + (i < w - 1 ? fl[k + 1] : 0) + (j > 0 ? fb[k - w] : 0) + (j < h - 1 ? ft[k + w] : 0);
        let v = d[k] + s * (inflow - fl[k] - fr[k] - ft[k] - fb[k]) / area;
        const t = target ? target[k] : 0;
        if (t > 0) {
          // reached from a wet neighbour: fill toward JRC's depth; never above it
          const reached = v > WET || (i > 0 && d[k - 1] > REACH) || (i < w - 1 && d[k + 1] > REACH) || (j > 0 && d[k - w] > REACH) || (j < h - 1 && d[k + w] > REACH);
          if (reached) v += (t - v) * Math.min(1, PULL * s);
          v = Math.min(v, t + 0.1);
        } else if (!(target && source[k])) {
          v *= Math.exp(-DRAIN * s);              // not this flood's land: the water leaves
        }
        d[k] = v > 1e-4 ? v : 0;
        if (d[k] > WET) wet++;
      }
      this.wet = wet;
    }
  }

  /**
   * The water as a mesh: marching squares over the cell centres, cut where the depth crosses WET.
   * The shore runs between a wet and a dry centre at the interpolated crossing, so it is smooth,
   * and it slides as the depths change instead of jumping a cell at a time. Rivers and lakes draw
   * themselves: the flood stops LAKE_CUT of the way into a source cell, along the same contour.
   */
  mesh() {
    const { w, h, x0, z0, dx, dz, source } = this.g, { b, d } = this;
    const pos = [], idx = [];
    const at = new Int32Array(w * h).fill(-1);       // vertex at a wet centre
    const cut = new Map();                           // vertex on a centre-to-centre edge: key k1 * 2 + (0 right, 1 down)
    const centre = k => {
      if (at[k] < 0) { at[k] = pos.length / 3; pos.push(x0 + (k % w) * dx, b[k] + d[k], z0 + Math.floor(k / w) * dz); }
      return at[k];
    };
    const edge = (k1, k2) => {
      const key = Math.min(k1, k2) * 2 + (Math.abs(k2 - k1) === 1 ? 0 : 1);
      let v = cut.get(key);
      if (v === undefined) {
        const t = source[k2] ? LAKE_CUT : (d[k1] - WET) / (d[k1] - d[k2]);   // k1 wet, k2 dry or lake
        const s1 = b[k1] + d[k1], s2 = b[k2] + d[k2];
        v = pos.length / 3; cut.set(key, v);
        pos.push(x0 + ((k1 % w) + ((k2 % w) - (k1 % w)) * t) * dx, s1 + (s2 - s1) * t,
          z0 + (Math.floor(k1 / w) + (Math.floor(k2 / w) - Math.floor(k1 / w)) * t) * dz);
      }
      return v;
    };
    const ring = [0, 0, 0, 0], poly = [];
    for (let j = 0; j < h - 1; j++) for (let i = 0; i < w - 1; i++) {
      const k = j * w + i;
      ring[0] = k; ring[1] = k + 1; ring[2] = k + 1 + w; ring[3] = k + w;   // round the square
      let wet = 0;
      for (const r of ring) wet += d[r] > WET && !source[r];
      if (!wet) continue;                            // dry, or all lake
      poly.length = 0;
      for (let c = 0; c < 4; c++) {
        const p = ring[c], q = ring[(c + 1) & 3], pw = d[p] > WET && !source[p], qw = d[q] > WET && !source[q];
        if (pw) poly.push(centre(p));
        if (pw !== qw) poly.push(pw ? edge(p, q) : edge(q, p));
      }
      for (let c = 1; c + 1 < poly.length; c++) idx.push(poly[0], poly[c + 1], poly[c]);
    }
    const P = new Float32Array(pos), N = new Float32Array(P.length);
    for (let k = 1; k < N.length; k += 3) N[k] = 1;
    return { pos: P, nrm: N, idx: new Uint32Array(idx) };
  }
}
