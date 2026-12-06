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
const CANAL_SHOW = 0.05;    // m of water in a hex's canals from which it is drawn
// Pumping (channel mode): the channels are kept filled from the rivers to `pump` m of water (set by
// the worker: navigable water for the boats, nearly full in a wildfire), at this rate (1/s of simulated time)
const PUMP_RATE = 0.05;
// The pumps fill the channels, then the fluid may settle: water a pumped channel loses downhill (a
// street on an embankment) would otherwise keep it filling, and the fluid stepping, for ever
const PUMP_MAX = 300;      // s of simulated time the filling may take at most
const PUMP_SETTLE = 5e-3;  // m/s: with the pumps on, the fluid has settled when no land water changes faster than this
// A hex's canal level rises by (water volume) / (canal plan area). A sliver of canal in a hex would
// make that so steep the explicit steps go unstable: its plan area counts as at least this share of
// the hex, its depth correspondingly less (the same volume, a shallower, wider channel).
const MIN_CANAL_SHARE = 0.05;
const GATE_W = 4;          // m: the narrowest outlet a gate gives a canal into the river
// A gate is a flood barrier on the bank, across the hex edge from the canal's hex to the river's: shut,
// it stops all water across that edge, along the canal and over the land, until the river stands
// higher than its crest (BARRIER_H above the canal hex's ground) and spills over it.
const BARRIER_H = 1.2;
const SETTLE_RATE = 2e-5;  // m/s: residual water has settled when no hex changes faster than this
const RECESSION_MAX = 3000; // s of simulated time after which the receding flood counts as settled
// While a flood is on, pulling toward JRC's depths and draining keep the pipes calm; with residual
// water nothing else does, and the water would slosh between hexes for ever. So then the flux in
// every pipe loses this much of itself a second (friction).
const FRICTION = 0.02;     // 1/s: sloshing dies down within a minute or so, the flow is hardly slowed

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
    this.barrierH = BARRIER_H;                    // m: the barriers' crest over the land behind them
    this.bankBarriers = false;                    // barriers along every bank, not only at the canals' gates
    this.pump = 0;                                // m of water the channels are kept filled to from the rivers (0: none)
    this.pumpBusy = false;                        // still filling them
    this.riverLift = 0;                           // m the rivers stand above their beds (the flood raises them)
    this.shown = new Uint8Array(n);               // drawn last tick (hysteresis between SHOW and HIDE)
    this.scenario = -1;                           // 0, 1, 2: 1-in-10, 100, 500; -1 off (water drains)
    this.t = 0;
    this.wet = 0;
  }
  setScenario(k) { if (k !== this.scenario) { this.scenario = k; this.t = 0; this.settled = false; if (k >= 0) this.hadFlood = true; } }

  /** Empty every hex and start the clock again (the scenario stays). */
  reset() {
    this.d.fill(0); this.f.fill(0); this.shown.fill(0);
    this.t = 0; this.wet = 0; this.land = 0; this.canalWater = 0;
    this.released = 0; this.intake = 0; this.settled = false; this.riverLift = 0;
    this.hadFlood = this.scenario >= 0;   // a flood since the start: what it leaves on the land stays (residual water)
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
  configure({ canals, gates, residual, barriers, barrierH }) {
    if (canals !== undefined) { this.reset(); this.buildCanals(canals); }
    if (gates) this.gateMode = gates;
    if (residual !== undefined) { this.residual = !!residual; this.settled = false; }
    // barriers along every bank (not only the canals' gates), and their crest over the land behind
    if (barriers !== undefined && !!barriers !== this.bankBarriers) { this.bankBarriers = !!barriers; this.blocked = null; this.settled = false; }
    if (barrierH !== undefined) { this.barrierH = barrierH; this.settled = false; }
    if (this.hasCanals || this.residual || this.bankBarriers) {
      if (!this.cap) this.buildCanals(null, true);
    } else this.cap = null;   // the plain fluid, exactly as before
  }

  buildCanals(c, keep = false) {
    const { n, nb, area, source, x, z } = this.h;
    this.hasCanals = !!c && c.V.some(v => v > 0);
    if (!keep) this.gates = [];
    this.blocked = null;   // the barriers' edges are set again for these gates (stepCanals)
    this.cap = new Float32Array(n);      // m of water over the hex the canals hold
    this.cBed = new Float32Array(n);     // m below the hex's ground of the (effective) canal bed
    this.cArea = new Float32Array(n);    // m², effective canal plan area
    this.kc = new Float32Array(n * 6);   // conductance along a canal across an edge
    this.gateDir = new Uint8Array(n * 6);  // 1: edge from canal to river, 2: from river to canal
    this.gateK = new Float32Array(n * 6);
    this.canalCap = 0;
    // the carved troughs' own depth per hex (volume / carved plan area): a canal narrower than a
    // terrain cell is carved as a shallower, wider trough, and its water is drawn in that trough
    this.trough = this.hasCanals && c.A ? Float32Array.from(c.V, (v, i) => c.A[i] > 0 ? v / c.A[i] : 0) : null;
    this.cGround = this.hasCanals && c.G ? c.G : null;   // the street level the canals are carved from, per hex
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

  /**
   * Every bank edge: from a land hex to a river or lake hex next to it ({ i, j, e }, as the gates),
   * the canals' gates among them. With `bankBarriers` on, all of them are barriers.
   */
  bankEdges() {
    if (this._bank) return this._bank;
    const { n, nb, source } = this.h, out = [];
    for (let i = 0; i < n; i++) {
      if (source[i]) continue;
      for (let m = 0; m < 6; m++) { const e = i * 6 + m, j = nb[e]; if (j >= 0 && source[j]) out.push({ i, j, e }); }
    }
    return this._bank = out;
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
    const blocked = this.blocked ||= new Uint8Array(n * 6);   // edges a shut barrier closes this substep
    for (let e = 0; e < n * 6; e++) kce[e] = this.canalK(e);
    const sub = Math.max(1, Math.ceil(dt / 0.5)), s = dt / sub;
    const keep = residual ? Math.exp(-FRICTION * s) : 1;
    let fastest = 0, busy = false;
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
      // the barriers: into the city shut unless 'open' (auto is a flap: it only lets water out) or
      // spilled over; out of the city shut only when 'closed'
      for (const g of this.bankBarriers ? this.bankEdges() : this.gates) {
        const r = back[g.e] >= 0 ? g.j * 6 + back[g.e] : -1;
        blocked[g.e] = this.gateMode === 'closed' ? 1 : 0;
        if (r >= 0) blocked[r] = this.gateMode === 'open' || L[g.j] > b[g.i] + this.barrierH ? 0 : 1;
      }
      for (let i = 0; i < n; i++) {
        // over the land only while water stands on it; along a canal whenever one crosses the edge
        const overland = L[i] > b[i];
        let out = 0;
        for (let m = 0; m < 6; m++) {
          const e = i * 6 + m, j = nb[e], ke = blocked[e] ? 0 : (overland ? k[e] : 0) + kce[e];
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
          // reached: by water that can come in (not over a shut barrier)
          if (d[j] - cap[j] > REACH && !(back[e] >= 0 && blocked[j * 6 + back[e]])) reached = true;
        }
        let v = d[i] + s * (inflow - outflow) / area[i];
        const t = target ? target[i] : 0;
        if (t > 0) {
          // JRC's water arrives as before (as volume): the canals hold their share of it. Behind bank
          // barriers it does not: there only the water that spills over them and flows on arrives
          // (its volume kept), so a barrier holds back what it holds back
          if (!this.bankBarriers) {
            if (reached) v += (t - v) * Math.min(1, PULL * s);
            v = Math.min(v, Math.max(t + 0.1, cap[i]));   // never above it (a canal may still be full)
          }
        } else if (residual) {
          // no flood, residual water: only the flow moves it (the rivers carry it off, above)
        } else if (!target) {
          // no flood: everything fades out, canals too (but pumped canals keep their water)
          v = this.pump && cap[i] > 0 ? (v > cap[i] ? cap[i] + (v - cap[i]) * Math.exp(-DRAIN * s) : v) : v * Math.exp(-DRAIN * s);
        } else if (!source[i] && v > cap[i]) {
          v = cap[i] + (v - cap[i]) * Math.exp(-DRAIN * s);   // not this flood's land: it drains, the canal keeps its water
        }
        // channel mode: the canals kept filled from the rivers (after the flood's own rules above)
        const pt = this.pump > 0 && cap[i] > 0 && !source[i] ? Math.min(cap[i], this.pump * cArea[i] / area[i]) : 0;
        // no flood since the start: locks hold each stretch of channel level, so the pumped
        // water runs along the channels but never out over the land (it would pile up in the low streets)
        if (this.pump > 0 && !this.hadFlood && !target && !source[i] && v > cap[i]) v = cap[i];
        if (v < pt) {
          v += (pt - v) * Math.min(1, PUMP_RATE * s);   // pumped in from the rivers
          if (v < 0.95 * pt) busy = true;
        }
        v = v > 1e-4 ? v : 0;
        // settling is about the water on the land: canal water the pumps keep moving does not count
        if (residual && !source[i] && (v - cap[i] > WET || d[i] - cap[i] > WET)) fastest = Math.max(fastest, Math.abs(v - d[i]) / s);
        d[i] = v;
        if (d[i] - cap[i] > WET) wet++;
      }
      this.wet = wet;
    }
    this.pumpBusy = busy && this.t < PUMP_MAX;
    // residual water has settled once the rivers are back and nothing moves any more
    // (with the pumps on, the channels stay a little in motion at their brims for ever: once they
    // are filled, that much counts as settled too)
    const still = this.pump > 0 && !this.pumpBusy ? PUMP_SETTLE : SETTLE_RATE;
    if (residual) this.settled = this.t > RECESSION_MAX || (this.riverLift === 0 && fastest < still);
    if (this.gates.length) for (let g = 0; g < this.gates.length; g++) {
      const { i, j } = this.gates[g];
      // open: the mode says so, (auto) the canal stands above the river and drains into it, or the
      // river spills over it
      const over = L[j] > b[i] + this.barrierH;
      this.gateOpen[g] = this.gateMode === 'open' || over || (this.gateMode === 'auto' && L[i] > L[j]) ? 1 : 0;
    }
    // the bank barriers the river spills over
    if (this.bankBarriers) {
      const bank = this.bankEdges(), over = this.bankOver ||= new Uint8Array(bank.length);
      for (let k = 0; k < bank.length; k++) over[k] = L[bank[k].j] > b[bank[k].i] + this.barrierH ? 1 : 0;
    }
    this.measure();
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

  /** For each hex corner, the (up to 3) other hexes that share it: share[(k*6 + m)*3 + c], -1 none. */
  cornerShare() {
    if (this.share) return this.share;
    const { n, corners } = this.h, at = new Map(), key = (k, m) => `${Math.round(corners[k * 12 + 2 * m] * 2)},${Math.round(corners[k * 12 + 2 * m + 1] * 2)}`;
    for (let k = 0; k < n; k++) for (let m = 0; m < 6; m++) {
      const q = key(k, m);
      (at.get(q) || at.set(q, []).get(q)).push(k);
    }
    const share = new Int32Array(n * 18).fill(-1);
    for (let k = 0; k < n; k++) for (let m = 0; m < 6; m++) {
      let c = 0;
      for (const o of at.get(key(k, m))) if (o !== k && c < 3) share[(k * 6 + m) * 3 + c++] = o;
    }
    return this.share = share;
  }

  /**
   * The water on the land as one surface at its level (not the lakes, which draw themselves): each
   * flooded hex (shown 1) flat at its water level, its corners at the mean level of the flooded hexes
   * sharing them (within 1 m), so neighbours join without steps. It is not lifted over the ground:
   * the terrain hides it wherever the ground stands higher, so the shoreline follows the terrain.
   * Hexes whose water is still inside their canals (shown 2) are not in this mesh: their level is
   * `surf`, drawn only along the channels by the worker (the fill share of the carved trough's depth).
   * `surf[i]`: the water level of hex i, `wdepth[i]` its water's depth (in the canal, or on the land
   * plus the full canal), where shown[i].
   */
  mesh() {
    const { b, d, shown, cap } = this, { source: src, area } = this.h, n = this.h.n;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    const lev = this.surf ||= new Float32Array(n), wd = this.wdepth ||= new Float32Array(n);
    let drawn = 0;
    for (let i = 0; i < n; i++) {
      // while a flood is on, only its own hexes are drawn: water spilling onto other land in the
      // pipes drains again, and drawing it would blink; draining (no flood) draws all that is left
      const may = !src[i] && (!target || target[i] > 0);
      const sd = this.standing(i);
      let s = may && (shown[i] === 1 ? sd > HIDE : sd > SHOW) ? 1 : 0;
      lev[i] = b[i] + sd;
      wd[i] = sd + (cap && cap[i] > 0 ? this.cBed[i] : 0);
      if (!s && cap && cap[i] > 0 && !src[i] && d[i] > 0) {
        const inCanal = Math.min(d[i], cap[i]) * area[i] / this.cArea[i];   // m of water in the canal
        if (inCanal > CANAL_SHOW) {
          const tD = this.trough?.[i] > 0 ? this.trough[i] : this.cBed[i];
          const top = this.cGround?.[i] || b[i];   // the street level of its canals (the hex's centre may lie lower or higher)
          s = 2; wd[i] = inCanal; lev[i] = top - tD * (1 - inCanal / this.cBed[i]);
        }
      }
      shown[i] = s;
      if (s === 1) drawn++;
    }
    this.drawn = drawn;   // land hexes still drawn: they stay until HIDE, below the WET the wet count uses
    const share = this.cornerShare();
    return hexMesh(this.h, i => shown[i] === 1, (i, m) => {
      if (m < 0) return lev[i];
      let sum = lev[i], cnt = 1;
      for (let c = 0; c < 3; c++) {
        const o = share[(i * 6 + m) * 3 + c];
        if (o >= 0 && shown[o] === 1 && Math.abs(lev[o] - lev[i]) < 1) { sum += lev[o]; cnt++; }
      }
      return sum / cnt;
    });
  }
}
