// « La vie de… » : un produit, un fournisseur, une rupture, une réclamation, une campagne, un indicateur,
// et la chaîne causale complète d'un événement. Même frise que « La vie d'une commande » (components/frise.js).
// Tout vient de /api/sim/journey/{type}/{id} et /api/sim/chain/{événement} : aucune donnée inventée.
import { api } from "../api.js";
import { live } from "../live.js";
import { h, fmt, clear, put } from "../util.js";
import { KPI, DEPTS, evtLabel } from "../lexique.js";
import { frise, ficheEtape, lienEntite } from "../components/frise.js";
import { seriesChart } from "../components/series.js";
import { tableOf } from "../components/pfrun.js";

export const title = "La vie de…";

export const TYPES = [
  { id: "produit", nom: "Un produit", q: "Flux de stock, bons, ruptures, ventes" },
  { id: "fournisseur", nom: "Un fournisseur", q: "Délais confirmés et réels, retards et suites" },
  { id: "rupture", nom: "Une rupture", q: "De l'épuisement au déblocage" },
  { id: "reclamation", nom: "Une réclamation", q: "Du motif au ticket, à la réponse, au départ éventuel" },
  { id: "campagne", nom: "Une campagne", q: "Commandes attribuées, charge, effets en aval" },
  { id: "indicateur", nom: "Un indicateur", q: "Série, responsables, traçabilité" },
];
const NOMS = Object.fromEntries(TYPES.map((t) => [t.id, t.nom]));

let V = null;

export async function mount(el, params) {
  V = { el, kind: null, id: null, data: null, sel: 0, company: null };
  V.types = h("div", { class: "vc-filtres", role: "group", "aria-label": "Type d'entité", id: "vie-types" },
    TYPES.map((t) => h("a", { class: "btn", href: `#/vie/${t.id}`, "data-k": t.id, "aria-pressed": "false" }, t.nom.replace(/^Une? /, ""))),
    h("a", { class: "btn", href: "#/commande" }, "commande"));
  V.liste = h("ul", { class: "vc-resultats", id: "vie-liste", "aria-label": "Entités" });
  V.aide = h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: 0 } });
  V.main = h("section", { class: "vc-main", id: "vie-main", "aria-live": "polite" });
  el.append(h("div", { class: "vc" },
    h("aside", { class: "vc-liste" }, h("p", { class: "surtitre" }, "Choisir une histoire"), h("h2", {}, "La vie de…"), V.types, V.liste, V.aide),
    V.main));
  V.onKey = (e) => {
    if (!V?.data?.steps?.length || e.target.closest("input, textarea, select")) return;
    if (e.key === "ArrowRight") { e.preventDefault(); select(Math.min(V.data.steps.length - 1, V.sel + 1)); }
    if (e.key === "ArrowLeft") { e.preventDefault(); select(Math.max(0, V.sel - 1)); }
  };
  document.addEventListener("keydown", V.onKey);
  api.company().then((c) => { if (V) V.company = c; }).catch(() => {});
  await update(params);
}

export function unmount() { if (V) document.removeEventListener("keydown", V.onKey); V = null; }

export async function update(params = []) {
  if (!V) return;
  const kind = params[0] === "chaine" ? "chaine" : (NOMS[params[0]] ? params[0] : "rupture");
  const id = params[1];
  if (kind !== V.kind) { V.kind = kind; await loadList(); }
  for (const a of V.types.querySelectorAll("[data-k]")) a.setAttribute("aria-pressed", String(a.dataset.k === kind));
  if (!live.state?.session?.exists) { clear(V.main).append(h("p", { class: "avis", "data-etat": "attention" }, "Aucune simulation en cours : démarrez-en une depuis le bandeau.")); return; }
  if (kind === "chaine" && id) return openChain(id);
  if (id) return open(kind, id);
  vide(kind);
}

function vide(kind) {
  const t = TYPES.find((x) => x.id === kind);
  clear(V.main).append(h("div", { class: "page", style: { padding: 0 } },
    h("p", { class: "surtitre" }, "Chronologies causales"),
    h("h2", { style: { font: "400 var(--t-3xl)/1.1 var(--f-titre)", margin: "0 0 12px" } }, t ? `La vie d'${t.nom.replace(/^Une? /, (m) => m === "Un " ? "un " : "une ")}` : "La vie de…"),
    h("p", { class: "chapo" }, "Une commande n'est qu'un fil parmi d'autres. Ici, suivez un produit, un fournisseur, une rupture, une réclamation, une campagne ou un indicateur : chaque étape est un événement réel du journal, relié à sa cause. La question posée en haut de chaque page vous guide."),
    h("ul", { class: "parcours-liste" }, TYPES.map((x) => h("li", {}, h("a", { href: `#/vie/${x.id}` }, x.nom), " — ", x.q)))));
}

async function loadList() {
  clear(V.liste);
  if (V.kind === "chaine") { V.liste.append(h("li", { class: "vide", style: { padding: "8px 4px" } }, "Choisissez un type ci-dessus, ou ouvrez une chaîne depuis la fiche d'une étape.")); return; }
  V.aide.textContent = {
    rupture: "Attentes de stock et ventes perdues, les plus récentes d'abord. Lancez une simulation avec une promotion pour en voir davantage.",
    produit: "Les produits qui ont connu le plus de ruptures d'abord.", fournisseur: "Tous les fournisseurs, avec leurs retards.",
    reclamation: "Les tickets les plus récents.", campagne: "Les campagnes lancées (paramétrées ou décidées par le pilotage).",
    indicateur: "Les indicateurs suivis par les départements.",
  }[V.kind] || "";
  try {
    const r = await api.get(`/api/sim/journeys/${V.kind}?limit=60`);
    if (!V) return;
    if (!r.items.length) { V.liste.append(h("li", { class: "vide", style: { padding: "8px 4px" } }, V.kind === "campagne" ? "Aucune campagne dans cette simulation. Démarrez-en une avec « Promotion de printemps » (bouton Nouvelle)." : "Rien pour l'instant : avancez le temps.")); return; }
    for (const it of r.items) {
      V.liste.append(h("li", {}, h("a", { href: `#/vie/${V.kind}/${encodeURIComponent(it.id)}`, "data-id": it.id, "aria-current": String(it.id === V.id) },
        h("span", { class: it.id.length < 14 ? "oid" : "" }, V.kind === "indicateur" ? (KPI[it.id]?.nom || it.label) : it.label),
        it.etat ? h("span", { class: "etiquette", "data-etat": it.etat, style: { fontSize: "10px" } }, it.etat === "critique" ? "perte" : "!") : h("span"),
        h("span", { class: "sous" }, it.sub))));
    }
  } catch (e) { V.liste.append(h("li", { class: "vide" }, e.message)); }
}

async function open(kind, id) {
  V.id = id;
  for (const a of V.liste.querySelectorAll("a")) a.setAttribute("aria-current", String(a.dataset.id === id));
  clear(V.main).append(h("p", { class: "vide" }, "Chargement…"));
  try { V.data = await api.get(`/api/sim/journey/${kind}/${encodeURIComponent(id)}`); }
  catch (e) { clear(V.main).append(h("div", { class: "indisponible" }, h("h2", {}, "Introuvable"), h("p", {}, e.message))); return; }
  if (!V) return;
  render();
}

const unite = (v, u) => (u === "ratio" ? fmt.pct(v) : u === "ƒ" ? fmt.money(v) : typeof v === "number" ? `${fmt.auto(v)}${u ? " " + u : ""}` : v ?? "—");

function render() {
  const d = V.data;
  V.sel = 0;
  clear(V.main);
  const titre = d.kind === "indicateur" ? (KPI[d.id]?.nom || d.id) : d.title;
  put(V.main,
    h("header", { class: "vc-entete" },
      h("div", {},
        h("p", { class: "surtitre" }, `${NOMS[d.kind]} · ${d.steps.length} événement${d.steps.length > 1 ? "s" : ""} du journal`),
        h("h2", { id: "vie-titre" }, d.kind === "rupture" ? "" : "La vie de ", h("span", { class: d.kind === "reclamation" ? "mono" : "" }, titre)),
        h("p", { class: "legende-note mono", style: { margin: "4px 0 0", fontSize: "var(--t-xs)", color: "var(--encre-3)" } }, d.subtitle),
        d.summary.map((x) => h("p", { class: "resume" }, x))),
      h("div", { style: { textAlign: "right", display: "grid", gap: "6px", justifyItems: "end" } },
        d.status ? h("span", { class: "etiquette", "data-etat": d.status.etat || undefined }, d.status.label) : null,
        h("span", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)" } }, `état au ${d.now}`),
        h("button", { class: "btn", onclick: () => open(d.kind, d.id) }, "Actualiser"))),
    question(d.pedagogy),
    h("dl", { class: "vie-faits", id: "vie-faits" }, d.facts.map((f) => h("div", {}, h("dt", {}, f.label), h("dd", {}, f.href ? h("a", { href: f.href }, unite(f.value, f.unit)) : unite(f.value, f.unit))))));
  if (d.steps.length) {
    V.frise = frise(d.steps.map((x) => ({ ...x, role: ["produit", "campagne", "indicateur"].includes(d.kind) && x.stage_name ? x.stage_name : x.role })), { width: V.main.clientWidth, id: "vie-frise", label: `Étapes : ${titre}`, onSelect: select });
    put(V.main, V.frise.el,
      h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: "0 0 8px" } },
        "En haut le métier, en bas le système d'information ; sous chaque étape, son rôle dans cette histoire. Les arcs relient une cause à son effet. ", h("kbd", {}, "←"), " ", h("kbd", {}, "→"), " pour parcourir."),
      V.detail = h("div", { class: "etape-detail", id: "vie-detail" }));
    select(0);
  } else put(V.main, h("p", { class: "avis", style: { margin: "24px 0" } }, "Aucun événement à placer sur la frise pour l'instant."));
  if (d.series.length) {
    const groups = d.kind === "fournisseur" ? [d.series] : d.series.map((x) => [x]);
    put(V.main, h("section", { class: "vie-series" }, h("h3", { class: "surtitre" }, "Dans le temps"),
      h("div", { class: "vie-graphes" }, groups.map((g) => {
        const labels = g[0].points.map((p) => p[2]);
        const by = (se) => { const m = new Map(se.points.map((p) => [p[2], p[1]])); return labels.map((l) => m.get(l) ?? null); };
        const unit = g[0].unit === "ratio" ? "ratio" : undefined;
        return h("figure", {}, h("figcaption", {}, g.map((x) => x.label).join(" et ")),
          seriesChart(g.map((se) => ({ name: se.label, values: by(se) })), labels, { unit, width: 520, height: 180, titre: g[0].label }));
      }))));
  }
  for (const t of d.tables) {
    const rows = t.rows || [];
    const cols = t.cols || (rows[0] ? Object.keys(rows[0]).filter((k) => k !== "cle" && k !== "ev" && k !== "jour_envoi") : []);
    const render = {};
    for (const [c, tpl] of Object.entries(t.link || {})) render[c] = (v) => (v === null || v === undefined ? "—" : h("a", { href: tpl.replace("{v}", encodeURIComponent(v)) }, String(v)));
    if (cols.includes("bon")) render.bon = (v) => h("span", { class: "mono" }, v);
    if (cols.includes("type") && d.kind === "fournisseur") render.type = (v) => evtLabel(v);
    if (t.id === "fenetres") for (const c of ["avant", "pendant", "apres"]) render[c] = (v, r) => unite(v, r.cle === "otd_rate" ? "ratio" : r.cle === "op_profit" ? "ƒ" : "");
    put(V.main, h("section", { class: "vie-table", id: `vie-t-${t.id}` }, h("h3", { class: "surtitre" }, t.title),
      tableOf(rows, cols, { compact: true, labels: t.labels, render, vide: t.vide, etat: (c, v) => (c === "retard_j" && v > 0 ? "attention" : undefined) }),
      t.note ? h("p", { class: "legende-note" }, t.note) : null));
  }
  put(V.main, etapes(d), pedagogie(d), liens(d));
}

function question(p) {
  if (!p?.question) return null;
  return h("aside", { class: "vie-question", id: "vie-question" }, h("p", { class: "surtitre" }, "La question à garder en tête"), h("p", { class: "q" }, p.question),
    p.lecture?.length ? h("ol", {}, p.lecture.map((x) => h("li", {}, x))) : null);
}

/** Étapes du parcours (processes.yaml, section journeys) : combien d'événements de cette instance y tombent. */
function etapes(d) {
  if (!d.stages?.length) return null;
  return h("section", { class: "vie-etapes", id: "vie-etapes" }, h("h3", { class: "surtitre" }, "Les étapes de cette vie"),
    h("ol", {}, d.stages.map((x) => h("li", { "data-vide": String(!x.events_in_view) },
      h("div", { class: "tete" }, h("strong", {}, x.name), h("span", { class: "mono" }, `${DEPTS[x.dept]?.nom || x.dept || ""} · ${x.app || ""}`),
        h("span", { class: "compte" }, x.event_types?.length ? `${x.events_in_view} événement${x.events_in_view > 1 ? "s" : ""} ici` : "sans événement du moteur")),
      h("p", {}, x.question)))));
}

function pedagogie(d) {
  const p = d.pedagogy || {};
  const yaml = p.source === "processes.yaml";
  return h("section", { class: "vie-lecons", id: "vie-lecons" },
    h("div", {},
      h("h3", { class: "surtitre" }, "Ce que cette histoire enseigne"),
      p.lesson ? h("p", { class: "lecon" }, p.lesson) : null,
      !p.lesson && p.lecons?.length ? h("ul", {}, p.lecons.map((x) => h("li", {}, x))) : null,
      p.systemique ? [h("h4", {}, "Lecture systémique"), h("p", {}, p.systemique)] : null,
      p.elsewhere ? [h("h4", {}, `Ailleurs : ${p.elsewhere.sector}`), h("p", {}, p.elsewhere.text)] : null,
      h("p", { class: "legende-note" }, yaml ? "Textes : companies/ostral/processes.yaml, section journeys (architecte d'entreprise)." : "Textes de repli intégrés à l'interface (section journeys de processes.yaml absente).")),
    h("div", {},
      p.questions?.length ? [h("h3", { class: "surtitre" }, "Questions à se poser"), h("ul", {}, p.questions.map((x) => h("li", {}, x)))] : null,
      p.pitfalls?.length ? [h("h3", { class: "surtitre" }, "Pièges"), h("ul", { class: "pieges" }, p.pitfalls.map((x) => h("li", {}, x)))] : null,
      p.tables?.length ? [h("h3", { class: "surtitre" }, "Où sont les données"), h("ul", {}, p.tables.map((x) => h("li", {}, h("code", {}, x))))] : null,
      h("h3", { class: "surtitre" }, "Limites de cette reconstitution"), h("ul", {}, (d.limits || []).map((x) => h("li", {}, x)),
        h("li", {}, "Données fictives, produites par le simulateur : ces histoires décrivent le modèle, pas une entreprise réelle."))));
}

function liens(d) {
  if (!d.links?.length) return null;
  return h("nav", { class: "lecon-suite", "aria-label": "Pour aller plus loin" }, h("p", { class: "surtitre" }, "Continuer l'exploration"),
    h("ul", {}, d.links.map((l) => h("li", {}, h("a", { href: l.href }, l.label)))));
}

function select(i) {
  if (!V?.data?.steps?.length) return;
  V.sel = i;
  V.frise.select(i);
  const d = V.data;
  ficheEtape(V.detail, d.steps[i], { company: V.company,
    onCause: (c) => { const j = d.steps.findIndex((x) => x.id === c); if (j >= 0) select(j); else location.hash = `#/vie/chaine/${c}`; },
    liens: (st) => [lienEntite(st)].filter(Boolean) });
}

// ------------------------------------------------------------------ chaîne causale d'un événement
async function openChain(id) {
  V.id = id;
  clear(V.main).append(h("p", { class: "vide" }, "Recherche des causes et des conséquences…"));
  let c;
  try { c = await api.get(`/api/sim/chain/${encodeURIComponent(id)}?depth=6&max_nodes=400`); }
  catch (e) { clear(V.main).append(h("div", { class: "indisponible" }, h("h2", {}, "Chaîne indisponible"), h("p", {}, e.message))); return; }
  if (!V) return;
  const origin = c.nodes.find((n) => n.depth === 0);
  // frise lisible : ascendants, origine, puis descendants proches (profondeur ≤ 2, 30 au plus)
  const proches = c.nodes.filter((n) => n.depth <= 0 || n.depth <= 2).slice(0, 48);
  V.data = { steps: proches };
  clear(V.main);
  put(V.main,
    h("header", { class: "vc-entete" }, h("div", {},
      h("p", { class: "surtitre" }, `Chaîne causale · ${c.ancestors} cause${c.ancestors > 1 ? "s" : ""} en amont · ${c.descendants} conséquence${c.descendants > 1 ? "s" : ""} en aval${c.truncated ? " (bornée)" : ""}`),
      h("h2", { id: "vie-titre" }, "D'où vient, où mène ", h("span", { class: "mono" }, `n° ${c.event}`)),
      h("p", { class: "resume" }, `« ${origin.step || evtLabel(origin.type)} » (${origin.entity} ${origin.entity_id}, ${origin.at}). `,
        c.ancestors ? `Il descend d'une chaîne de ${c.ancestors} événement${c.ancestors > 1 ? "s" : ""}. ` : "C'est une racine : aucune cause enregistrée. ",
        c.descendants ? `Il a entraîné ${c.descendants} événement${c.descendants > 1 ? "s" : ""}, dans ${Object.keys(c.by_dept).length} département${Object.keys(c.by_dept).length > 1 ? "s" : ""}.` : "Aucune conséquence enregistrée pour l'instant."))),
    h("dl", { class: "vie-faits", id: "vie-faits" },
      Object.entries(c.by_depth).map(([k, v]) => h("div", {}, h("dt", {}, `Conséquences de rang ${k}`), h("dd", {}, v))),
      Object.entries(c.by_dept).map(([k, v]) => h("div", {}, h("dt", {}, `Touche ${DEPTS[k]?.nom || k}`), h("dd", {}, v)))));
  V.frise = frise(proches, { width: V.main.clientWidth, id: "vie-frise", label: "Chaîne causale", onSelect: select, longueAttente: false });
  put(V.main, V.frise.el, V.detail = h("div", { class: "etape-detail", id: "vie-detail" }));
  select(Math.max(0, proches.findIndex((n) => n.depth === 0)));
  put(V.main, h("section", { class: "vie-table", id: "vie-t-chaine" }, h("h3", { class: "surtitre" }, "Tous les maillons"),
    tableOf(c.nodes.map((n) => ({ rang: n.depth, moment: n.at, etape: n.step || evtLabel(n.type), entite: n.entity_id, dept: n.dept, app: n.app, id: n.id })),
      ["rang", "moment", "etape", "entite", "dept", "app", "id"], { compact: true, max: 400,
        labels: { rang: "Rang", moment: "Moment", etape: "Étape", entite: "Entité", dept: "Dépt", app: "Appli", id: "Événement" },
        render: { id: (v) => h("a", { href: `#/vie/chaine/${v}` }, String(v)), rang: (v) => (v < 0 ? `cause ${-v}` : v === 0 ? "origine" : `+${v}`) } })),
    h("section", { class: "vie-lecons" }, h("div", {}, h("h3", { class: "surtitre" }, "Lire une chaîne causale"),
      h("p", {}, "Le rang mesure la distance à l'événement choisi : « cause 1 » est sa cause directe, « +2 » la conséquence d'une conséquence. Une chaîne qui traverse plusieurs départements est une dépendance organisationnelle : celui qui subit n'est pas celui qui décide.")),
      h("div", {}, h("h3", { class: "surtitre" }, "Limites"), h("ul", {}, c.limits.map((x) => h("li", {}, x))))));
}
