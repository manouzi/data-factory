// La vie d'une commande : chronologie causale réelle, double lecture métier / système d'information.
// Chaque étape est un événement du journal du moteur ; les deux dernières (analytique, indicateurs)
// sont dérivées et présentées comme telles.
import { api } from "../api.js";
import { live } from "../live.js";
import { h, fmt, clear, debounce, toast } from "../util.js";
import { evtLabel } from "../lexique.js";
import { frise as friseCausale, ficheEtape, lienEntite } from "../components/frise.js";

export const title = "La vie d'une commande";

const FILTRES = [["recentes", "Récentes"], ["en_cours", "En cours"], ["en_retard", "En retard"], ["reclamation", "Réclamation"],
  ["attente_stock", "Attente de stock"], ["retour", "Retour"], ["livrees", "Livrées"]];

let V = null;

export async function mount(el, params) {
  V = { el, filtre: sessionStorage.getItem("df.vc.filtre") || "reclamation", q: "", id: null, data: null, sel: 0, company: null };
  const liste = h("ul", { class: "vc-resultats", id: "vc-resultats", "aria-label": "Commandes" });
  const recherche = h("input", { type: "search", id: "vc-recherche", placeholder: "CMD-0001234 ou CLI-…", "aria-label": "Rechercher une commande",
    oninput: debounce((e) => { V.q = e.target.value.trim(); loadList(); }, 250) });
  const filtres = h("div", { class: "vc-filtres", role: "group", "aria-label": "Filtres" },
    FILTRES.map(([k, l]) => h("button", { class: "btn", "data-f": k, "aria-pressed": String(k === V.filtre), onclick: () => {
      V.filtre = k; sessionStorage.setItem("df.vc.filtre", k);
      for (const b of filtres.children) b.setAttribute("aria-pressed", String(b.dataset.f === k));
      loadList();
    } }, l)));
  V.liste = liste;
  V.main = h("section", { class: "vc-main", id: "vc-main", "aria-live": "polite" });
  el.append(h("div", { class: "vc" },
    h("aside", { class: "vc-liste" }, h("p", { class: "surtitre" }, "Choisir une commande"), h("h2", {}, "La vie d'une commande"), recherche, filtres, liste,
      h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: 0 } }, "Les commandes les plus récentes d'abord. « Réclamation » montre les histoires les plus longues.")),
    V.main));
  V.onKey = (e) => {
    if (!V?.data || e.target.closest("input, textarea, select")) return;
    const n = V.data.steps.length + V.data.derived.length;
    if (e.key === "ArrowRight") { e.preventDefault(); selectStep(Math.min(n - 1, V.sel + 1)); }
    if (e.key === "ArrowLeft") { e.preventDefault(); selectStep(Math.max(0, V.sel - 1)); }
  };
  document.addEventListener("keydown", V.onKey);
  api.company().then((c) => { if (V) V.company = c; }).catch(() => {});
  await loadList();
  if (params?.[0]) await open(params[0]);
  else emptyMain();
}

export function update(params) { if (params?.[0] && params[0] !== V?.id) open(params[0]); }
export function unmount() { if (V) document.removeEventListener("keydown", V.onKey); V = null; }

function emptyMain() {
  clear(V.main).append(h("div", { class: "page", style: { padding: 0 } },
    h("p", { class: "surtitre" }, "Chronologie causale"),
    h("h2", { style: { font: "400 var(--t-3xl)/1.1 var(--f-titre)", margin: "0 0 12px" } }, "Suivre une commande de bout en bout"),
    h("p", { class: "chapo" }, "Choisissez une commande à gauche. Vous verrez chacune de ses étapes telle que le simulateur l'a vécue — prise de commande, réservation, préparation, expédition, livraison, réclamation éventuelle — avec, pour chaque étape, ce qui se passe côté métier et côté système d'information, puis son apparition dans les indicateurs."),
    live.state?.session?.exists ? null : h("p", { class: "avis", "data-etat": "attention" }, "Aucune simulation en cours : démarrez-en une depuis le bandeau.")));
}

async function loadList() {
  if (!V) return;
  clear(V.liste);
  try {
    const r = await api.orders(V.filtre, V.q, 60);
    if (!V) return;
    if (!r.orders.length) { V.liste.append(h("li", { class: "vide", style: { padding: "8px 4px" } }, "Aucune commande pour ce filtre. Avancez le temps (+1 j) ou changez de filtre.")); return; }
    for (const o of r.orders) {
      V.liste.append(h("li", {}, h("a", { href: `#/commande/${o.id}`, "aria-current": String(o.id === V.id), "data-oid": o.id },
        h("span", { class: "oid" }, o.id), h("span", { class: "mono", style: { fontSize: "var(--t-xs)" } }, fmt.money(o.value)),
        h("span", { class: "sous" }, `${o.status_label} · ${o.zone}${o.warehouse ? " → " + o.warehouse : ""} · ${o.created.slice(5)}`,
          o.flags.length ? ` · ${o.flags.map(flagLabel).join(", ")}` : ""))));
    }
  } catch (e) { V.liste.append(h("li", { class: "vide" }, e.message)); }
}

const FLAGS = { late: "retard", claim: "réclamation", damage: "avarie", error: "erreur de préparation", return: "retour", refunded: "remboursée" };
const flagLabel = (f) => FLAGS[f] || f;

async function open(id) {
  V.id = id;
  for (const a of V.liste.querySelectorAll("a")) a.setAttribute("aria-current", String(a.dataset.oid === id));
  clear(V.main).append(h("p", { class: "vide" }, `Chargement de ${id}…`));
  try { V.data = await api.order(id); }
  catch (e) { clear(V.main).append(h("div", { class: "indisponible" }, h("h2", {}, "Commande introuvable"), h("p", {}, e.message))); return; }
  if (!V) return;
  render();
}

function resume(d) {
  const o = d.order;
  const created = d.steps.find((x) => x.type === "order.created");
  const parts = [];
  const date = created ? `${fmt.dateLongue(created.at.slice(0, 10))} à ${created.at.slice(11)}` : "";
  parts.push(`Commande de ${o.lines.length} ligne${o.lines.length > 1 ? "s" : ""} (${fmt.money(o.value)}${o.discount ? `, remise ${fmt.pct(o.discount)}` : ""}) passée ${date} sur le canal « ${o.channel_name} » par un client « ${o.segment_name} » de ${o.zone_name}.`);
  const anc = d.steps.find((x) => x.role === "ancêtre");
  if (anc) parts.push(`Elle a été provoquée par l'événement « ${evtLabel(anc.type)} » (${anc.entity_id}).`);
  if (o.warehouse) parts.push(`Servie par ${o.warehouse_name}.`);
  if (d.steps.some((x) => x.type === "order.backordered")) parts.push("Elle a dû attendre un réapprovisionnement.");
  if (o.delivered_day !== null && o.delivered_day !== undefined) parts.push(o.late_days ? `Livrée avec ${o.late_days} jour${o.late_days > 1 ? "s" : ""} de retard sur la date promise (${fmt.dateCourte(o.promised_date)}).` : `Livrée à temps (promis : ${fmt.dateCourte(o.promised_date)}).`);
  else parts.push(`Statut actuel : ${o.status_label} (promise pour le ${fmt.dateCourte(o.promised_date)}).`);
  if (o.tickets.length) parts.push(`${o.tickets.length} réclamation${o.tickets.length > 1 ? "s" : ""}.`);
  return parts.join(" ");
}

function render() {
  const d = V.data, o = d.order;
  clear(V.main);
  const parts = [
    h("header", { class: "vc-entete" },
      h("div", {}, h("p", { class: "surtitre" }, `Chronologie causale · ${d.steps.length} événements du journal + 2 étapes dérivées`),
        h("h2", { id: "vc-titre" }, "La vie de ", h("span", { class: "mono" }, o.id)),
        h("p", { class: "resume" }, resume(d))),
      h("div", { style: { textAlign: "right", display: "grid", gap: "6px", justifyItems: "end" } },
        h("span", { class: "etiquette", "data-etat": o.status === "cancelled" || o.status === "rejected" ? "critique" : o.late_days || o.tickets.length ? "attention" : undefined }, o.status_label),
        h("span", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)" } }, `état au ${d.now}`),
        h("button", { class: "btn", onclick: () => open(o.id) }, "Actualiser"))),
    d.processes_source === "repli" ? h("p", { class: "avis", "data-etat": "attention", style: { marginTop: "12px" } }, "Référentiel des processus absent : explications minimales intégrées (repli). Les fiches complètes viennent de companies/ostral/processes.yaml.") : null,
    frise(d),
    h("p", { class: "legende-note", style: { fontSize: "var(--t-xs)", color: "var(--encre-3)", margin: "0 0 8px" } },
      "Lecture : en haut le métier (qui fait quoi), en bas le système d'information (quelle application, quelles données). Les arcs lie-de-vin relient une cause à son effet lorsqu'ils ne sont pas voisins. ", h("kbd", {}, "←"), " ", h("kbd", {}, "→"), " pour parcourir."),
    V.detail = h("div", { class: "etape-detail", id: "vc-detail" }),
    lignes(o)];
  V.main.append(...parts.filter(Boolean));
  selectStep(V.sel < d.steps.length + d.derived.length ? V.sel : 0);
}

function frise(d) {
  const steps = [...d.steps, ...d.derived.map((x, i) => ({ ...x, derived: true, derivedIndex: i, type: `derive.${i}` }))];
  const fini = ["delivered", "cancelled", "rejected", "returned", "refunded"].includes(d.order.status);
  V.frise = friseCausale(steps, { width: V.main.clientWidth, id: "vc-frise", label: "Étapes de la commande", roles: false,
    premierDerive: d.steps.length, enCours: fini ? null : { nowMin: (live.state?.clock?.hour ?? 0) * 60 }, onSelect: selectStep });
  return V.frise.el;
}

function selectStep(i) {
  if (!V?.data) return;
  V.sel = i;
  V.frise?.select(i);
  const d = V.data, nEv = d.steps.length;
  const st = i < nEv ? d.steps[i] : { ...d.derived[i - nEv], derived: true };
  ficheEtape(V.detail, st, { company: V.company, kpiLink: "#/kpi/otd_rate",
    onCause: (c) => { const j = d.steps.findIndex((x) => x.id === c); if (j >= 0) selectStep(j); else toast("La cause est hors de cette chronologie."); },
    liens: (x) => [x.entity !== "order" ? lienEntite(x) : null, x.type === "order.backordered" ? h("a", { class: "btn btn-discret", href: `#/vie/rupture/${x.id}` }, "La vie de cette rupture →") : null].filter(Boolean) });
}

function lignes(o) {
  return h("section", { style: { marginTop: "32px" } },
    h("h4", { class: "surtitre", style: { marginBottom: "8px" } }, "Contenu de la commande"),
    h("table", { class: "tableau" }, h("thead", {}, h("tr", {}, h("th", {}, "Article"), h("th", {}, "Référence"), h("th", {}, "Fournisseur"), h("th", { class: "num" }, "Qté"), h("th", { class: "num" }, "Prix unitaire"))),
      h("tbody", {}, o.lines.map((l) => h("tr", {}, h("td", {}, l.name), h("td", { class: "mono" }, l.sku), h("td", {}, l.supplier), h("td", { class: "num" }, l.qty), h("td", { class: "num" }, fmt.money(l.unit_price)))))),
    h("p", { style: { marginTop: "12px", fontSize: "var(--t-s)" } }, "Client : ", h("a", { href: `#/jumeau/zone/${o.zone}` }, `${o.customer} (${o.zone_name})`),
      o.warehouse ? [" · entrepôt : ", h("a", { href: `#/jumeau/warehouse/${o.warehouse}` }, o.warehouse)] : null));
}
