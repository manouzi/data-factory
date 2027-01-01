// Séries temporelles comparées (SVG) et tableau d'écarts par département.
// Étiquettes en bout de courbe plutôt qu'une légende ; curseur de lecture au survol.
import { h, s, fmt } from "../util.js";
import { DEPTS, KPI } from "../lexique.js";

/**
 * series : [{name, values:[nombre|null…]}] (même longueur), labels : dates (AAAA-MM-JJ)
 * opts : {unit, height, width, titre}
 */
export function seriesChart(series, labels, opts = {}) {
  const W = opts.width || 560, H = opts.height || 200, m = { l: 48, r: 124, t: 12, b: 24 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const all = series.flatMap((x) => x.values).filter((v) => v !== null && v !== undefined && Number.isFinite(v));
  const svg = s("svg", { class: "series", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.titre || "séries comparées" });
  if (!all.length) { svg.append(s("text", { x: W / 2, y: H / 2, "text-anchor": "middle" }, "pas de données")); return svg; }
  let lo = Math.min(...all), hi = Math.max(...all);
  const borne01 = opts.unit === "ratio" && lo >= 0 && hi <= 1;
  if (borne01) { lo = Math.max(0, Math.min(lo, hi - 0.05)); hi = Math.min(1, hi + 0.01); }
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.08; lo -= borne01 ? 0 : pad; hi += borne01 ? 0 : pad;
  if (lo > 0 && lo < (hi - lo) * 0.6 && !borne01) lo = 0; // zéro visible quand il est proche
  const n = labels.length;
  const x = (i) => m.l + (n <= 1 ? iw / 2 : (i / (n - 1)) * iw);
  const y = (v) => m.t + ih - ((v - lo) / (hi - lo)) * ih;
  const grid = s("g", { class: "grille" }), axe = s("g", { class: "axe" });
  // graduations : assez de décimales pour que deux graduations voisines ne s'affichent jamais pareil
  const pas = (hi - lo) / 4;
  const dec = opts.unit === "ratio" ? Math.max(1, Math.ceil(-Math.log10(pas * 100)) + 1) : Math.max(0, Math.ceil(-Math.log10(pas)) + 1);
  const tick = (v) => (opts.unit === "ratio" ? `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: Math.min(3, dec), minimumFractionDigits: 0 })} %`
    : opts.unit === "ƒ" || Math.abs(pas) >= 1 ? fmt.auto(v, opts.unit) : v.toLocaleString("fr-FR", { maximumFractionDigits: Math.min(4, dec) }));
  for (let k = 0; k <= 4; k++) {
    const v = lo + ((hi - lo) * k) / 4;
    grid.append(s("line", { x1: m.l, x2: m.l + iw, y1: y(v), y2: y(v) }));
    axe.append(s("text", { x: m.l - 6, y: y(v) + 3.5, "text-anchor": "end" }, tick(v)));
  }
  const step = Math.max(1, Math.ceil(n / 6));
  for (let i = 0; i < n; i += step) axe.append(s("text", { x: x(i), y: H - 6, "text-anchor": "middle" }, (opts.xlabel || fmt.dateCourte)(labels[i])));
  axe.append(s("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih }));
  const clipId = "clip-" + Math.random().toString(36).slice(2, 8);
  svg.append(s("defs", {}, s("clipPath", { id: clipId }, s("rect", { x: m.l, y: m.t - 2, width: iw, height: ih + 4 }))));
  svg.append(grid, axe);
  if (opts.bande && n > 1) { const [a, b] = opts.bande; svg.append(s("rect", { x: x(Math.max(0, a)), y: m.t, width: Math.max(2, x(Math.min(n - 1, b)) - x(Math.max(0, a))), height: ih, fill: "var(--etat-critique-fond, #F6E3E1)", opacity: 0.55 })); }
  if (opts.repere !== undefined && opts.repere !== null && n > 1) { const xr = x(Math.max(0, Math.min(n - 1, opts.repere))); svg.append(s("line", { class: "repere", x1: xr, x2: xr, y1: m.t, y2: m.t + ih, stroke: "var(--etat-critique, #B3261E)", "stroke-width": 1.5, "stroke-dasharray": "4 3" })); }
  if (lo < 0 && hi > 0) svg.append(s("line", { x1: m.l, x2: m.l + iw, y1: y(0), y2: y(0), stroke: "var(--encre-3)", "stroke-width": 0.8 }));
  const ends = [];
  series.forEach((se, si) => {
    let d = "", pen = false;
    se.values.forEach((v, i) => {
      if (v === null || v === undefined || !Number.isFinite(v)) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true;
    });
    svg.append(s("path", { d, class: `courbe s${si}`, "clip-path": `url(#${clipId})` }));
    const lastI = se.values.map((v, i) => (Number.isFinite(v) ? i : -1)).filter((i) => i >= 0).pop();
    if (lastI !== undefined) ends.push({ si, name: se.name, v: se.values[lastI], yy: Math.max(m.t + 4, Math.min(m.t + ih, y(se.values[lastI]))) });
  });
  // étiquettes en bout de courbe, écartées si elles se chevauchent
  ends.sort((a, b) => a.yy - b.yy);
  for (let i = 1; i < ends.length; i++) if (ends[i].yy - ends[i - 1].yy < 13) ends[i].yy = ends[i - 1].yy + 13;
  for (const e of ends) svg.append(s("text", { x: m.l + iw + 6, y: e.yy + 4, class: `lbl-fin`, style: `fill: var(${["--encre", "--flux-physique", "--flux-donnees", "--flux-infra"][e.si]})` },
    `${(e.name.length > 18 ? e.name.slice(0, 17) + "…" : e.name)} ${fmt.auto(e.v, opts.unit)}`));
  // curseur
  const cur = s("g", { class: "curseur", style: "display:none" }, s("line", { y1: m.t, y2: m.t + ih }), s("text", { y: m.t + 10, "font-size": 10.5 }));
  const hit = s("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent" });
  svg.append(cur, hit);
  hit.addEventListener("pointermove", (ev) => {
    const r = svg.getBoundingClientRect(); const px = ((ev.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.round(((px - m.l) / iw) * (n - 1))));
    cur.style.display = ""; cur.querySelector("line").setAttribute("x1", x(i)); cur.querySelector("line").setAttribute("x2", x(i));
    const t = cur.querySelector("text"); t.setAttribute("x", Math.min(x(i) + 4, m.l + iw - 150));
    t.textContent = `${(opts.xlabel || fmt.dateCourte)(labels[i])} : ` + series.map((se) => fmt.auto(se.values[i], opts.unit)).join(" / ");
  });
  hit.addEventListener("pointerleave", () => { cur.style.display = "none"; });
  return svg;
}

/** Moyenne de r[k] pondérée par w(r) (lignes sans valeur ignorées). */
function moyPond(rows, k, w) {
  let a = 0, b = 0;
  for (const r of rows) { const v = r[k], p = w(r); if (v === null || v === undefined || !Number.isFinite(v) || !(p > 0)) continue; a += v * p; b += p; }
  return b ? a / b : null;
}

/** Agrégats d'un ensemble de lignes quotidiennes, recalculés sur les sommes pour les ratios. */
export function aggregate(rows) {
  const S = (k) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  const n = rows.length || 1;
  const rev = S("revenue");
  return {
    orders: S("orders") / n, revenue: rev / n, otd_rate: S("delivered") ? S("on_time") / S("delivered") : null,
    // définition A2 (moteur 1.3.0) : réservées dès la 1re tentative ÷ 1res tentatives de réservation (≤ 1) ;
    // sans alloc_first_attempts (lignes allégées du laboratoire) : moyenne des taux quotidiens pondérée par les commandes acceptées
    fill_rate: S("alloc_first_attempts") ? S("allocated_first") / S("alloc_first_attempts") : moyPond(rows, "fill_rate", (r) => (Number(r.orders) || 0) - (Number(r.rejected) || 0)),
    stock_days: rows.length ? rows.reduce((a, r) => a + (r.stock_days || 0), 0) / n : null,
    backorders: S("backorders") / n, backlog_orders: S("backlog_orders") / n,
    cost_per_parcel: S("shipped") ? S("logistics_cost") / S("shipped") : null,
    tickets_open: S("tickets_open") / n, response_hours: S("tickets_answered") ? S("response_h_sum") / S("tickets_answered") : null,
    satisfaction: rows.length ? rows.reduce((a, r) => a + (r.satisfaction || 0), 0) / n : null,
    active_customers: rows.length ? rows[rows.length - 1].active_customers : null,
    op_profit: S("op_profit") / n, op_margin: rev ? S("op_profit") / rev : null,
  };
}

/** Tableau des écarts par département entre une base et une variante. */
export function ecartsTable(base, variant, nomBase, nomVar) {
  const byDept = {};
  for (const [k, def] of Object.entries(KPI)) (byDept[def.dept] ||= []).push(k);
  const rows = [];
  for (const [dept, ks] of Object.entries(byDept)) {
    ks.forEach((k, i) => {
      const def = KPI[k], a = base[k], b = variant[k];
      const d = a !== null && b !== null && a !== undefined && b !== undefined ? b - a : null;
      const rel = d !== null && a ? d / Math.abs(a) : null;
      const negligeable = d !== null && (Math.abs(d) < 1e-9 || (rel !== null && Math.abs(rel) < 0.001) || (def.unite === "ratio" && Math.abs(d) < 0.0005));
      const mieux = d === null || negligeable ? null : d * def.sens > 0;
      rows.push(h("tr", {},
        i === 0 ? h("th", { rowspan: ks.length, scope: "rowgroup", style: { verticalAlign: "top" } }, DEPTS[dept]?.nom || dept) : null,
        h("td", { title: def.calc }, def.nom),
        h("td", { class: "num" }, fmt.auto(a, def.unite)), h("td", { class: "num" }, fmt.auto(b, def.unite)),
        h("td", { class: `num ${mieux === null ? "" : mieux ? "ecart-pos" : "ecart-neg"}` },
          d === null ? "—" : negligeable ? "≈ 0" : `${d > 0 ? "+" : ""}${def.unite === "ratio" ? fmt.n(d * 100, 1) + " pt" : fmt.auto(d, def.unite)}`,
          rel !== null && !negligeable && def.unite !== "ratio" ? ` (${rel > 0 ? "+" : ""}${fmt.n(rel * 100, 1)} %)` : "",
          mieux === null ? "" : mieux ? " ▲" : " ▼")));
    });
  }
  return h("table", { class: "tableau", id: "tableau-ecarts" },
    h("caption", {}, "Écarts par département (moyennes de la période ; ratios recalculés sur les sommes). ▲ = mieux pour l'indicateur, ▼ = moins bien."),
    h("thead", {}, h("tr", {}, h("th", {}, "Département"), h("th", {}, "Indicateur"), h("th", { class: "num" }, nomBase), h("th", { class: "num" }, nomVar), h("th", { class: "num" }, "Écart"))),
    h("tbody", {}, rows));
}
