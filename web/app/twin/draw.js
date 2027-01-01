// Dessin statique des quatre cadres du jumeau (SVG). Les éléments dynamiques (files, états)
// sont créés ici et référencés dans `refs` pour être mis à jour sans tout redessiner.
import { s } from "../util.js";
import { DEPTS, APPS } from "../lexique.js";
import {
  FW, FH, zoneXY, WAREHOUSE_OFFSET, PORT, SUPPLIER_XY, MARITIME, FRAMES, DEPT_BOX, APP_XY, APP_W, APP_H, ORG_EXT,
} from "./layout.js";

// bruit déterministe (pour une côte irrégulière mais identique à chaque ouverture)
function rng(seed) { let x = seed >>> 0; return () => { x ^= x << 13; x ^= x >>> 17; x ^= x << 5; return ((x >>> 0) % 10000) / 10000; }; }

function jitterLine(pts, amp, seed, subdiv = 4) {
  const r = rng(seed); const out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1, nx = -dy / len, ny = dx / len;
    for (let k = 0; k < subdiv; k++) {
      const t = k / subdiv, a = k === 0 ? 0 : (r() - 0.5) * 2 * amp;
      out.push([x1 + dx * t + nx * a, y1 + dy * t + ny * a]);
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}
const poly = (pts) => "M" + pts.map((p) => p.map((v) => v.toFixed(1)).join(",")).join("L");
function smooth(pts) { // courbe de Catmull-Rom → Bézier
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += `C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}

const sel = (kind, id, attrs = {}) => ({ "data-sel": `${kind}:${id}`, tabindex: "0", role: "button", ...attrs });

// ------------------------------------------------------------------ atlas
export function drawAtlas(company, refs) {
  const g = s("g", { class: "frame", "data-frame": "atlas" });
  const C = company;
  // mer (fond) + hachures de mer : lignes de niveau côtières
  g.append(s("rect", { x: -4000, y: -4000, width: 9000, height: 9000, fill: "var(--mer)" }));
  const coast = [[132, -40], [138, 60], [116, 130], [142, 200], [126, 262], [160, 318], [184, 356], [172, 384], [196, 396],
    [178, 420], [204, 446], [252, 474], [312, 500], [382, 520], [452, 546], [522, 560], [602, 584], [682, 592], [762, 602],
    [842, 590], [922, 606], [1040, 598]];
  const jc = jitterLine(coast, 7, 11, 5);
  const land = poly(jc) + "L1040,-40Z";
  // isobathes : copies décalées de la côte
  for (const [off, op] of [[14, 0.55], [30, 0.35], [52, 0.2]]) {
    const iso = jitterLine(coast.map(([x, y]) => [x - off * 0.9, y + off * 0.75]), 9, 20 + off, 4);
    g.append(s("path", { d: smooth(iso), fill: "none", stroke: "var(--mer-ligne)", "stroke-width": 0.8, opacity: op }));
  }
  g.append(s("path", { d: land, fill: "var(--terre)", stroke: "#8F9C99", "stroke-width": 1.1 }));
  // relief de la Haute-Comté : courbes de niveau + hachures
  const hct = zoneXY(C.zones.find((z) => z.id === "HCT"));
  for (let i = 0; i < 5; i++) {
    const rx = 150 - i * 26, ry = 70 - i * 12, r = rng(40 + i), pts = [];
    for (let a = 0; a <= 24; a++) {
      const t = (a / 24) * Math.PI * 2, k = 1 + (r() - 0.5) * 0.16;
      pts.push([hct[0] + 14 + Math.cos(t) * rx * k, hct[1] - 22 + Math.sin(t) * ry * k]);
    }
    g.append(s("path", { d: smooth(pts) + "Z", fill: i === 4 ? "var(--terre-relief)" : "none", stroke: "#B4A98F", "stroke-width": 0.7, opacity: 0.9 - i * 0.08 }));
  }
  const rr = rng(77);
  for (let i = 0; i < 46; i++) {
    const x = hct[0] - 120 + rr() * 270, y = hct[1] - 80 + rr() * 110;
    if (((x - hct[0] - 14) / 150) ** 2 + ((y - hct[1] + 22) / 70) ** 2 > 0.9) continue;
    g.append(s("path", { d: `M${x - 5},${y + 3}L${x},${y - 3}L${x + 5},${y + 3}`, fill: "none", stroke: "#A2967B", "stroke-width": 0.8 }));
  }
  // rivières
  const psg = zoneXY(C.zones.find((z) => z.id === "PSG"));
  const sauge = jitterLine([[hct[0] - 10, hct[1] + 30], [340, 210], [300, 290], [250, 350], [PORT[0] + 6, PORT[1] - 6]], 5, 5, 4);
  g.append(s("path", { d: smooth(sauge), fill: "none", stroke: "#8FA9AB", "stroke-width": 1.6 }));
  const ilve = jitterLine([[1040, 260], [900, 300], [800, 360], [700, 420], [660, 500], [640, 588]], 6, 9, 4);
  g.append(s("path", { d: smooth(ilve), fill: "none", stroke: "#8FA9AB", "stroke-width": 1.4 }));
  g.append(s("text", { x: 292, y: 262, class: "lbl-mer", "font-size": 10, transform: "rotate(-52 292 262)", "letter-spacing": "0.2em" }, "la Sauge"));
  g.append(s("text", { x: 812, y: 350, class: "lbl-mer", "font-size": 10, transform: "rotate(-30 812 350)" }, "l'Ilve"));
  // frontière est (importations terrestres)
  g.append(s("path", { d: "M984,-40 L978,120 L990,250 L980,420 L988,560", fill: "none", stroke: "#8D8470", "stroke-width": 1, "stroke-dasharray": "6 3 1.5 3" }));
  g.append(s("text", { x: 972, y: 96, class: "lbl-2", "font-size": 9, "text-anchor": "end", "font-style": "italic" }, "frontière"));
  g.append(s("text", { x: 60, y: 470, class: "lbl-mer", "font-size": 15 }, "MER D'ILVANE"));

  // routes principales (réseau de transport) — couche de fond neutre
  const roads = s("g", { class: "routes" });
  const whXY = {};
  for (const w of C.warehouses) {
    const z = zoneXY(C.zones.find((zz) => zz.id === w.zone)); const o = WAREHOUSE_OFFSET[w.id] || [20, 20];
    whXY[w.id] = [z[0] + o[0], z[1] + o[1]];
  }
  refs.whXY = whXY;
  const zXY = Object.fromEntries(C.zones.map((z) => [z.id, zoneXY(z)]));
  refs.zXY = zXY;
  const link = (a, b, w = 1.2) => roads.append(s("path", { d: `M${a[0]},${a[1]}L${b[0]},${b[1]}`, stroke: "var(--route)", "stroke-width": w, fill: "none" }));
  for (const z of C.zones) link(zXY[z.id], whXY[C.allocation_preference[z.id][0]], 1.4);
  link(whXY["W-PSG"], whXY["W-BRV"], 2.2); link(whXY["W-BRV"], whXY["W-CLM"], 2.2); link(zXY.LIS, whXY["W-CLM"], 1);
  link(PORT, whXY["W-PSG"], 2.2);
  g.append(roads);

  // zones de clientèle : aire de chalandise (rayon ∝ √part), nom
  refs.zones = {};
  for (const z of C.zones) {
    const [x, y] = zXY[z.id]; const r = 26 + Math.sqrt(z.share) * 70;
    const gz = s("g", sel("zone", z.id, { "aria-label": `Zone ${z.name}` }));
    gz.append(s("circle", { cx: x, cy: y, r, fill: "rgba(31,79,130,0.035)", stroke: "#93A0B4", "stroke-width": 0.9, "stroke-dasharray": "2 3", class: "cible" }));
    gz.append(s("circle", { cx: x, cy: y, r: 3.2, fill: "var(--encre)" }));
    gz.append(s("text", { x: x + 7, y: y - 6, class: "lbl", "font-size": 13 }, z.name));
    const sub = s("text", { x: x + 7, y: y + 8, class: "lbl-2 dyn-ind", "font-size": 9 }, "");
    gz.append(sub);
    const lost = s("text", { x: x + 7, y: y + 19, class: "lbl-2", "font-size": 9.5, fill: "var(--etat-critique)" });
    gz.append(lost);
    refs.zones[z.id] = { g: gz, sub, lost, r, x, y };
    g.append(gz);
  }

  // fournisseurs
  refs.suppliers = {};
  for (const sp of C.suppliers) {
    const [x, y] = SUPPLIER_XY[sp.id] || [500, 600];
    const gs = s("g", sel("supplier", sp.id, { "aria-label": `Fournisseur ${sp.name}` }));
    const mar = MARITIME.has(sp.id);
    gs.append(s("rect", { x: x - 11, y: y - 11, width: 22, height: 22, fill: "var(--calque)", stroke: "var(--flux-physique)", "stroke-width": 1.2, class: "cible", transform: mar ? "" : `rotate(45 ${x} ${y})` }));
    const u = s("use", { href: `assets/icones.svg#i-${mar ? "navire" : "fournisseur"}`, x: x - 8, y: y - 8, width: 16, height: 16, fill: "none", stroke: "var(--flux-physique)", "stroke-width": 1.5 });
    gs.append(u);
    const left = x > 900 || sp.id === "SUP-FER";
    const anchor = left ? "end" : "start", tx = left ? x - 16 : x + 16;
    gs.append(s("text", { x: tx, y: y - 2, class: "lbl-2", "font-size": 10, "text-anchor": anchor }, sp.name));
    const info = s("text", { x: tx, y: y + 10, class: "lbl-2 mono dyn-ind", "font-size": 9, "text-anchor": anchor }, `${sp.lead_days} j · ${sp.origin}`);
    gs.append(info);
    refs.suppliers[sp.id] = { g: gs, info, x, y };
    g.append(gs);
  }
  refs.supXY = Object.fromEntries(Object.entries(refs.suppliers).map(([k, v]) => [k, [v.x, v.y]]));

  // entrepôts : bâtiment + instruments de file (couche indicateurs)
  refs.warehouses = {};
  for (const w of C.warehouses) {
    const [x, y] = whXY[w.id];
    const gw = s("g", sel("warehouse", w.id, { "aria-label": w.name }));
    gw.append(s("rect", { x: x - 15, y: y - 12, width: 30, height: 24, fill: "var(--encre)", class: "cible", stroke: "var(--encre)" }));
    gw.append(s("use", { href: "assets/icones.svg#i-entrepot", x: x - 9, y: y - 9, width: 18, height: 18, fill: "none", stroke: "var(--encre-inverse)", "stroke-width": 1.6 }));
    gw.append(s("text", { x: x + 20, y: y - 2, class: "lbl", "font-size": 11 }, w.id));
    // instrument : trois barres (à préparer, prêts, attente de stock) + anneau de charge
    const ind = s("g", { class: "ind-entrepot dyn-ind", transform: `translate(${x + 20},${y + 3})` });
    const bars = ["file", "prêts", "attente"].map((lbl, i) => {
      const gg = s("g", { transform: `translate(${i * 30},0)` });
      gg.append(s("rect", { x: 0, y: 0, width: 26, height: 3, fill: "var(--papier-fonce)" }));
      const bar = s("rect", { x: 0, y: 0, width: 0, height: 3, fill: "var(--encre-2)" });
      const val = s("text", { x: 0, y: 13, class: "lbl-2 mono", "font-size": 8.5 }, "");
      gg.append(bar, val, s("text", { x: 0, y: 22, class: "lbl-2", "font-size": 7 }, lbl));
      ind.append(gg);
      return { bar, val };
    });
    const ring = s("circle", { cx: x, cy: y, r: 22, fill: "none", stroke: "transparent", "stroke-width": 2.5 });
    const alert = s("text", { x: x + 20, y: y + 36, class: "lbl dyn-ind", "font-size": 8.5, fill: "var(--etat-attention)" });
    gw.append(ring, ind, alert);
    refs.warehouses[w.id] = { g: gw, bars, ring, alert, x, y };
    g.append(gw);
  }
  // port
  g.append(s("g", {}, s("circle", { cx: PORT[0], cy: PORT[1], r: 3, fill: "none", stroke: "var(--encre-2)" }),
    s("text", { x: PORT[0] - 8, y: PORT[1] + 14, class: "lbl-2", "font-size": 8.5, "text-anchor": "end", "font-style": "italic" }, "port")));

  // siège : cartouche qui contient le cadre « org » (zoom continu)
  const [ix, iy, iw] = FRAMES.org.rect, ih = iw * FH / FW;
  const hq = s("g", sel("hq", "siege", { "aria-label": "Siège d'Ostral — entrer dans l'organisation (niveau 2)", class: "ancre" }));
  const bz = zXY.BRV;
  hq.append(s("path", { d: `M${bz[0]},${bz[1] - 4}L${ix + iw * 0.62},${iy + ih}`, stroke: "var(--encre-2)", "stroke-width": 0.8, "stroke-dasharray": "2 2" }));
  hq.append(s("rect", { x: ix - 3, y: iy - 15, width: iw + 6, height: ih + 18, fill: "var(--calque)", rx: 2, stroke: "var(--encre)", "stroke-width": 1, class: "cible" }));
  hq.append(s("text", { x: ix, y: iy - 5, class: "lbl", "font-size": 10, stroke: "none", "font-weight": 700 }, "SIÈGE D'OSTRAL"));
  hq.append(s("text", { x: ix + iw / 2, y: iy + ih + 14, class: "lbl-2", "font-size": 8.5, "text-anchor": "middle", stroke: "none", "font-style": "italic" }, "▸ entrer : départements, processus, SI"));
  refs.hqApps = s("text", { x: ix + iw, y: iy - 5, class: "lbl-2", "font-size": 8, "text-anchor": "end", stroke: "none", fill: "var(--etat-critique)" });
  hq.append(refs.hqApps);
  g.append(hq);
  // rose des vents et échelle
  g.append(s("g", { transform: "translate(930,520)" },
    s("path", { d: "M0,-22L5,0L0,22L-5,0Z", fill: "none", stroke: "var(--encre-2)" }), s("path", { d: "M0,-22L5,0L-5,0Z", fill: "var(--encre-2)" }),
    s("text", { x: 0, y: -27, "text-anchor": "middle", "font-size": 9, class: "lbl-2" }, "N")));
  g.append(s("g", { transform: "translate(830,560)" }, s("path", { d: "M0,0h80M0,-3v6M40,-2v4M80,-3v6", stroke: "var(--encre-2)", fill: "none" }),
    s("text", { x: 40, y: 14, "text-anchor": "middle", "font-size": 8.5, class: "lbl-2" }, "≈ 1 jour de transport")));
  refs.incidentLayer = s("g", { class: "couche-incidents" });
  g.append(refs.incidentLayer);
  return g;
}

// ------------------------------------------------------------------ organisation (niveaux 2 et 3)
export function drawOrg(company, processes, refs, steps, interactions = []) {
  const g = s("g", { class: "frame", "data-frame": "org" });
  g.append(s("rect", { x: 0, y: 0, width: FW, height: FH, fill: "var(--calque)", stroke: "var(--encre)", "stroke-width": 1 }));
  // quadrillage de plan
  const grid = s("g", { opacity: 0.5 });
  for (let x = 40; x < FW; x += 40) grid.append(s("path", { d: `M${x},0V${FH}`, stroke: "var(--filet)", "stroke-width": 0.5 }));
  for (let y = 40; y < FH; y += 40) grid.append(s("path", { d: `M0,${y}H${FW}`, stroke: "var(--filet)", "stroke-width": 0.5 }));
  g.append(grid);
  g.append(s("text", { x: 20, y: 24, "font-size": 11, fill: "var(--encre-3)", "letter-spacing": "0.14em" }, "SIÈGE D'OSTRAL — PLAN DE L'ORGANISATION"));
  // liens hiérarchiques légers DG → départements
  const links = s("g", { class: "org-liens" });
  const dg = DEPT_BOX.DG;
  for (const [d, b] of Object.entries(DEPT_BOX)) {
    if (d === "DG") continue;
    links.append(s("path", { d: `M${dg[0] + dg[2] / 2},${dg[1] + dg[3]}V146H${b[0] + b[2] / 2}V${b[1]}`, stroke: "var(--filet-fort)", "stroke-width": 0.8, fill: "none", opacity: b[1] > 300 ? 0 : 1 }));
  }
  g.append(links);
  refs.processLayer = s("g", { class: "couche-processus", opacity: 0 });
  refs.deps = {};
  for (const d of company.departments) {
    const b = DEPT_BOX[d.id]; if (!b) continue;
    const gd = s("g", sel("department", d.id, { "aria-label": d.name }));
    const isDsi = d.id === "DSI";
    gd.append(s("rect", { x: b[0], y: b[1], width: b[2], height: b[3], fill: "var(--calque)", stroke: "var(--encre)", "stroke-width": 1.2, class: "cible" }));
    gd.append(s("rect", { x: b[0], y: b[1], width: b[2], height: 4, fill: "var(--encre)" }));
    gd.append(s("use", { href: `assets/icones.svg#i-${DEPTS[d.id]?.ico || "dg"}`, x: b[0] + 10, y: b[1] + 14, width: 22, height: 22, fill: "none", stroke: "var(--encre)", "stroke-width": 1.5 }));
    gd.append(s("text", { x: b[0] + 40, y: b[1] + 24, "font-size": 11, "font-weight": 700, fill: "var(--encre)", "font-family": "var(--f-mono)", class: "dep-id" }, d.id));
    gd.append(s("text", { x: b[0] + 40, y: b[1] + 38, "font-size": 11.5, fill: "var(--encre-2)", class: "dep-nom" }, d.name));
    const act = s("text", { x: b[0] + 10, y: isDsi ? b[1] + 50 : b[1] + b[3] - 28, "font-size": 10, fill: "var(--encre-3)", "font-family": "var(--f-mono)" }, "");
    const kpi = s("text", { x: b[0] + 10, y: isDsi ? b[1] + 50 : b[1] + b[3] - 12, "font-size": 10.5, fill: "var(--encre)", "font-family": "var(--f-mono)", "text-anchor": isDsi ? "start" : "start" }, "");
    if (isDsi) { kpi.setAttribute("x", b[0] + b[2] - 10); kpi.setAttribute("text-anchor", "end"); }
    const pulse = s("rect", { x: b[0] - 3, y: b[1] - 3, width: b[2] + 6, height: b[3] + 6, fill: "none", stroke: "var(--flux-metier)", "stroke-width": 2, opacity: 0 });
    gd.append(act, kpi, pulse);
    refs.deps[d.id] = { g: gd, act, kpi, pulse, box: b };
    g.append(gd);
  }
  // cadre du SI dans la DSI (ancre du niveau 4)
  const [sx, sy, sw] = FRAMES.si.rect, sh = sw * FH / FW;
  const anc = s("g", sel("si", "systeme", { "aria-label": "Système d'information — entrer (niveau 4)", class: "ancre" }));
  anc.append(s("rect", { x: sx - 2, y: sy - 2, width: sw + 4, height: sh + 4, fill: "none", stroke: "var(--flux-donnees)", "stroke-width": 1, "stroke-dasharray": "3 2", class: "cible" }));
  g.append(anc);
  g.insertBefore(s("g", { class: "emplacement-interactions" }), g.querySelector("[data-sel^='department']"));
  g.append(refs.processLayer); // couloirs de processus (niveau 3), au-dessus des départements
  drawProcesses(processes, refs, steps);
  const il = drawInteractions(interactions, refs);
  g.querySelector(".emplacement-interactions").append(il);
  return g;
}

const KIND_COLORS = { information: "var(--flux-metier)", physique: "var(--flux-physique)", contrainte: "var(--etat-attention-trait)",
  decision: "var(--flux-indicateurs)", financier: "var(--flux-causal)" };

/** Niveau 2 : dépendances entre départements (processes.yaml, « interactions »).
 *  Trait plein : modélisée par le moteur ; tirets gris : existe dans une vraie entreprise, non modélisée. */
function drawInteractions(interactions, refs) {
  const L = s("g", { class: "couche-interactions" });
  refs.interactionLayer = L;
  const c = (d) => { const b = DEPT_BOX[d]; return [b[0] + b[2] / 2, b[1] + b[3] / 2]; };
  const seen = {};
  for (const it of interactions) {
    if (!DEPT_BOX[it.from] || !DEPT_BOX[it.to] || it.from === it.to) continue;
    const key = [it.from, it.to].sort().join("-"); const n = (seen[key] = (seen[key] || 0) + 1);
    const a = c(it.from), b = c(it.to);
    const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1;
    const bend = (it.from < it.to ? 1 : -1) * (26 + (n - 1) * 18);
    const q = [(a[0] + b[0]) / 2 - (dy / len) * bend, (a[1] + b[1]) / 2 + (dx / len) * bend];
    const col = it.modeled ? (KIND_COLORS[it.kind] || "var(--encre-2)") : "var(--etat-inactif)";
    const g = s("g", sel("interaction", it.id, { "aria-label": `${it.from} → ${it.to} : ${it.what}` }));
    g.append(s("path", { d: `M${a[0]},${a[1]}Q${q[0]},${q[1]} ${b[0]},${b[1]}`, fill: "none", stroke: "transparent", "stroke-width": 12, class: "cible" }));
    g.append(s("path", { d: `M${a[0]},${a[1]}Q${q[0]},${q[1]} ${b[0]},${b[1]}`, fill: "none", stroke: col, "stroke-width": it.modeled ? 1.3 : 1,
      "stroke-dasharray": it.modeled ? "" : "4 3", opacity: 0.75, "marker-end": "url(#fleche-interaction)" }), s("title", {}, `${it.id} · ${it.from} → ${it.to} (${it.kind}${it.modeled ? "" : ", non modélisée"}) : ${it.what}`));
    L.append(g);
  }
  return L;
}

const PROC_COLORS = { "P-O2C": "var(--flux-metier)", "P-P2P": "var(--flux-physique)", "P-SAV": "var(--flux-causal)", "P-PIL": "var(--flux-indicateurs)" };
const PROC_FALLBACK_COLORS = ["var(--flux-metier)", "var(--flux-physique)", "var(--flux-causal)", "var(--flux-indicateurs)", "var(--flux-infra)", "var(--flux-donnees)"];

/** Niveau 3 : chaque étape d'un processus est posée dans le département qui la porte ;
 *  le tracé relie les étapes dans l'ordre. Chaque changement de département est un passage de relais. */
function drawProcesses(processes, refs, stepsInfo = {}) {
  const L = refs.processLayer;
  refs.processes = {};
  const deptOf = (p, st) => (stepsInfo[st] || {}).dept || p.dept;
  // pré-passage : quels processus traversent chaque département (une rangée par processus)
  const rowsByDept = {};
  processes.forEach((p) => (p.steps || []).forEach((st) => {
    const d = deptOf(p, st); if (!DEPT_BOX[d]) return;
    (rowsByDept[d] ||= []); if (!rowsByDept[d].includes(p.id)) rowsByDept[d].push(p.id);
  }));
  processes.forEach((p, pi) => {
    const couleur = PROC_COLORS[p.id] || PROC_FALLBACK_COLORS[pi % PROC_FALLBACK_COLORS.length];
    const steps = (p.steps || []).filter((st) => DEPT_BOX[deptOf(p, st)]);
    if (!steps.length) return;
    const groups = [];
    for (const st of steps) {
      const d = deptOf(p, st); const last = groups[groups.length - 1];
      if (last && last.d === d) last.steps.push(st); else groups.push({ d, steps: [st] });
    }
    const marks = {}; const pts = [];
    for (const gr of groups) {
      const b = DEPT_BOX[gr.d]; const rows = rowsByDept[gr.d]; const row = rows.indexOf(p.id);
      const top = b[1] + 50, bottom = b[1] + b[3] - 12;
      const y = rows.length === 1 ? (top + bottom) / 2 : top + (row / (rows.length - 1)) * (bottom - top);
      const n = gr.steps.length;
      gr.steps.forEach((st, i) => {
        const x = b[0] + 18 + (n === 1 ? (b[2] - 36) / 2 : (i / (n - 1)) * (b[2] - 36));
        pts.push([x, y]); marks[st] = { x, y, d: gr.d, name: (stepsInfo[st] || {}).name };
      });
    }
    // tracé orthogonal (style plan de métro) : les passages d'un département à l'autre empruntent les couloirs
    const route = [pts[0]];
    for (let i = 1; i < pts.length; i++) {
      const [x1, y1] = pts[i - 1], [x2, y2] = pts[i];
      if (Math.abs(y1 - y2) < 0.5) { route.push([x2, y2]); continue; }
      const rowTop = (y) => (y < 140 ? 0 : y < 300 ? 1 : 2);
      const r1 = rowTop(y1), r2 = rowTop(y2);
      let cy;
      if (r1 === r2) cy = (r1 === 1 ? 292 : 522) + pi * 4;
      else cy = Math.min(r1, r2) === 0 ? 140 + pi * 2 : 304 + pi * 7;
      route.push([x1, cy], [x2, cy], [x2, y2]);
    }
  const gp = s("g", sel("process", p.id, { "aria-label": p.name }));
    const d = route.length > 1 ? rounded(route, 8) : `M${pts[0][0]},${pts[0][1]}h1`;
    gp.append(s("path", { d, fill: "none", stroke: couleur, "stroke-width": 9, opacity: 0.13, "stroke-linecap": "round", class: "cible" }));
    const path = s("path", { d, fill: "none", stroke: couleur, "stroke-width": 1.6 });
    gp.append(path);
    L.append(gp);
    refs.processes[p.id] = { g: gp, path, steps, couleur, marks, pts, name: p.name };
  });
  // légende des processus (coin inférieur droit du plan)
  const lg = s("g", { transform: "translate(300, 560)" });
  Object.entries(refs.processes).forEach(([id, p], i) => {
    const x = (i % 2) * 330, y = Math.floor(i / 2) * 18;
    lg.append(s("path", { d: `M${x},${y}h22`, stroke: p.couleur, "stroke-width": 2 }),
      s("text", { x: x + 28, y: y + 4, "font-size": 11, fill: "var(--encre-2)" }, `${id} — ${p.name}`));
  });
  L.append(lg);
}

function rounded(pts, r) { // polyligne à angles arrondis
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
    const l1 = Math.hypot(x1 - x0, y1 - y0), l2 = Math.hypot(x2 - x1, y2 - y1);
    const rr = Math.min(r, l1 / 2, l2 / 2);
    if (rr < 0.5) { d += `L${x1},${y1}`; continue; }
    const ax = x1 - ((x1 - x0) / l1) * rr, ay = y1 - ((y1 - y0) / l1) * rr, bx = x1 + ((x2 - x1) / l2) * rr, by = y1 + ((y2 - y1) / l2) * rr;
    d += `L${ax.toFixed(1)},${ay.toFixed(1)}Q${x1},${y1} ${bx.toFixed(1)},${by.toFixed(1)}`;
  }
  const last = pts[pts.length - 1];
  return d + `L${last[0]},${last[1]}`;
}

export function placeProcessSteps(refs) {
  const first = Object.values(refs.processes || {})[0];
  if (first && !refs.procLegend) {
    refs.procLegend = s("text", { x: 990, y: 632, "text-anchor": "end", "font-size": 9, fill: "var(--encre-3)", "font-style": "italic" },
      "nombre sur chaque étape : événements des 24 dernières heures virtuelles");
    first.g.parentNode?.append(refs.procLegend);
  }
  for (const p of Object.values(refs.processes || {})) {
    const len = p.path.getTotalLength();
    p.len = len;
    // abscisse curviligne de chaque étape (pour faire glisser les particules d'une étape à la suivante)
    const samples = [];
    for (let i = 0; i <= 200; i++) { const pt = p.path.getPointAtLength((i / 200) * len); samples.push([pt.x, pt.y, (i / 200) * len]); }
    for (const [st, m] of Object.entries(p.marks)) {
      let best = 0, bd = Infinity;
      for (const [x, y, at] of samples) { const dd = (x - m.x) ** 2 + (y - m.y) ** 2; if (dd < bd) { bd = dd; best = at; } }
      m.at = best;
      const gm = s("g", {});
      gm.append(s("circle", { cx: m.x, cy: m.y, r: 4, fill: "var(--calque)", stroke: p.couleur, "stroke-width": 1.5 }), s("title", {}, `${p.name} — ${m.name || st}`));
      m.t = s("text", { x: m.x, y: m.y - 7, "font-size": 8.5, fill: "var(--encre-2)", "font-family": "var(--f-mono)", "text-anchor": "middle" }, "");
      gm.append(m.t);
      p.g.append(gm);
    }
  }
}

// ------------------------------------------------------------------ système d'information (niveau 4)
export function drawSI(company, refs) {
  const g = s("g", { class: "frame", "data-frame": "si" });
  g.append(s("rect", { x: 0, y: 0, width: FW, height: FH, fill: "#F4F6F4", stroke: "var(--flux-donnees)", "stroke-width": 1.2 }));
  g.append(s("text", { x: 20, y: 26, "font-size": 11, fill: "var(--encre-3)", "letter-spacing": "0.14em" }, "SYSTÈME D'INFORMATION — APPLICATIONS ET ÉCHANGES"));
  const edges = s("g", { class: "si-liens" });
  g.append(edges);
  refs.appEdges = {};
  const c = (a) => [APP_XY[a][0], APP_XY[a][1]];
  for (const a of company.applications) {
    for (const t of a.feeds || []) {
      const [x1, y1] = c(a.id), [x2, y2] = c(t);
      const mx = (x1 + x2) / 2 + (y2 - y1) * 0.12, my = (y1 + y2) / 2 - (x2 - x1) * 0.12;
      const p = s("path", { d: `M${x1},${y1}Q${mx},${my} ${x2},${y2}`, fill: "none", stroke: "var(--flux-donnees)", "stroke-width": 1, opacity: 0.45, "marker-end": "url(#fleche-donnees)" });
      edges.append(p);
      refs.appEdges[`${a.id}>${t}`] = { p, q: [mx, my] };
    }
  }
  refs.apps = {};
  for (const a of company.applications) {
    const [x, y] = c(a.id);
    const ga = s("g", sel("application", a.id, { "aria-label": a.name }));
    const box = s("rect", { x: x - APP_W / 2, y: y - APP_H / 2, width: APP_W, height: APP_H, fill: "var(--calque)", stroke: "var(--encre)", "stroke-width": 1.2, class: "cible" });
    ga.append(box);
    ga.append(s("use", { href: `assets/icones.svg#i-${APPS[a.id]?.ico || "oms"}`, x: x - APP_W / 2 + 10, y: y - APP_H / 2 + 12, width: 22, height: 22, fill: "none", stroke: "var(--flux-donnees)", "stroke-width": 1.5 }));
    ga.append(s("text", { x: x - APP_W / 2 + 40, y: y - APP_H / 2 + 24, "font-size": 14, "font-weight": 700, "font-family": "var(--f-mono)", fill: "var(--encre)" }, a.id));
    ga.append(s("text", { x: x - APP_W / 2 + 40, y: y - APP_H / 2 + 38, "font-size": 10, fill: "var(--encre-2)" }, APPS[a.id]?.nom || a.name));
    ga.append(s("text", { x: x - APP_W / 2 + 10, y: y + APP_H / 2 - 24, "font-size": 9, fill: "var(--encre-3)" }, a.store));
    const st = s("text", { x: x - APP_W / 2 + 10, y: y + APP_H / 2 - 9, "font-size": 10, "font-family": "var(--f-mono)", fill: "var(--encre-2)" }, "");
    const flag = s("rect", { x: x - APP_W / 2, y: y - APP_H / 2, width: APP_W, height: 4, fill: "var(--encre)" });
    ga.append(st, flag);
    refs.apps[a.id] = { g: ga, st, box, flag, x, y };
    g.append(ga);
  }
  // cadre du journal (ancre du niveau 5)
  const [jx, jy, jw] = FRAMES.donnees.rect, jh = jw * FH / FW;
  const anc = s("g", sel("journal", "evenements", { "aria-label": "Journal d'événements — entrer (niveau 5)", class: "ancre" }));
  anc.append(s("rect", { x: jx - 2, y: jy - 16, width: jw + 4, height: jh + 18, fill: "none", stroke: "var(--encre)", "stroke-width": 0.8, class: "cible" }));
  anc.append(s("text", { x: jx, y: jy - 5, "font-size": 9, fill: "var(--encre-2)", "letter-spacing": "0.1em" }, "JOURNAL D'ÉVÉNEMENTS"));
  g.append(anc);
  return g;
}

// ------------------------------------------------------------------ données et événements (niveau 5)
export const SISMO = { x0: 110, x1: 960, y0: 70, rowH: 64, hours: 24 };
export const SISMO_APPS = ["OMS", "WMS", "TMS", "ERP", "CRM", "HDK", "DWH", "BI"];
export function drawDonnees(refs) {
  const g = s("g", { class: "frame", "data-frame": "donnees" });
  g.append(s("rect", { x: 0, y: 0, width: FW, height: FH, fill: "var(--calque)", stroke: "var(--encre)", "stroke-width": 1 }));
  g.append(s("text", { x: 20, y: 30, "font-size": 11, fill: "var(--encre-3)", "letter-spacing": "0.14em" }, "JOURNAL D'ÉVÉNEMENTS — SISMOGRAPHE DES 24 DERNIÈRES HEURES VIRTUELLES"));
  g.append(s("text", { x: 20, y: 48, "font-size": 10, fill: "var(--encre-3)" }, "une marque = un événement reçu (ou un échantillon, voir le facteur) ; hauteur = famille de flux"));
  SISMO_APPS.forEach((a, i) => {
    const y = SISMO.y0 + i * SISMO.rowH;
    g.append(s("path", { d: `M${SISMO.x0},${y + SISMO.rowH / 2}H${SISMO.x1}`, stroke: "var(--filet)", "stroke-width": 0.8 }));
    g.append(s("text", { x: 20, y: y + SISMO.rowH / 2 + 4, "font-size": 13, "font-family": "var(--f-mono)", "font-weight": 700, fill: "var(--encre)" }, a));
    g.append(s("text", { x: 60, y: y + SISMO.rowH / 2 + 4, "font-size": 9, fill: "var(--encre-3)" }, (APPS[a]?.nom || "").slice(0, 10)));
  });
  for (let hh = 0; hh <= SISMO.hours; hh += 6) {
    const x = SISMO.x0 + (hh / SISMO.hours) * (SISMO.x1 - SISMO.x0);
    g.append(s("path", { d: `M${x},${SISMO.y0 - 6}V${SISMO.y0 + SISMO_APPS.length * SISMO.rowH}`, stroke: "var(--filet)", "stroke-dasharray": "2 3" }));
    g.append(s("text", { x, y: SISMO.y0 + SISMO_APPS.length * SISMO.rowH + 14, "font-size": 9, fill: "var(--encre-3)", "text-anchor": "middle" }, hh === SISMO.hours ? "maintenant" : `−${SISMO.hours - hh} h`));
  }
  refs.sismoHit = s("rect", { x: SISMO.x0, y: SISMO.y0, width: SISMO.x1 - SISMO.x0, height: SISMO_APPS.length * SISMO.rowH, fill: "transparent", "data-sismo": "1" });
  g.append(refs.sismoHit);
  return g;
}

export function defs() {
  return s("defs", {},
    s("marker", { id: "fleche-donnees", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" },
      s("path", { d: "M0,0L10,5L0,10z", fill: "var(--flux-donnees)", opacity: 0.6 })),
    s("marker", { id: "fleche-interaction", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto" },
      s("path", { d: "M0,1L9,5L0,9", fill: "none", stroke: "#596070", "stroke-width": 1.2 })),
    s("pattern", { id: "hachure-critique", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      s("rect", { width: 6, height: 6, fill: "transparent" }), s("path", { d: "M0,0V6", stroke: "var(--etat-critique-trait)", "stroke-width": 2 })));
}
