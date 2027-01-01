// Dialogues de conduite : nouvelle simulation, sauvegarde, reprise, branchement.
import { api } from "../api.js";
import { live } from "../live.js";
import { h, fmt, toast } from "../util.js";
import { INCIDENTS } from "../lexique.js";

function dialog(title, body, actions) {
  const d = h("dialog", { "aria-label": title });
  const form = h("form", { method: "dialog" }, h("h2", {}, title), body, h("div", { class: "actions" }, actions));
  d.append(form);
  document.body.append(d);
  d.addEventListener("close", () => d.remove());
  d.showModal();
  return d;
}

export function dialogNew() {
  const prof = h("select", { name: "profile", id: "dn-profile" },
    h("option", { value: "decouverte" }, "Découverte — 15 % de l'échelle, rapide (recommandé)"),
    h("option", { value: "standard" }, "Standard — échelle 1, environ 100 000 clients"),
    h("option", { value: "avance" }, "Avancé — échelle 4, limité à 90 jours"));
  const seed = h("input", { type: "number", id: "dn-seed", value: "42", min: "0", step: "1" });
  // scénario : une promotion paramétrée donne des histoires riches (campagne, charge, ruptures, réclamations)
  const scen = h("select", { id: "dn-scenario" }, h("option", { value: "" }, "Activité ordinaire"),
    h("option", { value: "promo" }, "Promotion de printemps : J10 → J17, demande ×1,8, remise 15 %"));
  const plan = h("input", { type: "checkbox", id: "dn-plan", checked: true });
  const d = dialog("Nouvelle simulation", [
    h("p", { class: "avis" }, "La simulation en cours sera remplacée. Sauvegardez-la d'abord si vous voulez la retrouver."),
    h("label", { class: "champ" }, h("span", {}, "Profil"), prof),
    h("label", { class: "champ" }, h("span", {}, "Graine (même graine = même histoire)"), seed),
    h("label", { class: "champ" }, h("span", {}, "Scénario"), scen),
    h("label", { style: { display: "flex", gap: "8px", alignItems: "center" } }, plan, h("span", {}, "Plan de charge automatique (la logistique ajuste l'effectif chaque lundi ; ses décisions apparaissent au centre de contrôle et dans le fil)")),
  ], [
    h("button", { class: "btn", value: "annuler" }, "Annuler"),
    h("button", { class: "btn btn-principal", value: "ok", id: "dn-ok", onclick: async (e) => {
      e.preventDefault();
      try {
        const over = { profile: prof.value, seed: Number(seed.value) || 0 };
        if (!plan.checked) over.capacity_plan = { enabled: false };
        if (scen.value === "promo") over.campaigns = [{ id: "PROMO-PRINTEMPS", name: "Promotion de printemps", start_day: 10, days: 7, uplift: 1.8, discount: 0.15, cost: 1500 }];
        const st = await api.newSim(over);
        live.reset(st); d.close(); toast(`Nouvelle simulation : profil ${st.session.profile_label}, graine ${st.session.seed}.`);
      } catch (err) { toast(err.message, "critique"); }
    } }, "Créer"),
  ]);
}

export function dialogSave() {
  const lbl = h("input", { type: "text", id: "ds-label", maxlength: "80", placeholder: "ex. référence 30 jours" });
  const d = dialog("Sauvegarder un point de reprise", [
    h("p", {}, "Le run enregistre l'état complet (reprise, branchement) et la vérité du simulateur (Parquet) dans ", h("code", {}, "runs/"), "."),
    h("label", { class: "champ" }, h("span", {}, "Libellé"), lbl),
  ], [
    h("button", { class: "btn", value: "annuler" }, "Annuler"),
    h("button", { class: "btn btn-principal", id: "ds-ok", onclick: async (e) => {
      e.preventDefault();
      const b = e.currentTarget; b.disabled = true; b.textContent = "Écriture…";
      try {
        const r = await api.save(lbl.value.trim());
        d.close(); toast(`Run sauvegardé : ${r.run_id}`);
        document.dispatchEvent(new CustomEvent("df:runs"));
      } catch (err) { toast(err.message, "critique"); b.disabled = false; b.textContent = "Sauvegarder"; }
    } }, "Sauvegarder"),
  ]);
}

/**
 * Reprendre un run ; si son instantané vient d'une autre version du moteur (409), proposer de le relancer
 * avec les mêmes paramètres et la même graine jusqu'au même jour (la simulation est reproductible).
 * Retourne l'état de la session, ou null si rien n'a été fait.
 */
export async function reprendreRun(r) {
  const id = typeof r === "string" ? r : r.run_id;
  try { const st = await api.load(id); live.reset(st); toast(`Reprise de ${id} (${st.clock.now}).`); return st; }
  catch (e) {
    if (e.status !== 409) { toast(e.message, "critique"); return null; }
    if (!confirm(`${e.message}\n\nRelancer maintenant avec le moteur actuel ? (${r.simulated_days ?? "?"} jours simulés, quelques secondes)`)) return null;
    toast("Relance du run avec le moteur actuel…");
    try {
      const st = await api.post("/api/sim/replay", { run_id: id });
      live.reset(st);
      toast(`Run ${id} relancé avec le moteur ${st.session?.engine_version || ""} : même graine, mêmes paramètres, jour ${st.clock.day}.`);
      return st;
    } catch (e2) { toast(e2.message, "critique"); return null; }
  }
}

export const versionRun = (r) => (r.compatible === false ? `moteur ${r.engine_version} · ancien` : `moteur ${r.engine_version}`);

export async function dialogLoad() {
  let runs = [];
  try { runs = (await api.runs()).runs; } catch (e) { toast(e.message, "critique"); return; }
  const list = runs.length ? h("ul", { class: "liste-filet" }, runs.slice(0, 30).map((r) => h("li", {},
    h("div", { style: { display: "flex", justifyContent: "space-between", gap: "12px", alignItems: "center" } },
      h("div", {}, h("strong", {}, r.label || "(sans libellé)"), h("br"),
        h("small", { class: "mono" }, `${r.run_id} · ${r.profile} · ${r.simulated_days} j · graine ${r.seed} · ${versionRun(r)}`)),
      h("button", { class: "btn", disabled: !r.has_snapshot, title: r.compatible === false ? "Ancienne version du moteur : le run sera relancé avec les mêmes paramètres" : undefined, onclick: async (e) => {
        e.preventDefault();
        if (await reprendreRun(r)) d.close();
      } }, r.compatible === false ? "Relancer" : "Reprendre")))))
    : h("p", { class: "vide" }, "Aucun run sauvegardé pour l'instant.");
  const d = dialog("Reprendre un run sauvegardé", [list], [h("button", { class: "btn", value: "annuler" }, "Fermer")]);
}

/** Brancher : copie exacte de l'état présent, paramètres modifiés pour la suite. */
export function dialogBranch() {
  const st = live.state;
  if (!st?.session?.exists) return;
  const p = st.params;
  const whs = st.warehouses.map((w) => w.id);
  const num = (id, label, value, attrs = {}) => h("label", { class: "champ" }, h("span", {}, label),
    h("input", { type: "number", id, value, step: "0.05", ...attrs }));
  const dm = num("db-demande", "Multiplicateur de demande", p.demand_multiplier, { min: "0.2", max: "3" });
  const z = num("db-z", "Stock de sécurité (z)", Number(st.levers.z).toFixed(2), { min: "0", max: "4" });
  const prom = num("db-promesse", "Promesse de délai (± jours)", p.promise_days_delta, { step: "1", min: "-2", max: "5" });
  const pick = whs.map((w) => num(`db-pick-${w}`, `Capacité de préparation ${w} (×)`, p.pick_capacity[w] ?? 1, { min: "0.2", max: "3" }));
  const incKind = h("select", { id: "db-inc" }, h("option", { value: "" }, "— aucun —"),
    Object.entries(INCIDENTS).map(([k, v]) => h("option", { value: k }, v)));
  const incTarget = h("input", { type: "text", id: "db-inc-cible", placeholder: "cible : W-BRV, OMS, SUP-KES…" });
  const incHours = h("input", { type: "number", id: "db-inc-h", value: "24", min: "1", max: "720" });
  const incMag = h("input", { type: "number", id: "db-inc-mag", value: "0.5", step: "0.1" });
  const d = dialog("Brancher : créer un futur alternatif", [
    h("p", {}, "La branche part de l'état exact du ", h("strong", {}, st.clock.now),
      ". Seuls les paramètres modifiés changent ; la demande future reste tirée des mêmes nombres aléatoires (comparaison « toutes choses égales par ailleurs »)."),
    h("div", { class: "grille-2" }, dm, z, prom, ...pick),
    h("fieldset", { style: { border: "1px solid var(--filet)", padding: "12px" } },
      h("legend", {}, "Injecter un incident simulé (commence maintenant)"),
      h("div", { class: "grille-2" },
        h("label", { class: "champ" }, h("span", {}, "Nature"), incKind),
        h("label", { class: "champ" }, h("span", {}, "Cible"), incTarget),
        h("label", { class: "champ" }, h("span", {}, "Durée (h)"), incHours),
        h("label", { class: "champ" }, h("span", {}, "Intensité (facteur)"), incMag)),
      h("p", { class: "legende-note" }, "Intensité : facteur multiplicatif (0,5 = capacité divisée par deux ; 1,5 = demande +50 %). Sans effet pour une panne d'application.")),
  ], [
    h("button", { class: "btn", value: "annuler" }, "Annuler"),
    h("button", { class: "btn btn-principal", id: "db-ok", onclick: async (e) => {
      e.preventDefault();
      const changes = {};
      if (Number(dm.querySelector("input").value) !== p.demand_multiplier) changes.demand_multiplier = Number(dm.querySelector("input").value);
      if (Math.abs(Number(z.querySelector("input").value) - st.levers.z) > 1e-6) changes.safety_z = Number(z.querySelector("input").value);
      if (Number(prom.querySelector("input").value) !== p.promise_days_delta) changes.promise_days_delta = Number(prom.querySelector("input").value);
      const pc = { ...p.pick_capacity }; let pcChanged = false;
      whs.forEach((w, i) => { const v = Number(pick[i].querySelector("input").value); if (v !== (p.pick_capacity[w] ?? 1)) { pc[w] = v; pcChanged = true; } });
      if (pcChanged) changes.pick_capacity = pc;
      if (incKind.value) {
        const cur = (st.incidents_scheduled || []).concat(st.incidents || []).map(({ event_id, ends_in_hours, ...i }) => i);
        const id = `INC-${incKind.value}-${st.clock.hour}`;
        const inc = { id, kind: incKind.value, start_day: st.clock.day, start_hour: st.clock.hod + 1, hours: Number(incHours.value) || 24,
          magnitude: Number(incMag.value) };
        if (incTarget.value.trim()) inc.target = incTarget.value.trim().toUpperCase();
        changes.incidents = [...cur, inc];
      }
      if (!Object.keys(changes).length) { toast("Aucun paramètre modifié : la branche serait identique."); return; }
      try { const ns = await api.branch(changes); live.reset(ns); d.close(); toast(`Branche créée à ${ns.clock.now} : ${Object.keys(changes).join(", ")}.`); }
      catch (err) { toast(err.message, "critique"); }
    } }, "Brancher"),
  ]);
}

export function fmtRun(r) { return `${r.label || r.run_id} · ${r.simulated_days} j · ${fmt.n(r.counts?.orders)} cmd`; }
