// Bandeau de conduite : horloge virtuelle et commandes, présent sur toutes les vues.
import { api } from "../api.js";
import { live, kick } from "../live.js";
import { h, icon, fmt, clear, toast } from "../util.js";
import { dialogNew, dialogSave, dialogLoad, dialogBranch } from "./dialogues.js";

const VITESSES = [[1, "1 h/s"], [6, "6 h/s"], [24, "1 j/s"], [72, "3 j/s"], [168, "7 j/s"]];

export function mountBandeau(root) {
  let built = false;
  let el = {};

  async function run(fn, okMsg) {
    try { const st = await fn(); if (st?.session) live._setState(st); if (okMsg) toast(okMsg); kick(); }
    catch (e) { toast(e.message, "critique"); }
  }

  // raccourcis globaux (toutes les vues) : Espace lecture/pause, H +1 h, J +1 jour
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, dialog")) return;
    // Espace = lecture/pause partout hors champs de saisie, même si un bouton a le focus (Entrée l'active) ;
    // H et J restent inactifs sur un élément focalisable pour ne pas gêner la navigation au clavier.
    if (e.code !== "Space" && e.target.closest("button, a, [tabindex]")) return;
    const st = live.state; if (!st?.session?.exists) return;
    if (e.code === "Space") { e.preventDefault(); run(() => (st.session.playing ? api.pause() : api.play(st.session.speed))); }
    else if (e.key === "h" || e.key === "H") run(() => api.advance(1));
    else if (e.key === "j" || e.key === "J") run(() => api.advance(24));
  });

  function buildEmpty() {
    clear(root); built = false;
    root.append(
      h("div", { class: "horloge" }, h("span", { class: "h-date" }, "— — —"), h("span", { class: "h-heure" }, ""),
        h("span", { class: "h-sous" }, live.connected ? "aucune simulation en cours" : (live.error || "connexion…"))),
      h("div", { class: "commandes" },
        h("button", { class: "btn btn-principal", id: "cmd-nouvelle", onclick: async () => {
          await run(async () => { const st = await api.newSim({ profile: "decouverte" }); live.reset(st); return st; }, "Simulation créée (profil Découverte, graine 42).");
        } }, icon("nouveau"), "Démarrer une simulation (Découverte)"),
        h("button", { class: "btn", onclick: dialogNew }, "Autre profil…"),
        h("button", { class: "btn", onclick: dialogLoad }, icon("reprendre"), "Reprendre un run…")));
  }

  function build() {
    clear(root); built = true;
    el.date = h("span", { class: "h-date", id: "horloge-date" });
    el.heure = h("span", { class: "h-heure", id: "horloge-heure" });
    el.sous = h("span", { class: "h-sous" });
    el.play = h("button", { class: "btn btn-principal", id: "cmd-lecture", "aria-pressed": "false", onclick: () => {
      const st = live.state; if (!st) return;
      run(() => (st.session.playing ? api.pause() : api.play(st.session.speed)));
    } });
    el.vit = h("div", { class: "groupe-btn", role: "group", "aria-label": "Vitesse (heures virtuelles par seconde)" },
      VITESSES.map(([v, l]) => h("button", { class: "btn", "data-v": v, "aria-pressed": "false", title: `${v} heure(s) virtuelle(s) par seconde réelle`,
        onclick: () => run(() => (live.state.session.playing ? api.play(v) : api.speed(v))) }, l)));
    const step = (hours, label, ico, id) => h("button", { class: "btn", id, title: `Avancer de ${label}`, onclick: async (e) => {
      const b = e.currentTarget; b.disabled = true;
      await run(() => api.advance(hours));
      b.disabled = false;
    } }, icon(ico), label);
    el.marche = h("div", { class: "marche" });
    root.append(
      h("div", { class: "horloge", "aria-live": "off" }, el.date, el.heure, el.sous),
      h("div", { class: "commandes" }, el.play, el.vit),
      h("div", { class: "sep" }),
      h("div", { class: "commandes" }, step(1, "+1 h", "heure", "cmd-1h"), step(24, "+1 j", "jour", "cmd-1j"), step(720, "+30 j", "mois", "cmd-30j")),
      h("div", { class: "sep" }),
      h("div", { class: "commandes" },
        h("button", { class: "btn", id: "cmd-sauver", title: "Sauvegarder un point de reprise", "aria-label": "Sauvegarder", onclick: dialogSave }, icon("sauver"), h("span", { class: "lbl-long" }, "Sauvegarder")),
        h("button", { class: "btn", id: "cmd-reprendre", title: "Reprendre un run sauvegardé", "aria-label": "Reprendre", onclick: dialogLoad }, icon("reprendre"), h("span", { class: "lbl-long" }, "Reprendre")),
        h("button", { class: "btn", id: "cmd-brancher", title: "Brancher : créer un futur alternatif", "aria-label": "Brancher", onclick: dialogBranch }, icon("brancher"), h("span", { class: "lbl-long" }, "Brancher")),
        h("button", { class: "btn btn-discret", onclick: dialogNew, title: "Nouvelle simulation" }, icon("nouveau"))),
      el.marche);
  }

  function render(st) {
    if (!st?.session?.exists) { if (built || !root.childNodes.length || root.dataset.vide !== String(live.connected)) { buildEmpty(); root.dataset.vide = String(live.connected); } return; }
    if (!built) build();
    const c = st.clock, se = st.session;
    el.date.textContent = `${c.weekday.slice(0, 3)}. ${fmt.dateCourte(c.date)} ${c.date.slice(0, 4)}`;
    el.heure.textContent = `${String(c.hod).padStart(2, "0")}:00`;
    el.sous.textContent = `jour ${c.day} · ${fmt.n(st.counts.events)} événements · ${se.profile_label}, graine ${se.seed}`;
    el.play.setAttribute("aria-pressed", String(se.playing));
    clear(el.play).append(icon(se.playing ? "pause" : "lecture"), se.playing ? "Pause" : "Lecture");
    for (const b of el.vit.children) b.setAttribute("aria-pressed", String(Number(b.dataset.v) === se.speed));
    const origin = se.origin?.kind === "branch" ? "branche" : se.origin?.kind === "load" ? `reprise de ${se.origin.run_id}` : se.origin?.kind === "replay" ? "relance" : "nouvelle";
    clear(el.marche).append(
      h("span", { class: "etat", "data-etat": se.playing ? "normal" : "inactif" },
        se.playing ? `lecture · ${fmt.n(se.achieved_speed, 1)} h/s` : (se.stop_reason || "en pause")),
      h("span", { class: "etiquette", title: `empreinte ${se.fingerprint}, moteur ${se.engine_version}` }, origin));
  }

  live.on("state", render);
  live.on("error", () => render(live.state));
  render(live.state);
}
