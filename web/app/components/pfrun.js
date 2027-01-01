// Choix du run analysé par la plateforme data et construction avec progression.
// La plateforme (A3) travaille sur des runs sauvegardés, jamais sur la session vivante.
import { api } from "../api.js";
import { live } from "../live.js";
import { h, fmt, clear, toast, put } from "../util.js";
import { dialogSave } from "./dialogues.js";

/** Rafraîchit l'état de la session (origine à jour après une sauvegarde ; la vue peut s'ouvrir avant le premier sondage). */
export async function ensureState() {
  { try { live._setState(await api.state()); } catch { /* serveur injoignable : géré ailleurs */ } }
}

/** Run correspondant à la session vivante (sauvegardée ou reprise), s'il existe. */
export function sessionRun() {
  const o = live.state?.session?.origin || {};
  return o.saved_as || (o.kind === "load" ? o.run_id : null) || null;
}

/** Choisit le run : paramètre explicite, choix mémorisé, run de la session, premier run construit, plus récent. */
export function pickRun(runs, wanted) {
  const ids = new Set(runs.map((r) => r.run_id));
  for (const c of [wanted, sessionStorage.getItem("df.pf.run"), sessionRun()]) if (c && ids.has(c)) return c;
  return (runs.find((r) => r.has_platform) || runs[0])?.run_id || null;
}

export function rememberRun(id) { sessionStorage.setItem("df.pf.run", id); }

/** Sélecteur de run. onChange(runId). */
export function runSelect(runs, current, onChange) {
  const sel = h("select", { id: "pf-run", "aria-label": "Run analysé" }, runs.map((r) => h("option", { value: r.run_id, selected: r.run_id === current },
    `${r.label || "(sans libellé)"} — ${r.simulated_days} j, graine ${r.seed}${r.has_platform ? " · plateforme construite" : " · non construite"}${r.run_id === sessionRun() ? " · session en cours" : ""}`)));
  sel.addEventListener("change", () => { rememberRun(sel.value); onChange(sel.value); });
  return h("label", { class: "champ", style: { maxWidth: "720px" } }, h("span", {}, "Run analysé"), sel);
}

/** Aucun run : proposer de sauvegarder la session. */
export function noRunPanel() {
  return h("div", { class: "indisponible", role: "status" },
    h("span", { class: "surtitre" }, "Aucun run sauvegardé"),
    h("h2", {}, "La plateforme travaille sur un run sauvegardé"),
    h("p", {}, "Elle fabrique les systèmes sources (OMS, WMS, ERP…) à partir de la vérité d'un run, puis les ingère et les transforme. Sauvegardez d'abord la simulation en cours."),
    live.state?.session?.exists ? h("p", {}, h("button", { class: "btn btn-principal", onclick: dialogSave }, "Sauvegarder la session…")) : h("p", { class: "vide" }, "Démarrez une simulation depuis le bandeau."));
}

/** Panneau « plateforme non construite » avec bouton de construction et progression réelle (journal des tâches). */
export function buildPanel(run, onDone) {
  const out = h("div", { class: "indisponible", role: "status", id: "pf-construire" });
  const bar = h("span", { style: { width: "0%" } });
  const info = h("p", { class: "legende-note", "aria-live": "polite", style: { fontSize: "var(--t-s)" } });
  const btn = h("button", { class: "btn btn-principal", id: "pf-build", onclick: () => go() }, "Construire la plateforme");
  put(out, h("span", { class: "surtitre" }, "Plateforme non construite pour ce run"),
    h("h2", {}, "Construire la plateforme data"),
    h("p", {}, `Run ${run.label ? `« ${run.label} » ` : ""}(${run.run_id}, ${run.simulated_days} jours). La construction fabrique les 8 systèmes sources, les ingère par lots, puis calcule les couches brute, standardisée, métier et analytique, les contrôles qualité, la réconciliation et le catalogue. Sur cette machine, comptez de l'ordre d'une minute pour 30 jours en découverte.`),
    h("p", {}, btn), h("div", { class: "progression", hidden: true }, bar), info);
  async function go() {
    btn.disabled = true; btn.textContent = "Construction en cours…";
    out.querySelector(".progression").hidden = false;
    const t0 = performance.now();
    let stop = false;
    const tick = async () => {
      while (!stop) {
        try {
          const p = await api.get(`/api/runs/${encodeURIComponent(run.run_id)}/platform-progress`);
          const s = Math.round((performance.now() - t0) / 1000);
          if (p.expected) bar.style.width = `${Math.min(100, (100 * p.running_tasks_done) / p.expected)}%`;
          else bar.style.width = `${Math.min(95, p.running_tasks_done * 1.4)}%`;
          info.textContent = `${p.running_tasks_done} tâche${p.running_tasks_done > 1 ? "s" : ""} terminée${p.running_tasks_done > 1 ? "s" : ""}`
            + (p.expected ? ` sur ${p.expected} (${p.expected_source})` : "")
            + (p.last_task ? ` · dernière : ${p.last_task.task_id} (${p.last_task.layer})` : "") + ` · ${s} s`;
        } catch { /* le journal n'existe pas encore */ }
        await new Promise((r) => setTimeout(r, 700));
      }
    };
    tick();
    try {
      const b = await api.post("/api/platform/build", { run_id: run.run_id });
      stop = true; bar.style.width = "100%";
      const q = b.quality || {};
      info.textContent = `Construction ${b.status} en ${fmt.n(b.seconds, 1)} s · qualité : ${q.réussi ?? "?"} contrôles réussis sur ${q.total ?? "?"}${q.échec ? `, ${q.échec} en échec` : ""}.`;
      toast(`Plateforme construite (${fmt.n(b.seconds, 0)} s).`);
      document.dispatchEvent(new CustomEvent("df:runs"));
      setTimeout(() => onDone?.(b), 400);
    } catch (e) {
      stop = true; btn.disabled = false; btn.textContent = "Réessayer la construction";
      info.textContent = `Échec : ${e.message}`; toast(e.message, "critique");
    }
  }
  return out;
}

/** Lien vers la vie d'une commande d'un run : direct si la session vivante est ce run, sinon reprise du run d'abord. */
export function orderLink(run, orderId, label) {
  const same = sessionRun() === run;
  if (same) return h("a", { href: `#/commande/${orderId}`, class: "mono" }, label || orderId);
  return h("button", { class: "btn btn-discret mono", title: "La session vivante n'est pas ce run : il sera repris (la session non sauvegardée sera remplacée).",
    onclick: async () => {
      if (live.state?.session?.exists && !confirm(`Reprendre le run ${run} pour ouvrir ${orderId} ? La session en cours non sauvegardée sera remplacée.`)) return;
      const { reprendreRun } = await import("./dialogues.js");
      if (await reprendreRun(run)) location.hash = `#/commande/${orderId}`;
    } }, (label || orderId) + " ↺");
}

export function tableOf(rows, cols, opts = {}) {
  if (!rows?.length) return h("p", { class: "vide" }, opts.vide || "Aucune ligne.");
  cols = cols || Object.keys(rows[0]);
  return h("div", { class: "tableau-defile" }, h("table", { class: `tableau ${opts.compact ? "compact" : ""}` },
    h("thead", {}, h("tr", {}, cols.map((c) => h("th", { class: typeof rows[0][c] === "number" ? "num" : "" }, opts.labels?.[c] || c)))),
    h("tbody", {}, rows.slice(0, opts.max || 200).map((r) => h("tr", { onclick: opts.onRow ? () => opts.onRow(r) : undefined, style: opts.onRow ? { cursor: "pointer" } : undefined },
      cols.map((c) => { const v = r[c]; const cell = opts.render?.[c] ? opts.render[c](v, r) : typeof v === "number" ? fmt.n(v, Number.isInteger(v) ? 0 : 3) : v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v);
        return h("td", { class: typeof v === "number" ? "num" : "", "data-etat": opts.etat?.(c, v, r) }, cell); }))))));
}
