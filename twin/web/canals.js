// Streets into canals: the streets at least as wide as the user asks become channels carved into
// the terrain grid (terrain.js `cut`), so the drawn ground has them and the flood fluid finds them
// there (flood-sim.js setCanals reads its storage from the carved cells, not from the streets).
//
// Streets come from the pipeline (streets.bin, crates/pipeline/src/streets.rs): OSM centrelines with
// a carriageway width (tagged, else lanes × lane width, else the class's usual lanes). A canal is as
// wide as the carriageway and `depth` deep, its bed following the street's slope.
//
// The grid has a 10 m cell, wider than most canals, so each cell is lowered by depth × the share of
// its 10 × 10 m that the canal covers (16 samples a cell). The carved volume in the grid is then the
// canals' true volume, and a narrow canal shows as a shallower trough 10 m wide.
// Runs in the ground worker (terrain-worker.js).

/** Class names, in the order of the class byte (streets.rs CLASSES). */
export const STREET_CLASSES = ['motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary',
  'secondary_link', 'tertiary', 'tertiary_link', 'unclassified', 'residential', 'living_street', 'service', 'pedestrian'];

/** Parse streets.bin ('STR1'; see pipeline FORMAT.md "Streets"). */
export function parseStreets(buf) {
  const dv = new DataView(buf);
  if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'STR1') throw new Error('streets.bin: bad magic');
  const n = dv.getUint32(4, true), np = dv.getUint32(8, true);
  let at = 12;
  const take = (Type, count) => { const a = new Type(buf.slice(at, at + count * Type.BYTES_PER_ELEMENT)); at += count * Type.BYTES_PER_ELEMENT; return a; };
  const start = take(Uint32Array, n + 1), width = take(Float32Array, n), pts = take(Float32Array, np * 2);
  const cls = take(Uint8Array, n), src = take(Uint8Array, n);
  const length = new Float32Array(n);
  for (let w = 0; w < n; w++) for (let p = start[w]; p < start[w + 1] - 1; p++) length[w] += Math.hypot(pts[2 * p + 2] - pts[2 * p], pts[2 * p + 3] - pts[2 * p + 1]);
  return { n, start, width, pts, cls, src, length };
}

/** The ways at least `minWidth` metres wide, with their length in km (total and by width source). */
export function selectStreets(S, minWidth) {
  const ways = [], km = [0, 0, 0];
  for (let w = 0; w < S.n; w++) if (S.width[w] >= minWidth) { ways.push(w); km[S.src[w]] += S.length[w] / 1000; }
  return { ways, km: km[0] + km[1] + km[2], kmBySource: km };
}

/**
 * Carve the canals of `ways` into terrain T: sets T.cut (metres a cell is lowered; null for none)
 * and returns the tiles whose ground changed (the ones the previous canals touched too), the carved
 * cells, and the canals' volume (m³) and plan area (m²) as the grid holds them.
 */
export function carve(T, S, ways, depth) {
  const { nx, nz, cell: C, x0, z0 } = T, tc = T.meta.tileCells || 256;
  const before = T.cutCells || new Int32Array(0);
  const mask = new Uint16Array(nx * nz);   // which of a cell's 4 × 4 samples a canal covers
  const touched = [];
  for (const w of ways) {
    const hw = S.width[w] / 2, hw2 = hw * hw, reach = hw + C * Math.SQRT1_2;
    for (let p = S.start[w]; p < S.start[w + 1] - 1; p++) {
      const ax = S.pts[2 * p], az = S.pts[2 * p + 1], bx = S.pts[2 * p + 2], bz = S.pts[2 * p + 3];
      const dx = bx - ax, dz = bz - az, l2 = dx * dx + dz * dz;
      const dist2 = (px, pz) => {
        const t = l2 > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / l2)) : 0;
        return (px - ax - t * dx) ** 2 + (pz - az - t * dz) ** 2;
      };
      const i0 = Math.max(0, Math.floor((Math.min(ax, bx) - reach - x0) / C)), i1 = Math.min(nx - 1, Math.ceil((Math.max(ax, bx) + reach - x0) / C));
      const j0 = Math.max(0, Math.floor((Math.min(az, bz) - reach - z0) / C)), j1 = Math.min(nz - 1, Math.ceil((Math.max(az, bz) + reach - z0) / C));
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        const cx = x0 + i * C, cz = z0 + j * C;
        if (dist2(cx, cz) > reach * reach) continue;
        const k = j * nx + i;
        let m = mask[k];
        if (m === 0xffff) continue;
        for (let s = 0; s < 16; s++) {
          if (m & (1 << s)) continue;
          const sx = cx + ((s & 3) + 0.5) / 4 * C - C / 2, sz = cz + ((s >> 2) + 0.5) / 4 * C - C / 2;
          if (dist2(sx, sz) <= hw2) m |= 1 << s;
        }
        if (m && !mask[k]) touched.push(k);
        mask[k] = m;
      }
    }
  }
  let volume = 0, area = 0;
  const cut = touched.length ? (T.cut && T.cut.length === nx * nz ? T.cut.fill(0) : new Float32Array(nx * nz)) : null;
  for (const k of touched) {
    let m = mask[k], bits = 0;
    while (m) { m &= m - 1; bits++; }
    if (Number.isNaN(T.at(k % nx, (k / nx) | 0, true))) continue;   // no ground surveyed here
    cut[k] = depth * bits / 16;
    volume += cut[k] * C * C;
    area += bits / 16 * C * C;
  }
  T.cut = cut;
  T.cutCells = Int32Array.from(touched);
  // tiles share their edge vertices (overlap 1): a cell on a tile edge belongs to both
  const tileOf = new Map(T.meta.tiles.map((t, k) => [`${t.i0 / tc}_${t.j0 / tc}`, k]));
  const tiles = new Set();
  for (const list of [before, T.cutCells]) for (const k of list) {
    const i = k % nx, j = (k / nx) | 0, ti = Math.floor(i / tc), tj = Math.floor(j / tc);
    for (const a of i % tc === 0 && ti > 0 ? [ti, ti - 1] : [ti]) for (const b of j % tc === 0 && tj > 0 ? [tj, tj - 1] : [tj]) {
      const t = tileOf.get(`${a}_${b}`);
      if (t !== undefined) tiles.add(t);
    }
  }
  return { tiles: [...tiles], cells: T.cutCells, volume, area };
}

/**
 * What the flood fluid needs from the carved terrain, per H3 hex: the water the canals in it hold
 * (`V`, m³: the carved volume of its cells) and, per hex edge, the width of canal crossing it (`W`,
 * m: where a canal leads from one hex into the next, water can flow along it below the ground).
 */
export function hexCanals(hex, locate, T, S, ways) {
  const { n, nb } = hex, { nx, cell: C, x0, z0 } = T;
  const V = new Float64Array(n), W = new Float32Array(n * 6);
  for (const k of T.cutCells || []) {
    if (!T.cut[k]) continue;
    const h = locate(x0 + (k % nx) * C, z0 + ((k / nx) | 0) * C);
    if (h >= 0) V[h] += T.cut[k] * C * C;
  }
  for (const w of ways) {
    const seen = new Set();
    let prev = -1;
    for (let p = S.start[w]; p < S.start[w + 1] - 1; p++) {
      const ax = S.pts[2 * p], az = S.pts[2 * p + 1], bx = S.pts[2 * p + 2], bz = S.pts[2 * p + 3];
      const steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / 2));   // every 2 m
      for (let s = p === S.start[w] ? 0 : 1; s <= steps; s++) {
        const h = locate(ax + (bx - ax) * s / steps, az + (bz - az) * s / steps);
        if (h >= 0 && prev >= 0 && h !== prev) {
          const m = nb.subarray(prev * 6, prev * 6 + 6).indexOf(h);
          if (m >= 0 && !seen.has(prev * 6 + m)) {
            seen.add(prev * 6 + m);
            W[prev * 6 + m] += S.width[w];
            const q = nb.subarray(h * 6, h * 6 + 6).indexOf(prev);
            if (q >= 0) { seen.add(h * 6 + q); W[h * 6 + q] += S.width[w]; }
          }
        }
        prev = h;
      }
    }
  }
  return { V: Float32Array.from(V), W };
}

/**
 * The canals as a ground layer: a ribbon as wide as each canal along its centreline, every 5 m,
 * draped on the carved terrain (mitred at bends, the miter capped as in the pipeline's streets).
 */
export function canalRibbons(S, ways, T) {
  const pos = [], idx = [];
  for (const w of ways) {
    const hw = S.width[w] / 2, line = [];
    for (let p = S.start[w]; p < S.start[w + 1] - 1; p++) {
      const ax = S.pts[2 * p], az = S.pts[2 * p + 1], bx = S.pts[2 * p + 2], bz = S.pts[2 * p + 3];
      const steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / 5));
      for (let s = p === S.start[w] ? 0 : 1; s <= steps; s++) line.push([ax + (bx - ax) * s / steps, az + (bz - az) * s / steps]);
    }
    if (line.length < 2) continue;
    const unit = (a, b) => { const dx = b[0] - a[0], dz = b[1] - a[1], l = Math.hypot(dx, dz) || 1e-9; return [-dz / l, dx / l]; };
    const base = pos.length / 3;
    for (let i = 0; i < line.length; i++) {
      const a = i > 0 ? unit(line[i - 1], line[i]) : unit(line[0], line[1]);
      const b = i + 1 < line.length ? unit(line[i], line[i + 1]) : a;
      let mx = a[0] + b[0], mz = a[1] + b[1];
      const ml = Math.hypot(mx, mz);
      if (ml < 1e-6) { mx = a[0]; mz = a[1]; } else { mx /= ml; mz /= ml; }
      const k = Math.min(hw / Math.max(0.4, mx * a[0] + mz * a[1]), 2.5 * hw);
      for (const sgn of [1, -1]) {
        const x = line[i][0] + sgn * mx * k, z = line[i][1] + sgn * mz * k;
        const y = T.sample(x, z);
        pos.push(x, Number.isFinite(y) ? y : 0, z);
      }
    }
    for (let i = 0; i < line.length - 1; i++) {
      const l0 = base + 2 * i, r0 = l0 + 1, l1 = l0 + 2, r1 = l0 + 3;
      idx.push(l0, r0, r1, l0, r1, l1);
    }
  }
  const P = new Float32Array(pos), N = new Float32Array(P.length);
  for (let i = 1; i < N.length; i += 3) N[i] = 1;
  return { pos: P, nrm: N, idx: new Uint32Array(idx) };
}
