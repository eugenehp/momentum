// Flood water as a fluid, on PangeAI's H3 hexes: a shallow-water "virtual pipes" solver (O'Brien &
// Hodgins 1995; Mei, Decaudin & Hu 2007) where every hex exchanges water with its six neighbours
// across their shared edges (hex.bin, see hex-grid.js and crates/pipeline/src/hazards.rs hex_grid).
// Water rises out of the permanent rivers and lakes, flows over the terrain the twin draws, and
// advances into a hex only where JRC's flood of the chosen return period reaches, settling at JRC's
// depth there; anywhere else it drains away. So the motion is the fluid's and the extent and depths
// are the scored data's.
//
// Streets turned into canals (canals.js) are carved into the terrain; setCanals hands the fluid what
// they hold, measured from the carved cells. A hex with canals stores water below its ground first:
// its water surface is in the canal (bed = ground - canal depth) until the canals are full, and only
// the water above that stands on the land. Where a canal crosses from one hex into the next, water
// flows along it even while it is below the ground. JRC's flood brings each reached hex the same
// water as before (pulled toward JRC's depth, as volume), so the canals lower the standing water by
// what they hold and carry it on downhill. Without canals the fluid runs exactly as before.
//
// Flood gates sit wherever a hex with canals borders a river or lake hex: the canal's outlet
// (at least GATE_W wide). 'auto' is a flap gate: water leaves the canals into the river whenever
// the canal stands higher, and the river never comes in. 'closed' shuts them both ways, 'open'
// lets water through both ways. The gates only govern the canals; a river over its banks still
// flows over the land.
//
// Residual water (configure residual): when the flood goes off, the rivers fall back to their beds
// over RAMP seconds and take whatever reaches them; the water on the land runs back over the ground
// and, where there are canals, into them and through the gates. Water that has no way down stays:
// soaking away takes days, longer than the simulation runs. Without it, the receding flood simply
// fades out (DRAIN), as it always has.
//
// Runs in the ground worker (terrain-worker.js), which holds the terrain. `ground` is the terrain as
// surveyed (without the carved canals: their volume comes in through setCanals instead). (The square-grid version
// with smooth shorelines it replaces is kept outside the repo, /tmp/flood-sim.squares-smooth-shore.js.)

import { hexMesh, sampleGround } from './hex-grid.js';

const G = 9.81;
const WET = 0.03;          // m: wetter than this counts as wet (spread, the wet count)
const SHOW = 0.05, HIDE = 0.01;   // m: a hex is drawn from SHOW and stays drawn until HIDE (no blinking at the edge)
const SOURCE_RISE = 2.0;   // m above the ground a river or lake hex rises to while a flood is on
const RAMP = 60;           // s of simulated time for the sources to rise
const PULL = 0.05;         // 1/s: how fast a reached hex fills toward JRC's depth
const REACH = 0.3;         // m: a neighbour this deep lets the water into a hex
const DRAIN = 0.35;        // 1/s: how fast water leaves hexes the flood does not reach
const ABOVE_GROUND = 0.3;  // m: drawn water stays at least this far above the ground
// A hex's canal level rises by (water volume) / (canal plan area). A sliver of canal in a hex would
// make that so steep the explicit steps go unstable: its plan area counts as at least this share of
// the hex, its depth correspondingly less (the same volume, a shallower, wider channel).
const MIN_CANAL_SHARE = 0.05;
const GATE_W = 4;          // m: the narrowest outlet a gate gives a canal into the river
const SETTLE_RATE = 2e-5;  // m/s: residual water has settled when no hex changes faster than this
const RECESSION_MAX = 1200; // s of simulated time after which the receding flood counts as settled
// While a flood is on, pulling toward JRC's depths and draining keep the pipes calm; with residual
// water nothing else does, and the water would slosh between hexes for ever. So then the flux in
// every pipe loses this much of itself a second (friction).
const FRICTION = 0.3;      // 1/s

export class FloodSim {
  constructor(hex, ground) {
    this.h = hex;
    const { n, x, z, nb, corners } = hex;
    this.ground = sampleGround(hex, ground);
    this.b = this.ground.centre;
    this.d = new Float32Array(n);                 // water depth
    this.f = new Float32Array(n * 6);             // outflow to each neighbour, m³/s
    // per edge: shared edge length over centre distance (the pipe's conductance)
    this.k = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) for (let m = 0; m < 6; m++) {
      const j = nb[i * 6 + m];
      if (j < 0) continue;
      const dist = Math.hypot(x[j] - x[i], z[j] - z[i]);
      const e = Math.hypot(corners[i * 12 + 2] - corners[i * 12], corners[i * 12 + 3] - corners[i * 12 + 1]);
      this.k[i * 6 + m] = e / dist;
    }
    // for each edge, the neighbour's slot that points back (so inflow is a lookup, not a search)
    this.back = new Int8Array(n * 6).fill(-1);
    for (let i = 0; i < n; i++) for (let m = 0; m < 6; m++) {
      const j = nb[i * 6 + m];
      if (j >= 0) for (let q = 0; q < 6; q++) if (nb[j * 6 + q] === i) { this.back[i * 6 + m] = q; break; }
    }
    this.edgeLen = new Float32Array(n * 6);      // shared edge length, m (caps a canal crossing)
    this.dist = new Float32Array(n * 6);         // centre distance, m
    for (let i = 0; i < n; i++) for (let m = 0; m < 6; m++) {
      const j = nb[i * 6 + m];
      if (j < 0) continue;
      this.dist[i * 6 + m] = Math.hypot(x[j] - x[i], z[j] - z[i]);
      this.edgeLen[i * 6 + m] = this.k[i * 6 + m] * this.dist[i * 6 + m];
    }
    this.cap = null;                              // canal storage per hex, m of water over the hex; null: the plain fluid
    this.hasCanals = false;
    this.gateMode = 'auto';                       // 'auto' | 'closed' | 'open'
    this.gates = [];                              // { i, j, e, x, z }: canal hex i, river hex j, edge slot e (i*6+m)
    this.residual = false;
    this.riverLift = 0;                           // m the rivers stand above their beds (the flood raises them)
    this.shown = new Uint8Array(n);               // drawn last tick (hysteresis between SHOW and HIDE)
    this.scenario = -1;                           // 0, 1, 2: 1-in-10, 100, 500; -1 off (water drains)
    this.t = 0;
    this.wet = 0;
  }
  setScenario(k) { if (k !== this.scenario) { this.scenario = k; this.t = 0; this.settled = false; } }

  /** Empty every hex and start the clock again (the scenario stays). */
  reset() {
    this.d.fill(0); this.f.fill(0); this.shown.fill(0);
    this.t = 0; this.wet = 0; this.land = 0; this.canalWater = 0;
    this.released = 0; this.intake = 0; this.settled = false; this.riverLift = 0;
  }

  /**
   * The canals carved into the terrain (canals.js hexCanals): V[i] m³ held in hex i, W[i*6+m] m of
   * canal crossing its edge m. null, or no volume anywhere: no canals. The water starts again.
   */
  setCanals(c) { this.configure({ canals: c }); }

  /**
   * canals: as setCanals (the water starts again); gates: 'auto' | 'closed' | 'open'; residual:
   * whether a receding flood leaves the water that cannot run off. Gates and residual water change
   * the running fluid without restarting it.
   */
  configure({ canals, gates, residual }) {
    if (canals !== undefined) { this.reset(); this.buildCanals(canals); }
    if (gates) this.gateMode = gates;
    if (residual !== undefined) { this.residual = !!residual; this.settled = false; }
    if (this.hasCanals || this.residual) {
      if (!this.cap) this.buildCanals(null, true);
    } else this.cap = null;   // the plain fluid, exactly as before
  }

  buildCanals(c, keep = false) {
    const { n, nb, area, source, x, z } = this.h;
    this.hasCanals = !!c && c.V.some(v => v > 0);
    if (!keep) this.gates = [];
    this.cap = new Float32Array(n);      // m of water over the hex the canals hold
    this.cBed = new Float32Array(n);     // m below the hex's ground of the (effective) canal bed
    this.cArea = new Float32Array(n);    // m², effective canal plan area
    this.kc = new Float32Array(n * 6);   // conductance along a canal across an edge
    this.gateDir = new Uint8Array(n * 6);  // 1: edge from canal to river, 2: from river to canal
    this.gateK = new Float32Array(n * 6);
    this.canalCap = 0;
    if (!this.hasCanals) return;
    for (let i = 0; i < n; i++) {
      const V = c.V[i];
      if (!(V > 0)) continue;
      this.canalCap += V;
      this.cap[i] = V / area[i];
      this.cArea[i] = Math.max(V / c.depth, MIN_CANAL_SHARE * area[i]);
      this.cBed[i] = V / this.cArea[i];
    }
    for (let e = 0; e < n * 6; e++) if (c.W[e] > 0 && this.dist[e] > 0) this.kc[e] = Math.min(c.W[e], this.edgeLen[e]) / this.dist[e];
    // a gate on every edge from a hex with canals (not itself river) to a river or lake hex
    for (let i = 0; i < n; i++) {
      if (!(this.cap[i] > 0) || source[i]) continue;
      for (let m = 0; m < 6; m++) {
        const e = i * 6 + m, j = nb[e];
        if (j < 0 || !source[j] || this.back[e] < 0) continue;
        const r = j * 6 + this.back[e];
        const kg = Math.max(this.kc[e], Math.min(GATE_W, this.edgeLen[e]) / this.dist[e]);
        this.gateDir[e] = 1; this.gateDir[r] = 2;
        this.gateK[e] = this.gateK[r] = kg;
        this.gates.push({ i, j, e, x: (x[i] + x[j]) / 2, z: (z[i] + z[j]) / 2 });
      }
    }
    this.gateOpen = new Uint8Array(this.gates.length);
  }

  /** Conductance along the canal over edge e, the gates as set. */
  canalK(e) {
    const g = this.gateDir[e];
    if (!g) return this.kc[e];
    if (this.gateMode === 'open') return this.gateK[e];
    return g === 1 && this.gateMode === 'auto' ? this.gateK[e] : 0;   // auto: out to the river only
  }

  /** Water standing on the land of hex i (above what its canals hold), m. */
  standing(i) { return this.cap ? Math.max(0, this.d[i] - this.cap[i]) : this.d[i]; }

  /** Advance by dt seconds of simulated time (sub-stepped for stability). */
  step(dt) {
    if (this.cap) { this.stepCanals(dt); return; }
    const { n, nb, area, source } = this.h, { b, d, f, k, back } = this;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    const sub = Math.max(1, Math.ceil(dt / 0.5)), s = dt / sub;
    for (let it = 0; it < sub; it++) {
      this.t += s;
      if (target) {   // sources: rivers and lakes rise while a flood is on
        const lift = SOURCE_RISE * Math.min(1, this.t / RAMP);
        for (let i = 0; i < n; i++) if (source[i] && d[i] < lift) d[i] = lift;
      }
      // pipes: flux to each neighbour, driven by the difference in water surface
      for (let i = 0; i < n; i++) {
        const si = b[i] + d[i];
        let out = 0;
        for (let m = 0; m < 6; m++) {
          const e = i * 6 + m, j = nb[e];
          f[e] = j < 0 ? 0 : Math.max(0, f[e] + s * G * k[e] * (si - b[j] - d[j]));
          out += f[e];
        }
        if (out * s > d[i] * area[i]) {           // never send more than the hex holds
          const c = out > 0 ? d[i] * area[i] / (out * s) : 0;
          for (let m = 0; m < 6; m++) f[i * 6 + m] *= c;
        }
      }
      let wet = 0;
      for (let i = 0; i < n; i++) {
        let inflow = 0, outflow = 0, reached = d[i] > WET;
        for (let m = 0; m < 6; m++) {
          const e = i * 6 + m, j = nb[e];
          outflow += f[e];
          if (j < 0) continue;
          if (back[e] >= 0) inflow += f[j * 6 + back[e]];
          if (d[j] > REACH) reached = true;
        }
        let v = d[i] + s * (inflow - outflow) / area[i];
        const t = target ? target[i] : 0;
        if (t > 0) {
          if (reached) v += (t - v) * Math.min(1, PULL * s);   // reached: fill toward JRC's depth
          v = Math.min(v, t + 0.1);                            // never above it
        } else if (!(target && source[i])) {
          v *= Math.exp(-DRAIN * s);                           // not this flood's land: it drains
        }
        d[i] = v > 1e-4 ? v : 0;
        if (d[i] > WET) wet++;
      }
      this.wet = wet;
    }
    this.measure();
  }

  /**
   * step() with canals, gates or residual water: water surfaces in the canals, flows along them and
   * through the gates; canal water is kept. With no canals and no residual water it is step().
   */
  stepCanals(dt) {
    const { n, nb, area, source } = this.h, { b, d, f, k, back, cap, cBed, cArea } = this;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    const residual = !target && this.residual;
    const L = this.level ||= new Float32Array(n);
    const kce = this.kce ||= new Float32Array(n * 6);
    for (let e = 0; e < n * 6; e++) kce[e] = this.canalK(e);
    const sub = Math.max(1, Math.ceil(dt / 0.5)), s = dt / sub;
    const keep = residual ? Math.exp(-FRICTION * s) : 1;
    let fastest = 0;
    for (let it = 0; it < sub; it++) {
      this.t += s;
      if (target) {   // sources: rivers and lakes rise while a flood is on (their own water stands on top)
        const lift = this.riverLift = SOURCE_RISE * Math.min(1, this.t / RAMP);
        for (let i = 0; i < n; i++) if (source[i] && d[i] < cap[i] + lift) d[i] = cap[i] + lift;
      } else if (residual) {   // the rivers fall back to their beds over RAMP seconds and carry off what reaches them
        if (this.t <= s) this.fallFrom = this.riverLift;
        const lift = this.riverLift = (this.fallFrom ?? 0) * Math.max(0, 1 - this.t / RAMP);
        for (let i = 0; i < n; i++) if (source[i]) d[i] = cap[i] + lift;
      }
      // the water surface: in the canals until they are full, then on the land
      for (let i = 0; i < n; i++) L[i] = d[i] < cap[i] ? b[i] - cBed[i] + d[i] * area[i] / cArea[i] : b[i] + d[i] - cap[i];
      for (let i = 0; i < n; i++) {
        // over the land only while water stands on it; along a canal whenever one crosses the edge
        const overland = L[i] > b[i];
        let out = 0;
        for (let m = 0; m < 6; m++) {
          const e = i * 6 + m, j = nb[e], ke = (overland ? k[e] : 0) + kce[e];
          f[e] = j < 0 || ke === 0 ? 0 : Math.max(0, f[e] * keep + s * G * ke * (L[i] - L[j]));
          out += f[e];
        }
        if (out * s > d[i] * area[i]) {
          const c = out > 0 ? d[i] * area[i] / (out * s) : 0;
          for (let m = 0; m < 6; m++) f[i * 6 + m] *= c;
        }
      }
      // what passes the gates (the part of the flux along the canal, not over the land)
      for (const g of this.gates) {
        const e = g.e, r = g.j * 6 + back[e];
        const share = (e, i) => { const kk = (L[i] > b[i] ? k[e] : 0) + kce[e]; return kk > 0 ? kce[e] / kk : 0; };
        this.released += f[e] * share(e, g.i) * s;
        if (r >= 0) this.intake += f[r] * share(r, g.j) * s;
      }
      let wet = 0;
      for (let i = 0; i < n; i++) {
        let inflow = 0, outflow = 0, reached = d[i] - cap[i] > WET;
        for (let m = 0; m < 6; m++) {
          const e = i * 6 + m, j = nb[e];
          outflow += f[e];
          if (j < 0) continue;
          if (back[e] >= 0) inflow += f[j * 6 + back[e]];
          if (d[j] - cap[j] > REACH) reached = true;
        }
        let v = d[i] + s * (inflow - outflow) / area[i];
        const t = target ? target[i] : 0;
        if (t > 0) {
          // JRC's water arrives as before (as volume): the canals hold their share of it
          if (reached) v += (t - v) * Math.min(1, PULL * s);
          v = Math.min(v, Math.max(t + 0.1, cap[i]));   // never above it (a canal may still be full)
        } else if (residual) {
          // no flood, residual water: only the flow moves it (the rivers carry it off, above)
        } else if (!target) {
          v *= Math.exp(-DRAIN * s);                    // no flood: everything fades out, canals too
        } else if (!source[i] && v > cap[i]) {
          v = cap[i] + (v - cap[i]) * Math.exp(-DRAIN * s);   // not this flood's land: it drains, the canal keeps its water
        }
        v = v > 1e-4 ? v : 0;
        if (residual && !source[i]) fastest = Math.max(fastest, Math.abs(v - d[i]) / s);
        d[i] = v;
        if (d[i] - cap[i] > WET) wet++;
      }
      this.wet = wet;
    }
    // residual water has settled once the rivers are back and nothing moves any more
    if (residual) this.settled = this.t > RECESSION_MAX || (this.riverLift === 0 && fastest < SETTLE_RATE);
    if (this.gates.length) for (let g = 0; g < this.gates.length; g++) {
      const { i, j } = this.gates[g];
      // open: the mode says so, or (auto) the canal stands above the river and drains into it
      this.gateOpen[g] = this.gateMode === 'open' || (this.gateMode === 'auto' && L[i] > L[j]) ? 1 : 0;
    }
    this.measure();
  }

  /** The gates as two meshes, open and shut: squares `size` m across at `y(x, z)`. */
  gateMeshes(y, size = 24) {
    const sq = open => {
      const pos = [], idx = [];
      this.gates.forEach((g, n) => {
        if (!!this.gateOpen?.[n] !== open) return;
        const h = y(g.x, g.z), r = size / 2, b = pos.length / 3;
        pos.push(g.x - r, h, g.z - r, g.x + r, h, g.z - r, g.x + r, h, g.z + r, g.x - r, h, g.z + r);
        idx.push(b, b + 2, b + 1, b, b + 3, b + 2);
      });
      const P = new Float32Array(pos), N = new Float32Array(P.length);
      for (let i = 1; i < N.length; i += 3) N[i] = 1;
      return { pos: P, nrm: N, idx: new Uint32Array(idx) };
    };
    return { open: sq(true), shut: sq(false) };
  }

  /** Flooded land (m², the hexes mesh() may draw that stand wet) and the water in the canals (m³). */
  measure() {
    const { n, area, source } = this.h, d = this.d, cap = this.cap;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    let land = 0, held = 0;
    for (let i = 0; i < n; i++) {
      const sd = cap ? d[i] - cap[i] : d[i];
      if (!source[i] && (!target || target[i] > 0) && sd > WET) land += area[i];
      if (cap) held += Math.min(d[i], cap[i]) * area[i];
    }
    this.land = land;
    this.canalWater = held;
  }

  /**
   * The wet hexes (not the lakes, which draw themselves) at their water surface, but never below the
   * ground at a corner: a flat hex on sloping ground would otherwise be cut by the terrain, and the
   * cut would shimmer as the level changes every tick.
   */
  mesh() {
    const { b, d, shown } = this, src = this.h.source, { corner } = this.ground;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    let drawn = 0;
    for (let i = 0; i < this.h.n; i++) {
      // while a flood is on, only its own hexes are drawn: water spilling onto other land in the
      // pipes drains again, and drawing it would blink; draining (no flood) draws all that is left
      const may = !src[i] && (!target || target[i] > 0);
      const sd = this.standing(i);
      shown[i] = may && (shown[i] ? sd > HIDE : sd > SHOW) ? 1 : 0;
      drawn += shown[i];
    }
    this.drawn = drawn;   // hexes still drawn: they stay until HIDE, below the WET the wet count uses
    return hexMesh(this.h, i => shown[i] === 1, (i, m) => {
      const surface = b[i] + this.standing(i);
      return m < 0 ? surface : Math.max(surface, corner[i * 6 + m] + ABOVE_GROUND);
    });
  }
}
