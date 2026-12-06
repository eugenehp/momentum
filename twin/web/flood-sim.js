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

  /** The wet cells as a mesh: one quad per cell at its water surface, corners shared and averaged. */
  mesh() {
    const { w, h, x0, z0, dx, dz } = this.g, { b, d } = this;
    const cw = w + 1, corner = new Int32Array(cw * (h + 1)).fill(-1);
    const pos = [], idx = [];
    const vert = (ci, cj) => {
      const c = cj * cw + ci;
      if (corner[c] >= 0) return corner[c];
      let sum = 0, m = 0;                          // surface: mean of the wet cells round the corner
      for (const [i, j] of [[ci - 1, cj - 1], [ci, cj - 1], [ci - 1, cj], [ci, cj]]) {
        if (i < 0 || j < 0 || i >= w || j >= h) continue;
        const k = j * w + i;
        if (d[k] > WET) { sum += b[k] + d[k]; m++; }
      }
      corner[c] = pos.length / 3;
      pos.push(x0 + (ci - 0.5) * dx, sum / m, z0 + (cj - 0.5) * dz);
      return corner[c];
    };
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      if (d[j * w + i] <= WET || this.g.source[j * w + i]) continue;   // lakes draw themselves
      const a = vert(i, j), b1 = vert(i + 1, j), c = vert(i + 1, j + 1), e = vert(i, j + 1);
      idx.push(a, e, c, a, c, b1);
    }
    const P = new Float32Array(pos), N = new Float32Array(P.length);
    for (let k = 1; k < N.length; k += 3) N[k] = 1;
    return { pos: P, nrm: N, idx: new Uint32Array(idx) };
  }
}
