// Data URLs carry the build's version (`?v=`: the manifest's `version`, else its Last-Modified),
// so browsers (and the static site's service worker) can cache them for good: a rebuilt city
// gets new URLs, an unchanged one is never downloaded twice.
let version = '';
export function setDataVersion(v) { version = v ? encodeURIComponent(v) : ''; }
export function dataVersion() { return version; }
export function dataUrl(u) { return version ? `${u}${u.includes('?') ? '&' : '?'}v=${version}` : u; }

// Static hosting (GitHub Pages) sends .bin and .wasm uncompressed, so the site build publishes
// them gzipped (`name.bin.gz`) and the browser unpacks them. Set from `window.__SITE` (written
// into index.html by build-site.sh); off when the API server does HTTP compression itself.
const SITE = globalThis.__SITE || null;
export const GZ = !!(SITE && SITE.gz && typeof DecompressionStream !== 'undefined');
/** `url` with `.gz` before its query, when the site serves binaries gzipped. */
export function binUrl(url, gz = GZ) { return gz ? url.replace(/(\?|$)/, '.gz$1') : url; }

// The site build also cuts a city's big binaries into pieces (`name.bin.p0.gz`, `.p1.gz`, …: byte
// ranges, each gzipped on its own; index.json `parts`, see build_site.py), so they download side by
// side. {path: [bytes, where piece 1 starts, where piece 2 starts, …]}, the path as the app writes it (dir + file).
let parts = {};
/** A city's `parts` (index.json), its files relative to dir. */
export function setParts(dir, list) { for (const [f, v] of Object.entries(list || {})) parts[dir + f] = v; }
/** All of them, for a worker's setParts('', …). */
export function dataParts() { return parts; }

/** A binary data file's bytes: unpacked as it streams in if it came gzipped (not if the server
 *  already did), from its pieces in parallel if the site has it in pieces. */
export async function fetchBin(url, gz = GZ) {
  const [path, query] = url.split('?');
  const p = gz && parts[path];
  if (p) {
    const [bytes, ...starts] = p, out = new Uint8Array(bytes);
    const q = query ? `?${query}` : '';
    await Promise.all([0, ...starts].map((at, k) => readInto(`${path}.p${k}.gz${q}`, out, at)));
    return out.buffer;
  }
  return new Response(await unpacked(await get(binUrl(url, gz)))).arrayBuffer();
}
async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r;
}
/** One piece, unpacked chunk by chunk straight into out at offset `at`. */
async function readInto(url, out, at) {
  const rd = (await unpacked(await get(url))).getReader();
  for (;;) {
    const { done, value } = await rd.read();
    if (done) return;
    out.set(value, at);
    at += value.length;
  }
}
/** A response's body, through a gunzip stream if it starts with gzip's magic bytes. */
async function unpacked(r) {
  const rd = r.body.getReader();
  let head = await rd.read();
  while (!head.done && head.value.length < 2) {     // the magic bytes may be split over tiny chunks
    const more = await rd.read();
    if (more.done) break;
    const v = new Uint8Array(head.value.length + more.value.length);
    v.set(head.value); v.set(more.value, head.value.length);
    head = { done: false, value: v };
  }
  const body = new ReadableStream({
    start(c) { if (!head.done) c.enqueue(head.value); },
    async pull(c) { const { done, value } = await rd.read(); if (done) c.close(); else c.enqueue(value); },
    cancel(why) { return rd.cancel(why); },
  });
  const b = head.done ? null : head.value;
  return b && b[0] === 0x1f && b[1] === 0x8b ? body.pipeThrough(new DecompressionStream('gzip')) : body;
}
export async function gunzip(buf) {
  const b = new Uint8Array(buf, 0, Math.min(2, buf.byteLength));
  if (b[0] !== 0x1f || b[1] !== 0x8b) return buf;
  return new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}
