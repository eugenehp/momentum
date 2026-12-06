// The bonus model's finds on the map and in a panel (data: model/twin_finds.py -> model/finds.{bin,json}).
//
// On the map: every find the model reports in a hazard zone, filled on the ground in its confidence
// band, over any basemap; the picked one outlined in yellow so the image inside shows. A confidence
// slider redraws them live. In the panel: the model's scorecard (held-out precision and recall, how
// many finds independent data confirms, at the slider's threshold), a card per find with what it
// claims and its receipts, buttons to see it as the model did (Sentinel-2) or as it is (aerial
// photo), and "Judge 10": ten random finds in turn, the way the judges check them.
import { dataUrl, fetchBin } from './dataurl.js';

export const FIND_BUCKETS = [
  { id: 'b95', min: 0.95, color: '#c2008f', name: '≥ 0.95' },
  { id: 'b90', min: 0.90, color: '#ff2bc6', name: '0.90–0.95' },
  { id: 'b85', min: 0.85, color: '#ff7ad9', name: '0.85–0.90' },
  { id: 'b80', min: 0, color: '#ffbdea', name: 'under 0.85' },
];
export const FIND_SELECTED = '#ffd400';
const ZONE_NAMES = { flood_river: 'river flood 1-in-500', wildfire: 'wildfire' };

/** Parse model/finds.bin: two sections (fill, outline), each { vs, is, xz, idx } (see twin_finds.py). */
function parseFinds(buf) {
  const h = new DataView(buf);
  if (h.getUint32(0, true) !== 0x31444e46) throw new Error('finds.bin: not FND1');
  const n = h.getUint32(4, true);
  let o = 8;
  const section = () => {
    const nV = h.getUint32(o, true), nI = h.getUint32(o + 4, true); o += 8;
    const vs = new Uint32Array(buf, o, n + 1); o += 4 * (n + 1);
    const is = new Uint32Array(buf, o, n + 1); o += 4 * (n + 1);
    const xz = new Float32Array(buf, o, nV * 2); o += 8 * nV;
    const idx = new Uint32Array(buf, o, nI); o += 4 * nI;
    return { vs, is, xz, idx };
  };
  return { n, fill: section(), outline: section() };
}

/** An SFL1 mesh (terrain.js loadPolys) of some finds from one section, as a blob URL. */
function sfl1(sec, ks) {
  let nV = 0, nI = 0;
  for (const k of ks) { nV += sec.vs[k + 1] - sec.vs[k]; nI += sec.is[k + 1] - sec.is[k]; }
  const buf = new ArrayBuffer(12 + 8 * nV + 4 * nI), h = new DataView(buf);
  h.setUint32(0, 0x314c4653, true); h.setUint32(4, nV, true); h.setUint32(8, nI, true);
  const xz = new Float32Array(buf, 12, nV * 2), idx = new Uint32Array(buf, 12 + 8 * nV, nI);
  let v = 0, i = 0;
  for (const k of ks) {
    const v0 = sec.vs[k], v1 = sec.vs[k + 1];
    xz.set(sec.xz.subarray(v0 * 2, v1 * 2), v * 2);
    for (let j = sec.is[k]; j < sec.is[k + 1]; j++) idx[i++] = sec.idx[j] + v;
    v += v1 - v0;
  }
  return URL.createObjectURL(new Blob([buf]));
}

export class ModelFinds {
  /**
   * @param {object} o  dir (city data dir), groundAsk (the ground worker's request), gfx, flyTo,
   *   groundPoint (client x, y -> city { x, z } on the ground), setBasemap, basemap (-> current id),
   *   hasBasemap (id -> bool), esc, el (the panel element), toggle (its button)
   */
  constructor(o) {
    Object.assign(this, o);
    this.on = false; this.min = 0.8; this.sel = -1; this.tour = null;
    this.ready = false; this.drawn = null; this.busy = Promise.resolve();
  }

  async load() {
    const [j, buf] = await Promise.all([
      fetch(dataUrl(this.dir + 'model/finds.json')).then(r => r.ok ? r.json() : null),
      fetchBin(dataUrl(this.dir + 'model/finds.bin')).catch(() => null),
    ]);
    if (!j || !buf) return false;
    this.meta = j.meta; this.finds = j.finds; this.geo = parseFinds(buf);
    this.byId = new Map(this.finds.map((f, k) => [f.id, k]));
    this.min = Math.min(...this.finds.map(f => f.conf));
    this.floor = Math.floor(this.min * 100) / 100;
    this.toggle.hidden = false;
    this.toggle.onclick = () => this.show(!this.on);
    return true;
  }

  /** Once the ground polygons are in (the worker answers one 'polys' request at a time). */
  start() { this.ready = true; if (this.on) this.redraw(); }

  show(on) {
    this.on = on;
    this.toggle.setAttribute('aria-pressed', String(on));
    this.el.hidden = !on;
    this.legend.hidden = on || !this.legendHadSet();   // the panel says it all
    if (!on) { this.stopTour(); this.pick(-1); }
    this.fills();
    if (on) { this.render(); this.redraw(); }
  }

  /** The fills show while no find is picked: a picked one is outlined over the image, which must show to be checked. */
  fills() { for (const b of FIND_BUCKETS) this.gfx.setVisible(`poly:find_${b.id}`, this.on && this.sel < 0); }

  /** The finds at or over the threshold. */
  shown() { return this.finds.map((f, k) => k).filter(k => this.finds[k].conf >= this.min); }

  /** Redraw the fills for the threshold, one mesh per confidence band (queued: one request at a time). */
  redraw() {
    if (!this.ready || !this.on) return;
    const key = this.min.toFixed(3);
    if (this.drawn === key) return;
    this.drawn = key;
    const ks = this.shown();
    this.busy = this.busy.then(async () => {
      if (this.drawn !== key) return;   // the slider moved on
      const jobs = FIND_BUCKETS.map((b, i) => {
        const hi = i ? FIND_BUCKETS[i - 1].min : Infinity;
        const mine = ks.filter(k => this.finds[k].conf >= b.min && this.finds[k].conf < hi);
        return { name: `find_${b.id}`, url: sfl1(this.geo.fill, mine), minY: -Infinity, sub: true, mat: `find_${b.id}`, hidden: !this.on || this.sel >= 0, id: `poly:find_${b.id}`, gz: false };
      });
      await this.groundAsk('polys', { jobs });
      jobs.forEach(j => URL.revokeObjectURL(j.url));
    });
  }

  /** Select find k (-1: none): its yellow outline on the map and its card in the panel. */
  pick(k) {
    this.sel = k;
    this.fills();
    if (k < 0) { this.gfx.setVisible('poly:find_sel', false); this.render(); return; }
    const url = sfl1(this.geo.outline, [k]);
    this.busy = this.busy.then(async () => {
      await this.groundAsk('polys', { jobs: [{ name: 'find_sel', url, minY: -Infinity, sub: true, mat: 'find_sel', hidden: this.sel !== k, id: 'poly:find_sel', gz: false }] });
      URL.revokeObjectURL(url);
      if (this.sel === k) this.gfx.setVisible('poly:find_sel', true);
    });
    this.render();
  }

  /** Fly to find k and select it. */
  go(k, seconds = 2.5) {
    const f = this.finds[k];
    this.pick(k);
    return this.flyTo({ x: f.x, z: f.z, distance: Math.max(1100, f.r * 12), elevation: 62 }, seconds);
  }

  /** A click on the map: the shown find under it, if any (true: handled). */
  clickAt(cx, cy) {
    if (!this.on) return false;
    const p = this.groundPoint(cx, cy);
    if (!p) return false;
    const { vs, is, xz, idx } = this.geo.fill;
    for (const k of this.shown()) {
      const f = this.finds[k];
      if (Math.hypot(p.x - f.x, p.z - f.z) > f.r * 1.5 + 20) continue;
      for (let j = is[k]; j < is[k + 1]; j += 3) {
        const a = (vs[k] + idx[j]) * 2, b = (vs[k] + idx[j + 1]) * 2, c = (vs[k] + idx[j + 2]) * 2;
        const s = (x0, z0, x1, z1) => (x1 - x0) * (p.z - z0) - (z1 - z0) * (p.x - x0);
        const d1 = s(xz[a], xz[a + 1], xz[b], xz[b + 1]), d2 = s(xz[b], xz[b + 1], xz[c], xz[c + 1]), d3 = s(xz[c], xz[c + 1], xz[a], xz[a + 1]);
        if (!((d1 < 0 || d2 < 0 || d3 < 0) && (d1 > 0 || d2 > 0 || d3 > 0))) { this.stopTour(); this.pick(k); return true; }
      }
    }
    return false;
  }

  /** Judge 10: ten finds in turn (random from those shown, or the report's own sample). */
  startTour(fromReport) {
    let ks;
    if (fromReport) ks = this.meta.judge_sample.map(id => this.byId.get(id)).filter(k => k !== undefined);
    else {
      const pool = this.shown();
      for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [pool[i], pool[j]] = [pool[j], pool[i]]; }
      ks = pool.slice(0, 10);
    }
    if (!ks.length) return;
    this.tour = { ks, i: 0, fromReport };
    if (this.basemap() === 'map') this.setBasemap('satellite');   // the judges check against the imagery
    this.go(ks[0]);
  }
  step(d) {
    const t = this.tour;
    if (!t) return;
    t.i = (t.i + d + t.ks.length) % t.ks.length;
    this.go(t.ks[t.i]);
  }
  stopTour() { this.tour = null; }

  // ---------- the panel ----------
  stats(ks) {
    const z = { flood_river: 0, wildfire: 0 };
    let ov = 0, either = 0, ha = 0;
    for (const k of ks) {
      const f = this.finds[k];
      for (const n of f.zones) z[n] = (z[n] || 0) + 1;
      if (f.ov > 0) ov++;
      if (f.ov > 0 || f.ghsl > 0) either++;
      ha += f.area;
    }
    return { n: ks.length, z, ov, either, ha };
  }

  render() {
    const esc = this.esc, m = this.meta, ks = this.shown(), s = this.stats(ks);
    const pct = (a, b) => b ? `${Math.round(100 * a / b)}%` : '–';
    const held = m.held_out || {}, pc = held.per_class || {};
    const bar = v => `<span class="mf-bar"><i style="width:${Math.round(100 * v)}%"></i></span>`;
    const f = this.sel >= 0 ? this.finds[this.sel] : null, t = this.tour;
    const view = id => `<button data-v="${id}" aria-pressed="${this.basemap() === id}"${this.hasBasemap(id) || id === 'satellite' ? '' : ' disabled'}>`;
    const overview = `
      <header><b>Bonus model</b><span>built-up land in the hazard zones, from Sentinel-2 alone</span><button class="mf-close" aria-label="Close">×</button></header>
      <div class="mf-stats">
        <div><b>${s.n.toLocaleString('en')}</b><small>finds at ≥ ${this.min.toFixed(2)}</small></div>
        <div><b>${pct(s.ov, s.n)}</b><small>hold an Overture building</small></div>
        <div><b>${pct(s.either, s.n)}</b><small>building or GHSL built-up</small></div>
      </div>
      <div class="mf-zones">${Object.entries(s.z).map(([n, c]) => `<span class="mf-chip mf-${n}">${esc(ZONE_NAMES[n] || n)} <b>${c}</b></span>`).join('')}<span class="mf-chip">${s.ha.toFixed(0)} ha</span></div>
      <label class="mf-slider">Confidence ≥ <output>${this.min.toFixed(2)}</output>
        <input type="range" min="${this.floor}" max="0.99" step="0.01" value="${this.min.toFixed(2)}"></label>
      <ul class="mf-legend">${FIND_BUCKETS.map(b => `<li><i style="background:${b.color}"></i>${esc(b.name)}</li>`).join('')}<li><i style="background:${FIND_SELECTED}"></i>picked</li></ul>
      <details class="mf-held"><summary>Held-out test: <b>${pct(held.accuracy || 0, 1)}</b> of ${(held.pixels || 0).toLocaleString('en')} pixels right</summary>
        <table>${Object.entries(pc).map(([n, c]) => `<tr><th>${esc(n)}</th><td>precision ${bar(c.precision)} ${pct(c.precision, 1)}</td><td>recall ${bar(c.recall)} ${pct(c.recall, 1)}</td></tr>`).join('')}</table>
        <small>On 1 km blocks the model never saw. Teacher: ${esc(m.labels || '')}.</small></details>
      <div class="mf-actions"><button data-a="tour">▶ Judge 10</button>${m.judge_sample?.length ? '<button data-a="report">The report’s 10</button>' : ''}</div>`;
    const card = f ? `<section class="mf-card">
        <button class="mf-unpick" data-a="unpick" aria-label="Back to all finds">‹ All finds</button>
        <div class="mf-card-head"><b>${esc(f.id)}</b><span>${esc(f.cls)}</span>${t ? `<span class="mf-tour">${t.fromReport ? 'report sample' : 'judge'} ${t.i + 1} / ${t.ks.length}</span>` : ''}</div>
        <div class="mf-conf">confidence ${bar(f.conf)} <b>${f.conf.toFixed(2)}</b></div>
        <dl><dt>Area</dt><dd>${f.area.toFixed(2)} ha</dd>
          <dt>In the zone of</dt><dd>${f.zones.map(n => `<span class="mf-chip mf-${n}">${esc(ZONE_NAMES[n] || n)}</span>`).join(' ')}</dd>
          <dt>Overture buildings</dt><dd>${f.ov} ${f.ov > 0 ? '<span class="mf-ok">✓ confirmed</span>' : ''}</dd>
          <dt>GHSL built-up</dt><dd>${Math.round(f.ghsl)} m² per ha ${f.ov === 0 && f.ghsl > 0 ? '<span class="mf-ok">✓ confirmed</span>' : ''}</dd></dl>
        ${f.ov === 0 && f.ghsl === 0 ? '<p class="mf-no">✗ No independent data confirms this find: check it against the aerial photo.</p>' : ''}
        <div class="mf-view">See it: ${view('s2_2025')}as the model did</button>${view('satellite')}as it is (aerial)</button>${view('finds')}with the zones</button></div>
        <small>Sentinel-2 ${esc(m.scene?.date || '')}, receipt <code>${esc(m.receipts.scene)}</code>; zones, receipt <code>${esc(m.receipts.hazards)}</code></small>
        ${t ? '<div class="mf-nav"><button data-a="prev">‹ Previous</button><button data-a="next">Next ›</button></div>' : ''}
      </section>` : '';
    // a picked find's card comes first, so it is in view; the scorecard follows
    this.el.innerHTML = f ? card + overview : overview + '<p class="mf-hint">Click a find on the map, or run Judge 10.</p>';
    this.el.querySelector('.mf-close').onclick = () => this.show(false);
    const range = this.el.querySelector('input[type=range]'), out = this.el.querySelector('.mf-slider output');
    range.oninput = () => { out.textContent = (+range.value).toFixed(2); };
    range.onchange = () => { this.min = +range.value; if (this.sel >= 0 && this.finds[this.sel].conf < this.min) this.pick(-1); this.render(); this.redraw(); };
    this.el.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { this.setBasemap(b.dataset.v); this.render(); });
    this.el.querySelectorAll('[data-a]').forEach(b => b.onclick = () => {
      const a = b.dataset.a;
      if (a === 'tour' || a === 'report') this.startTour(a === 'report');
      else if (a === 'unpick') { this.stopTour(); this.pick(-1); }
      else this.step(a === 'next' ? 1 : -1);
    });
  }
}
