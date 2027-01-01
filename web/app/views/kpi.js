// « D'où vient un chiffre » : descente réelle d'un indicateur publié par la plateforme data (A3)
// jusqu'aux enregistrements sources et aux événements du simulateur, puis jusqu'à la vie d'une commande.
// Sans plateforme, ou pour un indicateur qu'elle ne publie pas : calcul de référence du moteur.
import { api, modules, ApiError } from "../api.js";
import { live } from "../live.js";
import { h, fmt, clear, put } from "../util.js";
import { KPI, DEPTS, evtLabel } from "../lexique.js";
import { seriesChart } from "../components/series.js";
import { indisponible } from "./laboratoire.js";
import { ensureState, pickRun, rememberRun, runSelect, noRunPanel, buildPanel, orderLink, tableOf } from "../components/pfrun.js";

export const title = "D'où vient un chiffre";
let root;
const MOTEUR = {
  otd_rate: { num: "on_time", den: "delivered", evt: "order.delivered", note: "Un événement order.delivered porte on_time = vrai si le jour de livraison ≤ jour promis." },
  fill_rate: { num: "allocated_first", den: "alloc_first_attempts", evt: "order.allocated", note: "Numérateur : commandes réservées dès la première tentative ; dénominateur : premières tentatives de réservation (moteur 1.3.0). Le taux ne peut donc pas dépasser 100 %." },
  orders: { num: "orders", evt: "order.created", note: "Un événement order.created = une commande." },
  revenue: { num: "revenue", evt: "order.shipped", note: "Le chiffre d'affaires est reconnu à l'expédition (order.shipped), pas à la commande." },
  backorders: { num: "backorders", evt: "order.backordered", note: "Stock : commandes en attente en fin de journée (état, pas un flux)." },
};
const COUCHE = { marts: "Analytique", core: "Métier", staging: "Standardisée", raw: "Brute", evenements: "Événements", sources: "Sources", seeds: "Référentiel" };
export const pfFmt = (v, unit) => (typeof unit === "string" && unit.startsWith("ƒ") ? fmt.money(v) : fmt.auto(v, unit === "ratio" ? "ratio" : undefined));

export async function mount(el, params) { root = h("div", { class: "page" }); el.append(root); await update(params); }

export async function update(params = []) {
  clear(root);
  const id = params[0] || "otd_rate";
  const m = await modules();
  put(root, h("p", { class: "surtitre" }, "Traçabilité"));
  if (!m.platform?.available) {
    put(root, h("h2", {}, KPI[id]?.nom || id), indisponible("La traçabilité par la plateforme data", "Chaque étape du calcul, de la valeur publiée aux événements d'origine.", "datafactory.platform.api", m.platform?.reason));
    return moteur(id);
  }
  const [{ runs }] = await Promise.all([api.runs(), ensureState()]);
  if (!runs.length) { put(root, h("h2", {}, "D'où vient un chiffre"), noRunPanel()); return moteur(id); }
  const run = pickRun(runs, params[1]); rememberRun(run);
  const info = runs.find((r) => r.run_id === run);
  const head = h("div");
  put(root, head);
  put(head, runSelect(runs, run, (r) => { location.hash = `#/kpi/${id}/${encodeURIComponent(r)}`; }));
  if (!info.has_platform) { put(root, h("h2", {}, "D'où vient un chiffre"), buildPanel(info, () => update(params))); return; }
  let kpis;
  try { kpis = (await api.get(`/api/platform/${encodeURIComponent(run)}/kpis`)).kpis; }
  catch (e) { if (e instanceof ApiError && e.status === 409) { put(root, buildPanel(info, () => update(params))); return; } throw e; }
  // boutons de traçabilité : seulement les indicateurs publiés par la plateforme
  put(root, h("nav", { class: "vc-filtres", style: { margin: "8px 0 24px" }, "aria-label": "Indicateurs publiés" },
    kpis.map((k) => h("a", { class: "btn", href: `#/kpi/${k.id}/${encodeURIComponent(run)}`, "aria-pressed": String(k.id === id) }, k.name))));
  const k = kpis.find((x) => x.id === id);
  if (!k) {
    put(root, h("h2", {}, KPI[id]?.nom || id), h("p", { class: "avis", "data-etat": "attention" },
      `« ${KPI[id]?.nom || id} » est un indicateur du moteur que la plateforme ne publie pas : il n'a pas de chaîne de traçabilité. Voici son calcul de référence.`));
    return moteur(id);
  }
  await trace(run, k, params[2]);
}

/** Un ratio publié au-delà de 100 % (contrôle A3 assert_ratio_kpis_within_bounds) : le signaler à côté des valeurs. */
function horsBornes(k) {
  if (k.unit !== "ratio") return null;
  const hors = k.daily.filter((d) => d.value !== null && (d.value > 1 || d.value < 0));
  if (!hors.length) return null;
  const pire = hors.reduce((a, b) => (Math.abs(b.value - 0.5) > Math.abs(a.value - 0.5) ? b : a));
  return h("p", { class: "avis", "data-etat": "attention", id: "kpi-hors-bornes" },
    h("strong", {}, `Ratio hors de [0 ; 100 %] sur ${hors.length} jour(s)`), ` (jusqu'à ${pfFmt(pire.value, "ratio")} le ${pire.date_day}). `,
    "Un ratio ne devrait pas dépasser 100 % : ici, la définition publiée par la plateforme date numérateur et dénominateur par des événements différents. ",
    k.id === "fill_rate" ? "Depuis le moteur 1.3.0, le taux de service du moteur rapporte les réservées dès la 1re tentative aux 1res tentatives (≤ 100 %) ; la plateforme n'est pas encore alignée (demande faite à A3)." : "Contrôle qualité : assert_ratio_kpis_within_bounds.");
}

async function trace(run, k, day) {
  const days = k.daily.filter((d) => d.value !== null);
  const sel = h("select", { id: "kpi-jour", "aria-label": "Jour tracé" }, h("option", { value: "" }, "dernier jour réconcilié"),
    days.slice().reverse().map((d) => h("option", { value: d.date_day, selected: d.date_day === day }, `${d.date_day} — ${pfFmt(d.value, k.unit)}`)));
  sel.addEventListener("change", () => { location.hash = `#/kpi/${k.id}/${encodeURIComponent(run)}${sel.value ? "/" + sel.value : ""}`; });
  put(root, h("h2", {}, k.name),
    h("p", { class: "chapo" }, k.definition),
    h("dl", { class: "kv", style: { maxWidth: "760px" } }, h("dt", {}, "Formule"), h("dd", {}, k.formula), h("dt", {}, "Propriétaire"), h("dd", {}, DEPTS[k.owner]?.nom || k.owner),
      h("dt", {}, "Sources"), h("dd", { class: "mono" }, (k.sources || []).join(", ")), k.target != null ? [h("dt", {}, "Cible / alerte"), h("dd", {}, `${pfFmt(k.target, k.unit)} / ${pfFmt(k.alert, k.unit)}`)] : null,
      h("dt", {}, "Vérité du moteur"), h("dd", { class: "mono" }, k.truth || "—")),
    h("figure", { style: { margin: "16px 0" } }, seriesChart([{ name: k.name, values: k.daily.map((d) => d.value) }], k.daily.map((d) => d.date_day), { unit: k.unit === "ratio" ? "ratio" : undefined, width: 900, height: 200 }),
      h("figcaption", { style: { fontSize: "var(--t-xs)", color: "var(--encre-3)" } }, "Valeurs publiées par marts.mart_kpi_daily (un point par jour ; vide = dénominateur nul).")),
    horsBornes(k),
    h("label", { class: "champ", style: { maxWidth: "360px" } }, h("span", {}, "Jour à tracer"), sel));
  const zone = h("section", { id: "kpi-trace" }, h("p", { class: "vide" }, "Calcul de la traçabilité…"));
  put(root, zone);
  let t;
  try { t = await api.get(`/api/platform/${encodeURIComponent(run)}/kpi/${k.id}/trace` + (day ? `?day=${day}` : "")); }
  catch (e) { put(clear(zone), h("p", { class: "avis", "data-etat": "critique" }, e.message)); return; }
  put(clear(zone), 
    h("h3", { class: "surtitre", style: { marginTop: "24px" } }, `Descente : ${t.name} le ${t.day} = ${pfFmt(t.value, t.unit)}`),
    t.reconciliation_note ? h("p", { class: "avis", "data-etat": "attention" }, t.reconciliation_note) : null,
    h("ol", { class: "descente" }, t.steps.map((st, i) => h("li", { "data-couche": COUCHE[st.layer] || st.layer, id: `etape-${i}` },
      h("h3", {}, st.table, h("small", {}, st.row_count == null ? "définition" : `${fmt.n(st.row_count)} ligne${st.row_count > 1 ? "s" : ""}`)),
      h("p", {}, st.explanation || ""),
      st.sql ? h("details", {}, h("summary", {}, "Requête SQL"), h("pre", {}, st.sql)) : null,
      st.sample?.length ? (st.layer === "evenements" ? evenements(run, st.sample) : h("details", { open: i === 0 }, h("summary", {}, `Échantillon (${st.sample.length})`), tableOf(st.sample, null, { compact: true, max: 10 }))) : null))),
    h("h3", { class: "surtitre", style: { marginTop: "16px" } }, "Lignage des colonnes"),
    h("p", { class: "mono", style: { fontSize: "var(--t-s)" } }, (t.column_lineage || []).map((g) => g.join(" + ")).join("  ←  ") || "—"),
    h("h3", { class: "surtitre", style: { marginTop: "16px" } }, `Enregistrements sources (${t.source_records?.length || 0})`),
    h("p", { style: { fontSize: "var(--t-s)", color: "var(--encre-2)", maxWidth: "75ch" } }, "Où chaque ligne est née : fichier du système source, numéro de ligne, lot d'ingestion et position dans le journal des modifications (LSN)."),
    tableOf(t.source_records || [], ["key", "table", "source_file", "source_row", "batch", "ingested_at", "lsn"], { compact: true, max: 30,
      render: { key: (v) => (/^CMD-/.test(v) ? orderLink(run, v) : v) } }));
}

function evenements(run, rows) {
  return h("div", {}, h("p", { style: { fontSize: "var(--t-s)" } }, "Les identifiants sont ceux du moteur : ouvrez la commande pour voir toute sa chronologie causale."),
    tableOf(rows, ["event_id", "occurred_at", "event_type", "entity_id", "app", "dept", "cause_id"], { compact: true, labels: { event_type: "type" },
      render: { entity_id: (v) => (/^CMD-/.test(v) ? orderLink(run, v) : v), event_type: (v) => `${evtLabel(v)} (${v})` } }));
}

async function moteur(id) {
  const def = KPI[id];
  if (!def) return;
  put(root, h("h3", { class: "surtitre", style: { margin: "32px 0 8px" } }, "Calcul de référence du moteur (session vivante)"),
    h("p", {}, `Définition : ${def.calc}. Indicateur suivi par ${DEPTS[def.dept]?.nom || def.dept}.`));
  if (!live.state?.session?.exists) { put(root, h("p", { class: "vide" }, "Démarrez une simulation pour voir les valeurs.")); return; }
  const { daily } = await api.daily();
  if (!daily.length) { put(root, h("p", { class: "vide" }, "Aucun jour encore clôturé.")); return; }
  put(root, h("figure", { style: { margin: 0 } }, seriesChart([{ name: def.nom, values: daily.map((r) => def.f(r)) }], daily.map((r) => r.date), { unit: def.unite, width: 900, height: 220 })));
  const mo = MOTEUR[id]; const last = daily[daily.length - 1];
  if (!mo) return;
  put(root, h("table", { class: "tableau", style: { maxWidth: "720px", marginTop: "16px" } }, h("caption", {}, `Dernier jour clôturé : ${last.date}`),
    h("tbody", {}, h("tr", {}, h("td", {}, "Numérateur"), h("td", { class: "mono" }, mo.num), h("td", { class: "num" }, fmt.n(last[mo.num], 2))),
      mo.den ? h("tr", {}, h("td", {}, "Dénominateur"), h("td", { class: "mono" }, mo.den), h("td", { class: "num" }, fmt.n(last[mo.den]))) : null,
      h("tr", {}, h("td", {}, "Valeur"), h("td", {}, ""), h("td", { class: "num" }, fmt.auto(def.f(last), def.unite))))),
    h("p", { style: { maxWidth: "70ch" } }, mo.note));
  const ev = await api.events({ type: mo.evt, limit: 12, before: live.state.counts.events + 1 });
  put(root, h("h3", { class: "surtitre", style: { margin: "24px 0 8px" } }, `Derniers événements comptés (${evtLabel(mo.evt)})`),
    h("ul", { class: "liste-filet", style: { maxWidth: "720px" } }, ev.events.map((e) => h("li", {}, h("span", { class: "mono" }, e.at), " · ",
      e.entity === "order" ? h("a", { href: `#/commande/${e.entity_id}` }, e.entity_id) : e.entity_id))));
}
