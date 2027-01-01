// Panneau d'inspection d'un élément du jumeau. Distingue visuellement ce qui est MESURÉ (lu dans la
// simulation) de ce qui est RÉDIGÉ (hypothèses de fonctionnement, à vérifier dans le laboratoire).
import { h, fmt, clear, icon } from "../util.js";
import { evtLabel, INCIDENTS } from "../lexique.js";

const KINDS = { warehouse: "Entrepôt", supplier: "Fournisseur", zone: "Zone de clientèle", department: "Département",
  application: "Application", customer: "Client", product: "Produit", process: "Processus", event: "Événement", interaction: "Dépendance entre départements" };

export function renderInspecteur(panel, data, { onClose, onEvent, onSelect } = {}) {
  clear(panel);
  panel.hidden = false;
  const head = h("header", {},
    h("div", { class: "surtitre" }, h("span", {}, `${KINDS[data.kind] || data.kind} · ${data.id}`),
      h("button", { class: "btn btn-discret", "aria-label": "Fermer le panneau", onclick: onClose, id: "insp-fermer" }, icon("fermer"))),
    h("h2", { id: "insp-titre" }, data.name || data.id),
    data.function ? h("p", {}, data.function, " ", h("span", { class: "nature nature-hypothese", title: "Texte rédigé à partir du modèle" }, "rédigé")) : null);
  panel.append(head);
  const sec = (titre, nature, ...content) => h("section", {}, h("h3", {}, titre, nature ? h("span", { class: `nature nature-${nature}` }, nature === "mesure" ? "mesuré" : nature === "hypothese" ? "hypothèse" : "dérivé") : null), ...content);

  if (data.problems?.length) panel.append(sec("Problèmes détectés", "mesure", h("ul", {}, data.problems.map((p) => h("li", {}, h("span", { class: "etat", "data-etat": "attention" }, p))))));
  if (data.state && Object.keys(data.state).length) {
    panel.append(sec("État", "mesure", h("dl", { class: "kv" }, Object.entries(data.state).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, fmt.auto(v))]))));
  }
  if (data.indicators?.length) {
    panel.append(sec("Indicateurs", "mesure", data.indicators.map((i) => h("div", { class: "indic", "data-etat": i.status, title: i.explain || "" },
      h("span", { class: "il" }, i.label), h("span", { class: "iv" }, fmt.auto(i.value, i.unit), i.unit && i.unit !== "ratio" && i.unit !== "ƒ" ? ` ${i.unit}` : "")))));
    if (data.not_measured?.length) panel.append(h("p", { class: "legende-note", style: { padding: "0 16px", fontSize: "var(--t-xs)", color: "var(--encre-3)" } },
      `Indicateurs du département non calculés par le moteur : ${data.not_measured.join(", ")} (plateforme data).`));
  }
  if (data.stock) {
    panel.append(sec("Stock par entrepôt", "mesure", h("table", { class: "tableau" },
      h("thead", {}, h("tr", {}, h("th", {}, ""), ...Object.keys(Object.values(data.stock)[0] || {}).map((k) => h("th", { class: "num" }, k)))),
      h("tbody", {}, Object.entries(data.stock).map(([w, v]) => h("tr", {}, h("td", {}, w), ...Object.values(v).map((x) => h("td", { class: "num" }, fmt.n(x)))))))));
  }
  if (data.inputs?.length || data.outputs?.length) {
    panel.append(sec("Entrées → sorties", "hypothese", h("div", { class: "grille-2", style: { gap: "12px" } },
      h("ul", {}, (data.inputs || []).map((x) => h("li", {}, x))), h("ul", {}, (data.outputs || []).map((x) => h("li", {}, x))))));
  }
  if (data.dependencies?.length) panel.append(sec("Dépend de", "hypothese", h("ul", {}, data.dependencies.map((x) => h("li", {}, x)))));
  if (data.consequences?.filter(Boolean).length) {
    panel.append(sec("Conséquences possibles d'une modification", "hypothese",
      h("ul", {}, data.consequences.filter(Boolean).map((x) => h("li", {}, x))),
      h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: "6px 0 0" } }, "Hypothèses à vérifier : « Brancher » crée un futur alternatif où vous pouvez les tester.")));
  }
  if (data.orders?.length) {
    panel.append(sec("Commandes", "mesure", h("ul", {}, data.orders.map((o) => h("li", {}, h("a", { href: `#/commande/${o}` }, o))))));
  }
  if (data.recent_events?.length) {
    panel.append(sec(`Événements récents (${data.recent_events.length})`, "mesure", evtList(data.recent_events, onEvent)));
  }
  if (data.docs?.length) panel.append(sec("Documentation", null, h("ul", {}, data.docs.map((d) => h("li", {}, h("a", { href: d.href }, d.title))))));
  if (data.extra) panel.append(data.extra);
}

export function evtList(events, onEvent) {
  return h("ul", { class: "evts" }, events.map((e) => h("li", {},
    h("time", {}, e.at.slice(5)), h("button", { onclick: () => onEvent && onEvent(e.id), title: `événement n° ${e.id}` },
      h("span", { class: "et" }, evtLabel(e.type)), " ", h("span", { style: { color: "var(--encre-3)" } }, e.entity_id)))));
}

/** Fiche d'un événement : ses champs, sa cause, ses effets directs. */
export function eventCard(r, onEvent) {
  const e = r.event;
  const rows = [["type", e.type], ["horodatage virtuel", e.at], ["entité", `${e.entity} ${e.entity_id}`], ["département", e.dept], ["application", e.app],
    ["identifiant", e.id], ["cause", e.cause ?? "aucune (événement racine)"]];
  const extra = h("div", {},
    h("section", {}, h("h3", {}, "Données de l'événement", h("span", { class: "nature nature-mesure" }, "mesuré")),
      h("pre", { style: { font: "var(--t-xs)/1.5 var(--f-mono)", background: "var(--papier-fonce)", padding: "8px", margin: 0, overflow: "auto", maxHeight: "160px" } }, JSON.stringify(e.data, null, 1))),
    h("section", {}, h("h3", {}, "Cause"), r.cause ? evtList([r.cause], onEvent) : h("p", { class: "vide" }, "Aucune : événement racine (décision, tirage de la demande ou début d'incident).")),
    h("section", {}, h("h3", {}, `Effets directs (${r.effects.length})`), r.effects.length ? evtList(r.effects, onEvent) : h("p", { class: "vide" }, "Aucun effet enregistré à ce jour.")),
    e.entity === "order" ? h("section", {}, h("a", { class: "btn", href: `#/commande/${e.entity_id}` }, "Suivre la vie de cette commande →")) : null);
  return { kind: "event", id: e.id, name: evtLabel(e.type), function: null,
    state: Object.fromEntries(rows), extra };
}

export function incidentLabel(i) { return `${INCIDENTS[i.kind] || i.kind}${i.target ? " · " + i.target : ""}`; }
