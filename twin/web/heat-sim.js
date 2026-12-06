// A hot summer day on PangeAI's H3 hexes (hex.bin): the air over the city warms with the sun, and
// open water cools the air around it by evaporating. Runs in the ground worker (terrain-worker.js).
//
// What is modelled, and how simply:
// - The air outside the city follows a hot day's curve: AIR_MIN at 05:00, AIR_MAX at 15:00 (a day over
//   35 °C, which the toolkit's climate data gives Potsdam several of a year by 2041-2060).
// - Each hex is warmer than that air by up to URBAN_K in full sun, in proportion to the heat proxy of its
//   buildings (sealed ground with little shade or water; hazards.rs). Hexes without buildings: 0.
// - Open water evaporates at the Penman (1948) open-water rate: a radiation term (the sun) and an
//   aerodynamic term (wind and the air's dryness). The latent heat it takes cools the hex by up to
//   COOL_K when the whole hex is water at LE_REF W/m² (calibrated to the ~2.5 K that urban blue space is
//   cooler than its surroundings in the literature; Völker et al. 2013). The rivers and lakes count, and
//   in channel mode the channels with water in them (the flood fluid's shown === 2), on the share of
//   the hex they cover. A channel also replaces the sealed street it was.
// - Each hex's temperature follows its target with a lag (TAU hours) and spreads to its neighbours,
//   more downwind (Potsdam's prevailing west-southwesterly, as the fire's).
// - The same day is run without the channels (the streets as streets) for the comparison.
// Not modelled: buildings' shade, night-time release of stored heat, humidity added to the air.

const AIR_MIN = 22, AIR_MAX = 36;      // °C outside the city: at 05:00 and 15:00
const SUNRISE = 5, SUNSET = 21;        // h
const URBAN_K = 3;                     // K over the air outside, heat proxy 1, full sun
const COOL_K = 2.5, LE_REF = 500;      // K of cooling over a hex all water, at LE_REF W/m² of latent heat
const TAU = 0.5;                       // h: how fast a hex follows its target
const SPREAD = 1.5;                    // 1/h: exchange with each neighbour
const WIND_FROM_DEG = 247.5, WIND_BIAS = 0.8, WIND_U = 2.5;   // m/s at 2 m, for the evaporation
const DEW = 14;                        // °C dew point of the air (dry, hot day)
const RN_MAX = 600;                    // W/m² net radiation over water at noon
const LAMBDA = 2.45e6;                 // J/kg latent heat of vaporisation
const GAMMA = 0.66;                    // hPa/K psychrometric constant

const es = T => 6.108 * Math.exp(17.27 * T / (T + 237.3));   // hPa, saturation vapour pressure

/** The air outside the city at hour t (°C). */
export function airAt(t) {
  if (t >= 5 && t <= 15) return AIR_MIN + (AIR_MAX - AIR_MIN) * (1 - Math.cos(Math.PI * (t - 5) / 10)) / 2;
  const s = t > 15 ? t - 15 : t + 9;   // 15:00 to 05:00 next day: 14 h of cooling
  return AIR_MAX - (AIR_MAX - AIR_MIN) * (1 - Math.cos(Math.PI * s / 14)) / 2;
}
/** The sun, 0..1, at hour t. */
export const sunAt = t => Math.max(0, Math.sin(Math.PI * (t - SUNRISE) / (SUNSET - SUNRISE)));
/** Open-water evaporation (mm/h, Penman 1948) at air temperature Ta and sun s. */
export function evaporation(Ta, s) {
  const D = 4098 * es(Ta) / (Ta + 237.3) ** 2;                        // hPa/K
  const rad = RN_MAX * s * 3600 / LAMBDA;                              // mm/h the radiation alone evaporates
  const aero = 0.26 * (1 + 0.54 * WIND_U) * Math.max(0, es(Ta) - es(DEW)) / 24;   // mm/h
  return (D * rad + GAMMA * aero) / (D + GAMMA);
}

export class HeatSim {
  /**
   * @param hex     the parsed hex grid
   * @param urban   heat proxy per hex (0..1; its buildings', footprint-weighted)
   * @param people  residents per hex
   */
  constructor(hex, urban, people) {
    this.h = hex;
    const n = hex.n;
    this.urban = new Float32Array(n); this.urban.set(urban.subarray(0, n));
    this.people = new Float32Array(n); this.people.set(people.subarray(0, n));
    this.a = new Float32Array(n);    // K over the air outside, with the channels
    this.a0 = new Float32Array(n);   // the same, the streets as streets
    this.tmp = new Float32Array(n);
    this.chan = new Float32Array(n); // channel water's share of each hex (set by the worker each tick)
    // exchange weights per edge: more from the upwind neighbour
    const to = (WIND_FROM_DEG + 180) * Math.PI / 180, wx = Math.sin(to), wz = -Math.cos(to);
    this.w = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) for (let m = 0; m < 6; m++) {
      const j = hex.nb[i * 6 + m];
      if (j < 0) continue;
      const dx = hex.x[i] - hex.x[j], dz = hex.z[i] - hex.z[j], l = Math.hypot(dx, dz) || 1;
      this.w[i * 6 + m] = 1 + WIND_BIAS * Math.max(0, (dx * wx + dz * wz) / l);   // from j toward i, along the wind
    }
    this.reset();
  }
  reset(t = 6) {
    this.t = t;
    this.evaporated = 0;   // m³ the channels gave to the air today
    this.mm = 0;           // mm of channel water evaporated
    const s = sunAt(t);
    for (let i = 0; i < this.h.n; i++) this.a[i] = this.a0[i] = this.target(i, s, 0, false);
  }
  /** The temperature a hex tends to, over the air outside (K). */
  target(i, sun, le, withChannels) {
    const river = this.h.source[i] ? 1 : 0, c = withChannels ? this.chan[i] : 0, water = Math.min(1, river + c);
    return URBAN_K * this.urban[i] * (1 - c) * sun - COOL_K * water * Math.min(1.5, le / LE_REF);
  }
  /** Advance dt hours. */
  step(dt) {
    const sub = Math.max(1, Math.ceil(dt / 0.05)), h = dt / sub;
    for (let k = 0; k < sub; k++) {
      this.t += h;
      const air = airAt(this.t), sun = sunAt(this.t), E = evaporation(air, sun), le = E * LAMBDA / 3600;
      this.E = E; this.air = air; this.sun = sun;
      for (const [a, ch] of [[this.a, true], [this.a0, false]]) {
        for (let i = 0; i < a.length; i++) a[i] += (this.target(i, sun, le, ch) - a[i]) * Math.min(1, h / TAU);
        this.spread(a, h);
      }
      let area = 0;
      for (let i = 0; i < this.chan.length; i++) area += this.chan[i] * this.h.area[i];
      this.evaporated += area * E / 1000 * h;
      if (area > 0) this.mm += E * h;
    }
  }
  spread(a, h) {
    const { nb } = this.h, w = this.w, o = this.tmp, f = SPREAD * h;
    for (let i = 0; i < a.length; i++) {
      let d = 0;
      for (let m = 0; m < 6; m++) { const j = nb[i * 6 + m]; if (j >= 0) d += w[i * 6 + m] * (a[j] - a[i]); }
      o[i] = a[i] + f * d;
    }
    a.set(o);
  }
  /** What the panel shows: the channels' cooling where people live, and the evaporation. */
  stats() {
    let cool = 0, peopleCooler = 0, people = 0, sum = 0, nC = 0, hottest = -Infinity;
    for (let i = 0; i < this.a.length; i++) {
      const d = this.a0[i] - this.a[i];
      if (d > cool) cool = d;
      if (this.chan[i] > 0) { sum += d; nC++; }
      if (d >= 0.5) peopleCooler += this.people[i];
      people += this.people[i];
      if (this.people[i] > 0 && this.a[i] > hottest) hottest = this.a[i];
    }
    return { t: this.t, air: this.air ?? airAt(this.t), E: this.E ?? 0, sun: this.sun ?? sunAt(this.t),
      evaporated: this.evaporated, mm: this.mm, cool, coolMean: nC ? sum / nC : 0, chanHexes: nC,
      peopleCooler, people, hottest: Number.isFinite(hottest) ? hottest + (this.air ?? airAt(this.t)) : null };
  }
}
