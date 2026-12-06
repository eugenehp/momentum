// The scorecard: today against the 2031 redesign, per judged category (Hazard-proof, Smart,
// Sustainable, Bonus), every number with its PangeAI receipts as chips that open the raw reply.
// The data (data/<city>/scorecard.json) is written by scripts/report.py from verified receipts only,
// the same numbers as the README's results.
//
//   import { mountScorecard } from './scorecard.js';
//   mountScorecard(element, url('scorecard.json'))   // resolves once drawn; a missing file draws nothing

const fmt = (v, unit) => {
  if (v == null) return '–';
  const a = Math.abs(v);
  const s = a >= 100 ? Math.round(v).toLocaleString('en-US') : a >= 10 ? v.toFixed(1) : a >= 0.05 || v === 0 ? v.toFixed(a ? 1 : 0) : v.toFixed(2);
  return unit === '%' ? `${s}%` : `${s}${unit ? ` <small>${unit}</small>` : ''}`;
};
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const CSS = `.sc { font-size: 13px; }
.sc h4 { margin: 14px 0 6px; font-size: 12px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.sc h4:first-child { margin-top: 0; }
.sc-row { padding: 6px 0; border-top: 1px solid rgba(0,0,0,.07); }
.sc-what { display: block; margin-bottom: 2px; }
.sc-nums { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.sc-nums b { font-size: 17px; font-weight: 800; letter-spacing: -.01em; }
.sc-was { color: var(--muted); text-decoration: line-through; text-decoration-thickness: 1px; }
.sc-delta { font-size: 11px; font-weight: 700; padding: 0 6px; border-radius: 999px; color: #fff; }
.sc-delta.good { background: #2d8a5b; } .sc-delta.bad { background: #b4232a; }
.sc-bar { height: 4px; border-radius: 2px; background: rgba(0,0,0,.08); margin: 4px 0 2px; position: relative; overflow: hidden; }
.sc-bar i { position: absolute; inset: 0 auto 0 0; background: #2d8a5b; border-radius: 2px; }
.sc-chips { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 3px; }
.sc-chip { font: 600 10.5px/1.6 ui-monospace, SFMono-Regular, Menlo, monospace; padding: 0 6px; border-radius: 999px;
  background: rgba(0,0,0,.06); color: inherit; text-decoration: none; white-space: nowrap; }
.sc-chip:hover { background: rgba(0,0,0,.14); }
.sc-note { color: var(--muted); font-size: 11.5px; }
.sc-foot { margin-top: 10px; font-size: 11.5px; color: var(--muted); }
.sc-foot a { color: inherit; }`;

function style() {
  if (document.getElementById('scorecard-css')) return;
  const st = document.createElement('style');
  st.id = 'scorecard-css'; st.textContent = CSS;
  document.head.append(st);
}

function chips(ids, R) {
  const shown = ids.slice(0, 3).map(c => {
    const r = R[c] || {};
    return `<a class="sc-chip" href="${esc(r.raw || '#')}" target="_blank" rel="noopener" title="${esc(`${r.tool || ''}: ${r.what || ''}${r.verified ? ' (re-run: same receipt)' : ''}`)}">${r.verified ? '✓ ' : ''}${c.slice(0, 8)}</a>`;
  });
  if (ids.length > 3) shown.push(`<span class="sc-chip" title="${esc(ids.slice(3).join(', '))}">+${ids.length - 3}</span>`);
  return shown.join('');
}

function row(r, R) {
  const has = r.today != null;
  const ch = has && r.today ? (r.plan - r.today) / r.today : null;
  const good = ch == null ? null : r.better === 'lower' ? ch < 0 : ch > 0;
  const delta = ch == null ? '' : `<span class="sc-delta ${good ? 'good' : 'bad'}">${ch > 0 ? '+' : '−'}${Math.abs(ch * 100) >= 99.95 && r.plan < 0.5 ? '100' : Math.abs(ch * 100).toFixed(Math.abs(ch) < 0.1 ? 1 : 0)}%</span>`;
  // for "lower is better", the bar shows what is left of today's exposure
  const bar = has && r.better === 'lower' && r.today ? `<div class="sc-bar" title="left of today"><i style="width:${Math.max(0.5, Math.min(100, 100 * r.plan / r.today)).toFixed(1)}%"></i></div>` : '';
  return `<div class="sc-row"><span class="sc-what">${esc(r.what)}</span>
    <div class="sc-nums">${has ? `<span class="sc-was">${fmt(r.today, r.unit)}</span> →` : ''} <b>${fmt(r.plan, r.unit)}</b> ${delta}</div>
    ${bar}${r.note ? `<div class="sc-note">${esc(r.note)}</div>` : ''}
    <div class="sc-chips">${chips(r.receipts || [], R)}</div></div>`;
}

/** Draw the scorecard into el. */
export async function mountScorecard(el, url) {
  if (!el) return;
  let d;
  try { d = await fetch(url).then(r => (r.ok ? r.json() : null)); } catch { d = null; }
  if (!d) { el.hidden = true; return; }
  style();
  const cats = [...new Set(d.rows.map(r => r.cat))];
  el.innerHTML = `<div class="sc">${cats.map(c => `<h4>${esc(c)}</h4>${d.rows.filter(r => r.cat === c).map(r => row(r, d.receipts)).join('')}`).join('')}
    <p class="sc-foot">Today → 2031. Plan saved as shapes ref <code>${esc(d.shapes_ref)}</code>; ✓ = re-run, same receipt back.
    <a href="${esc(d.receipts_log)}" target="_blank" rel="noopener">Every receipt, step by step</a></p></div>`;
  el.hidden = false;
}
