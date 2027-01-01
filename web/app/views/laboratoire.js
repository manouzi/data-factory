// Laboratoire : expériences (module A2, /api/lab) et comparaison de futurs.
// Sans le module, la comparaison de deux runs sauvegardés reste possible (données réelles des runs).
import { api, modules } from "../api.js";
import { h, fmt, clear, toast, put } from "../util.js";
import { KPI, DEPTS } from "../lexique.js";
import { seriesChart, aggregate, ecartsTable } from "../components/series.js";

export const title = "Laboratoire";
let root;

export async function mount(el, params) { root = h("div", { class: "page" }); el.append(root); await update(params); }

export async function update(params = []) {
  clear(root);
  const m = await modules();
  if (params[0] === "comparer") return comparerRuns(params[1], params[2]);
  if (params[0] === "calibrage") return calibrage();
  if (!m.lab?.available) {
    put(root, h("p", { class: "surtitre" }, "Comprendre"), h("h2", {}, "Laboratoire"),
      indisponible("Le laboratoire d'expériences", "Les huit expériences de pensée systémique (optimisation locale, goulot qui se déplace, coup de fouet, délais, indicateurs devenus cibles, résilience, centralisation, effets de second ordre) avec prédiction, simulation répliquée et comparaison.", "datafactory.lab.api", m.lab?.reason),
      h("h3", { class: "surtitre", style: { margin: "32px 0 8px" } }, "Disponible dès maintenant"),
      h("p", {}, "Comparer deux runs sauvegardés : mêmes indicateurs, mêmes départements, séries jour par jour. ",
        h("a", { href: "#/laboratoire/comparer" }, "Ouvrir la comparaison de runs →")));
    return;
  }
  if (params[0]) return experience(params[0]);
  return listeExperiences();
}

export function indisponible(nom, quoi, module, reason) {
  return h("div", { class: "indisponible", role: "status" },
    h("span", { class: "surtitre" }, "Terra incognita · module non disponible"),
    h("h2", {}, `Module non branché : ${nom.charAt(0).toLowerCase() + nom.slice(1)}`),
    h("p", {}, quoi),
    h("p", {}, "Cette vue est prête : elle s'animera dès que le module ", h("code", {}, module), " sera présent dans l'installation (il est développé en parallèle)."),
    reason ? h("p", { style: { fontSize: "var(--t-xs)", fontFamily: "var(--f-mono)", color: "var(--encre-3)" } }, reason) : null);
}

async function listeExperiences() {
  put(root, h("p", { class: "surtitre" }, "Comprendre"), h("h2", {}, "Laboratoire de pensée systémique"),
    h("p", { class: "chapo" }, "Chaque expérience pose une question et vous demande une prédiction avant de simuler. Plusieurs graines sont simulées pour chaque scénario : un écart n'est retenu que s'il dépasse le bruit. Le résultat n'est jamais forcé. ",
      h("a", { href: "portal/laboratoire/index.html" }, "Lire les leçons du laboratoire →"), " · ", h("a", { href: "#/laboratoire/calibrage", id: "lab-lien-calibrage" }, "Mon calibrage (journal des prédictions) →")));
  try {
    const { experiments } = await api.get("/api/lab/experiments");
    put(root, h("ol", { class: "liste-filet", style: { listStyle: "none", padding: 0 }, id: "lab-liste" }, experiments.map((x) => h("li", { style: { padding: "14px 0" } },
      h("a", { href: `#/laboratoire/${encodeURIComponent(x.id)}`, style: { font: "400 var(--t-xl)/1.2 var(--f-titre)", color: "var(--encre)" } }, `${String(x.number).padStart(2, "0")} · ${x.title}`),
      h("p", { style: { margin: "2px 0 0", font: "600 var(--t-xs)/1.4 var(--f-sans)", letterSpacing: ".1em", textTransform: "uppercase", color: "var(--encre-3)" } }, x.theme || ""),
      h("p", { style: { margin: "4px 0 0", font: "400 var(--t-m)/1.5 var(--f-serif)", color: "var(--encre-2)" } }, x.question)))));
  } catch (e) { put(root, h("p", { class: "avis", "data-etat": "critique" }, e.message)); }
  put(root, h("p", { style: { marginTop: "24px" } }, h("a", { href: "#/laboratoire/comparer" }, "Comparer deux runs sauvegardés →")));
}

const liste = (arr) => h("ul", {}, (arr || []).map((x) => h("li", {}, typeof x === "string" ? x : x.secteur ? [h("strong", {}, x.secteur), " — ", x.texte] : JSON.stringify(x))));
const titre3 = (t) => h("h3", { class: "surtitre", style: { margin: "28px 0 8px" } }, t);
const lu = (v, unit) => (v === null || v === undefined ? "—" : unit === "%" ? fmt.pct(v) : unit === "ƒ" ? fmt.money(v) : `${fmt.n(v, Math.abs(v) < 10 ? 2 : 0)}${unit && unit !== "0-1" ? " " + unit : ""}`);
const pm = (ci, unit) => (unit === "%" ? fmt.n((ci ?? 0) * 100, 1) + " pt" : lu(ci, unit));
const ecart = (d, unit) => (d === null || d === undefined ? "—" : `${d > 0 ? "+" : d < 0 ? "−" : ""}${unit === "%" ? fmt.n(Math.abs(d) * 100, 1) + " pt" : lu(Math.abs(d), unit)}`);

async function experience(id) {
  let x;
  try { x = await api.get(`/api/lab/experiments/${encodeURIComponent(id)}`); }
  catch (e) { put(root, h("p", { class: "avis", "data-etat": "critique" }, e.message)); return; }
  const predKey = `df.prediction.${id}`;
  const choix = x.prediction?.choices || [];
  const radios = h("fieldset", { class: "choix-prediction", id: "lab-prediction", style: { border: 0, padding: 0, margin: 0 } },
    h("legend", { style: { font: "400 var(--t-l)/1.4 var(--f-serif)", marginBottom: "8px" } }, x.prediction?.question || x.question),
    choix.map((c) => h("label", { style: { display: "flex", gap: "8px", alignItems: "center", padding: "4px 0" } },
      h("input", { type: "radio", name: "prediction", value: c.id, checked: localStorage.getItem(predKey) === c.id, onchange: () => { localStorage.setItem(predKey, c.id); majBouton(); } }), c.label)));
  const inputs = {};
  const form = h("div", { class: "grille-3" }, (x.params || []).map((p) => {
    const inp = h("input", { type: "number", id: `lab-p-${p.name}`, min: p.min, max: p.max, step: p.step ?? "any", value: p.default ?? "" });
    inputs[p.name] = inp;
    return h("label", { class: "champ" }, h("span", {}, `${p.label}${p.unit ? ` (${p.unit})` : ""}`), inp, p.help ? h("small", {}, p.help) : h("small", {}, `de ${p.min} à ${p.max}`));
  }));
  const out = h("div", { id: "lab-resultat" });
  const etat = h("div", { "aria-live": "polite" });
  const btn = h("button", { class: "btn btn-principal", id: "lab-lancer", onclick: () => lancer() }, "Lancer la simulation");
  const majBouton = () => { const ok = !choix.length || root.querySelector("input[name=prediction]:checked"); btn.disabled = !ok; btn.title = ok ? "" : "Choisissez d'abord votre prédiction"; };
  put(root, h("p", { class: "surtitre" }, h("a", { href: "#/laboratoire" }, "Laboratoire"), ` · expérience ${String(x.number).padStart(2, "0")}`),
    h("h2", {}, x.title),
    h("p", { class: "chapo" }, x.situation),
    titre3("1. Votre prédiction, avant de simuler"), radios,
    titre3("2. Paramètres"), form,
    h("p", { style: { fontSize: "var(--t-s)", color: "var(--encre-3)" } }, `Scénarios : ${(x.scenarios || []).map((s) => s.label).join(" · ")}. ${x.replications} graines par scénario, profil ${x.profile}. Durée estimée aux valeurs par défaut : ${fmt.n(x.estimated_seconds, 0)} s.`),
    h("p", {}, btn), etat, out,
    h("details", { style: { marginTop: "24px" } }, h("summary", {}, "Modèle et limites (à lire avant de croire un chiffre)"), h("p", {}, x.model), liste(x.limits)));
  majBouton();

  async function lancer() {
    const prediction = root.querySelector("input[name=prediction]:checked")?.value || null;
    const params = {};
    for (const [k, v] of Object.entries(inputs)) if (v.value !== "") params[k] = Number(v.value);
    btn.disabled = true; clear(out);
    const bar = h("span", { style: { width: "0%" } }), info = h("p", { class: "legende-note", style: { fontSize: "var(--t-s)" } });
    put(clear(etat), h("div", { class: "progression" }, bar), info);
    const t0 = performance.now();
    const chrono = setInterval(() => { if (!info.dataset.job) info.textContent = `Simulation en cours… ${Math.round((performance.now() - t0) / 1000)} s (calcul direct, moins d'une minute estimée)`; }, 500);
    try {
      let r = await api.post(`/api/lab/experiments/${encodeURIComponent(id)}/run`, { params, prediction });
      if (r.job_id) r = await suivreJob(r, bar, info);
      clearInterval(chrono); bar.style.width = "100%";
      info.textContent = `Terminé en ${fmt.n((performance.now() - t0) / 1000, 1)} s · ${r.timings?.simulations ?? "?"} simulations · résultat ${r.result_id}.`;
      resultat(x, r, prediction, out);
    } catch (e) { clearInterval(chrono); info.textContent = `Échec : ${e.message}`; toast(e.message, "critique"); }
    btn.disabled = false; btn.textContent = "Relancer avec ces paramètres";
  }
}

export async function suivreJob(j, bar, info) {
  info.dataset.job = j.job_id;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    const s = await api.get(`/api/lab/jobs/${j.job_id}`);
    const [k, n] = s.progress || [0, 0];
    if (n) bar.style.width = `${(100 * k) / n}%`;
    info.textContent = `Tâche longue ${j.job_id} : ${k}/${n || "?"} simulations · ${fmt.n(s.elapsed_seconds ?? 0, 0)} s sur ≈ ${fmt.n(j.estimated_seconds, 0)} s estimées`;
    if (s.status === "done") return api.get(`/api/lab/results/${s.result_id}`);
    if (s.status === "error") throw new Error(s.error || "échec de la tâche");
  }
}

const VERDICT_ETAT = { compatible: undefined, incompatible: "critique", "indéterminé": "attention" };
const VERDICT_TXT = {
  compatible: "Tout l'intervalle à 95 % de la mesure est dans la réponse que vous aviez choisie.",
  incompatible: "Aucun recouvrement entre l'intervalle de la mesure et votre réponse : votre modèle mental a raté quelque chose.",
  "indéterminé": "L'intervalle de la mesure chevauche une borne de votre réponse : avec ces graines, on ne peut pas trancher (plus de réplications).",
};
/** Valeur du verdict A2 : écart relatif en %, ou absolu (points pour un ratio). */
function fmtVerdict(v, Vd) {
  if (v === null || v === undefined) return "—";
  if (Vd.measure === "rel" || Vd.unit === "%") return `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmt.n(Math.abs(v) * 100, 1)} ${Vd.measure === "rel" ? "%" : "pt"}`;
  return `${v > 0 ? "+" : ""}${fmt.auto(v)} ${Vd.unit || ""}`;
}

function resultat(x, r, prediction, out) {
  const sc = r.scenarios || [], base = sc[0], vars = sc.slice(1);
  const Vd = r.verdict?.available ? r.verdict : null;
  // l'indicateur confronté est celui de la question (verdict A2, sinon prediction.kpi, sinon le premier de l'expérience)
  const k0 = Vd?.kpi || x.prediction?.kpi || r.experiment_kpis?.[0];
  const choices = r.prediction_choices || x.prediction?.choices || [];
  const c = choices.find((y) => y.id === prediction);
  const pv = Vd?.prediction_verdict;
  put(out, titre3("3. Votre prédiction face au résultat"),
    h("div", { class: "encadre encadre-experience", id: "lab-confrontation" }, h("h3", {}, "Confrontation"),
      h("p", {}, "Question : ", h("em", {}, r.question || x.prediction?.question || x.question)),
      h("p", {}, "Vous aviez prédit : ", h("strong", {}, c ? `« ${c.label} »` : "(aucune prédiction)"), "."),
      Vd ? [
        h("p", {}, `Mesuré : ${Vd.kpi_label}${Vd.window ? ` (fenêtre « ${Vd.window} »)` : ""}, écart ${Vd.measure === "rel" ? "relatif" : "absolu"} ${fmtVerdict(Vd.value, Vd)} ± ${fmtVerdict(Vd.ci95, Vd).replace(/^[+−]/, "")}, intervalle à 95 % [${fmtVerdict(Vd.interval?.[0], Vd)} ; ${fmtVerdict(Vd.interval?.[1], Vd)}].`),
        pv ? h("p", { id: "lab-verdict", "data-verdict": pv }, h("span", { class: "etiquette", "data-etat": VERDICT_ETAT[pv] }, `Verdict : ${pv}`), " ", VERDICT_TXT[pv] || "") : null,
        h("ul", { class: "verdicts", id: "lab-verdicts" }, Vd.choices.map((ch) => h("li", { "data-choisi": String(ch.id === prediction) },
          h("span", { class: "etiquette", "data-etat": VERDICT_ETAT[ch.verdict] }, ch.verdict), " ", ch.label, ch.id === prediction ? h("strong", {}, " ← votre réponse") : null))),
        h("p", {}, Vd.answer ? ["Réponse établie par la mesure : ", h("strong", {}, `« ${choices.find((y) => y.id === Vd.answer)?.label || Vd.answer} »`), "."] : "Aucune réponse n'est entièrement compatible : l'intervalle est trop large pour conclure (augmentez les réplications)."),
      ] : h("p", { class: "avis" }, "Verdict indisponible pour cette expérience (bornes de réponse non déclarées) : jugez l'écart vous-même."),
      h("p", { class: "legende-note" }, `Profil ${r.profile || x.profile || "decouverte"} : dynamique plus tendue que le profil standard ; comparez les écarts, pas les niveaux. `,
        h("a", { href: "#/laboratoire/calibrage" }, "Mon calibrage (journal des prédictions) →"))),
    x.id === "boucle" || r.experiment === "boucle" ? boucle(r) : null,
    x.id === "donnee-fausse" || r.experiment === "donnee-fausse" ? donneeFausse(r) : null,
    r.observations?.length ? [titre3("Observations calculées"), h("ul", { id: "lab-observations" }, r.observations.map((o) => h("li", {}, o)))] : null,
    titre3("4. Écarts par département"), ecartsLab(r, base, vars, k0),
    titre3("5. Jour après jour"), seriesLab(r, sc),
    h("details", { id: "lab-explication", style: { marginTop: "24px" } }, h("summary", { style: { font: "600 var(--t-m) var(--f-sans)", cursor: "pointer" } }, "Ouvrir l'explication : quel mécanisme produit ce résultat ?"),
      h("p", { style: { font: "400 var(--t-m)/1.65 var(--f-serif)", maxWidth: "75ch" } }, x.mechanisms),
      titre3("Questions de réflexion"), liste(x.reflection), titre3("Le même mécanisme ailleurs"), liste(x.transfer)),
    h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", marginTop: "16px" } }, r.disclaimer, " Reproduire : ", h("code", {}, r.command)),
    h("p", {}, h("button", { class: "btn", id: "lab-rapport", onclick: async (e) => {
      const b = e.currentTarget; b.disabled = true;
      try { const rep = await api.post("/api/lab/report", { result_id: r.result_id }); b.replaceWith(h("a", { class: "btn", href: rep.url, target: "_blank", id: "lab-rapport-lien" }, "Ouvrir le rapport HTML ↗")); }
      catch (err) { toast(err.message, "critique"); b.disabled = false; }
    } }, "Générer le rapport HTML")));
}

function ecartsLab(r, base, vars, k0) {
  const rows = [], autres = [];
  // lisibilité : on montre d'abord les indicateurs de la question et ceux qui bougent au-delà du bruit
  const garde = (k, d) => k === k0 || (r.experiment_kpis || []).includes(k) || vars.some((v) => d.significant?.[v.name]);
  const blocs = [];
  for (const [dept, kpis] of Object.entries(r.departments || {})) {
    const tous = Object.entries(kpis).filter(([, d]) => !(vars.every((v) => !d.delta?.[v.name]) && !d.values?.[base.name]));
    const a = tous.filter(([k, d]) => garde(k, d)), b = tous.filter(([k, d]) => !garde(k, d));
    if (a.length) blocs.push([dept, a, rows]);
    if (b.length) blocs.push([dept, b, autres]);
  }
  for (const [dept, ents, cible] of blocs) {
    const rows = cible;
    ents.forEach(([k, d], i) => rows.push(h("tr", {},
      i === 0 ? h("th", { rowspan: ents.length, scope: "rowgroup", style: { verticalAlign: "top" } }, DEPTS[dept]?.nom || dept) : null,
      h("td", {}, d.label), h("td", { class: "num" }, lu(d.values?.[base.name], d.unit)),
      vars.map((v) => {
        const delta = d.delta?.[v.name], sig = d.significant?.[v.name], mieux = delta * (d.better || 1) > 0;
        return h("td", { class: `num ${sig ? (mieux ? "ecart-pos" : "ecart-neg") : ""}`, title: sig ? "écart supérieur au bruit (IC 95 %)" : "écart dans le bruit : non significatif" },
          `${ecart(delta, d.unit)} ± ${pm(d.ci95?.[v.name], d.unit)}`, sig ? (mieux ? " ▲" : " ▼") : " ·");
      }))));
  }
  const tete = () => h("thead", {}, h("tr", {}, h("th", {}, "Département"), h("th", {}, "Indicateur"), h("th", { class: "num" }, base.label), vars.map((v) => h("th", { class: "num" }, `${v.label} − ${base.label}`))));
  return h("div", {}, h("div", { class: "tableau-defile" }, h("table", { class: "tableau", id: "lab-ecarts" },
    h("caption", {}, "Indicateurs de la question et écarts au-delà du bruit. Écart moyen apparié graine par graine ± intervalle à 95 %. ▲ mieux, ▼ moins bien, · dans le bruit."),
    tete(), h("tbody", {}, rows))),
    autres.length ? h("details", { id: "lab-ecarts-autres", style: { marginTop: "8px" } }, h("summary", {}, `Tout afficher : ${autres.length} autres indicateurs, dans le bruit (les lignes toujours nulles sont omises)`),
      h("div", { class: "tableau-defile" }, h("table", { class: "tableau compact" }, tete(), h("tbody", {}, autres)))) : null);
}

function seriesLab(r, sc) {
  const labels = (sc[0].daily || []).map((d) => d.date);
  const champs = [["otd_rate", "Ponctualité", "ratio"], ["orders", "Commandes", ""], ["revenue", "Chiffre d'affaires expédié", "ƒ"], ["backlog_lines", "Lignes en attente de préparation", ""], ["op_margin_7d", "Marge opérationnelle (7 j glissants)", "ratio"], ["backorders", "Commandes en attente de stock", ""]]
    .filter(([f]) => sc[0].daily?.some((d) => d[f] !== undefined));
  return h("div", { class: "petits-multiples" }, champs.map(([f, nom, unit]) => h("figure", {}, h("figcaption", {}, nom, h("small", {}, "moyenne des graines")),
    seriesChart(sc.map((s) => ({ name: s.label || s.name, values: (s.daily || []).map((d) => d[f] ?? null) })), labels, { unit, width: 420, height: 180, titre: nom }))));
}

/** Rendu d'un résultat de comparaison (contrat §8 : scenarios, departments, observations). */
export function renderResult(r, out) {
  clear(out);
  const sc = r.scenarios || [];
  if (!sc.length) { put(out, h("p", { class: "vide" }, "Résultat vide.")); return; }
  const labels = (sc[0].daily || []).map((d) => d.date);
  const keys = ["otd_rate", "fill_rate", "orders", "revenue", "backorders", "op_margin"];
  put(out, h("div", { class: "petits-multiples" }, keys.map((k) => h("figure", {},
    h("figcaption", {}, KPI[k].nom, h("small", {}, KPI[k].calc)),
    seriesChart(sc.map((x) => ({ name: x.name, values: (x.daily || []).map((d) => (k === "op_margin" && d.op_margin_7d !== undefined ? d.op_margin_7d : KPI[k].f(d))) })), labels, { unit: KPI[k].unite, width: 420, height: 180, titre: KPI[k].nom })))));
  if (sc.length >= 2) put(out, h("div", { style: { marginTop: "24px" } }, ecartsTable(aggregate(sc[0].daily || []), aggregate(sc[1].daily || []), sc[0].name, sc[1].name)));
  if (r.observations?.length) put(out, h("h3", { class: "surtitre", style: { margin: "24px 0 6px" } }, "Observations calculées"), h("ul", {}, r.observations.map((o) => h("li", {}, o))));
  if (r.result_id) put(out, h("p", {}, h("button", { class: "btn", onclick: async () => {
    try { const rep = await api.post("/api/lab/report", { result_id: r.result_id }); window.open(rep.url, "_blank"); } catch (e) { toast(e.message, "critique"); }
  } }, "Rapport HTML de l'expérience")));
}

async function comparerRuns(a, b) {
  put(root, h("p", { class: "surtitre" }, h("a", { href: "#/laboratoire" }, "Laboratoire"), " · comparaison"),
    h("h2", {}, "Comparer deux runs sauvegardés"),
    h("p", { class: "chapo" }, "Deux futurs de la même entreprise, jour après jour. Pour une comparaison « toutes choses égales par ailleurs », comparez deux runs de même graine issus d'un branchement."));
  let runs = [];
  try { runs = (await api.runs()).runs; } catch (e) { put(root, h("p", { class: "avis" }, e.message)); return; }
  if (runs.length < 2) { put(root, h("p", { class: "avis", "data-etat": "attention" }, "Il faut au moins deux runs sauvegardés. Sauvegardez, brancher (par exemple demande × 1,3), avancez, sauvegardez à nouveau.")); return; }
  const opt = (sel) => runs.map((r) => h("option", { value: r.run_id, selected: r.run_id === sel }, `${r.label || "(sans libellé)"} — ${r.simulated_days} j, graine ${r.seed} — ${r.run_id}`));
  const sa = h("select", { id: "cmp-a" }, opt(a || runs[1]?.run_id)), sb = h("select", { id: "cmp-b" }, opt(b || runs[0].run_id));
  const out = h("div", { id: "cmp-resultat", style: { marginTop: "24px" } });
  const go = () => { location.hash = `#/laboratoire/comparer/${encodeURIComponent(sa.value)}/${encodeURIComponent(sb.value)}`; };
  put(root, h("div", { class: "grille-2" }, h("label", { class: "champ" }, h("span", {}, "Base"), sa), h("label", { class: "champ" }, h("span", {}, "Variante"), sb)),
    h("p", {}, h("button", { class: "btn btn-principal", onclick: go, id: "cmp-go" }, "Comparer")), out);
  if (!(a && b)) return;
  try {
    const [da, db] = await Promise.all([api.runDaily(a), api.runDaily(b)]);
    const ra = runs.find((r) => r.run_id === a), rb = runs.find((r) => r.run_id === b);
    const warn = ra && rb && ra.seed !== rb.seed ? h("p", { class: "avis", "data-etat": "attention" }, "Graines différentes : une partie des écarts vient du hasard, pas des paramètres.") : null;
    // alignement par date
    const dates = [...new Set([...da.daily, ...db.daily].map((r) => r.date))].sort();
    const ia = new Map(da.daily.map((r) => [r.date, r])), ib = new Map(db.daily.map((r) => [r.date, r]));
    const common = dates.filter((d) => ia.has(d) && ib.has(d));
    renderResult({ scenarios: [
      { name: ra?.label || "base", daily: dates.map((d) => ia.get(d) || { date: d }) },
      { name: rb?.label || "variante", daily: dates.map((d) => ib.get(d) || { date: d }) }] }, out);
    const tbl = out.querySelector("#tableau-ecarts");
    if (tbl) tbl.replaceWith(ecartsTable(aggregate(common.map((d) => ia.get(d))), aggregate(common.map((d) => ib.get(d))), ra?.label || "base", rb?.label || "variante"));
    out.prepend(h("p", { style: { fontSize: "var(--t-s)", color: "var(--encre-2)" } }, `Période commune : ${common.length} jours (${common[0] || "—"} → ${common[common.length - 1] || "—"}). Sources : runs/${a}/truth/daily.parquet et runs/${b}/truth/daily.parquet.`), warn || "");
  } catch (e) { put(out, h("p", { class: "avis", "data-etat": "critique" }, e.message)); }
}

/** « Mon calibrage » : journal des prédictions tenu par le laboratoire (A2, GET /api/lab/predictions). */
async function calibrage() {
  put(root, h("p", { class: "surtitre" }, h("a", { href: "#/laboratoire" }, "Laboratoire"), " · journal des prédictions"), h("h2", {}, "Mon calibrage"),
    h("p", { class: "chapo" }, "Chaque prédiction faite avant une simulation est gardée avec son verdict. Le but n'est pas d'avoir raison : c'est de savoir sur quels mécanismes votre intuition est fiable, et sur lesquels elle vous trompe."));
  let j;
  try { j = await api.get("/api/lab/predictions"); } catch (e) { put(root, h("p", { class: "avis", "data-etat": "critique" }, e.message)); return; }
  const P = j.predictions || [];
  if (!P.length) { put(root, h("p", { class: "avis" }, "Aucune prédiction enregistrée. Ouvrez une expérience, prédisez, lancez : la confrontation sera notée ici."), h("p", {}, h("a", { class: "btn", href: "#/laboratoire" }, "Choisir une expérience"))); return; }
  const by = {};
  for (const p of P) { const b = (by[p.experiment] ||= { n: 0, compatible: 0, incompatible: 0, ind: 0 }); b.n++; if (p.verdict === "compatible") b.compatible++; else if (p.verdict === "incompatible") b.incompatible++; else b.ind++; }
  const S = j.summary || {};
  const tranche = (S.compatible || 0) + (S.incompatible || 0);
  put(root,
    h("dl", { class: "vie-faits", id: "calib-resume" }, h("div", {}, h("dt", {}, "Prédictions"), h("dd", {}, S.total ?? P.length)),
      h("div", {}, h("dt", {}, "Justes (compatibles)"), h("dd", {}, S.compatible ?? 0)), h("div", {}, h("dt", {}, "Fausses (incompatibles)"), h("dd", {}, S.incompatible ?? 0)),
      h("div", {}, h("dt", {}, "Indéterminées"), h("dd", {}, S.indetermine ?? 0)),
      h("div", {}, h("dt", {}, "Taux de justesse (hors indéterminées)"), h("dd", {}, tranche ? fmt.pct((S.compatible || 0) / tranche) : "—"))),
    titre3("Par mécanisme (expérience)"),
    tableLab(Object.entries(by).map(([k, b]) => ({ mecanisme: k, n: b.n, justes: b.compatible, fausses: b.incompatible, indeterminees: b.ind, taux: b.compatible + b.incompatible ? b.compatible / (b.compatible + b.incompatible) : null })),
      { mecanisme: "Expérience", n: "Prédictions", justes: "Justes", fausses: "Fausses", indeterminees: "Indéterminées", taux: "Taux" }, { taux: (v) => (v === null ? "—" : fmt.pct(v)), mecanisme: (v) => h("a", { href: `#/laboratoire/${v}` }, v) }, "calib-mecanismes"),
    titre3("Historique"),
    tableLab(P.slice().reverse().map((p) => ({ quand: String(p.created_at || "").replace("T", " ").slice(0, 16), experience: p.experiment, prediction: p.prediction, answer: p.answer, verdict: p.verdict })),
      { quand: "Quand", experience: "Expérience", prediction: "Votre réponse", answer: "Réponse établie", verdict: "Verdict" }, {}, "calib-historique"),
    h("p", { class: "legende-note" }, "Journal local du laboratoire : runs/lab/predictions.jsonl (jamais envoyé ailleurs). « Indéterminé » : l'intervalle de la mesure chevauche une borne."));
}

function tableLab(rows, labels, render = {}, id) {
  const cols = Object.keys(labels);
  return h("div", { class: "tableau-defile" }, h("table", { class: "tableau compact", id },
    h("thead", {}, h("tr", {}, cols.map((c) => h("th", { class: typeof rows[0]?.[c] === "number" ? "num" : "" }, labels[c])))),
    h("tbody", {}, rows.map((r) => h("tr", {}, cols.map((c) => h("td", { class: typeof r[c] === "number" ? "num" : "", "data-etat": c === "verdict" && r[c] === "incompatible" ? "critique" : c === "verdict" && r[c] === "indéterminé" ? "attention" : undefined }, render[c] ? render[c](r[c]) : r[c] ?? "—")))))));
}

// ------------------------------------------------------------------ expériences 9 et 10 : mettre en valeur le mécanisme
const lisse7 = (vals) => vals.map((_, i) => { const w = vals.slice(Math.max(0, i - 6), i + 1).filter((v) => v !== null && v !== undefined); return w.length ? w.reduce((a, b) => a + b, 0) / w.length : null; });

/** Expérience 9 : les trois variables de la boucle, alignées sur le même axe du temps, lissées sur 7 jours,
 * avec le jour de décrochage de chacune (calcul du laboratoire, repris de ses observations). */
function boucle(r) {
  const sc = r.scenarios || []; if (sc.length < 2) return null;
  const labels = sc[0].daily.map((d) => d.date);
  const w = r.windows?.pendant || [r.params?.start_day, null];
  const obs = (r.observations || []).join(" ");
  const jourDe = (mot) => { const m = obs.match(new RegExp(`${mot} au jour (\\d+)`)); return m ? Number(m[1]) : null; };
  const vars = [["otd_rate", "Ponctualité", "ratio", "ponctualité"], ["satisfaction", "Satisfaction (modèle, 0 à 1)", undefined, "satisfaction"], ["orders", "Commandes reçues par jour", undefined, "commandes"]];
  const day0 = sc[0].daily[0]?.day ?? 0;
  const figs = vars.map(([f, nom, unit, mot], i) => {
    const d = jourDe(mot);
    return h("figure", { class: "boucle-var", "data-var": f }, h("figcaption", {}, h("span", { class: "rang" }, `${i + 1}`), ` ${nom}`, d !== null ? h("small", {}, ` décroche au jour ${d}`) : null),
      seriesChart(sc.map((x) => ({ name: x.label, values: lisse7(x.daily.map((row) => row[f] ?? null)) })), labels,
        { unit, width: 1000, height: 150, titre: nom, bande: w[0] !== undefined ? [w[0] - day0, (w[1] ?? w[0]) - day0] : undefined, repere: d !== null ? d - day0 : undefined }));
  });
  return h("section", { class: "boucle", id: "lab-boucle" }, titre3("La boucle, variable après variable"),
    h("p", { class: "legende-note" }, "Même axe du temps pour les trois variables (moyennes glissantes sur 7 jours, moyenne des graines). La bande marque la dégradation ; le trait vertical, le jour où chaque variable décroche du futur normal (calcul du laboratoire). Lisez de haut en bas : retards → insatisfaction → moins de commandes."),
    figs, h("p", { class: "boucle-fleche" }, "Ponctualité ↓ → satisfaction ↓ → commandes ↓ → (moins de charge) → la ponctualité remonte : la boucle se referme, mais les clients partis ne reviennent pas."));
}

/** Expérience 10 : la chaîne incident → chiffre faux → décision → conséquence, avec les valeurs mesurées. */
function donneeFausse(r) {
  const sc = r.scenarios || []; if (sc.length < 2) return null;
  const [b, f] = sc, m = (x, k) => x.summary?.[k]?.mean, dl = (k) => f.summary?.[k]?.delta;
  const pct = (v) => (v === null || v === undefined ? "—" : fmt.pct(v));
  const etapes = [
    ["Incident de données", `Au jour ${r.params?.incident_day ?? "?"}, la définition de la ponctualité publiée change : une livraison à J+1 est comptée « à l'heure ».`, null],
    ["Chiffre faux", `Ponctualité publiée : ${pct(m(f, "otd_published_j1"))} avec la définition fausse, contre ${pct(m(b, "otd_rate"))} publiés avec des chiffres justes (la vraie ponctualité). Le seuil d'alerte de la direction est 90 %.`, "attention"],
    ["Décision", `La direction pilote sur ce chiffre : rassurée, elle renforce moins. ${fmt.n(f.decisions_count, 1)} décisions de pilotage en moyenne au lieu de ${fmt.n(b.decisions_count, 1)} ; pic du renfort de préparation ${ecart(dl("pick_lever_peak")?.mean, "×")} ± ${pm(dl("pick_lever_peak")?.ci95, "×")} ; coût du personnel ${ecart(dl("staff_cost")?.mean, "ƒ")}.`, "attention"],
    ["Réalité", `Ponctualité réelle : ${pct(m(f, "otd_rate"))} (contre ${pct(m(b, "otd_rate"))}) ; clients perdus ${ecart(dl("churned")?.mean, "clients")} ± ${pm(dl("churned")?.ci95, "clients")} ; résultat économique ${ecart(dl("economic_result")?.mean, "ƒ")} ± ${pm(dl("economic_result")?.ci95, "ƒ")}.`, "critique"],
  ];
  const decs = (x) => (x.decisions_sample || []).filter((d) => d.dept === "DG");
  return h("section", { class: "chaine-df", id: "lab-chaine-df" }, titre3("De l'incident de données à la décision"),
    h("ol", { class: "chaine-etapes" }, etapes.map(([t, txt, etat]) => h("li", { "data-etat": etat }, h("strong", {}, t), h("p", {}, txt)))),
    h("div", { class: "grille-2" }, [b, f].map((x) => h("div", {}, h("h4", { class: "surtitre" }, `Décisions de la direction — ${x.label}`),
      decs(x).length ? h("ul", { class: "liste-filet" }, decs(x).slice(0, 8).map((d) => h("li", {}, h("small", { class: "mono" }, `J${d.day} (mesuré J${d.measured_day}) · ${d.target}`), h("br"), d.action, h("small", { style: { display: "block", color: "var(--encre-3)" } }, `motif : ${d.reason}`))))
        : h("p", { class: "vide" }, "Aucune décision de la direction dans l'échantillon (graine 42) : le chiffre publié ne déclenchait rien.")))),
    h("p", { class: "legende-note" }, "Décisions : échantillon de la première graine (decisions_sample) ; comptes : moyenne des graines. La ponctualité publiée n'est pas une série quotidienne du résultat : seuls ses niveaux moyens sont montrés."));
}
