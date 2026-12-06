// Flood water as a fluid, on PangeAI's H3 hexes: a shallow-water "virtual pipes" solver (O'Brien &
// Hodgins 1995; Mei, Decaudin & Hu 2007) where every hex exchanges water with its six neighbours
// across their shared edges (hex.bin, see hex-grid.js and crates/pipeline/src/hazards.rs hex_grid).
// Water rises out of the permanent rivers and lakes, flows over the terrain the twin draws, and
// advances into a hex only where JRC's flood of the chosen return period reaches, settling at JRC's
// depth there; anywhere else it drains away. So the motion is the fluid's and the extent and depths
// are the scored data's.
//
// Runs in the ground worker (terrain-worker.js), which holds the terrain. (The square-grid version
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
    this.shown = new Uint8Array(n);               // drawn last tick (hysteresis between SHOW and HIDE)
    this.scenario = -1;                           // 0, 1, 2: 1-in-10, 100, 500; -1 off (water drains)
    this.t = 0;
    this.wet = 0;
  }
  setScenario(k) { if (k !== this.scenario) { this.scenario = k; this.t = 0; } }

  /** Advance by dt seconds of simulated time (sub-stepped for stability). */
  step(dt) {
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
  }

  /**
   * The wet hexes (not the lakes, which draw themselves) at their water surface, but never below the
   * ground at a corner: a flat hex on sloping ground would otherwise be cut by the terrain, and the
   * cut would shimmer as the level changes every tick.
   */
  mesh() {
    const { b, d, shown } = this, src = this.h.source, { corner } = this.ground;
    const target = this.scenario >= 0 ? this.h.depth[this.scenario] : null;
    for (let i = 0; i < this.h.n; i++) {
      // while a flood is on, only its own hexes are drawn: water spilling onto other land in the
      // pipes drains again, and drawing it would blink; draining (no flood) draws all that is left
      const may = !src[i] && (!target || target[i] > 0);
      shown[i] = may && (shown[i] ? d[i] > HIDE : d[i] > SHOW) ? 1 : 0;
    }
    return hexMesh(this.h, i => shown[i] === 1, (i, m) => {
      const surface = b[i] + d[i];
      return m < 0 ? surface : Math.max(surface, corner[i * 6 + m] + ABOVE_GROUND);
    });
  }
}
