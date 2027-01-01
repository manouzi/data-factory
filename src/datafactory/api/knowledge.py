"""Fiches des éléments du jumeau numérique : fonction, état, indicateurs, entrées, sorties,
dépendances, événements récents, problèmes, conséquences possibles d'une modification, documentation.

Deux natures de contenu, à ne pas confondre (et l'interface les distingue visuellement) :
* **mesuré** : état et indicateurs lus dans la simulation vivante à l'instant présent ;
* **rédigé** : fonction, dépendances et « conséquences possibles » — ce sont des *hypothèses* de
  fonctionnement, écrites à partir du modèle (engine.py), à vérifier dans le laboratoire.
  Elles ne sont jamais présentées comme des résultats.
"""
from __future__ import annotations

from .session import LiveSession, SessionError, event_dict

DEPARTMENTS = {
    "DG": {
        "function": "Fixe les objectifs (croissance, promesse, marge, stock) et arbitre entre départements.",
        "inputs": ["indicateurs quotidiens (BI)", "propositions des responsables"],
        "outputs": ["objectifs", "arbitrages", "règles (promesse de délai)"],
        "depends_on": ["BI", "DATA", "tous les départements"],
        "consequences": [
            "Allonger la promesse de délai améliore la ponctualité affichée mais peut réduire la conversion.",
            "Fixer un objectif unique (coût, stock) à un responsable déplace souvent le problème vers un autre "
            "département : voir l'expérience « indicateurs devenus cibles ».",
        ],
    },
    "COM": {
        "function": "Vend : canaux web, application, place de marché, comptoir professionnel. Porte la prise de commande.",
        "inputs": ["demande des clients", "prix et catalogue (ERP)", "stock disponible (WMS)"],
        "outputs": ["commandes (OMS)", "chiffre d'affaires"],
        "depends_on": ["OMS", "CRM", "stock disponible"],
        "consequences": [
            "Une hausse de la demande sans hausse de capacité allonge les files de préparation : "
            "le goulot se déplace vers la logistique.",
            "Une indisponibilité de l'OMS ne retarde pas les ventes : elle les perd (événements demand.lost).",
        ],
    },
    "MKT": {
        "function": "Acquiert et fidélise : campagnes, promotions, segments. Pilote le CRM.",
        "inputs": ["base clients (CRM)", "budget"],
        "outputs": ["campagnes", "pics de demande", "nouveaux clients"],
        "depends_on": ["CRM", "capacité logistique (pour tenir la promesse pendant une campagne)"],
        "consequences": [
            "Une campagne mal anticipée sature les entrepôts : retards, réclamations, attrition — "
            "l'effet peut annuler le gain de la campagne.",
        ],
    },
    "APR": {
        "function": "Décide quoi commander, quand et combien, auprès de six fournisseurs aux délais très différents.",
        "inputs": ["prévision de demande (lissage exponentiel)", "position de stock", "délais fournisseurs"],
        "outputs": ["décisions de réapprovisionnement", "bons de commande (ERP)"],
        "depends_on": ["ERP", "qualité et fraîcheur de la donnée de demande", "fournisseurs"],
        "consequences": [
            "Réduire le stock de sécurité (z) baisse le stock moyen mais augmente les ruptures, d'autant plus "
            "que le délai fournisseur est long et variable.",
            "Un retard d'information sur la demande (info_delay_days) amplifie les oscillations de commandes : "
            "effet coup de fouet.",
        ],
    },
    "LOG": {
        "function": "Reçoit, stocke, prépare et expédie depuis trois entrepôts ; gère le transporteur.",
        "inputs": ["commandes affectées (WMS)", "arrivages fournisseurs", "retours"],
        "outputs": ["colis expédiés (TMS)", "stock reçu"],
        "depends_on": ["WMS", "TMS", "effectifs (RH)", "capacité transporteur"],
        "consequences": [
            "Réduire les effectifs de préparation baisse le coût par colis tant que la file reste courte ; "
            "au-delà, la file croît vite (non-linéarité des files d'attente).",
            "Une file de préparation longue augmente le taux d'erreur, donc les réclamations (SAV).",
        ],
    },
    "SAV": {
        "function": "Traite les réclamations : retards, colis endommagés, erreurs de préparation ; gestes et retours.",
        "inputs": ["tickets (HDK)", "historique de commande"],
        "outputs": ["réponses", "remboursements (ERP)", "retours (WMS)"],
        "depends_on": ["HDK", "ERP", "CRM"],
        "consequences": [
            "Peu de conseillers : le délai de réponse s'allonge et dégrade la satisfaction, donc la fidélité.",
            "Le SAV subit les décisions des autres : il est l'endroit où les problèmes logistiques deviennent visibles.",
        ],
    },
    "RH": {
        "function": "Gère effectifs, absentéisme et intérim des entrepôts.",
        "inputs": ["absentéisme", "demandes d'intérim"],
        "outputs": ["intérimaires (après un délai)"],
        "depends_on": ["ERP"],
        "consequences": [
            "L'intérim arrive avec un délai : décidé sur une file déjà longue, il peut arriver après le pic.",
            "Les intérimaires sont moins productifs et font davantage d'erreurs dans le modèle.",
        ],
    },
    "DSI": {
        "function": "Exploite les applications transactionnelles (OMS, WMS, ERP, CRM, TMS, HDK).",
        "inputs": ["demandes des métiers", "incidents"],
        "outputs": ["disponibilité des applications"],
        "depends_on": ["infrastructure (simulée)"],
        "consequences": [
            "Chaque application est un point de passage : son arrêt ne produit pas le même effet selon "
            "qu'elle prend les commandes (perte), les prépare (file) ou les étiquette (colis bloqués).",
        ],
    },
    "DATA": {
        "function": "Construit l'entrepôt de données et les indicateurs ; garantit définitions, fraîcheur et qualité.",
        "inputs": ["extractions des systèmes sources"],
        "outputs": ["indicateurs (BI)", "catalogue", "traçabilité"],
        "depends_on": ["OMS", "WMS", "ERP", "CRM", "TMS", "HDK"],
        "consequences": [
            "Un indicateur mal défini ou en retard oriente les décisions de tous les autres départements.",
        ],
    },
}

APPLICATIONS = {
    "OMS": {"function": "Reçoit et suit les commandes, de la création à l'annulation.",
            "if_down": "Les commandes ne peuvent plus être prises : la demande est perdue (demand.lost)."},
    "WMS": {"function": "Réserve le stock, pilote réception et préparation en entrepôt.",
            "if_down": "Réception et préparation s'arrêtent : les files d'entrepôt s'allongent."},
    "ERP": {"function": "Achats, stocks comptables, avoirs ; moteur de réapprovisionnement.",
            "if_down": "Aucune décision de réapprovisionnement n'est prise pendant la panne."},
    "CRM": {"function": "Clients, segments, campagnes.",
            "if_down": "Dans ce moteur, la panne du CRM n'a pas encore d'effet modélisé (limite connue)."},
    "TMS": {"function": "Étiquettes, enlèvements et suivi transporteur.",
            "if_down": "Les colis prêts ne partent pas à l'heure de coupure (shipment.missed_pickup)."},
    "HDK": {"function": "Tickets du service client.",
            "if_down": "Les réclamations s'accumulent sans réponse."},
    "DWH": {"function": "Entrepôt de données analytique (construit par la plateforme data à partir des sources).",
            "if_down": "Pas de panne simulée par le moteur ; la fraîcheur se mesure dans la plateforme data."},
    "BI": {"function": "Tableaux de bord de pilotage.",
           "if_down": "Pas de panne simulée par le moteur."},
}

DOCS = {
    "department": [("Découvrir l'entreprise", "portal/index.html#c01")],
    "application": [("Le système d'information", "portal/index.html#c04")],
    "warehouse": [("Flux physiques et logistique", "portal/index.html#c03")],
    "supplier": [("Approvisionnement et stocks", "portal/index.html#c03")],
    "zone": [("Découvrir l'entreprise", "portal/index.html#c01")],
    "customer": [("La vie d'une commande", "#/commande")],
    "product": [("Approvisionnement et stocks", "portal/index.html#c03")],
}


def _recent(session: LiveSession, pred, n: int = 15, scan: int = 60000) -> list[dict]:
    sim = session.sim
    out = []
    ev = sim.events
    for i in range(len(ev) - 1, max(-1, len(ev) - 1 - scan), -1):
        e = ev[i]
        if pred(e):
            out.append(event_dict(sim, e))
            if len(out) >= n:
                break
    return out


def _ind(label, value, unit="", explain="", status="normal"):
    return {"label": label, "value": value, "unit": unit, "explain": explain, "status": status}


def entity(session: LiveSession, kind: str, eid: str) -> dict:
    with session.lock:
        sim = session.require()
        session._index()
        C = sim.company.raw
        last = sim.daily[-1] if sim.daily else {}
        st = session.state()
        if kind == "department":
            d = {x["id"]: x for x in C["departments"]}.get(eid)
            if not d:
                raise SessionError(404, f"Département inconnu : {eid}")
            k = DEPARTMENTS.get(eid, {})
            kpis = [_ind(x, last.get(x), explain="valeur du dernier jour clôturé (daily)") for x in d["kpis"]
                    if x in last]
            missing = [x for x in d["kpis"] if x not in last]
            act = next((x["events_24h"] for x in st["departments"] if x["id"] == eid), 0)
            problems = []
            if eid == "LOG":
                for w in st["warehouses"]:
                    if (w["backlog_hours"] or 0) > 16:
                        problems.append(f"{w['id']} : {w['backlog_hours']} h de préparation en attente (seuil : 16 h).")
            if eid == "SAV" and st["counts"]["tickets_queue"] > 30 * sim.scale:
                problems.append(f"{st['counts']['tickets_queue']} tickets en file.")
            if eid == "APR" and last.get("stockout_skus"):
                problems.append(f"{last['stockout_skus']} références en rupture avec commandes en attente (dernier jour).")
            return {"kind": kind, "id": eid, "name": d["name"], "head": d["head"], "function": k.get("function"),
                    "state": {"événements (24 h virtuelles)": act},
                    "indicators": kpis + [_ind("activité", act, "événements / 24 h")],
                    "not_measured": missing, "inputs": k.get("inputs", []), "outputs": k.get("outputs", []),
                    "dependencies": k.get("depends_on", []) + [f"application {a}" for a in d["apps"]],
                    "apps": d["apps"],
                    "recent_events": _recent(session, lambda e: e[5] == eid),
                    "problems": problems, "consequences": k.get("consequences", []),
                    "docs": [{"title": t, "href": h} for t, h in DOCS["department"]]}
        if kind == "application":
            a = {x["id"]: x for x in C["applications"]}.get(eid)
            if not a:
                raise SessionError(404, f"Application inconnue : {eid}")
            k = APPLICATIONS.get(eid, {})
            app_state = next(x for x in st["apps"] if x["id"] == eid)
            fed_by = [x["id"] for x in C["applications"] if eid in x.get("feeds", [])]
            problems = []
            if not app_state["up"]:
                problems.append("Application indisponible (incident simulé en cours).")
            if app_state["degraded"]:
                problems.append("Application ralentie (incident simulé en cours).")
            status = "critique" if not app_state["up"] else "attention" if app_state["degraded"] else "normal"
            return {"kind": kind, "id": eid, "name": a["name"], "function": k.get("function"),
                    "state": {"disponibilité": "disponible" if app_state["up"] else "indisponible",
                              "nature": a["kind"], "stockage": a["store"], "propriétaire": a["owner"],
                              "état simulé par le moteur": "oui" if app_state["simulated_state"] else "non"},
                    "status": status,
                    "indicators": [_ind("messages émis", app_state["events_24h"], "événements / 24 h",
                                        "événements du journal portant cette application")],
                    "inputs": [f"données de {x}" for x in fed_by] or ["saisies des utilisateurs"],
                    "outputs": [f"alimente {x}" for x in a.get("feeds", [])] or ["restitution"],
                    "dependencies": fed_by, "feeds": a.get("feeds", []),
                    "recent_events": _recent(session, lambda e: e[6] == eid),
                    "problems": problems, "consequences": [k.get("if_down", "")],
                    "docs": [{"title": t, "href": h} for t, h in DOCS["application"]]}
        if kind == "warehouse":
            w = sim.whs.get(eid)
            if not w:
                raise SessionError(404, f"Entrepôt inconnu : {eid}")
            s = next(x for x in st["warehouses"] if x["id"] == eid)
            problems = []
            if (s["backlog_hours"] or 0) > 16:
                problems.append(f"File de préparation : {s['backlog_hours']} h de travail en attente (seuil 16 h).")
            if (s["storage_util"] or 0) > 0.92:
                problems.append("Stockage > 92 % : congestion, la productivité de préparation baisse de 15 %.")
            if s["backorders"]:
                problems.append(f"{s['backorders']} commandes en attente de stock.")
            util = s["pick_util_last_day"]
            return {"kind": kind, "id": eid, "name": w["name"], "function": w["role"],
                    "state": {"zone": w["zone"], "assortiment": "complet" if w["assortment"] == "all" else "meilleures ventes",
                              "heure de coupure transporteur": f"{w['carrier_cutoff_hour']} h",
                              "absentéisme du jour": f"{s['absent']:.0%}", "intérimaires": s["temp"]},
                    "indicators": [
                        _ind("file de préparation", s["pick_queue"], "commandes",
                             status="attention" if (s["backlog_hours"] or 0) > 16 else "normal"),
                        _ind("travail en attente", s["backlog_hours"], "h", "lignes en file / capacité horaire"),
                        _ind("colis prêts", s["ready"], "colis", "attendent l'enlèvement transporteur"),
                        _ind("commandes en attente de stock", s["backorders"], "",
                             status="attention" if s["backorders"] else "normal"),
                        _ind("file de réception", s["receive_queue"], "lignes"),
                        _ind("occupation du stockage", s["storage_util"], "ratio",
                             status="attention" if (s["storage_util"] or 0) > 0.92 else "normal"),
                        _ind("utilisation de la préparation (veille)", util, "ratio"),
                        _ind("capacité de préparation", s["pick_capacity_h"], "lignes / h"),
                        _ind("capacité transporteur", s["carrier_capacity_d"], "colis / jour"),
                    ],
                    "inputs": ["commandes affectées par l'OMS", "arrivages fournisseurs", "retours clients"],
                    "outputs": ["colis remis au transporteur", "stock reçu"],
                    "dependencies": ["WMS", "TMS", "effectifs (RH)", "fournisseurs",
                                     f"transporteur (coupure {w['carrier_cutoff_hour']} h)"],
                    "recent_events": _recent(session, lambda e: (e[8].get("warehouse") == eid) or e[4] == eid),
                    "problems": problems,
                    "consequences": [
                        "+20 % de capacité de préparation : la file diminue si la préparation est le goulot ; "
                        "sinon le goulot se déplace vers le transporteur ou le stock (à tester).",
                        "Réduire l'effectif : économie immédiate, puis retards et réclamations si la file s'installe.",
                    ],
                    "docs": [{"title": t, "href": h} for t, h in DOCS["warehouse"]]}
        if kind == "supplier":
            sp = sim.suppliers.get(eid)
            if not sp:
                raise SessionError(404, f"Fournisseur inconnu : {eid}")
            s = next(x for x in st["suppliers"] if x["id"] == eid)
            cats = [c["name"] for c in C["categories"] if c["supplier"] == eid]
            mult = sim.params["supplier_lead_multiplier"].get(eid, 1.0)
            return {"kind": kind, "id": eid, "name": sp["name"],
                    "function": f"Fournit : {', '.join(cats)}. Origine : {sp['origin']}.",
                    "state": {"délai moyen": f"{sp['lead_days'] * mult:g} j", "variabilité (CV)": sp["lead_cv"],
                              "fiabilité": f"{sp['reliability']:.0%}", "minimum de commande": sp["moq"]},
                    "indicators": [_ind("bons de commande ouverts", s["open_pos"]),
                                   _ind("unités en commande", s["units"]),
                                   _ind("bons retardés (ouverts)", s["delayed"],
                                        status="attention" if s["delayed"] else "normal")],
                    "inputs": ["bons de commande (ERP)"], "outputs": ["arrivages en entrepôt"],
                    "dependencies": ["capacité hebdomadaire du fournisseur", "transport maritime ou terrestre"],
                    "recent_events": _recent(session, lambda e: e[8].get("supplier") == eid
                                             or (e[2] in ("po.arrived", "stock.received")
                                                 and sim.pos_.get(e[8].get("po") or e[4], {}).get("supplier") == eid)),
                    "problems": [f"{s['delayed']} bons de commande retardés."] if s["delayed"] else [],
                    "consequences": [
                        "Délai × 1,5 : davantage de stock en transit ; à stock de sécurité constant, plus de ruptures "
                        "sur les catégories de ce fournisseur (à tester).",
                    ],
                    "docs": [{"title": t, "href": h} for t, h in DOCS["supplier"]]}
        if kind == "zone":
            z = sim.zones.get(eid)
            if not z:
                raise SessionError(404, f"Zone inconnue : {eid}")
            active = sum(len(v) for (seg, zone), v in sim.active.items() if zone == eid)
            return {"kind": kind, "id": eid, "name": z["name"], "function": f"Zone de clientèle : {z['kind']}.",
                    "state": {"part de la clientèle (modèle)": f"{z['share']:.0%}",
                              "entrepôts préférés": " → ".join(C["allocation_preference"][eid])},
                    "indicators": [_ind("clients actifs", active)],
                    "inputs": ["colis livrés"], "outputs": ["commandes", "réclamations"],
                    "dependencies": [f"délai depuis {w} : {C['transit_days'][w][eid]} j" for w in C["transit_days"]],
                    "recent_events": _recent(session, lambda e: e[2] == "order.created" and e[8].get("zone") == eid, 10),
                    "problems": [], "consequences": [
                        "Si l'entrepôt préféré manque de stock, la commande part d'un entrepôt plus lointain : "
                        "délai plus long, risque de retard."],
                    "docs": [{"title": t, "href": h} for t, h in DOCS["zone"]]}
        if kind == "customer":
            c = sim.customers.get(eid)
            if not c:
                raise SessionError(404, f"Client inconnu : {eid}")
            orders = [o.id for o in list(sim.orders.values())[-50000:] if o.customer == eid][-20:]
            return {"kind": kind, "id": eid, "name": f"Client {eid}", "function": sim.segments[c.segment]["name"],
                    "state": {"segment": c.segment, "zone": c.zone, "canal": c.channel,
                              "actif": "oui" if c.active else "non", "commandes": c.n_orders},
                    "indicators": [_ind("satisfaction (modèle)", round(c.sat, 3), "0–1")],
                    "orders": orders, "inputs": [], "outputs": [], "dependencies": [],
                    "recent_events": _recent(session, lambda e: e[4] == eid or e[8].get("customer") == eid, 10),
                    "problems": [], "consequences": [],
                    "docs": [{"title": t, "href": h} for t, h in DOCS["customer"]]}
        if kind == "product":
            pr = sim.products.get(eid)
            if not pr:
                raise SessionError(404, f"Produit inconnu : {eid}")
            stock = {w: {"disponible": W["on_hand"][eid] - W["reserved"][eid], "physique": W["on_hand"][eid],
                         "en commande": W["on_order"][eid], "reliquats": W["backorder_qty"][eid]}
                     for w, W in sim.W.items() if eid in W["assort"]}
            return {"kind": kind, "id": eid, "name": pr.name, "function": f"Catégorie {pr.category}, classe {pr.abc}",
                    "state": {"prix": pr.price, "coût": pr.cost, "fournisseur": pr.supplier, "poids (kg)": pr.weight},
                    "stock": stock, "indicators": [], "inputs": [], "outputs": [], "dependencies": [pr.supplier],
                    "recent_events": _recent(session, lambda e: e[8].get("sku") == eid, 10),
                    "problems": [f"rupture à {w}" for w, s in stock.items() if s["disponible"] <= 0 and s["reliquats"]],
                    "consequences": [], "docs": [{"title": t, "href": h} for t, h in DOCS["product"]]}
    raise SessionError(404, f"Type d'élément inconnu : {kind}")
