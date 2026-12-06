// Traffic on the pontoon streets. The streets that turn into canals (canals.js) are floating
// pontoons. In street mode they are raised to street level and locked there, and cars drive on
// them. In channel mode they are lowered into channels, and boats float in them. When a wildfire
// is on in channel mode, water sprayers along the channels throw water onto the land beside them.
//
// Vehicles drive along the street centrelines (streets.bin) on the right-hand side, at real
// speeds. At a street's end each one takes another street that meets there, or turns round if
// there is none. They are drawn only near the camera: they are a few metres long, so from further
// away they would be under a pixel. Seeded, so every run starts the same way.
// Runs in the ground worker (terrain-worker.js).

export const CAR_MATS = ['car0', 'car1', 'car2', 'car3'];
const KINDS = {
  car: { every: 60, max: 2500, speed: [8, 14], lane: 0.25 },    // one car per 60 m of street; 30-50 km/h
  boat: { every: 140, max: 1200, speed: [1.5, 3.5], lane: 0.22 }, // one boat per 140 m of channel; 5-12 km/h
};
const SPRAY_EVERY = 60;    // m between sprayers along a channel, alternating sides
const SPRAY_REACH = 16;    // m a jet throws
const SPRAY_TOP = 4.5;     // m: the top of a jet's arc above the ground

function mulberry32(a) {
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

/** Growing vertex / index lists for one mesh. */
export class Builder {
  constructor() { this.pos = []; this.nrm = []; this.idx = []; }
  get verts() { return this.pos.length / 3; }
  /** A vertical prism: polygon `pts` ([[x, z], …], convex) from y to y + h, its top and sides (no bottom). */
  prism(pts, y, h) {
    const n = pts.length, top = y + h;
    let cx = 0, cz = 0;
    for (const [x, z] of pts) { cx += x / n; cz += z / n; }
    let b = this.verts;
    for (const [x, z] of pts) { this.pos.push(x, top, z); this.nrm.push(0, 1, 0); }
    for (let k = 1; k < n - 1; k++) this.idx.push(b, b + k, b + k + 1);
    for (let k = 0; k < n; k++) {
      const [ax, az] = pts[k], [bx, bz] = pts[(k + 1) % n];
      const l = Math.hypot(bx - ax, bz - az) || 1;
      let nx = (bz - az) / l, nz = -(bx - ax) / l;
      if (nx * ((ax + bx) / 2 - cx) + nz * ((az + bz) / 2 - cz) < 0) { nx = -nx; nz = -nz; }   // outward
      b = this.verts;
      this.pos.push(ax, y, az, bx, y, bz, bx, top, bz, ax, top, az);
      for (let c = 0; c < 4; c++) this.nrm.push(nx, 0, nz);
      this.idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
    }
  }
  /** A box `len` long (along ux, uz), `wid` wide, centred `off` m ahead of (x, z). */
  box(x, z, ux, uz, len, wid, y, h, off = 0) {
    const rx = -uz, rz = ux, l = len / 2, w = wid / 2, cx = x + ux * off, cz = z + uz * off;
    this.prism([[cx + ux * l + rx * w, cz + uz * l + rz * w], [cx + ux * l - rx * w, cz + uz * l - rz * w],
      [cx - ux * l - rx * w, cz - uz * l - rz * w], [cx - ux * l + rx * w, cz - uz * l + rz * w]], y, h);
  }
  done() {
    if (!this.idx.length) return null;
    return { pos: new Float32Array(this.pos), nrm: new Float32Array(this.nrm), idx: new Uint32Array(this.idx) };
  }
}

export class Traffic {
  /**
   * @param S     parsed streets.bin (canals.js parseStreets)
   * @param ways  the pontoon streets (way indices into S)
   * @param kind  'car' (street mode) or 'boat' (channel mode)
   */
  constructor(S, ways, kind) {
    this.S = S; this.ways = ways; this.kind = kind; this.t = 0;
    const K = this.K = KINDS[kind], W = ways.length;
    // each way's length along its points
    this.cum = []; this.len = new Float32Array(W);
    const wc = new Float64Array(W + 1);
    for (let wi = 0; wi < W; wi++) {
      const w = ways[wi], a = S.start[w], b = S.start[w + 1], c = new Float32Array(Math.max(1, b - a));
      for (let p = a + 1; p < b; p++) c[p - a] = c[p - a - 1] + Math.hypot(S.pts[2 * p] - S.pts[2 * p - 2], S.pts[2 * p + 1] - S.pts[2 * p - 1]);
      this.cum.push(c);
      this.len[wi] = c[c.length - 1];
      wc[wi + 1] = wc[wi] + this.len[wi];
    }
    // where ways meet: their end points, to the metre. node[wi*2 + end] -> junction; adj[junction] -> [wi*2 + end]
    const ids = new Map();
    this.node = new Int32Array(W * 2); this.adj = [];
    for (let wi = 0; wi < W; wi++) for (const end of [0, 1]) {
      const w = ways[wi], p = end ? S.start[w + 1] - 1 : S.start[w];
      const key = `${Math.round(S.pts[2 * p])},${Math.round(S.pts[2 * p + 1])}`;
      let id = ids.get(key);
      if (id === undefined) { id = this.adj.length; ids.set(key, id); this.adj.push([]); }
      this.node[wi * 2 + end] = id;
      this.adj[id].push(wi * 2 + end);
    }
    // vehicles, spread over the streets by length
    const L = wc[W], n = this.n = L > 0 ? Math.min(K.max, Math.floor(L / K.every)) : 0;
    this.vw = new Int32Array(n); this.vs = new Float32Array(n); this.vd = new Int8Array(n);
    this.vv = new Float32Array(n); this.vc = new Uint8Array(n);
    const rnd = this.rnd = mulberry32(kind === 'car' ? 7 : 11);
    for (let i = 0; i < n; i++) {
      const t = rnd() * L;
      let lo = 0, hi = W - 1;   // the last way that starts at or before t: one of non-zero length
      while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (wc[mid] <= t) lo = mid; else hi = mid - 1; }
      this.vw[i] = lo; this.vs[i] = Math.min(this.len[lo], t - wc[lo]);
      this.vd[i] = rnd() < 0.5 ? 1 : -1;
      this.vv[i] = K.speed[0] + rnd() * (K.speed[1] - K.speed[0]);
      this.vc[i] = Math.floor(rnd() * CAR_MATS.length);
    }
    // sprayers along the channels (drawn only in a wildfire): [x, z, outward x, outward z, phase]
    this.sprayers = [];
    if (kind === 'boat') {
      for (let wi = 0; wi < W; wi++) {
        const hw = S.width[ways[wi]] / 2;
        for (let s = SPRAY_EVERY / 2, side = 1; s < this.len[wi]; s += SPRAY_EVERY, side = -side) {
          const p = this.at(wi, s);
          const ox = -p.uz * side, oz = p.ux * side;
          this.sprayers.push([p.x + ox * (hw + 0.6), p.z + oz * (hw + 0.6), ox, oz, rnd() * 6.283]);
        }
      }
    }
  }

  /** Point and direction `s` m along way wi. */
  at(wi, s) {
    const c = this.cum[wi], a = this.S.start[this.ways[wi]], P = this.S.pts;
    let lo = 0, hi = Math.max(0, c.length - 2);
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (c[mid] <= s) lo = mid; else hi = mid - 1; }
    const p = a + lo, ax = P[2 * p], az = P[2 * p + 1];
    if (c.length < 2) return { x: ax, z: az, ux: 1, uz: 0 };
    const bx = P[2 * p + 2], bz = P[2 * p + 3], seg = c[lo + 1] - c[lo];
    if (seg < 1e-6) return { x: ax, z: az, ux: 1, uz: 0 };
    const t = Math.min(1, Math.max(0, (s - c[lo]) / seg));
    return { x: ax + (bx - ax) * t, z: az + (bz - az) * t, ux: (bx - ax) / seg, uz: (bz - az) / seg };
  }

  /** Advance every vehicle by dt seconds. */
  step(dt) {
    this.t += dt;
    const { len, node, adj, rnd, vw, vs, vd, vv } = this;
    for (let i = 0; i < this.n; i++) {
      let wi = vw[i], d = vd[i], s = vs[i] + d * vv[i] * dt;
      for (let hop = 0; hop < 4 && (s < 0 || s > len[wi]); hop++) {
        const end = s > len[wi] ? 1 : 0, over = end ? s - len[wi] : -s;
        const here = wi * 2 + end, opts = adj[node[here]];
        let pick = -1;
        if (opts.length > 1) {
          const k0 = Math.floor(rnd() * opts.length);
          for (let k = 0; k < opts.length; k++) {
            const e = opts[(k0 + k) % opts.length];
            if (e !== here && len[e >> 1] > 0) { pick = e; break; }
          }
        }
        if (pick < 0) { d = -d; s = end ? len[wi] - over : over; }   // a dead end: turn round
        else { wi = pick >> 1; if (pick & 1) { d = -1; s = len[wi] - over; } else { d = 1; s = over; } }
      }
      vw[i] = wi; vd[i] = d; vs[i] = Math.min(len[wi], Math.max(0, s));
    }
  }

  /**
   * The vehicles (and the sprayers, if `spray`) within view.r of (view.x, view.z), as meshes by
   * material: [[mat, mesh | null], …]. `ground(x, z)`: the drawn ground's height (NaN: none);
   * `water(x, z)`: the flood's water surface there, or NaN.
   */
  meshes(view, ground, water, spray) {
    const r2 = view.r * view.r, detail = view.detail;
    const out = this.kind === 'car' ? CAR_MATS.map(() => new Builder()) : [new Builder(), new Builder()];
    const S = this.S;
    let shown = 0, first = null;
    for (let i = 0; i < this.n; i++) {
      const wi = this.vw[i], p = this.at(wi, this.vs[i]), d = this.vd[i];
      const ux = p.ux * d, uz = p.uz * d, lane = Math.min(6, S.width[this.ways[wi]] * this.K.lane);
      const x = p.x - uz * lane, z = p.z + ux * lane;   // the right-hand side of the way
      if ((x - view.x) ** 2 + (z - view.z) ** 2 > r2) continue;
      let y = ground(x, z);
      if (!Number.isFinite(y)) continue;
      if (this.kind === 'car') {
        const B = out[this.vc[i]];
        if (detail) { B.box(x, z, ux, uz, 4.4, 1.8, y + 0.2, 0.75); B.box(x, z, ux, uz, 2.3, 1.6, y + 0.95, 0.55, -0.3); }
        else B.box(x, z, ux, uz, 4.4, 1.8, y + 0.2, 1.3);
      } else {
        const w = water(x, z);
        // no water deep enough in this hex, or its level is clearly below the channel here: no boat
        if (!Number.isFinite(w) || w < y - 0.3) continue;
        y = Math.max(w, y + 0.05);   // afloat (never under the carved ground it is drawn over)
        const rx = -uz, rz = ux, l = 3.5, hw = 1.2, sh = 0.45 * l;
        out[0].prism([[x + ux * l, z + uz * l], [x + ux * sh + rx * hw, z + uz * sh + rz * hw], [x - ux * l + rx * hw, z - uz * l + rz * hw],
          [x - ux * l - rx * hw, z - uz * l - rz * hw], [x + ux * sh - rx * hw, z + uz * sh - rz * hw]], y, 0.8);
        if (detail) out[1].box(x, z, ux, uz, 2.4, 1.7, y + 0.8, 0.9, -1.0);
      }
      if (!shown) first = [Math.round(x), Math.round(z)];
      shown++;
    }
    const meshes = this.kind === 'car' ? CAR_MATS.map((m, k) => [m, out[k].done()]) : [['boatHull', out[0].done()], ['boatCabin', out[1].done()]];
    let sprayers = 0;
    const B = new Builder();
    if (spray) for (const [x, z, ox, oz, ph] of this.sprayers) {
      if ((x - view.x) ** 2 + (z - view.z) ** 2 > r2) continue;
      const y = ground(x, z);
      if (!Number.isFinite(y)) continue;
      sprayers++;
      B.box(x, z, ox, oz, 0.3, 0.3, y, 2);   // the post
      // the jet sweeps back and forth over the land beside the channel
      const a = Math.sin(this.t * 1.2 + ph) * 1.1, c = Math.cos(a), s = Math.sin(a);
      const jx = ox * c - oz * s, jz = ox * s + oz * c, px = -jz, pz = jx;
      const b = B.verts, SEG = 8;
      for (let k = 0; k <= SEG; k++) {
        const f = k / SEG, reach = f * SPRAY_REACH, half = 0.15 + 1.4 * f;
        const h = y + 2 + (SPRAY_TOP - 2) * 4 * f * (1 - f) - 2 * f * f;   // up from the nozzle, down onto the ground
        const cx = x + jx * reach, cz = z + jz * reach;
        B.pos.push(cx + px * half, h, cz + pz * half, cx - px * half, h, cz - pz * half);
        B.nrm.push(0, 1, 0, 0, 1, 0);
        if (k) B.idx.push(b + 2 * k - 2, b + 2 * k - 1, b + 2 * k + 1, b + 2 * k - 2, b + 2 * k + 1, b + 2 * k);
      }
    }
    meshes.push(['spray', B.done()]);
    return { meshes, shown, sprayers, first };
  }
}
