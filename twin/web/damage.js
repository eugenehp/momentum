// Damage as it happens: the flood fluid and the fire (terrain-worker.js) post their state per H3 hex a
// few times a second; every building knows the hex it stands on (hazards.bin column `hex`, from the
// pipeline's hex_grid), so each post turns into live counts for the HUD.
//
// River flood: a building is wet while water stands on its hex's land (deeper than WET). Its damage
// follows the deepest water it has had so far, on JRC's European depth-damage curve for residential
// buildings (Huizinga, de Moel & Szewczyk 2017, JRC105688: share of the maximum damage at 0, 0.5, 1,
// 1.5, 2, 3, 4, 5, 6 m), times its footprint (the ground floor takes the water) times a maximum
// damage per m², structure and contents (FLOOD_MAX_EUR_M2, an estimate of the order JRC gives for
// Germany; a damage, once done, stays when the water goes). With canals on, the same is counted
// for the fluid without them, so the HUD shows what the canals save.
//
// Wildfire: a building is in the fire while its hex burns, and reached once its hex has burnt. The
// HUD counts both, the people to move out, and the value in the fire's path (floor area times a
// rebuilding cost, FIRE_REBUILD_EUR_M2): the fire map is a class map, not a building-loss model, so
// this is the value at stake, not a loss.
//
// Today or the redesign: buildings that do not stand in the city shown are left out, and residents
// are the city's (hazards.js exists / residentsOf). In the redesign the same water and fire are also
// counted on today's city, struck through beside the redesign's numbers. Under each row, a small chart
// of the people affected over the run (today's city dashed behind, in the redesign).

const WET = 0.03;                     // m of standing water: wet
const BANDS = [0.5, 1.5];             // m: shallow < 0.5 <= knee-deep < 1.5 <= deep
const CURVE_M = [0, 0.5, 1, 1.5, 2, 3, 4, 5, 6];
const CURVE_SHARE = [0, 0.25, 0.4, 0.5, 0.6, 0.75, 0.85, 0.95, 1];
const FLOOD_MAX_EUR_M2 = 700;         // € per m² of footprint, structure and contents (estimate, see above)
const FIRE_REBUILD_EUR_M2 = 2000;     // € per m² of floor to rebuild (German residential building cost, estimate)

/** Share of the maximum damage at water depth d (m), interpolated on the JRC curve. */
export function damageShare(d) {
  if (!(d > 0)) return 0;
  if (d >= CURVE_M[CURVE_M.length - 1]) return 1;
  let k = 1;
  while (CURVE_M[k] < d) k++;
  const t = (d - CURVE_M[k - 1]) / (CURVE_M[k] - CURVE_M[k - 1]);
  return CURVE_SHARE[k - 1] + t * (CURVE_SHARE[k] - CURVE_SHARE[k - 1]);
}

const fmt = v => Math.round(v).toLocaleString('en-US');
const eur = v => v >= 1e9 ? `€${(v / 1e9).toFixed(2)} bn` : v >= 1e6 ? `€${(v / 1e6).toFixed(1)} m` : `€${fmt(v / 1e3)}k`;

// the live block's look, beside the HUD's own (styles.css .hud)
const CSS = `.hud-live { margin-top: 10px; padding-top: 8px; border-top: 1px solid rgba(0,0,0,.1); font-size: 13px; line-height: 1.45; max-width: 560px; }
.hud-live b { font-family: inherit; font-size: inherit; font-weight: 700; }
.hud-live small { color: var(--muted); }
.hud-live s { text-decoration-thickness: 1px; }
.hud-live-row + .hud-live-row { margin-top: 4px; }
.hud-live-tag { display: inline-block; margin-right: 6px; padding: 0 7px; border-radius: 999px; color: #fff; font-size: 11px; font-weight: 700; vertical-align: 1px; }
.hud-live-tag.flood { background: #3a78b5; }
.hud-live-tag.fire { background: #c2410c; }
.hud-live-chart { display: block; width: 100%; height: 46px; margin-top: 4px; }
.hud-live-axis { display: flex; justify-content: space-between; color: var(--muted); font-size: 11px; }
.hud-live-axis i { display: inline-block; width: 12px; height: 2px; margin: 0 4px 3px 8px; vertical-align: middle; }
.hud-live-axis i.was { border-top: 2px dashed #8a8f98; height: 0; }`;

export class Damage {
  /** @param hz the Hazards instance (its columns, design switch and HUD) */
  constructor(hz) {
    if (typeof document !== 'undefined' && !document.getElementById('damage-css')) {
      const st = document.createElement('style');
      st.id = 'damage-css'; st.textContent = CSS;
      document.head.append(st);
    }
    this.hz = hz;
    this.flood = null;   // the running flood's tally
    this.fire = null;    // the running fire's tally
  }

  /** The buildings of a city (today, or the redesign) with their hex, footprint, floor and residents. */
  stock(design = this.hz.design) {
    const hz = this.hz, C = hz.cols;
    if (!C?.hex) return null;
    this._stocks ||= new Map();
    if (this._stocks.has(design)) return this._stocks.get(design);
    const ids = [];
    for (let g = 0; g < hz.n; g++) if (C.hex[g] >= 0 && hz.exists(g, design)) ids.push(g);
    const g = Uint32Array.from(ids);
    const S = {
      design, g,
      hex: Int32Array.from(g, i => C.hex[i]),
      foot: Float32Array.from(g, i => C.footprint_m2 ? C.footprint_m2[i] : C.floor_m2[i]),
      floor: Float32Array.from(g, i => C.floor_m2[i]),
      res: Float32Array.from(g, i => hz.residentsOf(i, design)),
    };
    this._stocks.set(design, S);
    return S;
  }

  /** The cities to count: the one shown and, in the redesign, today's under the same water and fire. */
  cities() {
    const now = this.stock();
    return now ? (this.hz.design ? [now, this.stock(false)] : [now]) : [];
  }

  // ---------- flood ----------
  floodState(d) {
    const cities = this.cities();
    if (!cities.length || (d.scenario < 0 && !this.flood)) return;
    const run = `${d.scenario}|${this.hz.design}|${d.run ?? 0}`;   // (run: the worker restarted the flood, e.g. for new barriers)
    if (!this.flood || (d.scenario >= 0 && this.flood.run !== run)) this.flood = { run, t: new Map(), series: [] };   // a new flood, or a new city: count afresh
    const [now, today] = cities.map(S => this.floodTally(S, d));
    this.flood = { ...this.flood, ...now, was: today || null, done: d.done, receding: d.scenario < 0, baseKind: d.baseKind };
    this.flood.series.push([now.people, today ? today.people : null]);
    this.show();
  }
  /** One city under the flood's water now; damage from the deepest water each building has had. */
  floodTally(S, d) {
    let T = this.flood.t.get(S.design);
    if (!T) this.flood.t.set(S.design, T = { max: new Float32Array(S.g.length), maxBase: null, peak: 0 });
    if (d.base && !T.maxBase) T.maxBase = new Float32Array(S.g.length);
    let wet = 0, people = 0, shallow = 0, knee = 0, deep = 0, damaged = 0, cost = 0, costBase = 0;
    for (let i = 0; i < S.g.length; i++) {
      const w = d.depth[S.hex[i]];
      if (w > WET) {
        wet++; people += S.res[i];
        if (w < BANDS[0]) shallow++; else if (w < BANDS[1]) knee++; else deep++;
      }
      if (w > T.max[i]) T.max[i] = w;
      if (T.max[i] > WET) { damaged++; cost += damageShare(T.max[i]) * S.foot[i] * FLOOD_MAX_EUR_M2; }
      if (T.maxBase) {
        const b = d.base[S.hex[i]];
        if (b > T.maxBase[i]) T.maxBase[i] = b;
        if (T.maxBase[i] > WET) costBase += damageShare(T.maxBase[i]) * S.foot[i] * FLOOD_MAX_EUR_M2;
      }
    }
    T.peak = Math.max(T.peak, people);
    return { wet, people, peak: T.peak, shallow, knee, deep, damaged, cost, costBase: T.maxBase ? costBase : null };
  }

  // ---------- fire ----------
  fireState(d) {
    if (!d.state) { this.fire = null; this.show(); return; }
    const cities = this.cities();
    if (!cities.length) return;
    const [now, today] = cities.map(S => {
      let burning = 0, reached = 0, people = 0, value = 0;
      for (let i = 0; i < S.g.length; i++) {
        const s = d.state[S.hex[i]];
        if (s === 0) continue;
        reached++; people += S.res[i]; value += S.floor[i] * FIRE_REBUILD_EUR_M2;
        if (s !== 255) burning++;
      }
      return { burning, reached, people, value };
    });
    const series = this.fire?.series || [];
    series.push([now.people, today ? today.people : null]);
    this.fire = { ...now, was: today || null, done: d.done, series };
    this.show();
  }

  /** People affected over the run as a small chart; in the redesign today's city dashed behind. */
  chart(series, color, label) {
    if (!series || series.length < 2) return '';
    const W = 300, H = 46, n = series.length;
    const top = Math.max(1, ...series.map(([a, b]) => Math.max(a, b ?? 0)));
    const line = k => series.map((v, i) => v[k] == null ? null : `${(i / (n - 1) * W).toFixed(1)},${(H - 2 - v[k] / top * (H - 6)).toFixed(1)}`).filter(Boolean).join(' ');
    const was = series.some(v => v[1] != null) ? `<polyline points="${line(1)}" fill="none" stroke="#8a8f98" stroke-width="1.5" stroke-dasharray="4 3"/>` : '';
    return `<svg class="hud-live-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${label}">
      ${was}<polyline points="${line(0)}" fill="none" stroke="${color}" stroke-width="2.2"/></svg>
      <div class="hud-live-axis"><span>${label}, peak ${fmt(top)}</span>${was ? '<span><i class="now" style="background:' + color + '"></i>2031 <i class="was"></i>today</span>' : ''}</div>`;
  }

  /** The live block under the HUD's tiles (an element hazards.js renders with id hud-live). */
  html() {
    const F = this.flood, W = this.fire, out = [];
    const on = this.hz.active, multi = this.hz.multi;
    const floodOn = F && (F.receding ? F.wet > 0 : multi || ['flood10', 'flood100', 'flood500'].some(s => on.has(s)));
    if (floodOn) {
      const saved = F.costBase != null && F.costBase > F.cost ? ` · ${F.baseKind === 'barriers' ? 'barriers' : 'canals'} save <b>${eur(F.costBase - F.cost)}</b>` : '';
      out.push(`<div class="hud-live-row"><span class="hud-live-tag flood">${F.done ? 'Flood settled' : F.receding ? 'Water receding' : 'Flood live'}</span>
        <b>${fmt(F.wet)}</b> buildings under water <small>(${fmt(F.shallow)} &lt; 0.5 m · ${fmt(F.knee)} to 1.5 m · ${fmt(F.deep)} deeper)</small>
        · <b>${fmt(F.people)}</b> people <small>peak ${fmt(F.peak)}${F.was ? ` <s>${fmt(F.was.peak)}</s>` : ''}</small>
        · damage so far <b>${eur(F.cost)}</b> <small>${fmt(F.damaged)} buildings${F.was ? ` · today's city <s>${eur(F.was.cost)}</s>` : ''}</small>${saved}</div>${this.chart(F.series, '#3a78b5', 'people under water')}`);
    }
    if (W && (multi || on.has('wildfire'))) {
      out.push(`<div class="hud-live-row"><span class="hud-live-tag fire">${W.done ? 'Fire out' : 'Fire live'}</span>
        <b>${fmt(W.burning)}</b> buildings in the fire now · <b>${fmt(W.reached)}</b> reached · <b>${fmt(W.people)}</b> people moved out${W.was ? ` <small><s>${fmt(W.was.people)}</s></small>` : ''}
        · <b>${eur(W.value)}</b> in its path${W.was ? ` <small>today's city <s>${eur(W.was.value)}</s></small>` : ''}</div>${this.chart(W.series, '#c2410c', 'people reached by fire')}`);
    }
    return out.join('');
  }

  show() {
    const el = document.getElementById('hud-live');
    if (el) { el.innerHTML = this.html(); el.hidden = !el.innerHTML; }
  }
}
