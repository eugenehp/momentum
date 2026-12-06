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
