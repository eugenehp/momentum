// Wildfire as it spreads, on PangeAI's H3 hexes: a cellular-automaton fire (as in Alexandridis et
// al. 2008, whose hexagonal form spreads evenly in every direction) over hex.bin (see hex-grid.js and
// crates/pipeline/src/hazards.rs hex_grid). Fires start deep in the forests; each burning hex lights
// its six neighbours with a chance that grows with their fuel (the WUI map's own vegetation
// classes), with the wind behind it and uphill; a hex burns for a few ticks, then is burnt out.
// Homes are reached where the scored wildfire zone holds, so the picture agrees with the numbers.
// In the redesign the sprinkler line along the forest edge (sprinklers.json, scripts/26_sprinklers.py)
// keeps the hexes it wets soaked: they light with a WET share of the chance, so the fire mostly stops at
// the line instead of running into the homes behind it. The scored zone itself does not change.
//
// The toolkit has wind speed but not direction: the wind here is Potsdam's prevailing
// west-southwesterly, an assumption the panel states. Seeded, so every run burns the same way.
// Runs in the ground worker (terrain-worker.js) beside the flood fluid.

import { hexMesh, sampleGround } from './hex-grid.js';

const BURN_TICKS = 7;        // ticks a hex burns before it is burnt out
const SPREAD = 0.15;         // chance per tick of lighting a neighbour of full fuel, no wind, flat
const IGNITIONS = 6;         // fires started at once, in the deepest forest
const WIND_FROM_DEG = 247.5; // west-southwest (compass, where the wind comes from)
const WIND = 0.9;            // how much the wind favours spread downwind (0 = none)
const LIFT_BURNING = 3.0, LIFT_BURNT = 0.8;   // m above the ground
const BARRIER_FUEL = 0.05;   // fuel from which a hex can carry the fire into the homes (as in step(): less does not burn)
const WET = 0.1;             // share of the chance a hex the sprinklers wet still lights (assumption: soaked
                             // gardens, roofs and forest edge catch from a neighbour's flames or embers rarely)

function mulberry32(a) {
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

export class FireSim {
  constructor(hex, ground) {
    this.h = hex;
    this.ground = sampleGround(hex, ground);
    this.state = new Uint8Array(hex.n);   // 0 unburnt, 1..BURN_TICKS burning, 255 burnt out
    this.on = false;
    this.burning = 0; this.burnt = 0; this.homesReached = 0;
    this.wet = new Uint8Array(hex.n); this.wetHexes = 0; this.held = 0;   // held: lightings the wet line stopped
    const to = (WIND_FROM_DEG + 180) * Math.PI / 180;
    this.wind = [Math.sin(to), -Math.cos(to)];   // downwind, in x east / z south
  }

  /** In the redesign the new quarters are built up: no fuel there. */
  setDesign(on) { this.design = !!on; }
  /**
   * Hexes kept wet by the sprayers along the channels (traffic.js; Uint8Array, 1 = wet), or null.
   * A wet hex does not catch fire, and one already burning goes out on the next step.
   */
  setSpray(mask) { this.spray = mask; }
  /**
   * Water barriers where the wildfire meets the city: every hex edge from wildland (fuel of at least
   * BARRIER_FUEL, outside the scored zone) into a hex of the scored zone (homes). On, the fire cannot
   * spread across them. The edges: barrierEdges() (i*6 + m, from the wildland hex i).
   */
  setBarriers(on) {
    this.blocked = null;
    if (!on) return;
    this.blocked = new Uint8Array(this.h.n * 6);
    for (const e of this.barrierEdges()) this.blocked[e] = 1;
  }
  barrierEdges() {
    if (this._barrier) return this._barrier;
    const { n, nb, fuel, zone } = this.h, out = [];
    for (let i = 0; i < n; i++) {
      if (zone[i] || fuel[i] < BARRIER_FUEL) continue;
      for (let m = 0; m < 6; m++) { const j = nb[i * 6 + m]; if (j >= 0 && zone[j]) out.push(i * 6 + m); }
    }
    return this._barrier = out;
  }
  fuelAt(i) { return (this.design && this.h.quarter[i]) || this.spray?.[i] ? 0 : this.h.fuel[i]; }
  /** The H3 ids (hex strings) the sprinklers wet; they count in the redesign only. */
  setWet(ids) {
    const at = new Map();
    for (let i = 0; i < this.h.n; i++) at.set(this.h.h3[i], i);
    this.wet.fill(0); this.wetHexes = 0;
    for (const id of ids || []) { const i = at.get(BigInt('0x' + id)); if (i !== undefined) { this.wet[i] = 1; this.wetHexes++; } }
  }

  /** Start (fires lit afresh, same places every time) or stop (everything clears). `seed`: other places (scripts/fire_compare.mjs). */
  setOn(on, restart = false, seed = 2026) {
    if (on === this.on && !restart) return;
    this.on = on;
    this.state.fill(0);
    this.burning = this.burnt = this.homesReached = this.held = 0;
    if (!on) return;
    const { n, nb, fuel } = this.h, rnd = mulberry32(seed);
    // ignitions: random hexes of full fuel whose six neighbours are full forest too
    const deep = [];
    for (let i = 0; i < n; i++) {
      if (fuel[i] < 0.85) continue;
      let ok = true;
      for (let m = 0; m < 6 && ok; m++) { const j = nb[i * 6 + m]; ok = j >= 0 && fuel[j] >= 0.85; }
      if (ok) deep.push(i);
    }
    for (let k = 0; k < IGNITIONS && deep.length; k++) this.state[deep.splice(Math.floor(rnd() * deep.length), 1)[0]] = 1;
    this.rnd = rnd;
  }

  step() {
    if (!this.on) return;
    const { n, nb, fuel, zone, x, z } = this.h, { state, rnd } = this, b = this.ground.centre;
    const lit = [];
    let burning = 0;
    for (let i = 0; i < n; i++) {
      const s = state[i];
      if (s === 0 || s === 255) continue;
      for (let m = 0; m < 6; m++) {
        const j = nb[i * 6 + m];
        if (j < 0 || state[j] !== 0 || this.fuelAt(j) < 0.05 || this.blocked?.[i * 6 + m]) continue;
        const ex = x[j] - x[i], ez = z[j] - z[i], dist = Math.hypot(ex, ez);
        const along = (ex * this.wind[0] + ez * this.wind[1]) / dist;
        const slope = Math.min(3, Math.max(0.4, Math.exp(3.5 * (b[j] - b[i]) / dist)));
        const p = SPREAD * Math.pow(this.fuelAt(j), 1.2) * (1 + WIND * along) * slope, r = rnd();
        const wet = this.design && this.wet[j];
        if (r < (wet ? p * WET : p)) lit.push(j);
        else if (wet && r < p) this.held++;
      }
      state[i] = s >= BURN_TICKS || this.spray?.[i] ? 255 : s + 1;   // burnt out, or put out by the sprayers
      if (state[i] !== 255) burning++; else this.burnt++;
    }
    for (const j of lit) if (state[j] === 0) { state[j] = 1; burning++; if (zone[j]) this.homesReached++; }
    this.burning = burning;
  }

  /** Burning and burnt hexes as two meshes, draped over the ground. */
  meshes() {
    const { centre, corner } = this.ground, st = this.state;
    const y = lift => (k, m) => (m < 0 ? centre[k] : corner[k * 6 + m]) + lift;
    return {
      burning: hexMesh(this.h, k => st[k] > 0 && st[k] < 255, y(LIFT_BURNING)),
      burnt: hexMesh(this.h, k => st[k] === 255, y(LIFT_BURNT)),
    };
  }
}
