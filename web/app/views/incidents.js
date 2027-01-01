// Laboratoire des incidents : choisir un incident, prédire sa propagation, l'observer (frise par département,
// carte des composants touchés reprise de la géométrie du jumeau), mesurer les indicateurs écartés et le retour
// à la normale ; mode enquête : un incident caché, des indices, une hypothèse, une vérification, un corrigé.
// Contrat : docs/CONTRATS.md §8 « /api/lab/incidents » (A2). Tant que le routeur n'est pas branché : « à venir ».
import { api, ApiError } from "../api.js";
import { h, s, fmt, clear, put, toast } from "../util.js";
import { DEPTS, APPS, KPI, evtLabel } from "../lexique.js";
import { DEPT_BOX, APP_XY, APP_W, APP_H } from "../twin/layout.js";
import { seriesChart } from "../components/series.js";
import { tableOf } from "../components/pfrun.js";
import { frise, ficheEtape } from "../components/frise.js";
import { suivreJob } from "./laboratoire.js";

export const title = "Laboratoire des incidents";
let root, CAT = null;
const ORDRE_DEPTS = ["DG", "COM", "MKT", "LOG", "APR", "SAV", "DSI", "DATA", "RH"];
const jour = (d) => `J${d}`;

export async function mount(el, params) { root = h("div", { class: "page", id: "inc-page" }); el.append(root); await update(params); }

export async function update(params = []) {
  clear(root);
  put(root, h("p", { class: "surtitre" }, "Comprendre"), h("h2", {}, "Laboratoire des incidents"));
  try { CAT = await api.get("/api/lab/incidents"); }
  catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 405)) return aVenir();
    put(root, h("p", { class: "avis", "data-etat": "critique" }, e.message)); return;
  }
  put(root, h("nav", { class: "onglets", role: "tablist", "aria-label": "Modes" },
    h("a", { role: "tab", id: "inc-mode-catalogue", href: "#/incidents", "aria-selected": String(params[0] !== "enquete") }, "Provoquer un incident"),
    h("a", { role: "tab", id: "inc-mode-enquete", href: "#/incidents/enquete", "aria-selected": String(params[0] === "enquete") }, "Mener une enquête")));
  if (params[0] === "enquete") return enquete(params[1]);
  return catalogue(params[0]);
}

function aVenir() {
  put(root, h("div", { class: "indisponible", role: "status", id: "inc-a-venir" },
    h("span", { class: "surtitre" }, "À venir · en cours d'intégration"),
    h("h2", {}, "Le routeur des incidents n'est pas encore branché"),
    h("p", {}, "Cette vue suit le contrat /api/lab/incidents rédigé par le simulateur (docs/CONTRATS.md §8) : catalogue d'incidents métier et techniques, exécution comparée au même run sans incident, propagation dans le temps, indicateurs écartés, retour à la normale, et mode enquête à cause cachée."),
    h("p", {}, "Elle s'animera dès que le routeur sera fusionné. En attendant, la chaîne causale de n'importe quel événement se lit dans ", h("a", { href: "#/vie" }, "La vie de…"), ", et les incidents de données dans ", h("a", { href: "#/plateforme" }, "la plateforme data"), ".")));
}

// ------------------------------------------------------------------ catalogue et exécution
function catalogue(kind) {
  const list = CAT.incidents || [];
  const fams = [...new Set(list.map((x) => x.family))];
  const grille = h("div", { class: "inc-catalogue", id: "inc-catalogue" }, fams.map((f) => h("section", {},
    h("h3", { class: "surtitre" }, `Incidents ${f}s`),
    h("ul", {}, list.filter((x) => x.family === f).map((x) => h("li", {}, h("a", { href: `#/incidents/${x.kind}`, "data-kind": x.kind, "aria-current": String(x.kind === kind) },
      h("strong", {}, x.label), h("span", { class: "sous" }, `${DEPTS[x.dept]?.nom || x.dept} · ${x.app}`), h("span", { class: "desc" }, x.description))))))));
  put(root, h("p", { class: "chapo" }, "Un incident ne reste jamais là où il naît. Choisissez-en un, dites où et quand vous pensez qu'il se propagera, puis observez : le même run est simulé avec et sans l'incident (mêmes nombres aléatoires), et tout écart est imputable à l'incident."), grille);
  const inc = list.find((x) => x.kind === kind);
  if (inc) preparer(inc);
}

function preparer(inc) {
  const zone = h("section", { class: "inc-prep", id: "inc-prep" });
  put(root, zone);
  const cible = inc.targets?.length ? h("select", { id: "inc-cible", "aria-label": "Cible" }, inc.targets.map((t) => h("option", { value: t.id }, t.label))) : null;
  const champs = (inc.params || []).map((p) => {
    const inp = h("input", { type: "number", id: `inc-p-${p.name}`, min: p.min, max: p.max, step: p.step, value: p.default });
    return h("label", { class: "champ" }, h("span", {}, `${p.label}${p.unit ? ` (${p.unit})` : ""}`), inp);
  });
  const debut = h("input", { type: "number", id: "inc-debut", min: 3, max: 60, step: 1, value: 14 });
  const duree = h("input", { type: "number", id: "inc-jours", min: 20, max: 90, step: 1, value: 45 });
  const graine = h("input", { type: "number", id: "inc-graine", min: 1, max: 9999, step: 1, value: 42 });
  // prédiction : ordre de propagation, premier indicateur touché, durée de retour à la normale
  const choix = [];
  const depts = h("div", { class: "inc-depts", id: "inc-pred-depts", role: "group", "aria-label": "Départements touchés, dans l'ordre" },
    ORDRE_DEPTS.map((d) => h("button", { class: "btn", type: "button", "data-d": d, "aria-pressed": "false", onclick: (e) => {
      const i = choix.indexOf(d);
      if (i >= 0) choix.splice(i, 1); else choix.push(d);
      for (const b of depts.children) { const k = choix.indexOf(b.dataset.d); b.setAttribute("aria-pressed", String(k >= 0)); b.dataset.rang = k >= 0 ? k + 1 : ""; }
      lancer.disabled = !choix.length;
    } }, DEPTS[d]?.nom || d)));
  const premier = h("select", { id: "inc-pred-kpi", "aria-label": "Premier indicateur écarté" }, h("option", { value: "" }, "— je ne sais pas —"),
    Object.entries(KPI).map(([k, v]) => h("option", { value: k }, v.nom)));
  const retour = h("input", { type: "number", id: "inc-pred-retour", min: 0, max: 90, step: 1, placeholder: "jours", "aria-label": "Jours de retour à la normale après la fin" });
  const lancer = h("button", { class: "btn btn-principal", id: "inc-lancer", disabled: true, onclick: () => executer() }, "Provoquer l'incident");
  const bar = h("span", { style: { width: "0%" } }), info = h("p", { class: "legende-note", id: "inc-info" });
  const out = h("div", { id: "inc-resultat" });
  put(zone,
    h("header", {}, h("p", { class: "surtitre" }, `${inc.family} · ${DEPTS[inc.dept]?.nom || inc.dept} · ${inc.app}`), h("h3", {}, inc.label), h("p", {}, inc.description)),
    h("div", { class: "inc-form" },
      h("fieldset", {}, h("legend", {}, "L'incident"), cible ? h("label", { class: "champ" }, h("span", {}, "Cible"), cible) : null, champs,
        h("label", { class: "champ" }, h("span", {}, "Jour de début"), debut), h("label", { class: "champ" }, h("span", {}, "Jours simulés (≤ 90)"), duree),
        h("label", { class: "champ" }, h("span", {}, "Graine"), graine)),
      h("fieldset", { class: "prediction" }, h("legend", {}, "Votre prédiction, avant de voir"),
        h("p", {}, "Quels départements seront touchés, et dans quel ordre ? Cliquez-les dans l'ordre d'arrivée."), depts,
        h("label", { class: "champ" }, h("span", {}, "Premier indicateur écarté"), premier),
        h("label", { class: "champ" }, h("span", {}, "Retour à la normale, jours après la fin"), retour))),
    h("p", {}, lancer, " ", h("div", { class: "progression", hidden: true }, bar)), info, out);
  zone.scrollIntoView({ block: "start", behavior: "smooth" });

  async function executer() {
    const body = { kind: inc.kind, start_day: Number(debut.value), days: Math.min(90, Number(duree.value)), seed: Number(graine.value), profile: "decouverte" };
    if (cible) body.target = cible.value;
    for (const p of inc.params || []) body[p.name] = Number(root.querySelector(`#inc-p-${p.name}`).value);
    const prediction = { departments: [...choix], first_kpi: premier.value || null, recovery_days: retour.value === "" ? null : Number(retour.value) };
    lancer.disabled = true; bar.parentElement.hidden = false; bar.style.width = "8%";
    info.textContent = "Simulation des deux runs (avec et sans l'incident)…";
    const t0 = performance.now();
    try {
      let r = await api.post("/api/lab/incidents/run", body);
      if (r.job_id) r = await suivreJob(r, bar, info);
      bar.style.width = "100%";
      info.textContent = `Calculé en ${fmt.n((performance.now() - t0) / 1000, 1)} s · ${r.command || ""}`;
      resultat(r, prediction, inc, out);
    } catch (e) { info.textContent = ""; put(out, h("p", { class: "avis", "data-etat": "critique" }, e.message)); }
    finally { lancer.disabled = !choix.length; setTimeout(() => { bar.parentElement.hidden = true; }, 600); }
  }
}

function resultat(r, pred, inc, out) {
  clear(out);
  const P = r.propagation || {}, I = r.incident || {};
  const reelles = [...(P.departments || [])].sort((a, b) => a.first_day - b.first_day || b.events - a.events);
  const ordre = reelles.map((x) => x.id);
  const kpisOff = (r.kpis || []).filter((k) => k.first_off_day !== null && k.first_off_day !== undefined).sort((a, b) => a.first_off_day - b.first_off_day);
  // confrontation
  const ok = pred.departments.filter((d) => ordre.includes(d));
  const rec = r.recovery || {};
  put(out, h("section", { class: "inc-confrontation", id: "inc-confrontation" },
    h("h3", { class: "surtitre" }, "Confrontation : votre prédiction et ce qui s'est passé"),
    h("table", { class: "tableau compact" }, h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Vous aviez prédit"), h("th", {}, "Observé"))),
      h("tbody", {},
        h("tr", {}, h("th", {}, "Départements, dans l'ordre"), h("td", {}, pred.departments.map((d, i) => `${i + 1}. ${d}`).join("  ") || "—"),
          h("td", {}, ordre.map((d, i) => `${i + 1}. ${d} (${jour(reelles[i].first_day)})`).join("  ") || "aucun")),
        h("tr", {}, h("th", {}, "Premier indicateur écarté"), h("td", {}, pred.first_kpi ? (KPI[pred.first_kpi]?.nom || pred.first_kpi) : "—"),
          h("td", {}, kpisOff[0] ? `${kpisOff[0].label} (${jour(kpisOff[0].first_off_day)})` : "aucun au-delà du seuil")),
        h("tr", {}, h("th", {}, "Retour à la normale après la fin"), h("td", {}, pred.recovery_days ?? "—"),
          h("td", {}, rec.recovered_day === null || rec.recovered_day === undefined ? "pas de retour dans la fenêtre simulée" : `${rec.recovery_days} j (${jour(rec.recovered_day)})`)))),
    h("p", {}, `${ok.length} département${ok.length > 1 ? "s" : ""} sur ${ordre.length} bien anticipé${ok.length > 1 ? "s" : ""}`,
      ordre.filter((d) => !pred.departments.includes(d)).length ? ` ; non anticipés : ${ordre.filter((d) => !pred.departments.includes(d)).join(", ")}.` : ".",
      inc.expected_path?.length ? ` Chemin attendu par le modèle : ${inc.expected_path.join(" → ")}.` : "")));
  // propagation dans le temps
  const jours = r.days || (P.timeline?.length ? Math.max(...P.timeline.map((t) => t.day)) + 1 : 0);
  const curseur = h("input", { type: "range", id: "inc-jour", min: 0, max: Math.max(0, jours - 1), step: 1, value: Math.min(jours - 1, I.end_day ?? jours - 1), "aria-label": "Jour observé" });
  const lib = h("output", { for: "inc-jour", class: "mono" });
  const carte = h("div", { class: "inc-carte", id: "inc-carte" });
  const fr = frisePropagation(P, I, jours, () => Number(curseur.value));
  const maj = () => { const d = Number(curseur.value); lib.textContent = `${jour(d)}${d >= I.start_day && d < I.end_day ? " · incident actif" : ""}`; dessinerCarte(carte, P, d); fr.curseur(d); };
  curseur.oninput = maj;
  put(out, h("section", { class: "inc-propagation", id: "inc-propagation" },
    h("h3", { class: "surtitre" }, `Propagation · ${fmt.n(P.caused_events || 0)} événements causés, profondeur ${P.max_depth ?? "—"}`),
    h("p", { class: "legende-note" }, "Chaque ligne est un département ; chaque case, un jour ; la teinte dit combien d'événements l'incident y a causés ce jour-là (lien causal enregistré). Le contour orange marque le premier jour où le département est touché ; en pointillé, il l'est seulement par l'écart de ses indicateurs (pas de lien causal direct). La bande rouge marque la durée de l'incident. Déplacez le curseur pour rejouer l'arrivée de l'onde dans les composants."),
    fr.el, h("p", { class: "inc-curseur" }, h("span", {}, "Jour observé "), curseur, " ", lib), carte));
  maj();
  // indicateurs écartés
  if (r.kpis?.length) {
    const dates = r.dates?.length === jours;
    const labels = dates ? r.dates : Array.from({ length: jours }, (_, i) => i);
    put(out, h("section", { id: "inc-kpis" }, h("h3", { class: "surtitre" }, "Indicateurs écartés (avec incident / sans incident)"),
      tableOf(r.kpis.map((k) => ({ indicateur: k.label, dept: k.dept, premier: k.first_off_day, pic: k.peak_day, ecart_pic: k.peak_delta, retour: k.recovered_day, jours_retour: k.recovery_days, cumul: k.cumulative_delta, _k: k })),
        ["indicateur", "dept", "premier", "pic", "ecart_pic", "retour", "jours_retour", "cumul"], { compact: true,
          labels: { indicateur: "Indicateur", dept: "Dépt", premier: "1er écart", pic: "Pic", ecart_pic: "Écart au pic", retour: "Retour", jours_retour: "Jours pour revenir", cumul: "Écart cumulé" },
          render: { premier: (v) => (v ?? "—") === "—" ? "—" : jour(v), pic: (v) => (v === null || v === undefined ? "—" : jour(v)), retour: (v, r) => (v === null || v === undefined ? (r.premier === null || r.premier === undefined ? "—" : "non revenu") : jour(v)),
            ecart_pic: (v, r) => fmtK(v, r._k.unit), cumul: (v, r) => fmtK(v, r._k.unit) },
          etat: (c, v, row) => (c === "retour" && (v === null || v === undefined) && row.premier !== null && row.premier !== undefined ? "critique" : undefined) }),
      h("div", { class: "petits-multiples" }, kpisOff.slice(0, 6).map((k) => h("figure", {}, h("figcaption", {}, k.label, h("small", {}, `seuil ±${fmtK(k.threshold, k.unit)}`)),
        seriesChart([{ name: "sans incident", values: k.base }, { name: "avec incident", values: k.incident }], labels,
          { unit: k.unit === "%" ? "ratio" : undefined, width: 420, height: 170, titre: k.label, xlabel: dates ? undefined : jour, bande: [I.start_day, I.end_day] }))))));
  }
  // retour à la normale
  put(out, h("section", { id: "inc-retour", class: "inc-retour" }, h("h3", { class: "surtitre" }, "Retour à la normale"),
    h("p", {}, `Incident du ${jour(I.start_day)} au ${jour(I.end_day ?? rec.incident_end_day)}. `,
      rec.recovered_day === null || rec.recovered_day === undefined ? "Dans la fenêtre simulée, l'entreprise n'est pas revenue à la normale : l'effet est durable ou plus long que la fenêtre." : `Tous les indicateurs suivis sont revenus sous leur seuil le ${jour(rec.recovered_day)}, soit ${rec.recovery_days} jours après la fin de l'incident.`),
    rec.not_recovered?.length ? h("p", { class: "avis", "data-etat": "attention" }, `Pas revenus : ${rec.not_recovered.map((k) => KPI[k]?.nom || k).join(", ")}. Un incident court peut laisser une trace longue (clients perdus, stock à reconstituer).`) : null));
  // exemple de chaîne
  if (P.chain_example?.length) {
    const steps = P.chain_example.map((e, i, a) => ({ ...e, at: String(e.ts).replace("T", " ").slice(0, 16), ts: e.ts_min ?? Date.parse(e.ts) / 60000, step: evtLabel(e.type), cause: e.cause !== undefined ? e.cause : i ? a[i - 1].id : null, entity: e.entity || "", role: i ? `rang ${i}` : "origine" }));
    const D = h("div", { class: "etape-detail", id: "inc-chaine-detail" });
    const f = frise(steps, { width: out.clientWidth, id: "inc-chaine", label: "Exemple de chaîne causale", longueAttente: false,
      onSelect: (i) => { f.select(i); ficheEtape(D, steps[i], {}); } });
    put(out, h("section", { id: "inc-exemple" }, h("h3", { class: "surtitre" }, "Une chaîne réelle, de l'incident à sa conséquence la plus lointaine"), f.el, D));
    f.select(0); ficheEtape(D, steps[0], {});
  }
  if (r.observations?.length) put(out, h("section", {}, h("h3", { class: "surtitre" }, "Observations calculées"), h("ul", {}, r.observations.map((o) => h("li", {}, o)))));
  put(out, h("p", { class: "legende-note" }, r.disclaimer || "Résultat simulé sur une entreprise fictive : il illustre un mécanisme, pas une vérité économique.", r.seed !== undefined ? ` Graine ${r.seed}, ${r.days} jours, profil ${r.profile}.` : ""));
  out.querySelector("#inc-confrontation")?.scrollIntoView({ block: "start", behavior: "smooth" });
}

const fmtK = (v, unit) => (v === null || v === undefined ? "—" : unit === "%" ? `${v > 0 ? "+" : ""}${fmt.n(v * 100, 1)} pt`
  : unit === "ƒ" ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmt.money(Math.abs(v))}` : `${v > 0 ? "+" : ""}${fmt.auto(v)}${unit ? " " + unit : ""}`);

function frisePropagation(P, I, jours, getDay) {
  const lignes = (P.departments || []).map((d) => d.id);
  const x0 = 110, cw = Math.max(8, Math.min(22, 900 / Math.max(1, jours))), rh = 22, y0 = 26;
  const W = x0 + jours * cw + 20, H = y0 + lignes.length * rh + 40;
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "inc-frise", role: "img", "aria-label": "Propagation par département et par jour", id: "inc-frise" });
  const max = Math.max(1, ...(P.timeline || []).flatMap((t) => Object.values(t.departments || {})));
  if (I.start_day !== undefined) svg.append(s("rect", { x: x0 + I.start_day * cw, y: y0 - 6, width: Math.max(cw, ((I.end_day ?? I.start_day + 1) - I.start_day) * cw), height: lignes.length * rh + 6, fill: "var(--etat-critique-fond)", opacity: 0.5 }));
  for (let d = 0; d < jours; d += Math.max(1, Math.ceil(jours / 15))) svg.append(s("text", { x: x0 + d * cw + cw / 2, y: 14, "text-anchor": "middle", "font-size": 10, fill: "var(--encre-3)" }, jour(d)));
  lignes.forEach((id, i) => {
    const y = y0 + i * rh;
    svg.append(s("text", { x: x0 - 8, y: y + rh / 2 + 4, "text-anchor": "end", "font-size": 11.5, fill: "var(--encre)" }, DEPTS[id]?.nom || id));
    const dep = (P.departments || []).find((x) => x.id === id);
    if (dep && dep.first_day !== undefined) svg.append(s("rect", { x: x0 + dep.first_day * cw + 1.5, y: y + 2.5, width: cw - 3, height: rh - 5, fill: "none", stroke: "var(--etat-attention)", "stroke-width": 1.5, "stroke-dasharray": dep.events ? "" : "2 2" },
      s("title", {}, `${DEPTS[id]?.nom || id} : touché dès ${jour(dep.first_day)} (${dep.via || ""})`)));
    for (const t of P.timeline || []) {
      const v = t.departments?.[id];
      if (!v) continue;
      const a = 0.18 + 0.82 * Math.sqrt(v / max);
      svg.append(s("rect", { x: x0 + t.day * cw + 1, y: y + 2, width: cw - 2, height: rh - 4, fill: "var(--flux-causal)", opacity: a.toFixed(2) }, s("title", {}, `${DEPTS[id]?.nom || id}, ${jour(t.day)} : ${v} événements causés`)));
    }
  });
  // indicateurs qui sortent de leur seuil : repères sous la grille
  const yk = y0 + lignes.length * rh + 14;
  svg.append(s("text", { x: x0 - 8, y: yk + 4, "text-anchor": "end", "font-size": 10.5, fill: "var(--encre-3)" }, "indicateurs écartés"));
  for (const t of P.timeline || []) if (t.kpis_off?.length) svg.append(s("circle", { cx: x0 + t.day * cw + cw / 2, cy: yk, r: Math.min(6, 2 + t.kpis_off.length), fill: "var(--etat-attention)" }, s("title", {}, `${jour(t.day)} : ${t.kpis_off.join(", ")}`)));
  const ligne = s("line", { y1: y0 - 8, y2: yk + 8, stroke: "var(--encre)", "stroke-width": 1.5 });
  svg.append(ligne);
  return { el: h("div", { class: "frise" }, svg), curseur(d) { ligne.setAttribute("x1", x0 + d * cw + cw / 2); ligne.setAttribute("x2", x0 + d * cw + cw / 2); } };
}

/** Carte des composants touchés jusqu'au jour d : départements (cadre « org » du jumeau) et applications (cadre « SI »). */
function dessinerCarte(el, P, d) {
  clear(el);
  const cumul = { dept: {}, app: {} };
  for (const t of P.timeline || []) if (t.day <= d) {
    for (const [k, v] of Object.entries(t.departments || {})) cumul.dept[k] = (cumul.dept[k] || 0) + v;
    for (const [k, v] of Object.entries(t.components || {})) cumul.app[k] = (cumul.app[k] || 0) + v;
  }
  const first = (arr, id) => arr?.find((x) => x.id === id)?.first_day;
  const panneau = (titre, items, box, total, premier) => {
    // touché par écart d'indicateur sans événement causé : contour pointillé, pas « intact »
    const svg = s("svg", { viewBox: "0 0 1000 640", class: "inc-mini", role: "img", "aria-label": titre });
    for (const [id, [x, y, w, hh]] of items) {
      const v = total[id] || 0, f = premier(id);
      const ecart = !v && f !== undefined && f <= d;
      svg.append(s("g", { "data-touche": v ? "oui" : ecart ? "ecart" : "non" },
        s("rect", { x, y, width: w, height: hh, rx: 4, fill: v ? "var(--flux-causal)" : "var(--calque)", "fill-opacity": v ? Math.min(0.85, 0.25 + Math.log10(1 + v) / 4).toFixed(2) : 1, stroke: ecart ? "var(--etat-attention)" : "var(--encre)", "stroke-width": v || ecart ? 2.5 : 1, "stroke-dasharray": ecart ? "8 5" : "" }),
        s("text", { x: x + w / 2, y: y + hh / 2 - 4, "text-anchor": "middle", "font-size": 24, "font-weight": 700, fill: "var(--encre)" }, box(id)),
        s("text", { x: x + w / 2, y: y + hh / 2 + 24, "text-anchor": "middle", "font-size": 19, fill: "var(--encre-2)" }, v ? `${fmt.n(v)} év. · dès ${jour(f)}` : ecart ? `écart d'indicateur dès ${jour(f)}` : "intact")));
    }
    return h("figure", {}, h("figcaption", {}, titre), svg);
  };
  el.append(
    panneau("Départements touchés (carte de l'organisation)", Object.entries(DEPT_BOX), (id) => id, cumul.dept, (id) => first(P.departments, id)),
    panneau("Applications touchées (carte du SI)", Object.entries(APP_XY).map(([id, [x, y]]) => [id, [x - APP_W / 2, y - APP_H / 2, APP_W, APP_H]]), (id) => id, cumul.app, (id) => first(P.components, id)));
}

// ------------------------------------------------------------------ mode enquête
async function enquete(id) {
  const zone = h("section", { class: "inc-enquete", id: "inc-enquete" });
  put(root, zone);
  if (!id) {
    let liste = [];
    try { liste = (await api.get("/api/lab/investigations")).investigations || []; } catch { /* liste facultative */ }
    const diff = h("select", { id: "enq-difficulte", "aria-label": "Difficulté" }, h("option", { value: "facile" }, "facile"), h("option", { value: "normal" }, "normale"));
    put(zone, h("p", { class: "chapo" }, "Le directeur constate que « quelque chose ne va pas ». Un incident a été tiré au hasard et caché. À vous de remonter des symptômes à la cause : indicateurs, files d'attente, événements, journaux applicatifs. Formulez une hypothèse, vérifiez-la, puis lisez le corrigé."),
      h("p", {}, h("label", {}, "Difficulté ", diff), " ", h("button", { class: "btn btn-principal", id: "enq-ouvrir", onclick: async (e) => {
        e.target.disabled = true; e.target.textContent = "Simulation de l'entreprise…";
        try { const r = await api.post("/api/lab/investigations", { difficulty: diff.value, profile: "decouverte" }); location.hash = `#/incidents/enquete/${r.investigation_id}`; }
        catch (err) { toast(err.message, "critique"); e.target.disabled = false; e.target.textContent = "Ouvrir une enquête"; }
      } }, "Ouvrir une enquête")),
      liste.length ? [h("h3", { class: "surtitre" }, "Enquêtes précédentes"), h("ul", {}, liste.map((x) => h("li", {}, h("a", { href: `#/incidents/enquete/${x.investigation_id}` }, x.investigation_id), ` · ${x.created_at || ""} · ${x.status}`)))] : null);
    return;
  }
  let E;
  try { E = await api.get(`/api/lab/investigations/${encodeURIComponent(id)}`); }
  catch (e) { put(zone, h("p", { class: "avis", "data-etat": "critique" }, e.message)); return; }
  const indices = h("div", { id: "enq-indice" });
  const boutons = h("div", { class: "vc-filtres", role: "group", "aria-label": "Indices" }, (E.clues || []).map((c) => h("button", { class: "btn", "data-c": c, "aria-pressed": "false", onclick: () => indice(c) },
    { kpis: "Indicateurs", queues: "Files d'attente", events: "Événements", logs: "Journaux applicatifs" }[c] || c)));
  async function indice(c) {
    for (const b of boutons.children) b.setAttribute("aria-pressed", String(b.dataset.c === c));
    clear(indices).append(h("p", { class: "vide" }, "Chargement de l'indice…"));
    try { const r = await api.get(`/api/lab/investigations/${encodeURIComponent(id)}/clues/${c}`); clear(indices); afficherIndice(c, r, indices, id); }
    catch (e) { clear(indices).append(h("p", { class: "avis", "data-etat": "critique" }, e.message)); }
  }
  const kinds = E.answer_schema?.kinds || [];
  const k = h("select", { id: "enq-kind", "aria-label": "Nature de l'incident" }, h("option", { value: "" }, "— nature —"), kinds.map((x) => h("option", { value: x.kind }, x.label)));
  const t = h("select", { id: "enq-cible", "aria-label": "Cible", disabled: true }, h("option", { value: "" }, "— cible —"));
  k.onchange = () => { const opts = E.answer_schema?.targets?.[k.value] || []; clear(t).append(h("option", { value: "" }, opts.length ? "— cible —" : "sans objet"), ...opts.map((x) => h("option", { value: x }, x))); t.disabled = !opts.length; };
  const j = h("input", { type: "number", id: "enq-jour", min: 0, max: E.days, step: 1, placeholder: "jour", "aria-label": "Jour de début" });
  const verdict = h("div", { id: "enq-verdict" });
  put(zone,
    h("blockquote", { class: "enq-briefing", id: "enq-briefing" }, h("p", { class: "surtitre" }, `Enquête ${E.investigation_id} · ${E.days} jours · observation au ${jour(E.observation_day)} · ${E.status}${E.attempts ? ` · ${E.attempts} tentative(s)` : ""}`), h("p", {}, E.briefing)),
    h("h3", { class: "surtitre" }, "1. Rassembler des indices"), boutons, indices,
    h("h3", { class: "surtitre" }, "2. Formuler une hypothèse"),
    h("p", { class: "enq-hypothese" }, k, " ", t, " ", h("label", {}, "a commencé vers le ", j), " ",
      h("button", { class: "btn btn-principal", id: "enq-verifier", onclick: async () => {
        if (!k.value) return toast("Choisissez une nature d'incident.");
        const body = { kind: k.value, start_day: j.value === "" ? null : Number(j.value) };
        if (!t.disabled && t.value) body.target = t.value;
        try { const r = await api.post(`/api/lab/investigations/${encodeURIComponent(id)}/answer`, body); corrige(r, verdict); if (r.solution) zone.querySelectorAll("#enq-verifier, #enq-reveler").forEach((b) => (b.disabled = true)); }
        catch (e) { toast(e.message, "critique"); }
      } }, "Vérifier"), " ",
      h("button", { class: "btn btn-discret", id: "enq-reveler", onclick: async () => {
        if (!confirm("Révéler le corrigé ? L'enquête sera close.")) return;
        try { corrige({ solution: await api.get(`/api/lab/investigations/${encodeURIComponent(id)}/solution`), revealed: true }, verdict); zone.querySelectorAll("#enq-verifier, #enq-reveler").forEach((b) => (b.disabled = true)); } catch (e) { toast(e.message, "critique"); }
      } }, "Révéler le corrigé")),
    verdict);
}

/** Libellé d'une série d'indice : lexique des KPI, sinon files d'attente (suffixe d'entrepôt ou d'application). */
const FILES = { backlog_lines: "Lignes à préparer en attente", recv_queue: "File de réception", carrier_left: "Colis laissés faute de transporteur",
  backorders: "Commandes en attente de stock", tickets_open: "Réclamations en attente", lines_lost: "Lignes perdues (ventes manquées)",
  tickets: "Réclamations reçues", pick_util: "Charge de préparation", orders: "Commandes" };
function nomSerie(k) {
  if (KPI[k]?.nom) return KPI[k].nom;
  const m = k.match(/^(.*?)_((?:W|SUP)-[A-Z]+|OMS|WMS|TMS|ERP|HDK)$/);
  const base = m ? m[1] : k;
  return (FILES[base] || base.replace(/_/g, " ")) + (m ? ` · ${m[2]}` : "");
}

function afficherIndice(c, r, el, id) {
  if (c === "kpis" || c === "queues") {
    const labels = r.days || [];
    const iso = /^\d{4}-\d{2}-\d{2}$/.test(labels[0] || "");
    put(el, h("div", { class: "petits-multiples" }, Object.entries(r.series || {}).map(([k, v]) => {
      const series = Array.isArray(v) ? [{ name: "observé", values: v }] : [{ name: "prévu", values: v.expected }, { name: "observé", values: v.observed }];
      return h("figure", {}, h("figcaption", {}, nomSerie(k)), seriesChart(series, labels, { unit: KPI[k]?.unite === "ratio" ? "ratio" : undefined, width: 420, height: 160, titre: k, xlabel: iso ? undefined : (x) => String(x) }));
    })), h("p", { class: "legende-note" }, c === "kpis" ? "« Prévu » : la même entreprise sans incident. Cherchez le premier indicateur qui décroche, et quand." : "Les files d'attente montrent où le travail s'accumule : c'est souvent là que l'onde est passée."));
  } else if (c === "events") {
    const days = Object.keys(r.counts_by_day_type || {});
    const types = [...new Set(days.flatMap((d) => Object.keys(r.counts_by_day_type[d])))];
    put(el, tableOf(days.map((d) => ({ jour: d, ...Object.fromEntries(types.map((t) => [t, r.counts_by_day_type[d][t] || 0])) })), ["jour", ...types], { compact: true, labels: Object.fromEntries(types.map((t) => [t, evtLabel(t)])) }),
      r.events?.length ? tableOf(r.events.map((e) => ({ id: e.id, moment: e.ts, type: evtLabel(e.type), dept: e.dept, app: e.app, entite: e.entity_id })), null, { compact: true, max: 200 }) : null,
      h("p", { class: "legende-note" }, "Les événements qui nommeraient l'incident sont retirés : vous voyez ce que verrait un exploitant."));
  } else if (c === "logs") {
    put(el, tableOf((r.logs || []).map((l) => ({ moment: l.ts, app: l.app, niveau: l.level, message: l.message })), ["moment", "app", "niveau", "message"], { compact: true, max: 300,
      etat: (col, v) => (col === "niveau" && v === "ERROR" ? "critique" : col === "niveau" && v === "WARN" ? "attention" : undefined) }));
  } else put(el, h("pre", {}, JSON.stringify(r, null, 1)));
}

const CHAMP_INC = { label: "Nature", kind: "Code", target: "Cible", start_day: "Début (jour)", start_hour: "Heure de début", end_day: "Fin (jour)", hours: "Durée (h)", magnitude: "Intensité" };
/** Corrigé d'enquête : réponse à /answer ({checks, feedback, solution: incident, explanation, observations, propagation})
 * ou corrigé révélé (/solution : {incident, mechanism, observations, propagation, recovery}). */
function corrige(r, el) {
  clear(el);
  const inc = r.revealed ? r.solution?.incident : r.solution;
  const expl = r.revealed ? r.solution?.mechanism : r.explanation;
  const obs = (r.revealed ? r.solution?.observations : r.observations) || [];
  const prop = r.revealed ? r.solution?.propagation : r.propagation;
  if (!r.revealed) {
    const ch = r.checks || {};
    put(el, h("div", { class: "avis", "data-etat": r.correct ? undefined : "attention", id: "enq-resultat", "data-correct": String(!!r.correct) },
      h("strong", {}, r.correct ? "Diagnostic exact." : "Pas tout à fait."), " ",
      h("span", { class: "enq-checks" }, Object.entries(ch).map(([k, v]) => h("span", { class: "etiquette", "data-etat": v ? undefined : "critique" }, `${{ kind: "nature", target: "cible", start_day: "jour de début (±2 j)" }[k] || k} ${v ? "✓" : "✗"}`))),
      r.feedback ? h("p", {}, r.feedback) : null));
  }
  if (!inc && !expl) return;
  put(el, h("section", { class: "enq-corrige", id: "enq-corrige" }, h("h3", { class: "surtitre" }, "3. Le corrigé"),
    inc ? h("dl", { class: "vie-faits" }, Object.entries(CHAMP_INC).filter(([k]) => inc[k] !== null && inc[k] !== undefined && inc[k] !== "")
      .map(([k, lbl]) => h("div", {}, h("dt", {}, lbl), h("dd", {}, k.endsWith("_day") ? jour(inc[k]) : String(inc[k]))))) : null,
    expl ? h("p", { class: "lecon" }, expl) : null,
    prop?.departments ? h("p", {}, h("strong", {}, "Propagation réelle : "), [...prop.departments].sort((a, b) => a.first_day - b.first_day).map((d) => `${d.id} (${jour(d.first_day)})`).join(" → ")) : null,
    obs.length ? h("ul", { class: "liste-filet" }, obs.map((o) => h("li", {}, o))) : null,
    h("p", { class: "legende-note" }, "Relisez vos indices avec le corrigé : lequel désignait la cause le plus tôt ? Une nouvelle enquête tire un autre incident.")));
}
