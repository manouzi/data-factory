// Centre de contrôle : l'état de l'entreprise simulée et de la machine, d'un seul regard.
// Principe ISA-101 : le normal est neutre ; seul l'anormal prend une couleur, toujours doublée d'un mot.
import { api, modules } from "../api.js";
import { live } from "../live.js";
import { h, fmt, clear, toast } from "../util.js";
import { APPS, INCIDENTS, KPI } from "../lexique.js";
import { dialogBranch, dialogSave, dialogLoad, dialogNew, reprendreRun, versionRun } from "../components/dialogues.js";

export const title = "Centre de contrôle";
let off = [];
let root;
let refs = {};

export async function mount(el) {
  root = h("div", { class: "cc" });
  el.append(root);
  const main = h("section", { class: "cc-principal", "aria-labelledby": "cc-titre" });
  const side = h("section", { class: "cc-cote", "aria-label": "Conduite, runs et ressources" });
  root.append(main, side);
  refs = {
    intro: h("div"), chiffres: h("div", { class: "chiffres-cles", id: "cc-chiffres" }), services: h("div", { class: "services", id: "cc-services" }),
    whs: h("div", { class: "synoptique", id: "cc-entrepots" }), sups: h("div", { class: "synoptique" }), incidents: h("ul", { class: "liste-filet", id: "cc-incidents" }),
    runs: h("ul", { class: "liste-filet", id: "cc-runs" }), decisions: h("ul", { class: "liste-filet", id: "cc-decisions" }), sections: h("div", { id: "cc-sections" }), res: h("dl", { class: "kv" }), mods: h("ul", { class: "liste-filet" }),
  };
  main.append(
    h("p", { class: "surtitre" }, "Salle de conduite"),
    h("h2", { id: "cc-titre" }, "Centre de contrôle"), refs.intro,
    refs.sections);
  refs.sections.append(
    h("h3", {}, "Chiffres des 7 derniers jours clôturés"), refs.chiffres,
    h("h3", {}, "Services simulés"), refs.services,
    h("h3", {}, "Entrepôts — files et saturation"), refs.whs,
    h("h3", {}, "Fournisseurs — commandes en cours"), refs.sups,
    h("h3", {}, "Décisions de pilotage récentes"), h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: "0 0 6px" } },
      "Qui a décidé quoi, sur quel chiffre : le plan de charge hebdomadaire et les responsables simulés agissent pendant que vous observez."), refs.decisions,
    h("h3", {}, "Incidents"), refs.incidents);
  side.append(
    h("h3", { style: { marginTop: 0 } }, "Conduite"),
    h("div", { style: { display: "flex", flexWrap: "wrap", gap: "8px" } },
      h("button", { class: "btn", onclick: dialogNew }, "Nouvelle simulation…"),
      h("button", { class: "btn", onclick: dialogSave }, "Sauvegarder…"),
      h("button", { class: "btn", onclick: dialogLoad }, "Reprendre…"),
      h("button", { class: "btn", onclick: dialogBranch }, "Brancher / injecter un incident…")),
    h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)" } },
      "Raccourcis : ", h("kbd", {}, "Espace"), " lecture/pause · ", h("kbd", {}, "H"), " +1 h · ", h("kbd", {}, "J"), " +1 jour."),
    h("h3", {}, "Runs sauvegardés"), refs.runs,
    h("h3", {}, "Modules"), refs.mods,
    h("h3", {}, "Ressources de la machine"), refs.res,
    h("p", {}, h("button", { class: "btn btn-danger", id: "cmd-arret", onclick: arret }, "Arrêter le serveur proprement")));
  off.push(live.on("state", render));
  render(live.state);
  loadRuns(); loadMods(); loadRes();
  const onRuns = () => loadRuns();
  document.addEventListener("df:runs", onRuns);
  off.push(() => document.removeEventListener("df:runs", onRuns));
  const resT = setInterval(loadRes, 10000);
  off.push(() => clearInterval(resT));
}

/** Premier écran : trois pas pour entrer dans l'entreprise avant de la conduire. */
function premiereVisite() {
  const lancer = h("button", { class: "btn btn-principal", id: "cc-lancer-30j", onclick: async (e) => {
    const b = e.currentTarget; b.disabled = true; b.textContent = "Simulation d'un mois…";
    try {
      let st = await api.newSim({ profile: "decouverte", seed: 42 });
      st = await api.advance(720); live.reset(st);
      location.hash = "#/jumeau";
    } catch (err) { toast(err.message, "critique"); b.disabled = false; b.textContent = "Lancer 30 jours"; }
  } }, "Lancer 30 jours");
  return h("div", { class: "premiere-visite", id: "cc-premiere" },
    h("p", { class: "chapo" }, "Aucune simulation n'est en cours. Avant de conduire Ostral, faites connaissance : trois pas, un quart d'heure."),
    h("ol", { class: "trois-pas" },
      h("li", {}, h("span", { class: "num" }, "1"), h("h4", {}, "Découvrir Ostral"), h("p", {}, "Ce qu'elle vend, à qui, avec quels entrepôts, fournisseurs et départements."),
        h("a", { class: "btn", href: "portal/entreprise/01-decouvrir.html" }, "Lire (5 min)")),
      h("li", {}, h("span", { class: "num" }, "2"), h("h4", {}, "Voir la carte"), h("p", {}, "Le jumeau numérique : cinq niveaux, de la géographie jusqu'au journal d'événements."),
        h("a", { class: "btn", href: "#/jumeau" }, "Ouvrir la carte")),
      h("li", {}, h("span", { class: "num" }, "3"), h("h4", {}, "Faire vivre un mois"), h("p", {}, "Profil Découverte, graine 42 : trente jours simulés en quelques secondes, puis la carte s'anime."),
        lancer)));
}

async function loadDecisions(st) {
  const key = st?.counts?.events;
  if (refs.decisions.dataset.k === String(key)) return;
  refs.decisions.dataset.k = String(key);
  try {
    const r = await api.events({ type: "manager.decision", before: 1e12, limit: 6 });
    clear(refs.decisions);
    if (!r.events.length) { refs.decisions.append(h("li", { class: "vide" }, "Aucune décision pour l'instant : le plan de charge est revu chaque lundi.")); return; }
    for (const e of r.events.reverse()) refs.decisions.append(h("li", {},
      h("small", { class: "mono", style: { color: "var(--encre-3)" } }, `${e.at} · ${e.entity_id}${e.data?.planned ? " · plan de charge" : ""}`), h("br"),
      h("span", {}, e.data?.action || "décision"), e.data?.reason ? h("small", { style: { display: "block", color: "var(--encre-2)" } }, `motif : ${e.data.reason}${e.data.delay_days !== undefined ? ` · mesuré il y a ${e.data.delay_days} j` : ""}`) : null,
      h("a", { href: `#/vie/chaine/${e.id}`, style: { fontSize: "var(--t-xs)" } }, "conséquences →")));
  } catch (err) { clear(refs.decisions).append(h("li", { class: "vide" }, err.message)); }
}

export function unmount() { off.forEach((f) => f()); off = []; }

function etatSeuil(v, att, crit) { return v === null || v === undefined ? "normal" : v >= crit ? "critique" : v >= att ? "attention" : "normal"; }

function render(st) {
  if (!root) return;
  if (!st?.session?.exists) {
    clear(refs.intro).append(premiereVisite());
    refs.sections.hidden = true;
    [refs.chiffres, refs.services, refs.whs, refs.sups, refs.incidents].forEach(clear);
    return;
  }
  refs.sections.hidden = false;
  loadDecisions(st);
  const se = st.session, c = st.clock, d = st.last_day;
  const orig = se.origin?.kind === "branch" ? `une branche créée à partir d'une autre simulation (changements : ${Object.keys(se.origin.changes || {}).join(", ")})`
    : se.origin?.kind === "load" ? `la reprise du run ${se.origin.run_id}`
    : se.origin?.kind === "replay" ? `la relance du run ${se.origin.run_id} (produit par le moteur ${se.origin.engine_from}, rejoué avec le moteur ${se.origin.engine_to} : mêmes paramètres, même graine${se.origin.branched ? " ; c'était une branche, ses paramètres finaux s'appliquent ici dès le départ" : ""})`
    : "une nouvelle simulation";
  clear(refs.intro).append(h("p", { class: "chapo" },
    `Ostral vit son ${c.day}e jour (${c.weekday} ${fmt.dateLongue(c.date).replace(/^\w+ /, "")}, ${String(c.hod).padStart(2, "0")} h). `,
    `Vous observez ${orig} — profil ${se.profile_label}, graine ${se.seed}, moteur ${se.engine_version}. `,
    `${fmt.n(st.counts.orders)} commandes et ${fmt.n(st.counts.events)} événements depuis le début.`));

  // chiffres clés (dernier jour clôturé) — chaque chiffre dit ce qu'il mesure
  clear(refs.chiffres);
  const w = st.week;
  const cle = [["otd_rate", "otd_rate", "Ponctualité", "ratio", "livrées à la date promise ÷ livrées (Σ sur 7 jours)"],
    ["fill_rate", "fill_rate", "Taux de service", "ratio", "réservées dès la 1re tentative ÷ 1res tentatives (Σ sur 7 jours)"],
    ["orders", "orders_per_day", "Commandes par jour", "", "moyenne des commandes créées sur 7 jours"],
    ["revenue", "revenue_per_day", "Chiffre d'affaires par jour", "ƒ", "moyenne des ventes expédiées sur 7 jours"],
    ["backorders", "backorders_end", "En attente de stock", "", "commandes en reliquat à la fin du dernier jour"]];
  for (const [k, wk, lbl, unit, calc] of cle) {
    const v = w ? w[wk] : null;
    const trace = k !== "backorders"; // « en attente de stock » : état du moteur, non publié par la plateforme data
    refs.chiffres.append(h(trace ? "a" : "div", { class: "chiffre-cle", href: trace ? `#/kpi/${k}` : undefined, style: { textDecoration: "none", color: "inherit" },
      title: trace ? `${calc} — cliquer pour voir d'où vient ce chiffre` : `${calc} — indicateur du moteur, sans chaîne de traçabilité` },
      h("div", { class: "cv" }, fmt.auto(v, unit)), h("div", { class: "cl" }, lbl, h("br"), h("span", { class: "cc-def" }, calc))));
  }
  if (!d) refs.chiffres.append(h("p", { class: "vide", style: { gridColumn: "1 / -1" } }, "Aucun jour encore clôturé : les indicateurs quotidiens apparaissent à minuit virtuel."));

  // services
  clear(refs.services);
  for (const a of st.apps) {
    const etat = !a.up ? "critique" : a.degraded ? "attention" : "normal";
    const mot = !a.up ? "indisponible" : a.degraded ? "ralenti" : a.simulated_state ? "disponible" : "non simulé";
    refs.services.append(h("button", { class: "service", "data-etat": etat, onclick: () => { location.hash = `#/jumeau/application/${a.id}`; },
      title: `${APPS[a.id]?.nom} — ouvrir dans le jumeau` },
      h("span", { class: "sid" }, a.id), h("span", { class: "snom" }, APPS[a.id]?.nom),
      h("span", { class: "etat", "data-etat": a.simulated_state ? etat : "inactif" }, mot),
      h("span", { class: "sact" }, `${fmt.n(a.events_24h)} msg/24 h`)));
  }

  // entrepôts
  clear(refs.whs).append(h("div", { class: "ligne entete" }, h("span", {}, "Entrepôt"), h("span", {}, "Travail en attente (seuil 16 h)"),
    h("span", { class: "v" }, "File"), h("span", { class: "v" }, "Prêts"), h("span", { class: "v" }, "Attente stock"), h("span", { class: "v" }, "Stockage")));
  for (const w of st.warehouses) {
    const bh = w.backlog_hours ?? 0;
    const e = etatSeuil(bh, 16, 32);
    const es = etatSeuil(w.storage_util, 0.92, 0.98);
    refs.whs.append(h("button", { class: "ligne", onclick: () => { location.hash = `#/jumeau/warehouse/${w.id}`; } },
      h("span", { class: "id" }, w.id),
      h("span", {}, h("div", { style: { display: "flex", justifyContent: "space-between", fontSize: "var(--t-xs)", color: "var(--encre-3)" } },
        h("span", {}, w.name), h("span", { class: "mono" }, `${fmt.n(bh, 1)} h`)),
        h("div", { class: "jauge", "data-etat": e, style: { "--v": Math.min(bh / 32, 1), "--seuil": 0.5 } })),
      h("span", { class: "v" }, fmt.n(w.pick_queue)), h("span", { class: "v" }, fmt.n(w.ready)),
      h("span", { class: "v", style: w.backorders ? { color: "var(--etat-attention)", fontWeight: 600 } : {} }, fmt.n(w.backorders)),
      h("span", { class: "v", style: es !== "normal" ? { color: "var(--etat-attention)", fontWeight: 600 } : {} }, fmt.pct(w.storage_util))));
  }

  // fournisseurs
  clear(refs.sups).append(h("div", { class: "ligne entete", style: { gridTemplateColumns: "7.5em 1fr repeat(3, 6.5em)" } },
    h("span", {}, "Fournisseur"), h("span", {}, ""), h("span", { class: "v" }, "Bons ouverts"), h("span", { class: "v" }, "Unités"), h("span", { class: "v" }, "Retardés")));
  for (const s of st.suppliers) {
    refs.sups.append(h("button", { class: "ligne", style: { gridTemplateColumns: "7.5em 1fr repeat(3, 6.5em)" }, onclick: () => { location.hash = `#/jumeau/supplier/${s.id}`; } },
      h("span", { class: "id" }, s.id), h("span", { class: "nom" }, s.name),
      h("span", { class: "v" }, fmt.n(s.open_pos)), h("span", { class: "v" }, fmt.n(s.units)),
      h("span", { class: "v", style: s.delayed ? { color: "var(--etat-attention)", fontWeight: 600 } : {} }, fmt.n(s.delayed))));
  }

  // incidents
  clear(refs.incidents);
  for (const i of st.incidents) refs.incidents.append(h("li", {}, h("span", { class: "etat", "data-etat": "critique" }, `${INCIDENTS[i.kind] || i.kind}${i.target ? " — " + i.target : ""}`),
    " ", h("small", { class: "mono" }, `${i.id} · fin dans ${i.ends_in_hours} h`)));
  for (const i of st.incidents_scheduled || []) refs.incidents.append(h("li", {}, h("span", { class: "etat", "data-etat": "inactif" }, `Prévu : ${INCIDENTS[i.kind] || i.kind}${i.target ? " — " + i.target : ""}`),
    " ", h("small", { class: "mono" }, `jour ${i.start_day}, ${i.start_hour || 0} h, ${i.hours || 24} h`)));
  if (!refs.incidents.childNodes.length) refs.incidents.append(h("li", { class: "vide" }, "Aucun incident actif ni prévu. Pour en provoquer un : « Brancher / injecter un incident ». Les incidents sont strictement simulés."));
}

async function loadRuns() {
  try {
    const { runs } = await api.runs();
    clear(refs.runs);
    if (!runs.length) { refs.runs.append(h("li", { class: "vide" }, "Aucun run. « Sauvegarder » crée un point de reprise complet.")); return; }
    for (const r of runs.slice(0, 8)) {
      refs.runs.append(h("li", {}, h("div", { style: { display: "flex", justifyContent: "space-between", gap: "8px", alignItems: "start" } },
        h("div", { style: { minWidth: 0 } }, h("strong", {}, r.label || "(sans libellé)"), h("br"),
          h("small", { class: "mono", style: { color: "var(--encre-3)", overflowWrap: "anywhere" } }, `${r.run_id}`), h("br"),
          h("small", {}, `${r.profile} · ${r.simulated_days} j · ${fmt.n(r.counts?.orders)} commandes · graine ${r.seed} · ${versionRun(r)}`)),
        h("div", { style: { display: "grid", gap: "4px" } },
          h("button", { class: "btn", disabled: !r.has_snapshot, "data-run": r.run_id, title: r.compatible === false ? "Ancienne version du moteur : relance avec les mêmes paramètres et la même graine" : undefined,
            onclick: () => reprendreRun(r) }, r.compatible === false ? "Relancer" : "Reprendre"),
          h("a", { class: "btn btn-discret", href: `#/laboratoire/comparer/${encodeURIComponent(r.run_id)}` }, "Comparer")))));
    }
  } catch (e) { clear(refs.runs).append(h("li", { class: "vide" }, e.message)); }
}

async function loadMods() {
  const m = await modules(true);
  clear(refs.mods);
  const ligne = (ok, nom, detail) => h("li", {}, h("span", { class: "etat", "data-etat": ok ? "normal" : "inactif" }, nom), " ",
    h("small", { style: { color: "var(--encre-3)" } }, detail));
  refs.mods.append(
    ligne(true, "Simulation vivante", "moteur en mémoire, 127.0.0.1"),
    ligne(m.platform?.available, "Plateforme data", m.platform?.available ? "disponible" : "module non disponible dans cette version"),
    ligne(m.lab?.available, "Laboratoire d'expériences", m.lab?.available ? "disponible" : "module non disponible dans cette version"),
    ligne(m.processes?.available, "Référentiel des processus", m.processes?.available ? "processes.yaml chargé" : "repli intégré (processes.yaml absent)"));
}

async function loadRes() {
  try {
    const r = await api.system();
    clear(refs.res);
    const row = (k, v) => [h("dt", {}, k), h("dd", {}, v)];
    refs.res.append(...row("Charge (1, 5, 15 min)", `${(r.load_avg || []).join(" · ")} / ${r.cpu_count} cœurs`),
      ...row("Mémoire du serveur", `${fmt.n(r.process_rss_mb)} Mo`), ...row("Mémoire disponible", `${fmt.n(r.mem_available_gb, 1)} / ${fmt.n(r.mem_total_gb, 1)} Go`),
      ...row("Disque libre", `${fmt.n(r.disk_free_gb)} Go`), ...row("Runs sur disque", `${fmt.n(r.runs_size_mb, 1)} Mo`));
  } catch { /* serveur arrêté */ }
}

async function arret() {
  if (!confirm("Arrêter le serveur ? La simulation non sauvegardée sera perdue.")) return;
  try { const r = await api.shutdown(); toast(r.message); } catch (e) { toast(e.message, "critique"); }
}
