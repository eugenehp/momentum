// The H3 hexes (resolution 10, ~66 m edges) the water and fire run on, as the pipeline writes them
// (hex.bin, crates/pipeline/src/hazards.rs hex_grid): PangeAI works in H3 hexes, so the twin's
// simulations do too. Column layout, little-endian, after "HEX1" and u32 n:
//   u64 h3[n], f32 x[n], f32 z[n], f32 corners[n*12], i32 nb[n*6], f32 area[n],
//   f32 d10[n], d100[n], d500[n], f32 fuel[n], u8 source[n], u8 zone[n], u8 quarter[n] (redesign)

export function parseHexGrid(buf) {
  const dv = new DataView(buf);
  if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'HEX1') throw new Error('hex.bin: bad magic');
  const n = dv.getUint32(4, true);
  let at = 8;
  const take = (Type, count) => { const a = new Type(buf.slice(at, at + count * Type.BYTES_PER_ELEMENT)); at += count * Type.BYTES_PER_ELEMENT; return a; };
  const h3 = take(BigUint64Array, n);
  const x = take(Float32Array, n), z = take(Float32Array, n);
  const corners = take(Float32Array, n * 12);
  const nb = take(Int32Array, n * 6);
  const area = take(Float32Array, n);
  const depth = [take(Float32Array, n), take(Float32Array, n), take(Float32Array, n)];
  const fuel = take(Float32Array, n);
  const source = take(Uint8Array, n), zone = take(Uint8Array, n);
  const quarter = at + n <= buf.byteLength ? take(Uint8Array, n) : new Uint8Array(n);
  return { n, h3, x, z, corners, nb, area, depth, fuel, source, zone, quarter };
}

/** Ground heights the meshes need: at each hex's centre and six corners. */
export function sampleGround(hex, ground) {
  const { n, x, z, corners } = hex;
  const centre = new Float32Array(n), corner = new Float32Array(n * 6);
  const g = (a, b) => { const y = ground(a, b); return Number.isFinite(y) ? y : 0; };
  for (let k = 0; k < n; k++) {
    centre[k] = g(x[k], z[k]);
    for (let m = 0; m < 6; m++) corner[k * 6 + m] = g(corners[k * 12 + 2 * m], corners[k * 12 + 2 * m + 1]);
  }
  return { centre, corner };
}

/**
 * Hexes as one mesh: a fan of six triangles each, at `y(k, m)` for corner m (-1 = centre).
 * `want(k)` picks the hexes; normals point up (the ground shading does the rest).
 */
export function hexMesh(hex, want, y) {
  const pos = [], idx = [];
  for (let k = 0; k < hex.n; k++) {
    if (!want(k)) continue;
    const b = pos.length / 3;
    pos.push(hex.x[k], y(k, -1), hex.z[k]);
    for (let m = 0; m < 6; m++) pos.push(hex.corners[k * 12 + 2 * m], y(k, m), hex.corners[k * 12 + 2 * m + 1]);
    for (let m = 0; m < 6; m++) idx.push(b, b + 1 + m, b + 1 + (m + 1) % 6);
  }
  const P = new Float32Array(pos), N = new Float32Array(P.length);
  for (let i = 1; i < N.length; i += 3) N[i] = 1;
  return { pos: P, nrm: N, idx: new Uint32Array(idx) };
}

/**
 * `(x, z) => hex index`, or -1 off the grid: the hex whose centre is nearest (an H3 cell holds the
 * points nearest its centre, up to H3's small distortion), within that hex's corner radius.
 */
export function hexLocator(hex) {
  const { n, x, z, corners } = hex, B = 150;
  let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
  for (let k = 0; k < n; k++) { x0 = Math.min(x0, x[k]); z0 = Math.min(z0, z[k]); x1 = Math.max(x1, x[k]); z1 = Math.max(z1, z[k]); }
  const bx = Math.max(1, Math.ceil((x1 - x0) / B) + 1), bz = Math.max(1, Math.ceil((z1 - z0) / B) + 1);
  const buckets = Array.from({ length: bx * bz }, () => []);
  const r2 = new Float32Array(n);
  for (let k = 0; k < n; k++) {
    buckets[Math.floor((z[k] - z0) / B) * bx + Math.floor((x[k] - x0) / B)].push(k);
    for (let m = 0; m < 6; m++) r2[k] = Math.max(r2[k], (corners[k * 12 + 2 * m] - x[k]) ** 2 + (corners[k * 12 + 2 * m + 1] - z[k]) ** 2);
  }
  return (px, pz) => {
    const ci = Math.floor((px - x0) / B), cj = Math.floor((pz - z0) / B);
    let best = -1, bd = Infinity;
    for (let j = cj - 1; j <= cj + 1; j++) for (let i = ci - 1; i <= ci + 1; i++) {
      if (i < 0 || j < 0 || i >= bx || j >= bz) continue;
      for (const k of buckets[j * bx + i]) { const d = (x[k] - px) ** 2 + (z[k] - pz) ** 2; if (d < bd) { bd = d; best = k; } }
    }
    return best >= 0 && bd <= r2[best] ? best : -1;
  };
}
