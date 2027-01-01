// Particules d'événements (Canvas 2D). Une particule = un événement réel reçu de /api/sim/poll
// (ou, au-delà de la limite de transmission, un échantillon représentant `weight` événements).
// Aucune particule n'est créée sans événement : pas d'animation décorative.
export class Particles {
  constructor(canvas) {
    this.c = canvas; this.ctx = canvas.getContext("2d");
    this.items = []; this.max = 900; this.dropped = 0;
    this.marks = []; this.maxMarks = 6000; // marques persistantes (sismographe)
    const mq = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    this.reduced = !!mq?.matches; mq?.addEventListener?.("change", (e) => { this.reduced = e.matches; });
  }
  resize(w, h) {
    const dpr = window.devicePixelRatio || 1;
    this.c.width = Math.round(w * dpr); this.c.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.w = w; this.h = h;
  }
  /** p = {frame, pts:[[x,y]…] (repère du cadre), start (ms), dur (ms), color, r, kind: "trait"|"pulse"|"croix"} */
  add(p) {
    // mouvement réduit : pas de déplacement, une impulsion fixe à l'arrivée (même événement, même couleur)
    if (this.reduced && p.kind === "trait") p = { ...p, kind: "pulse", pts: [p.pts[p.pts.length - 1]], r: (p.r || 2) + 1 };
    if (this.items.length >= this.max) { this.items.shift(); this.dropped++; }
    this.items.push(p);
  }
  mark(m) {
    this.marks.push(m);
    if (this.marks.length > this.maxMarks) this.marks.splice(0, this.marks.length - this.maxMarks);
  }
  clear() { this.items = []; this.marks = []; }
  /** `tf(frame)` → {a, e, f} (échelle, translation) ou null si le cadre est masqué. */
  draw(now, tf, extra) {
    const ctx = this.ctx; ctx.clearRect(0, 0, this.w, this.h);
    if (extra) extra(ctx);
    const keep = [];
    for (const p of this.items) {
      const t = (now - p.start) / p.dur;
      if (t < 0) { keep.push(p); continue; }
      if (t > 1) continue;
      keep.push(p);
      const m = tf(p.frame); if (!m) continue;
      const k = m.a;
      if (p.kind === "pulse") {
        const [x, y] = p.pts[0];
        const sx = m.e + x * k, sy = m.f + y * k;
        ctx.globalAlpha = (1 - t) * 0.85;
        ctx.strokeStyle = p.color; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(sx, sy, (p.r0 || 4) + t * (p.r || 18) * Math.min(1.6, Math.max(0.6, k)), 0, Math.PI * 2); ctx.stroke();
        continue;
      }
      if (p.kind === "croix") {
        const [x, y] = p.pts[0]; const sx = m.e + x * k, sy = m.f + y * k, r = 4;
        ctx.globalAlpha = 1 - t; ctx.strokeStyle = p.color; ctx.lineWidth = 1.8;
        ctx.beginPath(); ctx.moveTo(sx - r, sy - r); ctx.lineTo(sx + r, sy + r); ctx.moveTo(sx + r, sy - r); ctx.lineTo(sx - r, sy + r); ctx.stroke();
        continue;
      }
      // déplacement le long d'une polyligne (ou courbe quadratique si p.q)
      const e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      const [x, y] = pointAt(p, e);
      const sx = m.e + x * k, sy = m.f + y * k;
      const [tx, ty] = pointAt(p, Math.max(0, e - 0.08));
      ctx.globalAlpha = t > 0.85 ? (1 - t) / 0.15 : 1;
      ctx.strokeStyle = p.color; ctx.lineWidth = Math.max(1, p.r * 0.7); ctx.globalAlpha *= 0.45;
      ctx.beginPath(); ctx.moveTo(m.e + tx * k, m.f + ty * k); ctx.lineTo(sx, sy); ctx.stroke();
      ctx.globalAlpha = t > 0.85 ? (1 - t) / 0.15 : 1;
      ctx.fillStyle = p.color;
      ctx.beginPath(); ctx.arc(sx, sy, p.r, 0, Math.PI * 2); ctx.fill();
      if (p.ring) { ctx.strokeStyle = p.ring; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(sx, sy, p.r + 2, 0, Math.PI * 2); ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    this.items = keep;
  }
}

function pointAt(p, t) {
  const pts = p.pts;
  if (p.q) { // courbe de Bézier quadratique [a, q, b]
    const [a, q, b] = [pts[0], p.q, pts[pts.length - 1]], u = 1 - t;
    return [u * u * a[0] + 2 * u * t * q[0] + t * t * b[0], u * u * a[1] + 2 * u * t * q[1] + t * t * b[1]];
  }
  if (pts.length === 2) return [pts[0][0] + (pts[1][0] - pts[0][0]) * t, pts[0][1] + (pts[1][1] - pts[0][1]) * t];
  if (!p._len) {
    p._seg = []; let L = 0;
    for (let i = 0; i < pts.length - 1; i++) { const l = Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]); p._seg.push(l); L += l; }
    p._len = L || 1;
  }
  let d = t * p._len;
  for (let i = 0; i < p._seg.length; i++) {
    if (d <= p._seg[i] || i === p._seg.length - 1) {
      const u = p._seg[i] ? Math.min(1, d / p._seg[i]) : 0;
      return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * u, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * u];
    }
    d -= p._seg[i];
  }
  return pts[pts.length - 1];
}
