// Frise causale à deux couloirs (métier en haut, système d'information en bas) et fiche d'une étape.
// Composant partagé par « La vie d'une commande » et « La vie de… » (produit, fournisseur, rupture…).
// Chaque étape est un événement réel du journal ; les étapes dérivées (derived: true) sont dessinées en pointillé.
import { h, s, fmt, clear, toast } from "../util.js";
import { DEPTS, APPS, evtLabel } from "../lexique.js";

const ETATS = { "order.backordered": "attention", "delivery.failed": "attention", "ticket.opened": "attention", "return.requested": "attention",
  "order.rejected": "critique", "order.cancelled": "critique", "po.delayed": "attention", "incident.started": "critique",
  "demand.lost": "critique", "customer.churned": "critique" };
const MARQUES = new Set(["ancêtre", "ascendant", "origine"]);

/**
 * steps : [{id, ts, at, type, step, dept, app, cause, role, derived, data, data_produced, etat}]
 * opts : {width, id, label, onSelect(i), enCours: {nowMin} | null, premierDerive: index, longueAttente: bool}
 * Retourne {el, select(i)}.
 */
export function frise(steps, opts = {}) {
  const n = Math.max(1, steps.length), x0 = 56;
  const avail = Math.max(700, (opts.width || 1000) - 80);
  const colW = Math.max(100, Math.min(170, (avail - x0 - 10) / n)), W = x0 + n * colW + 10, H = 300;
  const yT = 34, yM = 118, yS = 222;
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, style: `width:${W}px;max-width:none`, role: "list",
    "aria-label": opts.label || "Étapes", id: opts.id || undefined });
  svg.append(s("text", { x: 8, y: yM + 4, class: "couloir-lbl" }, "Métier"), s("text", { x: 8, y: yS + 4, class: "couloir-lbl" }, "SI"),
    s("path", { d: `M${x0 - 20},${yM}H${W - 10}`, stroke: "var(--filet)", "stroke-width": 1 }),
    s("path", { d: `M${x0 - 20},${yS}H${W - 10}`, stroke: "var(--filet)", "stroke-width": 1, "stroke-dasharray": "3 3" }));
  const cx = (i) => x0 + i * colW + colW / 2;
  const idx = new Map(steps.map((st, i) => [st.id, i]));
  // liens causaux : voisins = trait droit ; éloignés = arc au-dessus
  steps.forEach((st, i) => {
    if (!st.cause || !idx.has(st.cause)) return;
    const j = idx.get(st.cause);
    if (j === i - 1) svg.append(s("path", { d: `M${cx(j) + 9},${yM}H${cx(i) - 9}`, class: "lien-causal", "stroke-width": 1.6 }));
    else { const top = yM - 30 - Math.min(40, Math.abs(i - j) * 6); svg.append(s("path", { d: `M${cx(j)},${yM - 10}C${cx(j)},${top} ${cx(i)},${top} ${cx(i)},${yM - 10}`, class: "lien-causal", "stroke-dasharray": "3 2" })); }
  });
  const reels = steps.filter((x) => !x.derived);
  const nReels = opts.premierDerive ?? reels.length;
  if (opts.premierDerive && nReels > 0 && nReels < steps.length)
    svg.append(s("path", { d: `M${cx(nReels - 1) + 9},${yM}H${cx(nReels) - 9}`, stroke: "var(--flux-indicateurs)", "stroke-width": 1.2, "stroke-dasharray": "1 3", fill: "none" }));
  // l'attente la plus longue entre deux étapes consécutives : là où l'entité a « dormi »
  let gapMax = -1, gapI = -1;
  if (opts.longueAttente !== false) steps.forEach((st, i) => { if (i && !st.derived && !steps[i - 1].derived && st.ts - steps[i - 1].ts > gapMax) { gapMax = st.ts - steps[i - 1].ts; gapI = i; } });
  if (gapI > 0 && gapMax >= 240) {
    const xa = cx(gapI - 1) + 12, xb = cx(gapI) - 12;
    svg.append(s("rect", { x: xa, y: yM - 4, width: xb - xa, height: 8, fill: "var(--etat-attention-fond)", opacity: 0.7 }));
    svg.append(s("text", { x: (xa + xb) / 2, y: yM - 10, "text-anchor": "middle", "font-size": 9.5, fill: "var(--etat-attention)", "font-weight": 600 }, "attente la plus longue"));
  }
  const last = reels[reels.length - 1];
  if (opts.enCours && last && opts.enCours.nowMin > last.ts) {
    const xl = cx(nReels - 1);
    svg.append(s("text", { x: xl + colW / 2, y: yT + 16, "text-anchor": "middle", class: "duree", style: "fill: var(--etat-attention); font-weight: 700" }, `+${fmt.duree(opts.enCours.nowMin - last.ts)}…`));
    svg.append(s("text", { x: xl + colW / 2, y: yM - 10, "text-anchor": "middle", "font-size": 9.5, fill: "var(--etat-attention)", "font-weight": 600 }, "attend toujours"));
  }
  let lastDay = null;
  steps.forEach((st, i) => {
    const x = cx(i), derived = st.derived;
    if (!derived) {
      const day = st.at.slice(0, 10);
      if (day !== lastDay) { svg.append(s("text", { x: x - colW / 2 + 4, y: yT - 14, "font-size": 10.5, fill: "var(--encre-2)", "font-weight": 600 }, fmt.dateCourte(day))); lastDay = day; }
      svg.append(s("text", { x, y: yT, class: "t-heure", "text-anchor": "middle", "font-size": 10.5, fill: "var(--encre-3)", "font-family": "var(--f-mono)" }, st.at.slice(11)));
      const prev = steps[i - 1];
      if (prev && !prev.derived) svg.append(s("text", { x: x - colW / 2, y: yT + 16, class: "duree", "text-anchor": "middle",
        style: i === gapI && gapMax >= 240 ? "fill: var(--etat-attention); font-weight: 700" : undefined }, `+${fmt.duree(st.ts - prev.ts)}`));
    } else svg.append(s("text", { x, y: yT, "text-anchor": "middle", "font-size": 10, fill: "var(--flux-indicateurs)", "font-style": "italic" }, "dérivée"));
    const late = st.type === "order.delivered" && st.data?.late_days > 0;
    const etat = st.etat || (late ? "attention" : ETATS[st.type]);
    const g = s("g", { class: "etape", role: "listitem", tabindex: "0", "data-i": i, "data-etat": etat, "data-role": st.role || undefined,
      "aria-label": `${st.step || evtLabel(st.type)}, ${st.at || "étape dérivée"}${st.role ? ", " + st.role : ""}`,
      onclick: () => opts.onSelect?.(i), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); opts.onSelect?.(i); } } });
    g.append(s("path", { d: `M${x},${yM + 9}V${yS - 9}`, stroke: "var(--filet-fort)", "stroke-width": 1, "stroke-dasharray": derived ? "1 3" : "" }));
    g.append(s("circle", { cx: x, cy: yM, r: 8, class: "pastille", "stroke-dasharray": derived ? "2 2" : "" }));
    if (MARQUES.has(st.role)) g.append(s("circle", { cx: x, cy: yM, r: 3, fill: "var(--flux-causal)" }));
    g.append(s("rect", { x: x - 7, y: yS - 7, width: 14, height: 14, class: "pastille", "stroke-dasharray": derived ? "2 2" : "" }));
    // largeur de texte tirée de la colonne (≈ 6,4 px par caractère en 11,5 px, 6 px en mono 10 px) : jamais de débord sur la voisine
    wrap(g, st.step || evtLabel(st.type), x, yM + 26, Math.floor((colW - 12) / 6.4), 12, "var(--encre)", 600, undefined, 2);
    g.append(s("text", { x, y: yM + 58, "text-anchor": "middle", "font-size": 10.5, fill: "var(--encre-3)" }, DEPTS[st.dept]?.nom || st.dept || ""));
    if (st.role && opts.roles !== false) g.append(s("text", { x, y: yM + 72, "text-anchor": "middle", "font-size": 9.5, fill: "var(--flux-causal)", "font-style": "italic" }, st.role.length > Math.floor(colW / 5.6) ? st.role.slice(0, Math.floor(colW / 5.6) - 1) + "…" : st.role, s("title", {}, st.role)));
    g.append(s("text", { x, y: yS + 24, "text-anchor": "middle", "font-size": 11, "font-family": "var(--f-mono)", "font-weight": 700, fill: "var(--flux-donnees)" }, st.app || ""));
    const table = (st.data_produced || [])[0];
    if (table) {
      // plusieurs tables (« a/b ») : la première, puis « +n » ; le nom complet reste en infobulle
      const noms = table.replace(/ \(.*\)/, "").split(/\s*[/,]\s*/).filter(Boolean);
      const autres = noms.length - 1 + Math.max(0, (st.data_produced || []).length - 1);
      wrap(g, noms[0] + (autres ? ` +${autres}` : ""), x, yS + 40, Math.floor((colW - 10) / 6), 11, "var(--encre-3)", 400, "var(--f-mono)", 2,
        (st.data_produced || []).join(" · "));
    }
    svg.append(g);
  });
  const el = h("div", { class: "frise" }, svg);
  return {
    el,
    select(i) {
      for (const g of svg.querySelectorAll(".etape")) g.setAttribute("aria-selected", String(Number(g.dataset.i) === i));
      svg.querySelector(`.etape[data-i="${i}"]`)?.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
    },
  };
}

/**
 * Texte SVG sur plusieurs lignes dans une largeur de `max` caractères : coupe aux espaces, puis aux séparateurs
 * (. _ / -) pour les identifiants, tronque avec « … » au-delà de `maxLines` ; le texte complet va dans <title>.
 */
export function wrap(g, text, x, y, max, lh, fill, weight, family, maxLines = 3, full) {
  max = Math.max(6, max);
  const tokens = [];
  for (const w of String(text).split(" ")) {
    if (w.length <= max) { tokens.push(w); continue; }
    // mot trop long : découpe aux séparateurs (en les gardant en fin de morceau), puis à la longueur
    let buf = "";
    for (const part of w.split(/(?<=[._/-])/)) {
      if ((buf + part).length > max && buf) { tokens.push(buf); buf = ""; }
      buf += part;
      while (buf.length > max) { tokens.push(buf.slice(0, max - 1) + "-"); buf = buf.slice(max - 1); }
    }
    if (buf) tokens.push(buf);
  }
  const lines = []; let cur = "";
  for (const w of tokens) {
    const sep = cur && !/[._/-]$/.test(cur) ? " " : "";
    if ((cur + sep + w).length > max && cur) { lines.push(cur); cur = w; } else cur = cur + sep + w;
  }
  if (cur) lines.push(cur);
  const cut = lines.length > maxLines;
  const shown = lines.slice(0, maxLines);
  if (cut) { const l = shown[maxLines - 1]; shown[maxLines - 1] = (l.length >= max ? l.slice(0, max - 1) : l) + "…"; }
  const t = s("g", { class: "lbl-etape" });
  shown.forEach((l, i) => t.append(s("text", { x, y: y + i * lh, "text-anchor": "middle", "font-size": family ? 10 : 11.5, fill, "font-weight": weight, "font-family": family }, l)));
  if (cut || full) t.append(s("title", {}, full || String(text)));
  g.append(t);
}

/**
 * Fiche d'une étape : vue métier et vue SI côte à côte.
 * opts : {company, onCause(causeId), kpiLink, liens: (st) => [éléments]}
 */
export function ficheEtape(D, st, opts = {}) {
  clear(D);
  const list = (arr) => (arr?.length ? h("ul", {}, arr.map((x) => h("li", {}, x))) : h("p", { class: "vide" }, "—"));
  const proc = opts.company?.processes?.find((p) => p.id === st.process);
  const metier = h("div", {},
    h("p", { class: "surtitre" }, "Vue métier", st.derived ? " · étape dérivée" : st.role ? ` · ${st.role}` : ""),
    h("h3", {}, st.step || evtLabel(st.type)),
    h("dl", { class: "kv" }, h("dt", {}, "Département"), h("dd", {}, DEPTS[st.dept]?.nom || st.dept || "—"),
      h("dt", {}, "Processus"), h("dd", {}, st.process ? `${st.process}${proc ? " — " + proc.name : ""}` : "—"),
      st.at ? [h("dt", {}, "Moment (virtuel)"), h("dd", {}, st.at)] : null,
      st.entity_id ? [h("dt", {}, "Entité"), h("dd", {}, `${st.entity} ${st.entity_id}`)] : null),
    h("p", {}, st.business || "Pas de fiche métier pour ce type d'événement."),
    st.depends_on ? [h("h4", {}, "Dépend de"), list(st.depends_on)] : null,
    st.risks ? [h("h4", {}, "Risques"), list(st.risks)] : null,
    st.consequences ? [h("h4", {}, "Conséquences"), list(st.consequences)] : null,
    st.values ? [h("h4", {}, `Indicateurs du ${st.day}`), h("dl", { class: "kv" }, Object.entries(st.values).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, typeof v === "number" && v < 1.0001 && v > 0 && k.includes("ponctualité") ? fmt.pct(v) : fmt.auto(v))])),
      opts.kpiLink ? h("p", { style: { marginTop: "8px" } }, h("a", { href: opts.kpiLink }, "D'où vient ce chiffre ? →")) : null] : null,
    st.pending ? h("p", { class: "avis" }, st.pending) : null);
  const si = h("div", {},
    h("p", { class: "surtitre" }, "Vue système d'information"),
    h("h3", {}, st.app ? `${st.app} — ${APPS[st.app]?.nom || ""}` : "—"),
    h("p", {}, st.it || "Pas de fiche SI pour ce type d'événement."),
    st.data_produced ? [h("h4", {}, "Données produites"), h("ul", {}, st.data_produced.map((x) => h("li", {}, h("code", {}, x))))] : null,
    st.derived ? h("p", { class: "avis" }, st.note) : [
      h("h4", {}, `Événement n° ${st.id}`, st.cause ? ` · cause n° ${st.cause}` : " · racine"),
      h("pre", {}, JSON.stringify({ type: st.type, entity: `${st.entity} ${st.entity_id}`, dept: st.dept, app: st.app, cause: st.cause, data: st.data }, null, 1)),
      h("p", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
        st.cause ? h("button", { class: "btn btn-discret", onclick: () => (opts.onCause ? opts.onCause(st.cause) : toast("La cause est hors de cette chronologie.")) }, "← aller à la cause") : null,
        h("a", { class: "btn btn-discret", href: `#/vie/chaine/${st.id}` }, "Chaîne causale complète →"),
        ...(opts.liens?.(st) || []))]);
  D.append(metier, si);
  if (st.lesson) D.append(h("div", { style: { gridColumn: "1 / -1", borderLeft: 0, paddingLeft: 0 } }, h("h4", {}, "Comprendre cette étape"), h("div", { class: "lecon" }, st.lesson)));
}

/** Lien vers la « vie » de l'entité portée par un événement, quand elle existe. */
export function lienEntite(st) {
  const d = st.data || {};
  if (st.entity === "order") return h("a", { class: "btn btn-discret", href: `#/commande/${st.entity_id}` }, `La vie de ${st.entity_id} →`);
  if (st.entity === "ticket") return h("a", { class: "btn btn-discret", href: `#/vie/reclamation/${st.entity_id}` }, `La vie de ${st.entity_id} →`);
  if (st.entity === "campaign") return h("a", { class: "btn btn-discret", href: `#/vie/campagne/${st.entity_id}` }, "La vie de la campagne →");
  if (st.entity === "stock" && d.sku) return h("a", { class: "btn btn-discret", href: `#/vie/produit/${d.sku}` }, `La vie de ${d.sku} →`);
  if (st.entity === "purchase_order" && d.supplier) return h("a", { class: "btn btn-discret", href: `#/vie/fournisseur/${d.supplier}` }, `Le fournisseur ${d.supplier} →`);
  if (st.type === "order.backordered" || st.type === "demand.lost") return h("a", { class: "btn btn-discret", href: `#/vie/rupture/${st.id}` }, "La vie de cette rupture →");
  return null;
}
