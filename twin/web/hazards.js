// Hazard simulator for the twin: scenarios (each river flood, wildfire, heat, all at once) colour
// the buildings through the layer palette, and their impact (buildings, residents, floor area,
// infrastructure) is computed here from the per-building table the pipeline writes
// (hazards.json + hazards.bin, see crates/pipeline/src/hazards.rs). The same sums will score a
// redesigned city.

import { playTour } from './tour.js';
import { Damage } from './damage.js';

const fmt = n => Math.round(n).toLocaleString('en-US');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

export const SCENARIOS = [
  { id: 'flood10', name: 'River flood, 1-in-10 years', short: 'Flood 1-in-10', layer: 'flood10' },
  { id: 'flood100', name: 'River flood, 1-in-100 years', short: 'Flood 1-in-100', layer: 'flood100' },
  { id: 'flood500', name: 'River flood, 1-in-500 years', short: 'Flood 1-in-500', layer: 'flood500', worst: true },
  { id: 'wildfire', name: 'Wildfire', short: 'Wildfire', layer: 'wildfire', worst: true },
  { id: 'heat', name: 'Summer heat (proxy)', short: 'Heat', layer: 'heat' },
];
// when several are on, a building takes the colour of the first that reaches it
const PRIORITY = ['flood10', 'flood100', 'flood500', 'heat', 'wildfire'];

export const INFRA = [
  { kind: 'substations', name: 'Substations', color: '#7b2cbf', unit: 'count' },
  { kind: 'power_plants', name: 'Power plant', color: '#d00000', unit: 'count' },
  { kind: 'power_lines', name: 'Power lines', color: '#e09f00', unit: 'km' },
  { kind: 'railways', name: 'Railways', color: '#2b2b2b', unit: 'km' },
  { kind: 'waterways', name: 'Waterways', color: '#1f78b4', unit: 'km' },
  { kind: 'protected_areas', name: 'Protected areas', color: '#2d6a4f', unit: 'area' },
];
// the redesign's vacated land given back, shown in Redesign (pipeline: infra_design_*.bin)
export const DESIGN_GROUND = [
  { kind: 'design_wetland', color: '#8cc9b0' },
  { kind: 'design_forest', color: '#5f9a63' },
];
const DESIGN_YEAR = 2031;
// the minimum street width slider (m): narrower than 3 m is a lane, not a street
const CANAL_MIN_W = 3, CANAL_MAX_W = 20;

export class Hazards {
  /**
   * @param o.dir      data directory URL prefix
   * @param o.url      (file) => versioned URL
   * @param o.layers   the Layers instance (palette bits and the colour channel)
   * @param o.onInfra  (kind, on) => show / hide an infrastructure ground layer
   */
  constructor(o) {
    this.o = o;
    this.active = new Set(['flood500']);
    this.multi = false;
    this.infraOn = new Set(['substations', 'power_plants', 'power_lines', 'railways']);
    this.loaded = null;
    this.design = false;   // Today, or the redesign (DESIGN_YEAR)
    // streets into canals (canals.js): off, or the streets at least minWidth m wide, depth m deep;
    // ?canals=<min width> switches them on at load
    const q = Number(new URLSearchParams(location.search).get('canals'));
    // gates where canals meet a river: 'auto' (flap: out only), 'closed', 'open'; residual: a receding
    // flood leaves what cannot run off (switched on with the canals, so the drainage shows)
    this.canals = { on: q > 0, minWidth: q > 0 ? Math.min(CANAL_MAX_W, Math.max(CANAL_MIN_W, q)) : 8, depth: 2, gates: 'auto', residual: q > 0 };
    this.canalStats = null;   // what the last carve made (terrain-worker.js 'canals')
    this.canalPre = null;     // the streets the slider picks, before they are carved
    this.canalBusy = false;
    this.floodLive = null;    // the flood fluid's last tick
    this.damage = new Damage(this);   // live damage as the water and fire spread (damage.js)
    if (this.canals.on) this.applyCanals();
  }

  // ---------- streets into canals ----------
  applyCanals() {
    this.canalBusy = true;
    this.o.onCanals?.({ ...this.canals });
  }
  canalsDone(d) {
    this.canalBusy = false;
    this.canalStats = d.error ? { error: d.error } : d.stats;
    this.floodLive = null;
    this._rerender?.();
  }
  canalPreview(d) {
    if (d.minWidth !== this.canals.minWidth) return;   // an older slider position
    this.canalPre = d;
    const el = document.getElementById('canal-pre');
    if (el) el.innerHTML = this.canalPreHtml();
  }
  floodStatus(d) {
    this.floodLive = d;
    const el = document.getElementById('canal-live');
    if (el) el.innerHTML = this.canalLiveHtml();
  }
  canalPreHtml() {
    const p = this.canalPre;
    if (!p) return 'Counting streets…';
    if (p.error) return `Street data missing (${esc(p.error)}). Run <code>pipeline potsdam streets</code>.`;
    const [tag, lanes, cls] = p.kmBySource;
    return `<b>${fmt(p.ways)}</b> street sections, <b>${p.km.toFixed(1)} km</b>, are at least ${this.canals.minWidth} m wide
      <small>(width tagged in OSM on ${tag.toFixed(1)} km, from the lane count on ${lanes.toFixed(1)} km, from the street class on ${cls.toFixed(1)} km)</small>`;
  }
  canalLiveHtml() {
    const f = this.floodLive, c = this.canalStats;
    const ha = m2 => `${fmt(m2 / 1e4)} ha`;
    if (!f || (f.scenario < 0 && !f.residual)) return 'Switch a river flood on to watch the canals take the water, then off to watch them drain what is left.';
    const receding = f.scenario < 0;
    const what = receding ? 'Water left on the land' : 'Flooded land now';
    if (f.canalCap == null) return `${what}: <b>${ha(f.land)}</b>${this.canals.on && c && !c.error ? ' <small>(the canals reach no hex of the grid)</small>' : ''}.${f.done ? '' : ' <small>Still flowing…</small>'}`;
    const less = f.baseLand ? (1 - f.land / f.baseLand) * 100 : 0;
    const gates = f.gates ? ` Flood gates: <b>${f.gatesOpen}</b> of ${f.gates} open; through them <b>${fmt(f.released)} m³</b> left the canals for the rivers${f.intake > 0.5 ? `, ${fmt(f.intake)} m³ came in from the rivers` : ''}.` : '';
    return `${what}: <b>${ha(f.land)}</b> with canals, <b>${ha(f.baseLand ?? 0)}</b> without${f.baseLand ? ` (${less >= 0 ? '−' : '+'}${Math.abs(less).toFixed(1)}%)` : ''}.
      The canals hold <b>${fmt(f.canalWater)} m³</b> of the ${fmt(f.canalCap)} m³ they can take inside the flood's hex grid (the city).${gates}${f.done ? (receding ? ' <small>Settled: what is left has no way down.</small>' : '') : ' <small>Still flowing…</small>'}`;
  }
  canalPanelHtml() {
    const c = this.canals, st = this.canalStats;
    const made = !c.on ? '' : this.canalBusy ? '<p class="note">Carving the canals into the terrain…</p>'
      : st?.error ? `<p class="note">Could not carve the canals: ${esc(st.error)}</p>`
      : st ? `<p class="note">Carved: <b>${st.km.toFixed(1)} km</b> of canals (${fmt(st.ways)} street sections), ${fmt(st.area / 1e4)} ha of channel holding <b>${fmt(st.volume)} m³</b>.</p>` : '';
    return `<section class="hz-canals"><h3>Streets into canals</h3>
      <p class="note">Streets at least this wide become canals across their whole carriageway, cut into the terrain. The flood water runs into them and along them; after the flood they drain what is left on the land through flood gates into the rivers.</p>
      <button class="hz-play${c.on ? ' on' : ''}" data-act="canals" aria-pressed="${c.on}">${c.on ? 'Canals on: turn back into streets' : 'Turn streets into canals'}</button>
      <label class="hz-range">Minimum street width <output id="canal-w">${c.minWidth} m</output>
        <input type="range" id="canal-width" min="${CANAL_MIN_W}" max="${CANAL_MAX_W}" step="0.5" value="${c.minWidth}"></label>
      <label class="hz-range">Canal depth <output id="canal-d">${c.depth} m</output>
        <input type="range" id="canal-depth" min="0.5" max="5" step="0.5" value="${c.depth}"></label>
      <p class="note" id="canal-pre">${this.canalPreHtml()}</p>
      ${made}
      <h4 class="hz-sub">Flood gates <small>${st?.gates != null && c.on ? `${fmt(st.gates)} where a canal meets a river or lake` : 'where a canal meets a river or lake'}</small></h4>
      <div class="hz-gates" role="group" aria-label="Flood gates">
        ${[['auto', 'Automatic', 'Flap gates: the canals drain into the river whenever they stand higher; the river never comes in'],
          ['closed', 'Closed', 'Shut both ways: the canals keep what they hold'],
          ['open', 'Open', 'Open both ways: a rising river runs into the canals']]
          .map(([k, label, tip]) => `<button data-gates="${k}" aria-pressed="${c.gates === k}" title="${esc(tip)}">${label}</button>`).join('')}
      </div>
      <label class="hz-check"><input type="checkbox" id="canal-residual" ${c.residual ? 'checked' : ''}> Residual water: when the flood goes off, keep the water that cannot run off
        <small>(over the ground or through the canals and gates to the rivers). Off: the receding flood fades out.</small></label>
      <p class="note" id="canal-live">${this.canalLiveHtml()}</p>
      <p class="note">The terrain grid has 10 m cells: a canal narrower than that is carved as a shallower 10 m trough of the same volume. The building and resident counts above come from JRC's flood maps and do not change with the canals; the flooded land comes from the simulation.</p>
    </section>`;
  }

  load() {
    return this.loaded ||= (async () => {
      const [meta, buf] = await Promise.all([
        fetch(this.o.url('hazards.json')).then(r => r.json()),
        fetch(this.o.url('hazards.bin')).then(r => r.arrayBuffer()),
      ]);
      this.meta = meta;
      this.n = meta.count;
      this.cols = {};
      meta.columns.forEach((c, i) => { this.cols[c.id] = new Float32Array(buf, 8 + i * this.n * 4, this.n); });
      return this;
    })();
  }

  /** The palette bit of a layer's category, once the layers are in. */
  bit(layerId, catId) {
    const l = this.o.layers.layers?.find(x => x.id === layerId);
    return l?.categories.find(c => c.id === catId)?.bit ?? -1;
  }
  depthClass(d) { const t = this.meta.thresholds; return d >= t.deep ? 'deep' : d >= t.mid ? 'mid' : 'shallow'; }
  /** The category a scenario gives building g, or null if it does not reach it. */
  classOf(s, g) {
    const C = this.cols;
    if (s.startsWith('flood')) {
      const d = C[s][g];
      return C.flood_zone[g] > 0 && d > 0 ? `${s}_${this.depthClass(d)}` : null;
    }
    if (s === 'wildfire') {
      const k = C.wildfire[g];
      return k < 0 ? null : ['intermix_forest', 'interface_forest', 'intermix_grass', 'interface_grass', 'burned'][k];
    }
    if (s === 'heat') { const h = C.heat[g], t = this.meta.thresholds; return h >= t.hot ? 'hot' : h >= t.warm ? 'warm' : null; }
    return null;
  }
  /** Whether building g stands: today the redesign's new blocks do not; in it, the vacated ones do not. */
  exists(g, design = this.design) { const k = this.cols.design?.[g] ?? 0; return design ? k !== 1 : k !== 2; }
  hits(s, g, design = this.design) { return this.exists(g, design) && this.classOf(s, g) !== null; }
  residentsOf(g, design = this.design) { return design && this.cols.residents_design ? this.cols.residents_design[g] : this.cols.residents[g]; }

  recolor() {
    if (!this.meta || !this.o.layers.layers) return;
    const L = this.o.layers, colors = L.colors;
    colors.fill(-1);
    const on = PRIORITY.filter(s => this.active.has(s));
    let shown = 0;
    for (let g = 0; g < this.n; g++) {
      if (!this.exists(g)) continue;
      if (this.multi) {
        const k = (this.cols.flood_zone[g] > 0) + (this.cols.wildfire[g] >= 0) + (this.cols.heat[g] >= this.meta.thresholds.warm);
        if (k) { colors[g] = this.bit('multi', `multi${k}`); shown++; }
        continue;
      }
      for (const s of on) {
        const c = this.classOf(s, g);
        if (c) { colors[g] = this.bit(s, c); shown++; break; }
      }
    }
    this.shown = shown;
    L.layerAt = performance.now() / 1000;   // cross-fade into the new colours
    L.onChange(colors);
    this.renderHud();
    // the fluid plays the flood that is on (the worst, if the count view is on)
    const f = this.multi ? 2 : ['flood10', 'flood100', 'flood500'].findIndex(s => this.active.has(s));
    if (f !== this.flood) { this.flood = f; this.o.onFlood?.(f); }
    const fire = this.multi || this.active.has('wildfire'), fireKey = `${fire}|${this.design}`;
    if (fireKey !== this.fireKey) { this.fireKey = fireKey; this.o.onFire?.(fire, this.design); }
  }

  /** The on-map readout: what is switched on and what it reaches, large enough for a film. */
  renderHud() {
    const el = document.getElementById('hud');
    if (!el) return;
    const ids = this.multi ? ['flood500', 'wildfire', 'heat'] : PRIORITY.filter(s => this.active.has(s));
    if (!ids.length) { el.hidden = true; return; }
    const im = this.impact(ids);
    const title = this.tour ? this.tour.say : this.multi ? 'All three hazards at once'
      : ids.length > 2 ? `${ids.length} hazards at once`
      : ids.map(s => SCENARIOS.find(x => x.id === s).name).join(' + ');
    const was = this.design ? this.impact(ids, false) : null;
    const tile = (v, label, before) => `<div><b>${v}</b><span>${label}${before != null ? ` <em>was ${before}</em>` : ''}</span></div>`;
    el.innerHTML = `<h4>${this.design ? '<span class="hud-tag">Redesign</span>' : ''}${esc(title)}</h4><div class="hud-tiles">
      ${tile(fmt(im.buildings), 'buildings', was && fmt(was.buildings))}
      ${tile(fmt(im.residents), 'people (est.)', was && fmt(was.residents))}
      ${tile(fmt(im.infra.substations || 0), 'substations')}
      ${tile(`${(im.infra.railways || 0).toFixed(0)} km`, 'railway')}
    </div><div class="hud-live" id="hud-live" hidden></div>`;
    el.hidden = false;
    this.damage.show();
  }

  /** Buildings, residents, floor area and infrastructure a set of scenarios reaches (union). */
  impact(ids, design = this.design) {
    const C = this.cols, r = { buildings: 0, residents: 0, floor: 0, infra: {} };
    for (let g = 0; g < this.n; g++) {
      if (!ids.some(s => this.hits(s, g, design))) continue;
      r.buildings++; r.residents += this.residentsOf(g, design); r.floor += C.floor_m2[g];
    }
    const idx = ids.map(s => this.meta.scenarios.indexOf(s));
    for (const { kind } of INFRA) {
      const fs = this.meta.infra[kind]?.features || [];
      if (fs[0]?.hits) r.infra[kind] = fs.filter(f => idx.some(i => f.hits[i])).length;
      // a line's metres in the union: the most any one scenario covers (zones nest, so this is
      // exact for floods and a lower bound when mixing hazards)
      else if (fs[0]?.hits_m) r.infra[kind] = fs.reduce((a, f) => a + Math.max(0, ...idx.map(i => f.hits_m[i])), 0) / 1000;
    }
    return r;
  }

  // ---------- panel ----------
  renderPanel(el, rerender) {
    if (!this.meta || !this.o.layers.layers) {
      el.innerHTML = '<h2>Simulate</h2><p class="note">Loading hazard data…</p>';
      Promise.all([this.load(), this.o.layers.load()]).then(() => { this.recolor(); rerender(); });
      return;
    }
    const L = this.o.layers;
    const layerOf = id => L.layers.find(l => l.id === id);
    const swatches = id => (layerOf(id)?.categories || []).filter(c => c.n).map(c =>
      `<li><i style="background:${c.color}"></i>${esc(c.name)}<span class="n">${fmt(c.n)}</span></li>`).join('');
    const row = s => {
      const on = !this.multi && this.active.has(s.id), im = this.impact([s.id]), was = this.design ? this.impact([s.id], false) : null;
      return `<div class="hz-row${on ? ' on' : ''}">
        <button class="hz-toggle" data-s="${s.id}" aria-pressed="${on}">${esc(s.name)}${s.worst ? ' <small>worst case</small>' : ''}</button>
        <div class="hz-stats"><b>${fmt(im.buildings)}</b> buildings · <b>${fmt(im.residents)}</b> people${was ? ` <span class="was">was ${fmt(was.residents)}</span>` : ''}</div>
        ${on ? `<ul class="hz-legend">${swatches(s.layer)}</ul>` : ''}
      </div>`;
    };
    const ids = this.multi ? ['flood500', 'wildfire', 'heat'] : PRIORITY.filter(s => this.active.has(s));
    const im = ids.length ? this.impact(ids) : null;
    const J = this.meta.judged;
    const judged = [
      ids.includes('flood500') ? `river flood <b>${fmt(J.flood500.residents)}</b>` : '',
      ids.includes('wildfire') ? `wildfire <b>${fmt(J.wildfire.residents)}</b>` : '',
    ].filter(Boolean).join(' · ');
    const infraVal = (k, v) => k.unit === 'km' ? `${v.toFixed(1)} km` : fmt(v);
    const infraTotals = Object.fromEntries(INFRA.map(k => {
      const fs = this.meta.infra[k.kind]?.features || [];
      return [k.kind, fs[0]?.length_m !== undefined ? fs.reduce((a, f) => a + f.length_m, 0) / 1000 : fs.length];
    }));

    const D = this.meta.design;
    const DJ = D?.judged, jt = (hz, k = 'residents_in_zone') => fmt(Math.round(DJ.totals[hz][k]));
    const designNote = this.design && D ? `<p class="note hz-design-note"><b>${fmt(D.moved)}</b> people move: everyone in an H3 hex the worst-case flood touches
        (${fmt(D.moved_from_flood)}), then ${fmt(D.moved_from_wildfire ?? D.moved_from_forest)} from wildfire-zone homes, most exposed first,
        into <b>${D.quarters}</b> new quarters of ${fmt(D.quarter_hexes ?? 0)} whole farmland hexes near rail (${fmt(D.quarters_ha)} ha, ${D.density_per_ha} people/ha), one hexagonal block a hex.
        ${fmt(D.vacated_ha.flood_plain_to_wetland)} ha of flood plain becomes wetland, ${fmt(D.vacated_ha.forest_plots_to_forest)} ha of forest plots return to forest.
        ${DJ ? `PangeAI's own count over the whole design (ref ${esc(DJ.shapes_ref)}, ${DJ.calls} read_sites calls): <b>${jt('flood_river')}</b> residents in the 1-in-500 flood zone
        (today ${fmt(Math.round(DJ.today.flood_river.residents_in_zone))}), <b>${jt('wildfire')}</b> in the wildfire zone (today ${fmt(Math.round(DJ.today.wildfire.residents_in_zone))}).`
        : 'Not yet checked with PangeAI read_sites: estimated from the exports.'}</p>` : '';
    el.innerHTML = `<div class="hz-design" role="group" aria-label="City">
        <button data-design="0" aria-pressed="${!this.design}">Today</button>
        <button data-design="1" aria-pressed="${this.design}">Redesign ${DESIGN_YEAR}</button>
      </div>
      ${designNote}
      <h2>Simulate the Earth</h2>
      <p class="note">Switch hazards on to see what they reach. One flood at a time; with several hazards on, a building shows the first that reaches it.</p>
      <button class="hz-play${this.tour ? ' on' : ''}" data-act="play">${this.tour ? `■ Stop <small>${this.tour.i + 1} / ${this.tour.n}</small>` : '▶ Play simulation'}</button>
      <div class="hz-all">
        <button class="btn" data-act="all">All on</button>
        <button class="btn" data-act="none">All off</button>
        <button class="btn${this.multi ? ' on' : ''}" data-act="multi" aria-pressed="${this.multi}">Count hazards per building</button>
      </div>
      ${this.multi ? `<ul class="hz-legend">${swatches('multi')}</ul>` : ''}
      <div class="hz-list">${SCENARIOS.map(row).join('')}</div>
      <p class="note">Water and fire are simulated: the flood flows from the rivers to JRC's extent; fires start in the forests and spread with fuel, slope and wind. Wind from the west-southwest (Potsdam's prevailing wind; the toolkit has its speed, not its direction).</p>
      ${im ? `<section class="hz-impact"><h3>Impact${ids.length > 1 ? ' of these together' : ''}</h3>
        <dl>
          <dt>Buildings</dt><dd>${fmt(im.buildings)}</dd>
          <dt>Residents (est.)</dt><dd>${fmt(im.residents)}</dd>
          <dt>Floor area</dt><dd>${fmt(im.floor / 1e4)} ha</dd>
          ${INFRA.filter(k => k.unit !== 'area').map(k => `<dt>${esc(k.name)}</dt><dd>${infraVal(k, im.infra[k.kind] || 0)} <small>of ${infraVal(k, infraTotals[k.kind])}</small></dd>`).join('')}
        </dl>
        ${judged ? `<p class="note">Judged residents (check_city, 100 m, receipt ${esc(J.call)}): ${judged}.</p>` : ''}
      </section>` : ''}
      ${this.canalPanelHtml()}
      <section class="hz-infra"><h3>Infrastructure</h3><div class="swatches">${INFRA.map(k => `
        <button class="swatch" data-k="${k.kind}" aria-pressed="${this.infraOn.has(k.kind)}">
          <i style="background:${k.color}"></i><span>${esc(k.name)}</span><span class="n">${k.unit === 'area' ? fmt(infraTotals[k.kind]) : infraVal(k, infraTotals[k.kind])}</span></button>`).join('')}</div></section>
      <section class="hz-none"><h3>Not a hazard here</h3><ul>${this.meta.notHere.map(x => `<li><b>${esc(x.hazard)}</b>: ${esc(x.why)}</li>`).join('')}</ul></section>`;

    this._rerender = rerender;
    const apply = () => { this.recolor(); rerender(); };
    if (!this.canalPre) this.o.onCanalPreview?.(this.canals.minWidth);
    el.querySelector('[data-act=canals]').onclick = () => {
      this.canals.on = !this.canals.on;
      if (this.canals.on) this.canals.residual = true;   // the canals drain the residual water: show it
      this.applyCanals(); rerender();
    };
    el.querySelectorAll('[data-gates]').forEach(b => b.onclick = () => { this.canals.gates = b.dataset.gates; this.o.onDrainage?.({ gates: b.dataset.gates }); rerender(); });
    el.querySelector('#canal-residual').onchange = e => { this.canals.residual = e.target.checked; this.o.onDrainage?.({ residual: e.target.checked }); rerender(); };
    const width = el.querySelector('#canal-width'), depth = el.querySelector('#canal-depth');
    width.oninput = () => {
      this.canals.minWidth = +width.value;
      el.querySelector('#canal-w').textContent = `${width.value} m`;
      this.o.onCanalPreview?.(this.canals.minWidth);
    };
    depth.oninput = () => { this.canals.depth = +depth.value; el.querySelector('#canal-d').textContent = `${depth.value} m`; };
    // carved when the slider is let go (not on every step of a drag)
    width.onchange = depth.onchange = () => { if (this.canals.on) { this.applyCanals(); rerender(); } };
    el.querySelectorAll('.hz-toggle').forEach(b => b.onclick = () => {
      const s = b.dataset.s;
      this.multi = false;
      if (this.active.has(s)) this.active.delete(s);
      else {
        // the floods nest (each return period's zone holds the more frequent ones): one at a time
        if (s.startsWith('flood')) for (const f of ['flood10', 'flood100', 'flood500']) this.active.delete(f);
        this.active.add(s);
      }
      apply();
    });
    el.querySelector('[data-act=all]').onclick = () => { this.multi = false; ['flood500', 'wildfire', 'heat'].forEach(s => this.active.add(s)); INFRA.forEach(k => this.setInfra(k.kind, true)); apply(); };
    el.querySelector('[data-act=none]').onclick = () => { this.multi = false; this.active.clear(); INFRA.forEach(k => this.setInfra(k.kind, false)); apply(); };
    el.querySelector('[data-act=multi]').onclick = () => { this.multi = !this.multi; apply(); };
    el.querySelectorAll('[data-design]').forEach(b => b.onclick = () => { this.setDesign(b.dataset.design === '1'); rerender(); });
    el.querySelector('[data-act=play]').onclick = () => {
      if (this.tour) { this.tour.ctl.abort(); this.tour = null; apply(); return; }
      const ctl = new AbortController();
      this.tour = { ctl, i: 0, n: 1, say: '' };
      playTour({
        hz: this, flyTo: this.o.flyTo, apply, signal: ctl.signal,
        onStep: (i, n, say) => { if (this.tour?.ctl === ctl) Object.assign(this.tour, { i, n, say }); },
      }).finally(() => { if (this.tour?.ctl === ctl) { this.tour = null; apply(); } });
    };
    el.querySelectorAll('.hz-infra .swatch').forEach(b => b.onclick = () => { this.setInfra(b.dataset.k, !this.infraOn.has(b.dataset.k)); rerender(); });
  }
  /** Today or the redesign: the map's year glides past DESIGN_YEAR (vacated buildings sink, new ones rise). */
  setDesign(on) {
    if (on === this.design) return;
    this.design = on;
    this.o.setYear?.(on ? DESIGN_YEAR + 1 : null);
    for (const k of DESIGN_GROUND) this.o.onInfra(k.kind, on);
    this.recolor();
  }
  setInfra(kind, on) {
    on ? this.infraOn.add(kind) : this.infraOn.delete(kind);
    this.o.onInfra(kind, on);
  }

  /** Card rows: every PangeAI value at the building. */
  /**
   * The top of a building's card: what reaches it, one chip a hazard (worst case), its residents today
   * and in the redesign, and what the redesign does with it.
   */
  summary(gid) {
    if (!this.meta) return null;
    const C = this.cols, t = this.meta.thresholds, chips = [];
    if (C.flood_zone[gid] > 0 && C.flood500[gid] > 0) {
      const from = C.flood10[gid] > 0 ? '1-in-10' : C.flood100[gid] > 0 ? '1-in-100' : '1-in-500';
      chips.push({ kind: 'flood', label: 'River flood', value: `${C.flood500[gid].toFixed(1)} m`, note: `from the ${from}-year flood` });
    }
    const k = C.wildfire[gid];
    if (k >= 0) chips.push({ kind: 'fire', label: 'Wildfire', value: this.meta.wildfireClasses[k].replace(/^Homes /, '') });
    const h = C.heat[gid];
    if (h >= t.warm) chips.push({ kind: 'heat', label: 'Heat', value: h >= t.hot ? 'hot spot' : 'warm' });
    const fate = C.design?.[gid] ?? 0;
    return {
      chips, fate,
      fateText: ['Stays in 2031', 'Comes down in 2031: its people move to a new quarter', 'New in 2031: a block in a new quarter'][fate],
      residents: C.residents[gid], residents2031: C.residents_design?.[gid],
    };
  }
  /** Every data value at the building, for the card's fold, and the receipts they come from (listed once). */
  facts(gid) {
    if (!this.meta) return { rows: [], calls: [] };
    const skip = new Set(['residents', 'floor_m2', 'flood_zone', 'wildfire', 'design', 'residents_design', 'hex', 'footprint_m2']);
    const rows = [], calls = new Set();
    for (const c of this.meta.columns) {
      if (skip.has(c.id)) continue;
      const v = this.cols[c.id][gid];
      if (!Number.isFinite(v)) continue;
      if (c.id.startsWith('flood') && !(this.cols.flood_zone[gid] > 0)) continue;
      const unit = c.unit === '0-1' || c.unit === 'share' || c.unit === 'bool' || c.unit === 'class' || !c.unit ? '' : ` ${c.unit}`;
      rows.push([c.name, `${v.toFixed(c.digits)}${esc(unit)}`]);
      if (c.call) calls.add(c.call);
    }
    return { rows, calls: [...calls] };
  }
}
