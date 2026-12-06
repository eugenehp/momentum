// Wildfire as it spreads: a cellular-automaton fire on the 50 m grid the pipeline writes (fire.bin,
// see crates/pipeline/src/hazards.rs fire_grid), the kind fire models such as Alexandridis et al.
// (2008) use. Fires start deep in the forests; each burning cell lights its eight neighbours with a
// chance that grows with their fuel (the WUI map's own vegetation classes), with the wind behind it
// and uphill; a cell burns for a few ticks, then is burnt out. Homes are reached where the scored
// wildfire zone holds, so the picture agrees with the numbers.
//
// The toolkit has wind speed but not direction: the wind here is Potsdam's prevailing
// west-southwesterly, an assumption the panel states. Seeded, so every run burns the same way.
// Runs in the ground worker (terrain-worker.js) beside the flood fluid.

const BURN_TICKS = 7;        // ticks a cell burns before it is burnt out
const SPREAD = 0.2;          // chance per tick of lighting a neighbour of full fuel, no wind, flat
const IGNITIONS = 6;         // fires started at once, in the deepest forest
const WIND_FROM_DEG = 247.5; // west-southwest (compass, where the wind comes from)
const WIND = 0.9;            // how much the wind favours spread downwind (0 = none)
const LIFT_BURNING = 3.0, LIFT_BURNT = 0.8;   // m above the ground

export function parseFireGrid(buf) {
  const dv = new DataView(buf);
  if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'FIR1') throw new Error('fire.bin: bad magic');
  const w = dv.getUint32(4, true), h = dv.getUint32(8, true), n = w * h;
  const f = k => dv.getFloat32(12 + 4 * k, true);
  return {
    w, h, x0: f(0), z0: f(1), dx: f(2), dz: f(3),
    fuel: new Float32Array(buf.slice(28, 28 + n * 4)),
    zone: new Uint8Array(buf, 28 + n * 4, n),
  };
}

function mulberry32(a) {
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

export class FireSim {
  constructor(grid, ground) {
    this.g = grid;
    const { w, h, x0, z0, dx, dz } = grid, n = w * h;
    this.b = new Float32Array(n);
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const y = ground(x0 + i * dx, z0 + j * dz);
      this.b[j * w + i] = Number.isFinite(y) ? y : 0;
    }
    this.state = new Uint8Array(n);   // 0 unburnt, 1..BURN_TICKS burning, 255 burnt out
    this.on = false;
    this.burning = 0; this.burnt = 0; this.homesReached = 0;
    // downwind unit vector in grid terms: i east, j south
    const to = (WIND_FROM_DEG + 180) * Math.PI / 180;
    this.wind = [Math.sin(to), -Math.cos(to)];
  }

  /** Start (fires lit afresh, same places every time) or stop (everything clears). */
  setOn(on) {
    if (on === this.on) return;
    this.on = on;
    this.state.fill(0);
    this.burning = this.burnt = this.homesReached = 0;
    if (!on) return;
    const { w, h, fuel } = this.g, rnd = mulberry32(2026);
    // ignitions: random cells of full fuel whose whole neighbourhood is forest too
    const deep = [];
    for (let j = 2; j < h - 2; j++) for (let i = 2; i < w - 2; i++) {
      let ok = true;
      for (let dj = -2; dj <= 2 && ok; dj++) for (let di = -2; di <= 2 && ok; di++) ok = fuel[(j + dj) * w + i + di] >= 0.85;
      if (ok) deep.push(j * w + i);
    }
    for (let k = 0; k < IGNITIONS && deep.length; k++) this.state[deep.splice(Math.floor(rnd() * deep.length), 1)[0]] = 1;
    this.rnd = rnd;
  }

  step() {
    if (!this.on) return;
    const { w, h, fuel, zone, dx, dz } = this.g, { state, b, rnd } = this, n = w * h;
    const lit = [];
    let burning = 0;
    for (let k = 0; k < n; k++) {
      const s = state[k];
      if (s === 0 || s === 255) continue;
      const i = k % w, j = (k - i) / w;
      for (let dj = -1; dj <= 1; dj++) for (let di = -1; di <= 1; di++) {
        if (!di && !dj) continue;
        const ii = i + di, jj = j + dj;
        if (ii < 0 || jj < 0 || ii >= w || jj >= h) continue;
        const q = jj * w + ii;
        if (state[q] !== 0 || fuel[q] < 0.05) continue;
        const ex = di * dx, ez = dj * dz, dist = Math.hypot(ex, ez);
        const along = (ex * this.wind[0] + ez * this.wind[1]) / dist;
        const slope = Math.min(3, Math.max(0.4, Math.exp(3.5 * (b[q] - b[k]) / dist)));
        const p = SPREAD * Math.pow(fuel[q], 1.2) * (1 + WIND * along) * slope * (di && dj ? 0.7 : 1);
        if (rnd() < p) lit.push(q);
      }
      state[k] = s >= BURN_TICKS ? 255 : s + 1;
      if (state[k] !== 255) burning++; else this.burnt++;
    }
    for (const q of lit) if (state[q] === 0) { state[q] = 1; burning++; if (zone[q]) this.homesReached++; }
    this.burning = burning;
  }

  /** Burning and burnt cells as two meshes, quads draped over the ground (corners averaged). */
  meshes() {
    const { w, h, x0, z0, dx, dz } = this.g, { b, state } = this;
    const groundAt = (ci, cj) => {
      let s = 0, m = 0;
      for (const [i, j] of [[ci - 1, cj - 1], [ci, cj - 1], [ci - 1, cj], [ci, cj]]) {
        if (i < 0 || j < 0 || i >= w || j >= h) continue;
        s += b[j * w + i]; m++;
      }
      return s / m;
    };
    const build = (want, lift) => {
      const cw = w + 1, corner = new Map(), pos = [], idx = [];
      const vert = (ci, cj) => {
        const c = cj * cw + ci;
        let v = corner.get(c);
        if (v === undefined) { v = pos.length / 3; corner.set(c, v); pos.push(x0 + (ci - 0.5) * dx, groundAt(ci, cj) + lift, z0 + (cj - 0.5) * dz); }
        return v;
      };
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        if (!want(state[j * w + i])) continue;
        const a = vert(i, j), b1 = vert(i + 1, j), c = vert(i + 1, j + 1), e = vert(i, j + 1);
        idx.push(a, e, c, a, c, b1);
      }
      const P = new Float32Array(pos), N = new Float32Array(P.length);
      for (let k = 1; k < N.length; k += 3) N[k] = 1;
      return { pos: P, nrm: N, idx: new Uint32Array(idx) };
    };
    return {
      burning: build(s => s > 0 && s < 255, LIFT_BURNING),
      burnt: build(s => s === 255, LIFT_BURNT),
    };
  }
}
