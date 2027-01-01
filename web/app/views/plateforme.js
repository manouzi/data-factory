// Plateforme data (A3) : catalogue, lignage, qualité et réconciliation, pipeline, incidents data.
// Chaque onglet lit un point d'accès réel de /api/platform/<run>/… ; rien n'est recalculé ici.
import { api, modules, ApiError } from "../api.js";
import { h, s, fmt, clear, toast, put } from "../util.js";
import { indisponible } from "./laboratoire.js";
import { ensureState, pickRun, rememberRun, runSelect, noRunPanel, buildPanel, tableOf } from "../components/pfrun.js";

export const title = "Plateforme data";
const ONGLETS = [["catalogue", "Catalogue"], ["lignage", "Lignage"], ["qualite", "Qualité et réconciliation"], ["pipeline", "Pipeline"], ["incidents", "Incidents data"], ["enquete", "Enquête"]];
const COUCHES = ["sources", "raw", "seeds", "staging", "core", "marts", "consommation"];
const NOM_COUCHE = { sources: "Systèmes sources", raw: "Brute", seeds: "Référentiels", staging: "Standardisée", core: "Métier", marts: "Analytique", consommation: "Consommation" };
let root, V;

export async function mount(el, params) { root = h("div", { class: "page pf" }); el.append(root); await update(params); }
export function unmount() { V = null; }

export async function update(params = []) {
  clear(root);
  put(root, h("p", { class: "surtitre" }, "Comprendre"), h("h2", {}, "Plateforme data"),
    h("p", { class: "chapo" }, "Comment les systèmes sources d'Ostral deviennent des tables analytiques, puis des indicateurs — avec leurs défauts, leur fraîcheur et leur traçabilité. ",
      h("a", { href: "portal/plateforme/index.html" }, "Lire les leçons de la plateforme →")));
  const m = await modules();
  if (!m.platform?.available) { put(root, indisponible("La plateforme data", "Sources → ingestion → couches → indicateurs ; catalogue, qualité, observabilité.", "datafactory.platform.api", m.platform?.reason)); return; }
  const [{ runs }] = await Promise.all([api.runs(), ensureState()]);
  if (!runs.length) { put(root, noRunPanel()); return; }
  const run = pickRun(runs, params[0]);
  rememberRun(run);
  const onglet = ONGLETS.some(([k]) => k === params[1]) ? params[1] : "catalogue";
  V = { run, runs, onglet, sub: params[2], info: runs.find((r) => r.run_id === run) };
  put(root, runSelect(runs, run, (id) => { location.hash = `#/plateforme/${encodeURIComponent(id)}/${V.onglet}`; }));
  if (!V.info.has_platform) { put(root, buildPanel(V.info, () => update([run, onglet]))); return; }
  const tabs = h("div", { class: "onglets", role: "tablist" }, ONGLETS.map(([k, l]) => h("button", { role: "tab", "aria-selected": String(k === onglet), id: `onglet-${k}`,
    onclick: () => { location.hash = `#/plateforme/${encodeURIComponent(run)}/${k}`; } }, l)));
  V.zone = h("section", { role: "tabpanel", id: "pf-zone" });
  put(root, tabs, V.zone);
  const P = (k) => api.get(`/api/platform/${encodeURIComponent(run)}/${k}`);
  try {
    if (onglet === "catalogue") await catalogue(P);
    if (onglet === "lignage") await lignage(P);
    if (onglet === "qualite") await qualite(P);
    if (onglet === "pipeline") await pipeline(P);
    if (onglet === "incidents") await incidents(P);
    if (onglet === "enquete") await enquete(params[2]);
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) { put(clear(V.zone), buildPanel(V.info, () => update([run, onglet]))); return; }
    put(V.zone, h("p", { class: "avis", "data-etat": "critique" }, e.message));
  }
}

// ---------------------------------------------------------------- catalogue
async function catalogue(P) {
  const c = await P("catalog");
  const det = h("div", { id: "pf-detail" });
  const filtre = h("input", { type: "search", placeholder: "Filtrer (nom, couche, propriétaire)…", "aria-label": "Filtrer les tables", style: { maxWidth: "360px" } });
  const zone = h("div");
  const draw = () => {
    const q = filtre.value.trim().toLowerCase();
    const rows = c.tables.filter((t) => !q || `${t.relation} ${t.layer} ${t.owner} ${t.description}`.toLowerCase().includes(q));
    put(clear(zone), tableOf(rows, ["relation", "layer", "grain", "owner", "rows", "description"], {
      compact: true, labels: { relation: "Table", layer: "Couche", grain: "Grain", owner: "Propriétaire", rows: "Lignes", description: "Description" },
      onRow: (t) => tableDetail(P, t, det) }));
  };
  filtre.addEventListener("input", draw);
  const sz = c.sizes || {};
  put(V.zone, h("p", {}, `${c.tables.length} tables documentées · ${c.kpis?.length ?? 0} indicateurs · ${c.glossary?.length ?? 0} termes de glossaire métier · brut ${fmt.n((sz.raw_bytes || 0) / 1e6, 1)} Mo, Parquet ${fmt.n((sz.parquet_bytes || 0) / 1e6, 1)} Mo.`),
    filtre, h("div", { class: "grille-2", style: { alignItems: "start", gap: "24px" } }, zone, det));
  draw();
}

async function tableDetail(P, t, det) {
  put(clear(det), h("h3", { class: "mono" }, t.relation),
    h("p", {}, t.description || "Pas de description."),
    h("dl", { class: "kv" }, h("dt", {}, "Couche"), h("dd", {}, NOM_COUCHE[t.layer] || t.layer), h("dt", {}, "Grain"), h("dd", {}, t.grain || "—"),
      h("dt", {}, "Propriétaire"), h("dd", {}, t.owner || "—"), h("dt", {}, "Lignes"), h("dd", {}, fmt.n(t.rows)), h("dt", {}, "Fichier"), h("dd", { class: "mono" }, t.file || "—"),
      h("dt", {}, "Amont"), h("dd", { class: "mono" }, (t.upstream || []).join(", ") || "—"), h("dt", {}, "Aval"), h("dd", { class: "mono" }, (t.downstream || []).join(", ") || "—")),
    t.columns?.length ? tableOf(t.columns.map((c) => (typeof c === "string" ? { colonne: c } : c)), null, { compact: true, max: 60 }) : null);
  if (/^(raw|seeds|staging|core|marts|ops)\./.test(t.relation)) {
    try {
      const r = await P(`table/${t.relation}?limit=8`);
      put(det, h("h4", { class: "surtitre", style: { marginTop: "16px" } }, `Aperçu (${fmt.n(r.count)} lignes au total)`), tableOf(r.rows, null, { compact: true }));
    } catch (e) { put(det, h("p", { class: "vide" }, e.message)); }
  }
}

// ---------------------------------------------------------------- lignage (graphe en colonnes par couche)
async function lignage(P) {
  const [lin, cat] = await Promise.all([P("lineage"), P("catalog")]);
  const byId = new Map(lin.nodes.map((n) => [n.id, n]));
  const cols = COUCHES.map((c) => lin.nodes.filter((n) => n.layer === c).sort((a, b) => (a.kind + a.label).localeCompare(b.kind + b.label)));
  const NW = 150, NH = 13, GAP = 4, CW = 178, top = 30;
  const H = top + Math.max(...cols.map((c) => c.length)) * (NH + GAP) + 10, W = COUCHES.length * CW;
  const pos = new Map();
  cols.forEach((c, ci) => c.forEach((n, i) => pos.set(n.id, [ci * CW + 8, top + i * (NH + GAP)])));
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Lignage : ${lin.nodes.length} nœuds, ${lin.edges.length} liens` });
  COUCHES.forEach((c, ci) => svg.append(s("text", { x: ci * CW + 8, y: 16, "font-size": 10, "font-weight": 600, fill: "var(--encre-3)", "letter-spacing": "1" }, (NOM_COUCHE[c] || c).toUpperCase())));
  const paths = lin.edges.filter((e) => pos.has(e.from) && pos.has(e.to)).map((e) => {
    const [x1, y1] = pos.get(e.from), [x2, y2] = pos.get(e.to);
    const a = [x1 + NW, y1 + NH / 2], b = [x2, y2 + NH / 2];
    const p = s("path", { d: `M${a[0]},${a[1]} C${a[0] + 20},${a[1]} ${b[0] - 20},${b[1]} ${b[0]},${b[1]}` });
    p._e = e; svg.append(p); return p;
  });
  const nodes = new Map();
  for (const n of lin.nodes) {
    const [x, y] = pos.get(n.id) || [0, 0];
    const g = s("g", { class: "n", transform: `translate(${x},${y})`, tabindex: "0", "data-id": n.id });
    g.append(s("rect", { width: NW, height: NH, rx: 2 }), s("text", { x: 4, y: 9.5 }, (n.label || n.id).replace(/^(raw|staging|core|marts|seeds)\./, "").slice(0, 26)));
    g.append(s("title", {}, `${n.label} (${n.kind}${n.owner ? ", " + n.owner : ""})`));
    g.addEventListener("click", () => select(n.id)); g.addEventListener("keydown", (e) => { if (e.key === "Enter") select(n.id); });
    svg.append(g); nodes.set(n.id, g);
  }
  const up = new Map(), down = new Map();
  for (const e of lin.edges) { (up.get(e.to) || up.set(e.to, []).get(e.to)).push(e.from); (down.get(e.from) || down.set(e.from, []).get(e.from)).push(e.to); }
  const closure = (start, m) => { const seen = new Set(), st = [start]; while (st.length) { for (const x of m.get(st.pop()) || []) if (!seen.has(x)) { seen.add(x); st.push(x); } } return seen; };
  const det = h("div", { id: "pf-detail" });
  function select(id) {
    const A = closure(id, up), D = closure(id, down);
    for (const [k, g] of nodes) g.setAttribute("class", `n ${k === id ? "sel" : A.has(k) ? "amont" : D.has(k) ? "aval" : ""}`);
    for (const p of paths) { const e = p._e; p.classList.toggle("actif", (e.to === id || A.has(e.to)) && (A.has(e.from) || e.from === id) || (e.from === id || D.has(e.from)) && (D.has(e.to) || e.to === id)); }
    const n = byId.get(id), t = cat.tables.find((x) => x.relation === id);
    put(clear(det), h("h3", { class: "mono" }, n.label), h("p", {}, `${n.kind} · couche ${NOM_COUCHE[n.layer] || n.layer}${n.owner ? " · " + n.owner : ""} — ${A.size} nœuds en amont (bleu), ${D.size} en aval (ocre).`),
      t ? h("p", {}, t.description || "", t.grain ? ` Grain : ${t.grain}.` : "") : null,
      n.kind === "kpi" ? h("p", {}, h("a", { href: `#/kpi/${id.replace(/^kpi:/, "")}` }, "D'où vient ce chiffre ? →")) : null);
  }
  put(V.zone, h("p", {}, `${lin.nodes.length} nœuds, ${lin.edges.length} liens de tables, ${Array.isArray(lin.column_edges) ? lin.column_edges.length : lin.column_edges} liens de colonnes. Cliquez un nœud : son amont et son aval s'allument. Ce graphe est celui que la plateforme écrit à chaque construction (_ops/lineage.json, aussi exporté en OpenLineage).`),
    h("div", { class: "lignage" }, svg), det);
  const kpi = lin.nodes.find((n) => n.kind === "kpi" && /otd/.test(n.id)); if (kpi) select(kpi.id);
}

// ---------------------------------------------------------------- qualité
async function qualite(P) {
  const q = await P("quality");
  const n = (st) => q.results.filter((r) => r.status === st).length;
  const etat = (c, v) => (c === "status" || c === "verdict") ? (/échec|diverg/.test(v) ? "critique" : /avert|documenté/.test(v) ? "attention" : undefined) : undefined;
  const mauvais = q.results.filter((r) => r.status !== "réussi");
  put(V.zone, 
    h("p", {}, `${q.results.length} contrôles : ${n("réussi")} réussis, ${n("avertissement")} avertissements, ${n("échec")} échecs. Historique sur ${q.history_builds} construction(s).`),
    h("h3", { class: "surtitre" }, "Réconciliation avec la vérité du simulateur"),
    h("p", { style: { maxWidth: "75ch" } }, "Chaque indicateur publié est recalculé depuis la vérité du moteur et comparé, jour par jour. Un écart « documenté » a une raison connue ; un écart « divergent » est un défaut."),
    tableOf(q.reconciliation, ["kpi_id", "verdict", "days", "max_abs_diff", "rule"], { compact: true, etat, labels: { kpi_id: "Indicateur", verdict: "Verdict", days: "Jours", max_abs_diff: "Écart max", rule: "Règle" },
      render: { kpi_id: (v) => h("a", { href: `#/kpi/${v}` }, v) } }),
    h("h3", { class: "surtitre", style: { marginTop: "24px" } }, `Contrôles non réussis (${mauvais.length})`),
    tableOf(mauvais, ["check_id", "kind", "target", "severity", "status", "failing_rows", "detail", "owner"], { compact: true, etat, vide: "Tous les contrôles sont réussis." }),
    h("details", { style: { marginTop: "16px" } }, h("summary", {}, `Tous les contrôles (${q.results.length})`),
      tableOf(q.results, ["check_id", "kind", "target", "severity", "status", "failing_rows", "detail", "owner"], { compact: true, etat, max: 500 })));
}

// ---------------------------------------------------------------- pipeline
async function pipeline(P) {
  const p = await P("pipeline");
  const b = p.last_build || {};
  const layers = Object.entries(b.layers || {}).map(([k, v]) => ({ couche: k, ...v }));
  const t0 = Math.min(...p.tasks.map((t) => Date.parse(t.started_at))), t1 = Math.max(...p.tasks.map((t) => Date.parse(t.ended_at || t.started_at)));
  const W = 900, RH = 9, svg = s("svg", { viewBox: `0 0 ${W} ${p.tasks.length * (RH + 2) + 24}`, role: "img", "aria-label": "Chronologie des tâches de la dernière construction", style: "width:100%;height:auto;background:var(--calque);border:1px solid var(--filet)" });
  const sx = (ms) => 190 + ((ms - t0) / Math.max(1, t1 - t0)) * (W - 200);
  p.tasks.forEach((t, i) => {
    const y = 14 + i * (RH + 2), a = sx(Date.parse(t.started_at)), z = sx(Date.parse(t.ended_at || t.started_at));
    svg.append(s("text", { x: 4, y: y + 7.5, "font-size": 7.5, "font-family": "var(--f-mono)", fill: "var(--encre-2)" }, t.task_id.slice(0, 34)),
      s("rect", { x: a, y, width: Math.max(1.5, z - a), height: RH, fill: t.status === "succes" ? "var(--encre-2)" : "var(--etat-critique-trait)" }, s("title", {}, `${t.task_id} · ${t.layer} · ${fmt.n(t.seconds, 2)} s · ${t.status}${t.rows_out != null ? " · " + fmt.n(t.rows_out) + " lignes" : ""}`)));
  });
  svg.append(s("text", { x: W - 4, y: 10, "text-anchor": "end", "font-size": 8, fill: "var(--encre-3)" }, `${fmt.n((t1 - t0) / 1000, 1)} s`));
  put(V.zone, 
    h("p", {}, `Dernière construction ${b.build_id || "—"} : ${b.status || "—"} en ${fmt.n(b.seconds, 1)} s, ${b.built_days ?? "—"} jours construits${b.resumed_from ? `, reprise de ${b.resumed_from}` : ""}.`),
    tableOf(layers, ["couche", "tasks", "seconds", "rows_out"], { compact: true, labels: { couche: "Couche", tasks: "Tâches", seconds: "Secondes", rows_out: "Lignes produites" } }),
    h("h3", { class: "surtitre", style: { marginTop: "24px" } }, `Chronologie des ${p.tasks.length} tâches`), svg,
    h("h3", { class: "surtitre", style: { marginTop: "24px" } }, "Historique des constructions"),
    tableOf(p.history.map((x) => ({ ...x, qualite: x.quality ? `${x.quality.réussi}/${x.quality.total}` : "—", duckdb_mo: x.disk_bytes?.duckdb ? x.disk_bytes.duckdb / 1e6 : null })),
      ["build_id", "label", "status", "seconds", "built_days", "qualite", "duckdb_mo"], { compact: true, labels: { duckdb_mo: "DuckDB (Mo)", qualite: "Contrôles réussis" } }),
    h("h3", { class: "surtitre", style: { marginTop: "24px" } }, "Journal d'ingestion (derniers lots)"),
    tableOf(p.ingestion_log_tail.slice().reverse(), ["system", "batch", "cutoff", "dataset", "rows", "duplicates", "late", "schema", "status"], { compact: true, etat: (c, v) => c === "status" && v !== "ok" ? "attention" : undefined }));
}

// ---------------------------------------------------------------- incidents data (déclarés)
async function incidents(P) {
  const d = await P("incidents");
  const kinds = Object.entries(d.catalog);
  const kind = h("select", { id: "inc-kind" }, h("option", { value: "" }, "Au hasard"), kinds.map(([k, v]) => h("option", { value: k }, `${v.name} (${v.system.toUpperCase()})`)));
  const jour = h("input", { type: "number", id: "inc-day", min: "1", max: String(V.info.simulated_days - 1), placeholder: "au hasard" });
  const out = h("div", { id: "inc-resultat" });
  const btn = h("button", { class: "btn btn-principal", id: "inc-go", onclick: async () => {
    btn.disabled = true; const t0 = performance.now();
    const timer = setInterval(() => { btn.textContent = `Reconstruction du bac à sable… ${Math.round((performance.now() - t0) / 1000)} s`; }, 500);
    try {
      const body = {};
      if (kind.value) body.kind = kind.value;
      if (jour.value) body.day = Number(jour.value);
      const r = await api.post(`/api/platform/${encodeURIComponent(V.run)}/incidents`, body);
      renderIncident(r, out);
    } catch (e) { toast(e.message, "critique"); }
    clearInterval(timer); btn.disabled = false; btn.textContent = "Injecter et reconstruire";
  } }, "Injecter et reconstruire");
  put(V.zone,
    h("p", { style: { maxWidth: "75ch" } }, "Un incident data abîme les fichiers sources d'une copie du run (bac à sable), puis la plateforme est entièrement reconstruite. On mesure ce que les contrôles détectent et ce que deviennent les indicateurs. Ici l'incident est déclaré : vous savez ce qui a été cassé. Pour chercher une cause cachée, ouvrez l'onglet ",
      h("a", { href: `#/plateforme/${encodeURIComponent(V.run)}/enquete` }, "Enquête"), "."),
    h("ul", { class: "liste-filet", id: "inc-liste" }, kinds.map(([k, v]) => h("li", {}, h("strong", {}, v.name), ` — ${v.system.toUpperCase()} : ${v.what}`))),
    h("div", { class: "grille-3", style: { alignItems: "end" } }, h("label", { class: "champ" }, h("span", {}, "Incident"), kind), h("label", { class: "champ" }, h("span", {}, "Jour d'injection"), jour)),
    h("p", {}, btn), out);
  const joues = (d.runs || []).filter((r) => !r.hidden);
  if (joues.length) put(V.zone, h("h3", { class: "surtitre", style: { marginTop: "24px" } }, "Incidents déclarés déjà joués sur ce run"),
    tableOf(joues, ["incident_id", "kind", "created_at", "detected_by", "kpis"], { compact: true, labels: { incident_id: "Incident", kind: "Nature", created_at: "Joué le", detected_by: "Détecté par", kpis: "Indicateurs touchés" },
      render: { detected_by: (v) => (v || []).join(", ") || "rien", kpis: (v) => (v || []).join(", ") || "—" } }));
}

/** Variation lisible fournie par la plateforme (écart absolu, relatif borné, ratios en points). */
function variation(r) {
  if (r.max_abs_change_label || r.max_rel_change_label) return [r.max_abs_change_label, r.max_rel_change_label && !r.rel_capped ? ` (${r.max_rel_change_label})` : r.max_rel_change_label ? ` (${r.max_rel_change_label}, borné)` : ""].join("");
  const v = r.max_rel_change;
  if (v === null || v === undefined) return "—";
  return Math.abs(v) > 10 ? (v > 0 ? "> +1 000 %" : "< −1 000 %") : `${v > 0 ? "+" : ""}${fmt.pct(v)}`;
}
const effetsTable = (e) => tableOf(Object.entries(e.kpi_effects || {}).map(([k, v]) => ({ kpi: k, ...v })), ["kpi", "days_changed", "first_day", "variation"], { compact: true, vide: "Aucun indicateur modifié.",
  labels: { kpi: "Indicateur", days_changed: "Jours modifiés", first_day: "Premier jour", variation: "Variation maximale" },
  render: { variation: (v, r) => variation(r), kpi: (v) => h("a", { href: `#/kpi/${v}` }, v) } });

function renderIncident(r, out) {
  const e = r.enquete || r, a = r.answer;
  put(clear(out),
    h("h3", {}, a ? `${a.name} — jour ${a.day} (${a.date})` : `Incident ${r.incident_id}`),
    a ? h("p", {}, a.what, " ", a.mechanism || "") : null,
    h("p", {}, `Reconstruction ${e.build?.status} en ${fmt.n(e.build?.seconds, 1)} s.`),
    h("h4", { class: "surtitre" }, `Détecté par (${e.detected_by?.length || 0})`),
    tableOf(e.detected_by || [], ["check_id", "kind", "status", "failing_rows", "baseline_failing_rows", "detail"], { compact: true, vide: "Aucun contrôle n'a rien vu : l'incident est silencieux.", etat: (c, v) => c === "status" && v === "échec" ? "critique" : c === "status" ? "attention" : undefined }),
    h("h4", { class: "surtitre" }, "Effets sur les indicateurs"), effetsTable(e),
    e.reconciliation_divergent && Object.keys(e.reconciliation_divergent).length ? h("p", {}, "Réconciliation divergente : ", Object.entries(e.reconciliation_divergent).map(([k, n]) => `${k} (${n} j)`).join(", ")) : null);
}

// ---------------------------------------------------------------- enquête à cause cachée (A3, /investigations)
async function enquete(id) {
  const base = `/api/platform/${encodeURIComponent(V.run)}/investigations`;
  const liste = await api.get(base);
  V.invOptions = liste.options || {};
  if (!id) {
    const go = h("button", { class: "btn btn-principal", id: "enq-pf-demarrer", onclick: async () => {
      go.disabled = true; const t0 = performance.now();
      const t = setInterval(() => { go.textContent = `Incident tiré au hasard, reconstruction… ${Math.round((performance.now() - t0) / 1000)} s`; }, 500);
      try { const r = await api.post(base, {}); location.hash = `#/plateforme/${encodeURIComponent(V.run)}/enquete/${r.investigation_id}`; }
      catch (e) { toast(e.message, "critique"); go.disabled = false; go.textContent = "Démarrer une enquête"; }
      clearInterval(t);
    } }, "Démarrer une enquête");
    put(V.zone,
      h("p", { style: { maxWidth: "75ch" } }, "Lundi matin, un indicateur a bougé. Un incident data a été tiré au hasard et caché : vous ne voyez que ce que verrait un analyste (contrôles en alerte, volumes d'ingestion, indicateurs modifiés). Trouvez la nature, la table et le jour. Indice au premier et au deuxième essai faux, corrigé au troisième."),
      h("p", {}, go),
      liste.investigations?.length ? [h("h3", { class: "surtitre" }, "Enquêtes de ce run"),
        tableOf(liste.investigations, ["investigation_id", "created_at", "status", "attempts", "score"], { compact: true,
          labels: { investigation_id: "Enquête", created_at: "Ouverte le", status: "Statut", attempts: "Essais", score: "Score" },
          render: { investigation_id: (v) => h("a", { href: `#/plateforme/${encodeURIComponent(V.run)}/enquete/${v}` }, v) } })] : null);
    return;
  }
  const E = await api.get(`${base}/${encodeURIComponent(id)}`);
  const S = E.symptoms || {};
  const ing = Object.entries(S.build?.ingestion || {}).map(([sys, v]) => ({ systeme: sys.toUpperCase(), ...v }));
  const verdict = h("div", { id: "enq-pf-verdict" });
  put(V.zone,
    h("blockquote", { class: "enq-briefing", id: "enq-pf-briefing" }, h("p", { class: "surtitre" }, `Enquête ${E.investigation_id} · ${E.status} · ${E.attempts || 0} essai(s)${E.score !== undefined && E.score !== null ? ` · score ${E.score}` : ""}`), h("p", {}, S.question || "Quelque chose a changé dans les chiffres. Quoi, où, depuis quand ?")),
    h("h3", { class: "surtitre" }, "Symptômes"),
    h("h4", { class: "surtitre" }, "Contrôles en alerte"),
    tableOf(S.detected_by || [], ["check_id", "family", "table", "status", "failing_rows", "baseline_failing_rows", "magnitude"], { compact: true, vide: "Aucun contrôle en alerte : l'incident est silencieux, cherchez dans les indicateurs.",
      labels: { check_id: "Contrôle", family: "Famille", table: "Table", status: "Statut", failing_rows: "Lignes en échec", baseline_failing_rows: "Avant", magnitude: "Ampleur" },
      etat: (c, v) => c === "status" && v === "échec" ? "critique" : c === "status" ? "attention" : undefined }),
    h("h4", { class: "surtitre" }, "Ingestion par système"),
    tableOf(ing, null, { compact: true, labels: { systeme: "Système", rows: "Lignes", duplicates: "Doublons", late: "En retard", quarantined: "En quarantaine" } }),
    h("h4", { class: "surtitre" }, "Indicateurs modifiés"), effetsTable(S),
    S.reconciliation_divergent && Object.keys(S.reconciliation_divergent).length ? h("p", {}, "Réconciliation divergente : ", Object.entries(S.reconciliation_divergent).map(([k, n]) => `${k} (${n} j)`).join(", ")) : null,
    (E.hints || []).length ? [h("h4", { class: "surtitre" }, "Indices obtenus"), h("ul", { id: "enq-pf-indices" }, E.hints.map((x) => h("li", {}, x)))] : null,
    E.solution ? corrigePf(E.solution) : formulaire(base, id, verdict), verdict);
}

function formulaire(base, id, verdict) {
  const O = V.invOptions;
  const kind = h("select", { id: "enq-pf-kind", "aria-label": "Nature" }, h("option", { value: "" }, "— nature —"), (O.kinds || []).map((k) => h("option", { value: k.kind }, k.name)));
  const table = h("input", { id: "enq-pf-table", list: "enq-pf-tables", placeholder: "table (ex. oms__orders)", "aria-label": "Table", size: 26 });
  const dl = h("datalist", { id: "enq-pf-tables" }, (O.tables || []).map((t) => h("option", { value: t })));
  const day = h("input", { type: "number", id: "enq-pf-jour", min: O.days?.first ?? 0, max: O.days?.last ?? 365, placeholder: "jour", "aria-label": "Jour (0 = premier jour)" });
  return h("section", { class: "diag" }, h("h3", { class: "surtitre" }, "Votre diagnostic"),
    h("p", { class: "enq-hypothese" }, kind, " ", table, dl, " ", h("label", {}, "depuis le jour ", day), " ",
      h("button", { class: "btn btn-principal", id: "enq-pf-valider", onclick: async () => {
        if (!kind.value) return toast("Choisissez une nature.");
        try {
          const r = await api.post(`${base}/${encodeURIComponent(id)}/answer`, { kind: kind.value, table: table.value || null, day: day.value === "" ? null : Number(day.value) });
          const ch = r.checks || {};
          clear(verdict).append(h("div", { class: "avis", "data-etat": r.status === "résolu" ? undefined : "attention", id: "enq-pf-resultat" },
            h("strong", {}, `Essai ${r.attempt} · ${r.status}`), ` · nature ${ch.kind ? "✓" : "✗"} · table ${ch.table ? "✓" : "✗"} · jour ${ch.day ? "✓" : "✗"}`, r.score !== undefined ? ` · score ${r.score}` : "",
            r.hint ? h("p", {}, "Indice : ", r.hint) : null));
          if (r.solution) verdict.append(corrigePf(r.solution));
        } catch (e) { toast(e.message, "critique"); }
      } }, "Soumettre"), " ",
      h("button", { class: "btn btn-discret", id: "enq-pf-abandon", onclick: async () => {
        if (!confirm("Abandonner et voir le corrigé ? Le score sera 0.")) return;
        try { const r = await api.post(`${base}/${encodeURIComponent(id)}/reveal`, {}); clear(verdict).append(corrigePf(r.solution || r)); } catch (e) { toast(e.message, "critique"); }
      } }, "Abandonner et voir le corrigé")),
    h("p", { class: "legende-note" }, `Barème : ${V.invOptions.scoring ? JSON.stringify(V.invOptions.scoring) : "50 / 30 / 20, −10 par essai supplémentaire, −5 par indice"}. Jour : indice (0 = ${V.invOptions.days?.start_date || "premier jour"}), tolérance ± 1 jour.`));
}

function corrigePf(a) {
  return h("div", { class: "encadre encadre-intuition", id: "enq-pf-corrige" }, h("h3", {}, `Corrigé : ${a.name || a.kind}`),
    h("p", {}, [a.what, a.system ? `Système : ${String(a.system).toUpperCase()}` : null, a.table ? `table ${a.table}` : null, a.day !== undefined ? `jour ${a.day}${a.date ? ` (${a.date})` : ""}` : null].filter(Boolean).join(" · ")),
    a.mechanism ? h("p", {}, a.mechanism) : null, a.expected_detection ? h("p", {}, "Détection attendue : ", String(a.expected_detection)) : null);
}
