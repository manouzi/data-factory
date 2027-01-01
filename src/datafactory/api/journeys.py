"""« La vie de… » : chronologies causales d'un produit, d'un fournisseur, d'une rupture, d'une réclamation,
d'une campagne et d'un indicateur, plus la chaîne causale complète d'un événement.

Principe : tout vient du journal du moteur (événements et leur champ `cause`) et de l'état réel de la
simulation (`sim.pos_`, `sim.W`, `sim.movements`, `sim.daily`). Rien n'est inventé ; quand une relation
n'est pas causale dans le moteur (par exemple une attrition sans cause enregistrée), la réponse le dit.

Forme commune d'une « vie » (contrat de l'interface, web/app/views/vie.js) :
    {kind, id, title, subtitle, status{label, etat}, summary[], facts[{label, value, unit}],
     steps[événements enrichis + role], series[{id, label, unit, points[[jour, valeur]]}],
     tables[{id, title, columns[{key, label}], rows[], note}], links[{label, href}],
     pedagogy{question, lecture[], lecons[], systemique, source}, limits[], now}
"""
from __future__ import annotations

from collections import defaultdict

from .processes import load_processes
from .session import LiveSession, SessionError, event_dict

KINDS = ("produit", "fournisseur", "rupture", "reclamation", "campagne", "indicateur")
MAX_STEPS = 48
SCAN_EVENTS = 400_000      # bornes de la recherche des descendants (une seule passe vers l'avant)
SCAN_DAYS = 60

# Textes de repli ; A1 peut les remplacer par une section `journeys:` de processes.yaml (même clés).
FALLBACK_JOURNEYS = {
    "produit": {
        "question": "Pourquoi ce produit manque-t-il parfois alors que l'entreprise en commande régulièrement ?",
        "lecture": ["Le stock monte par à-coups (réceptions) et descend en continu (expéditions).",
                    "Chaque bon de commande répond à une décision de réapprovisionnement prise plusieurs jours avant.",
                    "Une rupture apparaît quand la demande pendant le délai fournisseur dépasse le stock de sécurité."],
        "lecons": ["Le stock est un tampon entre deux rythmes : celui des clients et celui du fournisseur.",
                   "On décide toujours sur une prévision, avec un délai : l'erreur se paie plus tard."],
        "systemique": "Boucle de régulation avec retard : position de stock → décision → bon → délai → réception.",
    },
    "fournisseur": {
        "question": "Que coûte réellement un fournisseur qui livre en retard ?",
        "lecture": ["Comparez le délai confirmé au délai réel de chaque bon.",
                    "Suivez un bon en retard : ses réceptions débloquent-elles des commandes en attente ?",
                    "Le coût d'un retard apparaît en aval : attente des clients, tickets, attrition."],
        "lecons": ["La fiabilité d'un fournisseur se mesure en variabilité autant qu'en moyenne.",
                   "Un retard amont se propage jusqu'au service client, qui n'en connaît pas la cause."],
        "systemique": "Propagation : APR (bon) → LOG (réception) → COM (commandes) → SAV (tickets) → MKT (attrition).",
    },
    "rupture": {
        "question": "Combien de temps dure une rupture, et qui la voit ?",
        "lecture": ["L'épuisement est constaté par le WMS quand une commande ne trouve pas son stock.",
                    "Le déblocage dépend d'un bon souvent décidé avant la rupture.",
                    "Les commandes débloquées repartent toutes en même temps : pic de préparation."],
        "lecons": ["Une rupture est la conséquence visible d'une décision prise des jours plus tôt.",
                   "Le déblocage crée une vague : la rupture d'hier devient la surcharge de demain."],
        "systemique": "Retard d'information et effet de vague : stock nul → reliquats → réception → pic de charge.",
    },
    "reclamation": {
        "question": "Comment une livraison en retard devient-elle un client perdu ?",
        "lecture": ["Partez de la cause du ticket : l'étape de la commande qui a déçu.",
                    "Mesurez le temps de réponse : il dépend de la file du service client ce jour-là.",
                    "L'attrition n'est causale que si le moteur l'a enregistrée comme conséquence."],
        "lecons": ["Le service client traite des symptômes dont la cause est ailleurs.",
                   "La satisfaction a une mémoire : une mauvaise expérience pèse plus qu'une bonne."],
        "systemique": "Boucle de renforcement : retards → tickets → file saturée → réponses lentes → attrition.",
    },
    "campagne": {
        "question": "Une campagne réussie pour le marketing l'est-elle pour l'entreprise ?",
        "lecture": ["Comptez les commandes attribuées à la campagne, puis regardez la charge des entrepôts.",
                    "Comparez la ponctualité pendant la campagne à celle de la semaine d'avant.",
                    "Regardez après la fin : le creux post-promotionnel rend une partie des ventes."],
        "lecons": ["Un indicateur local (ventes) peut s'améliorer pendant que l'indicateur global (marge) se dégrade.",
                   "La capacité logistique est une contrainte que la demande ne voit pas."],
        "systemique": "Effet de second ordre : demande + → charge + → retards + → tickets + → attrition +.",
    },
    "indicateur": {
        "question": "D'où vient ce chiffre, et que fait-on quand il bouge ?",
        "lecture": ["La série vient des indicateurs quotidiens du moteur (référence de réconciliation).",
                    "La traçabilité détaillée (couches, SQL, enregistrements) est dans « D'où vient un chiffre ».",
                    "Les décisions du pilotage montrent qui réagit à ce chiffre et avec quel retard."],
        "lecons": ["Un indicateur est une définition, pas une vérité : changer la définition change le chiffre.",
                   "Piloter sur un indicateur retardé, c'est corriger un problème déjà passé."],
        "systemique": "Boucle de pilotage : mesure → délai → décision → effet → nouvelle mesure.",
    },
}

ETATS = {"order.backordered": "attention", "delivery.failed": "attention", "ticket.opened": "attention",
         "po.delayed": "attention", "demand.lost": "critique", "order.cancelled": "critique",
         "customer.churned": "critique", "incident.started": "critique", "order.rejected": "critique"}


# ----------------------------------------------------------------------------- outils communs
# noms des parcours dans processes.yaml (section journeys, rédigée par A1)
A1_KEYS = {"produit": "product", "fournisseur": "supplier", "rupture": "stockout", "reclamation": "claim",
           "campagne": "campaign", "indicateur": "kpi"}
PEDAGOGY_FIELDS = ("title", "example", "pick", "tables", "stages", "departments", "apps", "questions", "pitfalls",
                   "lesson", "elsewhere")



def _fr1(x: float) -> str:
    """Nombre à une décimale, virgule française (texte des résumés)."""
    return f"{x:.1f}".replace(".", ",")

def _pedagogy(procs: dict, kind: str) -> dict:
    base = dict(FALLBACK_JOURNEYS.get(kind, {}))
    j = (procs.get("journeys") or {}).get(A1_KEYS.get(kind, kind)) or (procs.get("journeys") or {}).get(kind)
    if j:
        base.update({k: j[k] for k in PEDAGOGY_FIELDS if k in j})
        base["source"] = "processes.yaml"
    else:
        base["source"] = "repli"
    return base


def _assign_stages(out: dict) -> None:
    """Rattache chaque événement à l'étape du parcours (première étape dont event_types contient son type)
    et compte les événements par étape ; une étape sans type d'événement reste affichée avec sa question."""
    stages = out["pedagogy"].get("stages") or []
    count = defaultdict(int)
    for st in out["steps"]:
        sg = next((x for x in stages if st["type"] in (x.get("event_types") or [])), None)
        if sg:
            st["stage"] = sg["id"]
            st["stage_name"] = sg["name"]
            count[sg["id"]] += 1
    out["stages"] = [{**x, "events_in_view": count.get(x["id"], 0)} for x in stages]


def _enrich(sim, e, et, role=None) -> dict:
    d = event_dict(sim, e)
    info = et.get(e[2], {})
    d["step"] = info.get("step") or e[2]
    for k in ("process", "business", "it", "data_produced", "depends_on", "risks", "consequences", "lesson"):
        if info.get(k):
            d[k] = info[k]
    if role:
        d["role"] = role
    if e[2] in ETATS:
        d["etat"] = ETATS[e[2]]
    if e[2] == "order.delivered" and (e[8] or {}).get("late_days"):
        d["etat"] = "attention"
    if e[2] == "po.arrived" and (e[8] or {}).get("late"):
        d["etat"] = "attention"
    return d


def _ancestors(session: LiveSession, eid: int, limit: int = 40) -> list[tuple]:
    out, e = [], session.event(eid)
    cause = e[7] if e else None
    while cause and len(out) < limit:
        c = session.event(cause)
        if c is None:
            break
        out.append(c)
        cause = c[7]
    return out


def _descendants(session: LiveSession, eid: int, max_depth: int = 6, max_nodes: int = 400):
    """Une seule passe vers l'avant : un événement est descendant si sa cause est déjà atteinte.
    Correct parce qu'un effet est toujours émis après sa cause (eid croissant)."""
    ev = session.sim.events
    root = session.event(eid)
    if root is None:
        return [], False
    depth = {eid: 0}
    out, truncated = [], False
    t_end = root[1] + SCAN_DAYS * 1440
    for i in range(eid, min(len(ev), eid + SCAN_EVENTS)):
        e = ev[i]
        if e[1] > t_end and e[0] > eid + 2000:
            break
        c = e[7]
        if c in depth and depth[c] < max_depth:
            depth[e[0]] = depth[c] + 1
            out.append((e, depth[c] + 1))
            if len(out) >= max_nodes:
                truncated = True
                break
    else:
        truncated = len(ev) > eid + SCAN_EVENTS
    return out, truncated


def chain(session: LiveSession, eid: int, max_depth: int = 6, max_nodes: int = 400) -> dict:
    """Ascendants (jusqu'à la racine) et descendants causaux d'un événement."""
    max_depth = max(1, min(int(max_depth), 12))
    max_nodes = max(10, min(int(max_nodes), 1000))
    with session.lock:
        sim = session.require()
        session._index()
        e = session.event(eid)
        if e is None:
            raise SessionError(404, f"Événement introuvable : {eid}")
        et = load_processes(sim.company.id)["event_types"]
        anc = _ancestors(session, eid)
        desc, truncated = _descendants(session, eid, max_depth, max_nodes)
        nodes = [{**_enrich(sim, x, et, "ascendant"), "depth": -(i + 1)} for i, x in enumerate(anc)]
        nodes.append({**_enrich(sim, e, et, "origine"), "depth": 0})
        nodes += [{**_enrich(sim, x, et, "descendant"), "depth": d} for x, d in desc]
        nodes.sort(key=lambda n: (n["ts"], n["id"]))
        by_depth = defaultdict(int)
        by_dept = defaultdict(int)
        for x, d in desc:
            by_depth[d] += 1
            by_dept[x[5]] += 1
        return {"event": eid, "nodes": nodes, "ancestors": len(anc), "descendants": len(desc),
                "by_depth": dict(sorted(by_depth.items())), "by_dept": dict(by_dept),
                "truncated": truncated, "max_depth": max_depth,
                "limits": [f"Descendants cherchés sur {SCAN_DAYS} jours virtuels et {SCAN_EVENTS:,} événements au plus, "
                           f"profondeur ≤ {max_depth}, {max_nodes} nœuds au plus.".replace(",", " "),
                           "Seuls les liens enregistrés par le moteur (champ cause) sont suivis : une influence diffuse "
                           "(satisfaction, file d'attente partagée) n'apparaît pas comme un lien."],
                "now": sim.now_label()}


def _day(ts):
    return ts // 1440


def _daily_series(sim, key, label, unit="", start=0, end=None):
    rows = sim.daily[start:end]
    return {"id": key, "label": label, "unit": unit,
            "points": [[r["day"], r.get(key)] for r in rows if r.get(key) is not None]}


def _po_row(sim, po):
    sent_d = _day(po["ts"])
    conf_d = po.get("confirmed_h", po["expected_h"]) // 24
    arr_d = _day(po["arrived_ts"]) if po.get("arrived_ts") is not None else None
    late = (arr_d - conf_d) if arr_d is not None else None
    return {"jour_envoi": sent_d, "bon": po["id"], "fournisseur": po["supplier"], "entrepot": po["warehouse"], "unites": po["units"],
            "envoye": sim.date_of(sent_d).isoformat(), "confirme": sim.date_of(conf_d).isoformat(),
            "arrive": sim.date_of(arr_d).isoformat() if arr_d is not None else None,
            "delai_confirme_j": conf_d - sent_d, "delai_reel_j": (arr_d - sent_d) if arr_d is not None else None,
            "retard_j": max(0, late) if late is not None else None,
            "cause_retard": po.get("delay_reason"), "statut": po.get("status"), "ev": po.get("ev")}


def _base(sim, procs, kind, oid, title, subtitle=""):
    return {"kind": kind, "id": oid, "title": title, "subtitle": subtitle, "status": None, "summary": [],
            "facts": [], "steps": [], "series": [], "tables": [], "links": [], "limits": [],
            "pedagogy": _pedagogy(procs, kind), "processes_source": procs["source"], "now": sim.now_label()}


def _cap_steps(steps, keep_first=6):
    """Borne la frise : garde les premières étapes et les plus récentes, en disant combien sont masquées."""
    steps.sort(key=lambda d: (d["ts"], d["id"]))
    if len(steps) <= MAX_STEPS:
        return steps, 0
    hidden = len(steps) - MAX_STEPS
    return steps[:keep_first] + steps[-(MAX_STEPS - keep_first):], hidden


# ----------------------------------------------------------------------------- les vies
def journey(session: LiveSession, kind: str, oid: str) -> dict:
    if kind not in KINDS:
        raise SessionError(404, f"Type inconnu : {kind} (valeurs : {', '.join(KINDS)})")
    with session.lock:
        sim = session.require()
        session._index()
        procs = load_processes(sim.company.id)
        out = globals()[f"_j_{kind}"](session, sim, procs, oid)
        _assign_stages(out)
        for se in out["series"]:     # dates réelles pour l'axe (jour virtuel → AAAA-MM-JJ)
            se["points"] = [[d, v, sim.date_of(d).isoformat()] for d, v in se["points"]]
        return out


def _j_produit(session, sim, procs, sku):
    pr = sim.products.get(sku)
    if pr is None:
        raise SessionError(404, f"Produit introuvable : {sku}")
    et = procs["event_types"]
    sup = sim.suppliers[pr.supplier]
    out = _base(sim, procs, "produit", sku, pr.name, f"{sku} · catégorie {pr.category} · classe {pr.abc}")
    # état par entrepôt
    wh_rows = []
    for wid, W in sim.W.items():
        if sku not in W["on_hand"]:
            continue
        wh_rows.append({"entrepot": wid, "en_stock": W["on_hand"][sku], "reserve": W["reserved"][sku],
                        "disponible": W["on_hand"][sku] - W["reserved"][sku], "en_commande": W["on_order"][sku],
                        "en_attente_clients": W["backorder_qty"].get(sku, 0)})
    # flux de stock journaliers (mouvements réels)
    n_days = max(1, _day(sim.hour * 60) + 1)
    level = [0] * n_days
    inflow = [0] * n_days
    outflow = [0] * n_days
    for ts, wid, s, q, reason, ref in sim.movements:
        if s != sku:
            continue
        d = min(n_days - 1, _day(ts))
        level[d] += q
        if q > 0 and reason != "stock_initial" and reason != "stock_initial_plafonne":
            inflow[d] += q
        elif q < 0:
            outflow[d] -= q
    acc, pts = 0, []
    for d in range(n_days):
        acc += level[d]
        pts.append([d, acc])
    out["series"] = [{"id": "stock", "label": "Stock physique (tous entrepôts)", "unit": "u", "points": pts},
                     {"id": "sorties", "label": "Unités expédiées", "unit": "u", "points": [[d, v] for d, v in enumerate(outflow)]},
                     {"id": "entrees", "label": "Unités reçues", "unit": "u", "points": [[d, v] for d, v in enumerate(inflow)]}]
    # bons de commande contenant l'article
    pos = []
    for po in sim.pos_.values():
        q = next((ln["qty"] for ln in po["lines"] if ln["sku"] == sku), None)
        if q is None:
            continue
        r = _po_row(sim, po)
        r["qte_article"] = q
        pos.append(r)
    # ruptures : attentes de stock et demandes perdues qui citent l'article
    rupt = []
    for eid in session.by_type.get("order.backordered", []):
        e = session.event(eid)
        if e and sku in (e[8].get("missing") or []):
            rupt.append(e)
    lost = []
    for eid in session.by_type.get("demand.lost", []):
        e = session.event(eid)
        if e and sku in (e[8].get("skus") or []):
            lost.append(e)
    # frise : un seul entrepôt (celui de la dernière rupture, sinon le plus actif), sinon illisible
    focus_w = next((e[8].get("warehouse") for e in sorted(rupt + lost, key=lambda x: -x[1]) if e[8].get("warehouse")), None)
    if focus_w is None and wh_rows:
        focus_w = max(wh_rows, key=lambda r: len(session.by_entity.get(f"{r['entrepot']}/{sku}", [])))["entrepot"]
    steps = []
    for eid in session.by_entity.get(f"{focus_w}/{sku}", []):
        steps.append(_enrich(sim, session.event(eid), et, "réception"))
    for r in pos:
        if r["ev"] and r["entrepot"] == focus_w and r["delai_confirme_j"] is not None and r["ev"] > 1 and not sim.pos_[r["bon"]].get("initial"):
            e = session.event(r["ev"])
            if e:
                steps.append(_enrich(sim, e, et, "bon"))
    steps += [_enrich(sim, e, et, "rupture") for e in rupt + lost if e[8].get("warehouse") in (focus_w, None)]
    steps, hidden = _cap_steps(steps, keep_first=0)
    out["focus"] = focus_w
    out["steps"] = steps
    shipped = sum(outflow)
    out["facts"] = [
        {"label": "Prix de vente", "value": pr.price, "unit": "ƒ"}, {"label": "Coût d'achat", "value": pr.cost, "unit": "ƒ"},
        {"label": "Fournisseur", "value": f"{sup['name']} ({pr.supplier})", "href": f"#/vie/fournisseur/{pr.supplier}"},
        {"label": "Délai fournisseur nominal", "value": sup["lead_days"], "unit": "j"},
        {"label": "Unités expédiées depuis le début", "value": shipped, "unit": "u"},
        {"label": "Bons de commande", "value": len(pos)},
        {"label": "Attentes de stock (commandes)", "value": len(rupt)},
        {"label": "Demandes perdues (article indisponible)", "value": len(lost)}]
    avail = sum(r["disponible"] for r in wh_rows)
    waiting = sum(r["en_attente_clients"] for r in wh_rows)
    out["status"] = ({"label": "en rupture", "etat": "critique"} if waiting and avail <= 0 else
                     {"label": "disponible", "etat": None})
    out["summary"] = [
        f"{pr.name} ({sku}) se vend {pr.price:.2f} ƒ et s'achète {pr.cost:.2f} ƒ chez {sup['name']}, "
        f"délai nominal {sup['lead_days']} j.",
        f"{shipped} unités expédiées, {len(pos)} bons de commande, {len(rupt)} commande(s) mise(s) en attente "
        f"et {len(lost)} demande(s) perdue(s) faute de stock depuis le début de la simulation.",
        f"La frise suit l'entrepôt {focus_w} : bons envoyés, réceptions de l'article et ruptures, les plus récents."]
    out["tables"] = [
        {"id": "entrepots", "title": "Stock par entrepôt (maintenant)", "rows": wh_rows,
         "labels": {"entrepot": "Entrepôt", "en_stock": "En stock", "reserve": "Réservé", "disponible": "Disponible",
                    "en_commande": "En commande", "en_attente_clients": "Dû aux clients"}},
        {"id": "bons", "title": "Bons de commande contenant l'article", "rows": pos[-40:][::-1],
         "cols": ["bon", "entrepot", "qte_article", "envoye", "confirme", "arrive", "delai_confirme_j", "delai_reel_j", "retard_j", "cause_retard"],
         "labels": _PO_LABELS, "note": f"{len(pos)} bons au total ; les 40 plus récents."},
        {"id": "ruptures", "title": "Ruptures de l'article", "rows": [
            {"evenement": e[0], "moment": event_dict(sim, e)["at"], "type": "attente de stock" if e[2] == "order.backordered" else "demande perdue",
             "entrepot": e[8].get("warehouse"), "commande": e[4] if e[3] == "order" else None}
            for e in sorted(rupt + lost, key=lambda x: x[1])[-30:][::-1]],
         "labels": {"evenement": "Événement", "moment": "Moment", "type": "Nature", "entrepot": "Entrepôt", "commande": "Commande"},
         "link": {"evenement": "#/vie/rupture/{v}", "commande": "#/commande/{v}"}}]
    out["links"] = [{"label": f"Le fournisseur {sup['name']}", "href": f"#/vie/fournisseur/{pr.supplier}"},
                    {"label": "Indicateur : taux de service", "href": "#/vie/indicateur/fill_rate"}]
    if hidden:
        out["limits"].append(f"La frise montre {MAX_STEPS} étapes : {hidden} étapes intermédiaires sont masquées "
                             "(voir les tableaux).")
    out["limits"].append("Le stock tracé est physique (tous entrepôts), reconstruit à partir des mouvements enregistrés "
                         "par le moteur ; le stock disponible retire les réservations.")
    return out


_PO_LABELS = {"bon": "Bon", "fournisseur": "Fournisseur", "entrepot": "Entrepôt", "unites": "Unités", "qte_article": "Qté",
              "envoye": "Envoyé", "confirme": "Arrivée confirmée", "arrive": "Arrivée réelle",
              "delai_confirme_j": "Délai confirmé (j)", "delai_reel_j": "Délai réel (j)", "retard_j": "Retard (j)",
              "cause_retard": "Cause du retard", "statut": "Statut"}


def _consequences(session, sim, eid):
    """Conséquences réelles en aval d'un événement : comptage par type et par département."""
    desc, truncated = _descendants(session, eid, max_depth=8, max_nodes=600)
    by_type = defaultdict(int)
    for e, _ in desc:
        by_type[e[2]] += 1
    return desc, dict(by_type), truncated


def _j_fournisseur(session, sim, procs, sid):
    sup = sim.suppliers.get(sid)
    if sup is None:
        raise SessionError(404, f"Fournisseur introuvable : {sid}")
    et = procs["event_types"]
    out = _base(sim, procs, "fournisseur", sid, sup["name"], f"{sid} · {sup.get('origin', '')}")
    rows = [_po_row(sim, po) for po in sim.pos_.values() if po["supplier"] == sid]
    arrived = [r for r in rows if r["arrive"]]
    late = [r for r in arrived if r["retard_j"]]
    mean = lambda xs: round(sum(xs) / len(xs), 2) if xs else None
    # le bon en retard le plus récent (ou celui demandé) : sa chaîne en aval
    focus = None
    if late:
        focus = next((po for po in reversed(list(sim.pos_.values())) if po["supplier"] == sid and po.get("arrived_ts")
                      and _po_row(sim, po)["retard_j"]), None)
    steps, conseq = [], {}
    if focus:
        ids = session.by_entity.get(focus["id"], [])
        for i in ids:
            steps.append(_enrich(sim, session.event(i), et, "bon"))
        arr = next((i for i in ids if session.event(i)[2] == "po.arrived"), None)
        if arr:
            desc, conseq, _ = _consequences(session, sim, arr)
            # réceptions et commandes débloquées (les plus parlantes) ; le reste est compté
            for e, d in desc:
                if e[2] in ("stock.received",) and d == 1:
                    steps.append(_enrich(sim, e, et, "réception"))
                elif e[2] in ("order.allocated", "order.delivered", "ticket.opened", "customer.churned", "refund.issued"):
                    steps.append(_enrich(sim, e, et, "conséquence"))
    steps, hidden = _cap_steps(steps)
    out["steps"] = steps
    out["facts"] = [
        {"label": "Délai nominal", "value": sup["lead_days"], "unit": "j"},
        {"label": "Fiabilité contractuelle", "value": sup.get("reliability"), "unit": "ratio"},
        {"label": "Bons envoyés", "value": len(rows)}, {"label": "Bons arrivés", "value": len(arrived)},
        {"label": "Bons en retard (vs confirmé)", "value": len(late)},
        {"label": "Ponctualité réelle", "value": round(1 - len(late) / len(arrived), 3) if arrived else None, "unit": "ratio"},
        {"label": "Délai confirmé moyen", "value": mean([r["delai_confirme_j"] for r in arrived]), "unit": "j"},
        {"label": "Délai réel moyen", "value": mean([r["delai_reel_j"] for r in arrived]), "unit": "j"}]
    out["status"] = {"label": f"{len(late)} retard(s)", "etat": "attention" if late else None}
    out["summary"] = [f"{sup['name']} ({sup.get('origin', '')}) : délai nominal {sup['lead_days']} j, "
                      f"{len(rows)} bons envoyés, {len(late)} arrivés après la date confirmée."]
    if focus:
        r = _po_row(sim, focus)
        nb = conseq.get("order.allocated", 0)
        out["summary"].append(
            f"La frise suit le bon en retard le plus récent, {focus['id']} : confirmé pour le {r['confirme']}, arrivé le "
            f"{r['arrive']} ({r['retard_j']} j de retard{', ' + r['cause_retard'] if r['cause_retard'] else ''}). "
            f"Ses réceptions ont débloqué {nb} commande(s) en attente.")
        out["tables"].append({"id": "consequences", "title": f"Conséquences enregistrées en aval de l'arrivée de {focus['id']}",
                              "rows": [{"type": k, "nombre": v} for k, v in sorted(conseq.items(), key=lambda x: -x[1])],
                              "labels": {"type": "Type d'événement", "nombre": "Nombre"},
                              "note": "Descendants causaux réels (champ cause), profondeur ≤ 8."})
    elif rows:
        out["summary"].append("Aucun bon n'est arrivé en retard pour l'instant : la frise est vide. Avancez le temps.")
    # série : délai réel par bon (jour d'envoi) et délai confirmé
    out["series"] = [
        {"id": "delai_reel", "label": "Délai réel (j)", "unit": "j", "points": [[r["jour_envoi"], r["delai_reel_j"]] for r in arrived]},
        {"id": "delai_confirme", "label": "Délai confirmé (j)", "unit": "j", "points": [[r["jour_envoi"], r["delai_confirme_j"]] for r in arrived]}]
    out["tables"].insert(0, {"id": "bons", "title": "Bons de commande", "rows": rows[-60:][::-1],
                             "cols": ["bon", "entrepot", "unites", "envoye", "confirme", "arrive", "delai_confirme_j",
                                      "delai_reel_j", "retard_j", "cause_retard", "statut"], "labels": _PO_LABELS,
                             "note": f"{len(rows)} bons au total ; les 60 plus récents."})
    prods = [p for p in sim.products.values() if p.supplier == sid]
    out["links"] = [{"label": f"Produit {p.name}", "href": f"#/vie/produit/{p.sku}"} for p in prods[:6]]
    if hidden:
        out["limits"].append(f"{hidden} étapes masquées dans la frise (voir le tableau des conséquences).")
    out["limits"].append("Le retard se mesure contre la date confirmée au moment de l'envoi, au jour près.")
    return out


def _j_rupture(session, sim, procs, oid):
    try:
        eid = int(oid)
    except ValueError:
        raise SessionError(422, "Une rupture s'identifie par le numéro de l'événement d'épuisement.") from None
    e = session.event(eid)
    if e is None or e[2] not in ("order.backordered", "demand.lost"):
        raise SessionError(404, f"L'événement {oid} n'est ni une attente de stock ni une demande perdue.")
    et = procs["event_types"]
    d = e[8] or {}
    skus = d.get("missing") or d.get("skus") or []
    wid = d.get("warehouse")
    sku = skus[0] if skus else None
    pname = sim.products[sku].name if sku in sim.products else sku
    out = _base(sim, procs, "rupture", str(eid), f"Rupture de {pname}" if sku else "Rupture",
                f"événement n° {eid} · {wid or 'tous entrepôts'} · {', '.join(skus)}")
    steps = [_enrich(sim, a, et, "ascendant") for a in _ancestors(session, eid)]
    steps.append(_enrich(sim, e, et, "épuisement"))
    resolved = None
    if e[2] == "order.backordered":
        o = sim.orders[e[4]]
        al = o.t.get("ev_allocated")
        cancelled = [i for i in session.by_entity.get(o.id, []) if session.event(i)[2] == "order.cancelled"]
        if al and al > eid:
            ale = session.event(al)
            chain_up = _ancestors(session, al)          # réception → arrivée → bon → décision
            for a in reversed(chain_up):
                if a[0] != eid:
                    steps.append(_enrich(sim, a, et, "déblocage"))
            for i in session.by_entity.get(chain_up[1][4] if len(chain_up) > 1 else "", []):
                x = session.event(i)
                if x[2] == "po.delayed":
                    steps.append(_enrich(sim, x, et, "déblocage"))
            steps.append(_enrich(sim, ale, et, "débloquée"))
            # autres commandes débloquées par la même réception
            rcpt = ale[7]
            desc, _ = _descendants(session, rcpt, max_depth=1, max_nodes=200) if rcpt else ([], False)
            others = [x for x, _ in desc if x[2] == "order.allocated" and x[4] != o.id]
            steps += [_enrich(sim, x, et, "autre commande débloquée") for x in others[:12]]
            resolved = {"duree_min": ale[1] - e[1], "autres": len(others)}
            arr = next((a for a in chain_up if a[2] == "po.arrived"), None)
            rc = next((a for a in chain_up if a[2] == "stock.received"), None)
            if arr and rc and arr[1] < e[1] < rc[1]:
                resolved["quai"] = (e[1] - arr[1], rc[1] - arr[1])
            po_id = next((a[4] for a in chain_up if a[2] == "po.arrived"), None)
            if po_id and po_id in sim.pos_:
                out["tables"].append({"id": "bon", "title": "Le bon qui a débloqué la rupture", "rows": [_po_row(sim, sim.pos_[po_id])],
                                      "cols": ["bon", "fournisseur", "entrepot", "unites", "envoye", "confirme", "arrive", "delai_reel_j", "retard_j", "cause_retard"],
                                      "labels": _PO_LABELS})
                out["links"].append({"label": f"Le fournisseur {sim.pos_[po_id]['supplier']}", "href": f"#/vie/fournisseur/{sim.pos_[po_id]['supplier']}"})
        elif cancelled:
            steps.append(_enrich(sim, session.event(cancelled[0]), et, "annulation"))
        out["links"].insert(0, {"label": f"La vie de la commande {o.id}", "href": f"#/commande/{o.id}"})
    # bons en cours pour l'article et l'entrepôt (si non débloquée)
    if not resolved and sku:
        pend = [_po_row(sim, po) for po in sim.pos_.values() if po["status"] == "sent"
                and (wid is None or po["warehouse"] == wid) and any(ln["sku"] == sku for ln in po["lines"])]
        out["tables"].append({"id": "attendus", "title": "Bons en route pour cet article", "rows": pend,
                              "cols": ["bon", "fournisseur", "entrepot", "unites", "envoye", "confirme"], "labels": _PO_LABELS,
                              "vide": "Aucun bon en route : aucune décision de réapprovisionnement n'est encore prise."})
    steps.sort(key=lambda x: (x["ts"], x["id"]))
    seen, uniq = set(), []
    for s in steps:
        if s["id"] not in seen:
            seen.add(s["id"]); uniq.append(s)
    out["steps"] = uniq
    dur = resolved["duree_min"] if resolved else (sim.hour * 60 - e[1])
    out["status"] = {"label": "débloquée · stock à quai", "etat": "attention"} if resolved and resolved.get("quai") else ({"label": "débloquée", "etat": None} if resolved else
                     {"label": "perdue" if e[2] == "demand.lost" else "en cours", "etat": "critique" if e[2] == "demand.lost" else "attention"})
    out["facts"] = [{"label": "Articles manquants", "value": ", ".join(skus) or "—"},
                    {"label": "Entrepôt", "value": wid or "—"},
                    {"label": "Durée de l'attente" if resolved else "Attente écoulée", "value": round(dur / 1440, 2), "unit": "j"}]
    if resolved:
        out["facts"].append({"label": "Autres commandes débloquées par la même réception", "value": resolved["autres"]})
    if e[2] == "demand.lost":
        out["summary"] = [f"Le {event_dict(sim, e)['at']}, un client n'a pas pu commander {', '.join(skus)} : "
                          f"la vente ({d.get('value', 0):.2f} ƒ) est perdue sans laisser de commande. C'est la rupture invisible : "
                          "aucun ticket, aucun retard, seulement un manque à gagner."]
    else:
        out["summary"] = [f"Le {event_dict(sim, e)['at']}, la commande {e[4]} ne trouve pas {', '.join(skus)} à {wid} : elle passe en attente."]
        if resolved:
            out["summary"].append(f"Elle est débloquée {_fr1(dur / 1440)} j plus tard par une réception ; "
                                  f"{resolved['autres']} autre(s) commande(s) débloquée(s) par la même réception.")
            if resolved.get("quai"):
                a, b = resolved["quai"]
                out["summary"].append(f"Point à remarquer : la marchandise était déjà arrivée au quai {_fr1(a / 60)} h avant "
                                      f"l'épuisement, mais n'a été réceptionnée que {_fr1(b / 60)} h après son arrivée. "
                                      "La fin de l'attente tient ici à la file de réception, pas au fournisseur.")

        else:
            out["summary"].append("Elle attend toujours (ou a été annulée).")
    if sku:
        out["links"].append({"label": f"La vie du produit {pname}", "href": f"#/vie/produit/{sku}"})
    out["links"].append({"label": "La chaîne causale complète de l'épuisement", "href": f"#/vie/chaine/{eid}"})
    out["limits"].append("Le déblocage suit la cause enregistrée de la réservation : la dernière réception d'un article "
                         "qui manquait à la commande (moteur ≥ 1.2.0).")
    return out


def _j_reclamation(session, sim, procs, tid):
    ids = session.by_entity.get(tid)
    if not ids:
        raise SessionError(404, f"Réclamation introuvable : {tid}")
    et = procs["event_types"]
    opened = session.event(ids[0])
    oid = (opened[8] or {}).get("order")
    o = sim.orders.get(oid)
    out = _base(sim, procs, "reclamation", tid, f"Réclamation {tid}", f"commande {oid} · motif : {opened[8].get('reason')}")
    steps = [_enrich(sim, a, et, "origine") for a in _ancestors(session, ids[0])]
    # cause du ticket, puis tout le ticket
    steps += [_enrich(sim, session.event(i), et, "ticket") for i in ids]
    # suite côté commande après l'ouverture (retour, remboursement)
    for i in session.by_entity.get(oid, []):
        x = session.event(i)
        if x[0] > ids[0] and x[2] in ("return.requested", "return.received", "refund.issued"):
            steps.append(_enrich(sim, x, et, "suite"))
    # attrition : causale si le moteur l'a enregistrée comme descendante du ticket ou de la commande
    churn = None
    if o:
        for i in session.by_entity.get(o.customer, []):
            x = session.event(i)
            if x[2] == "customer.churned" and x[0] > (o.ev_created or 0):
                anc = {a[0] for a in _ancestors(session, x[0])}
                causal = bool(anc & (set(ids) | set(session.by_entity.get(oid, []))))
                churn = (x, causal)
                steps.append({**_enrich(sim, x, et, "attrition" if causal else "attrition (non causale)")})
                break
    seen, uniq = set(), []
    for s in sorted(steps, key=lambda x: (x["ts"], x["id"])):
        if s["id"] not in seen:
            seen.add(s["id"]); uniq.append(s)
    out["steps"] = uniq
    ans = next((session.event(i) for i in ids if session.event(i)[2] == "ticket.answered"), None)
    res = next((session.event(i) for i in ids if session.event(i)[2] == "ticket.resolved"), None)
    refund = next((s for s in uniq if s["type"] == "refund.issued"), None)
    out["facts"] = [{"label": "Commande", "value": oid, "href": f"#/commande/{oid}"},
                    {"label": "Motif", "value": opened[8].get("reason")},
                    {"label": "Délai de réponse", "value": ans[8].get("response_hours") if ans else None, "unit": "h"},
                    {"label": "Issue", "value": res[8].get("outcome") if res else "en cours"},
                    {"label": "Remboursement", "value": refund["data"].get("amount") if refund else None, "unit": "ƒ"},
                    {"label": "Client perdu ensuite", "value": ("oui (causal)" if churn[1] else "oui (sans lien causal enregistré)") if churn else "non"}]
    out["status"] = ({"label": "client perdu", "etat": "critique"} if churn and churn[1] else
                     {"label": "résolue" if res else "ouverte", "etat": None if res else "attention"})
    cause = steps[0] if steps and steps[0]["role"] == "origine" else None
    out["summary"] = [f"Ticket ouvert le {event_dict(sim, opened)['at']} pour la commande {oid}, motif « {opened[8].get('reason')} »"
                      + (f", à la suite de l'étape « {cause['step']} »." if cause else ".")]
    if ans:
        out["summary"].append(f"Première réponse en {ans[8].get('response_hours')} h ; issue : {res[8].get('outcome') if res else 'en cours'}.")
    if churn:
        out["summary"].append("Le client est parti ensuite : " + ("le moteur relie ce départ à cette histoire." if churn[1] else
                              "le moteur n'enregistre pas de lien causal ; ne concluez pas à une conséquence."))
    out["links"] = [{"label": f"La vie de la commande {oid}", "href": f"#/commande/{oid}"},
                    {"label": "Indicateur : délai de réponse", "href": "#/vie/indicateur/response_hours"},
                    {"label": "La chaîne causale de l'ouverture", "href": f"#/vie/chaine/{ids[0]}"}]
    return out


def _j_campagne(session, sim, procs, cid):
    ids = session.by_entity.get(cid)
    if not ids:
        raise SessionError(404, f"Campagne introuvable : {cid}")
    et = procs["event_types"]
    start = session.event(ids[0])
    d = start[8] or {}
    out = _base(sim, procs, "campagne", cid, d.get("name") or cid,
                f"{cid} · hausse {d.get('uplift', 1):g}× · remise {round(100 * d.get('discount', 0))} %"
                + (" · décidée par le pilotage" if d.get("auto") else ""))
    end_e = next((session.event(i) for i in ids if session.event(i)[2] == "campaign.ended"), None)
    d0 = _day(start[1])
    d1 = _day(end_e[1]) if end_e else _day(sim.hour * 60)
    steps = [_enrich(sim, a, et, "origine") for a in _ancestors(session, ids[0])]
    steps.append(_enrich(sim, start, et, "lancement"))
    orders = [o for o in sim.orders.values() if o.campaign == cid]
    for o in orders[:5]:
        if o.ev_created:
            steps.append(_enrich(sim, session.event(o.ev_created), et, "commande attribuée"))
    if end_e:
        steps.append(_enrich(sim, end_e, et, "fin"))
    # effets en aval : décisions du pilotage pendant et après, et commandes attribuées en retard
    for i in session.by_type.get("manager.decision", []):
        x = session.event(i)
        if d0 <= _day(x[1]) <= d1 + 14:
            steps.append(_enrich(sim, x, et, "pilotage (même période)"))
    late_att = [o for o in orders if "late" in o.flags]
    claims = [o for o in orders if "claim" in o.flags]
    steps.sort(key=lambda x: (x["ts"], x["id"]))
    out["steps"], hidden = _cap_steps(steps)
    # comparaison avant / pendant / après, sur les indicateurs quotidiens réels
    def window(a, b, key, agg="mean"):
        rows = [r for r in sim.daily[max(0, a):max(0, b)] if r.get(key) is not None]
        if not rows:
            return None
        vals = [r[key] for r in rows]
        return round(sum(vals) / len(vals), 4)
    n = max(1, d1 - d0)
    comp = []
    for key, label in (("orders", "Commandes / jour"), ("lines", "Lignes à préparer / jour"), ("otd_rate", "Ponctualité"),
                       ("backlog_orders", "Commandes en cours"), ("tickets", "Tickets / jour"), ("churned", "Clients perdus / jour"),
                       ("op_profit", "Résultat opérationnel / jour")):
        comp.append({"indicateur": label, "avant": window(d0 - n, d0, key), "pendant": window(d0, d1, key),
                     "apres": window(d1, d1 + n, key), "cle": key})
    out["tables"] = [{"id": "fenetres", "title": f"Avant, pendant et après ({n} jours chacun)", "rows": comp,
                      "cols": ["indicateur", "avant", "pendant", "apres"],
                      "labels": {"indicateur": "Indicateur", "avant": "Avant", "pendant": "Pendant", "apres": "Après"},
                      "note": "Moyennes des indicateurs quotidiens du moteur sur des fenêtres de même durée. "
                              "Une seule simulation : c'est une observation, pas une mesure d'effet (voir le laboratoire, expérience 8)."}]
    value = sum(o.value for o in orders)
    out["facts"] = [{"label": "Commandes attribuées", "value": len(orders)},
                    {"label": "Valeur attribuée", "value": round(value, 2), "unit": "ƒ"},
                    {"label": "Dont livrées en retard", "value": len(late_att)},
                    {"label": "Dont avec réclamation", "value": len(claims)},
                    {"label": "Période", "value": f"J{d0} → J{d1}" + ("" if end_e else " (en cours)")}]
    out["status"] = {"label": "terminée" if end_e else "en cours", "etat": None if end_e else "attention"}
    out["summary"] = [f"Campagne lancée le {event_dict(sim, start)['at'][:10]}"
                      + (f", terminée le {event_dict(sim, end_e)['at'][:10]}" if end_e else ", toujours active")
                      + f" : {len(orders)} commandes attribuées ({value:,.0f} ƒ).".replace(",", " "),
                      f"{len(late_att)} de ces commandes ont été livrées en retard et {len(claims)} ont donné lieu à une réclamation."]
    out["series"] = [_daily_series(sim, "orders", "Commandes / jour", "", max(0, d0 - 14), d1 + 21),
                     _daily_series(sim, "otd_rate", "Ponctualité", "ratio", max(0, d0 - 14), d1 + 21)]
    out["mark"] = [d0, d1]
    out["links"] = [{"label": "Expérience 8 du laboratoire : effets de second ordre d'une promotion", "href": "#/laboratoire"},
                    {"label": "La chaîne causale du lancement", "href": f"#/vie/chaine/{ids[0]}"}]
    if hidden:
        out["limits"].append(f"{hidden} étapes masquées dans la frise.")
    out["limits"].append("Seules les 5 premières commandes attribuées figurent dans la frise ; les autres sont comptées.")
    return out


def _j_indicateur(session, sim, procs, kpi):
    if not sim.daily or kpi not in sim.daily[-1]:
        raise SessionError(404, f"Indicateur inconnu du moteur ou aucun jour clôturé : {kpi}")
    et = procs["event_types"]
    C = sim.company.raw
    owners = [dpt["id"] for dpt in C["departments"] if kpi in dpt.get("kpis", [])]
    out = _base(sim, procs, "indicateur", kpi, kpi, "indicateur quotidien du moteur")
    out["series"] = [_daily_series(sim, kpi, kpi, "ratio" if kpi.endswith("_rate") else "")]
    vals = [r[kpi] for r in sim.daily if isinstance(r.get(kpi), (int, float))]
    steps = []
    for i in session.by_type.get("manager.decision", []):
        x = session.event(i)
        if x[4] in owners or x[5] in owners:
            steps.append(_enrich(sim, x, et, "décision d'un responsable"))
    out["steps"], hidden = _cap_steps(steps)
    out["facts"] = [{"label": "Dernière valeur", "value": vals[-1] if vals else None},
                    {"label": "Minimum", "value": min(vals) if vals else None},
                    {"label": "Maximum", "value": max(vals) if vals else None},
                    {"label": "Jours mesurés", "value": len(vals)},
                    {"label": "Départements responsables", "value": ", ".join(owners) or "—"}]
    out["summary"] = [f"{len(vals)} valeurs quotidiennes calculées par le moteur. "
                      + (f"{len(steps)} décision(s) prises par les départements qui en sont responsables ({', '.join(owners)}) : "
                         "lisez-les comme des réactions possibles, le moteur ne relie pas une décision à un indicateur précis."
                         if steps else "Aucune décision du pilotage n'a été prise par les départements responsables.")]
    out["links"] = [{"label": "D'où vient ce chiffre : la traçabilité par la plateforme data", "href": f"#/kpi/{kpi}"}]
    out["limits"].append("La série est la référence du moteur ; la valeur publiée par la plateforme peut différer "
                         "(définition, date de reconnaissance) : la traçabilité explique l'écart.")
    return out


# ----------------------------------------------------------------------------- catalogues de choix
def candidates(session: LiveSession, kind: str, limit: int = 40) -> dict:
    if kind not in KINDS:
        raise SessionError(404, f"Type inconnu : {kind}")
    limit = max(1, min(int(limit), 200))
    with session.lock:
        sim = session.require()
        session._index()
        items = []
        if kind == "produit":
            lost = defaultdict(int)
            for t in ("order.backordered", "demand.lost"):
                for i in session.by_type.get(t, []):
                    for s in (session.event(i)[8].get("missing") or session.event(i)[8].get("skus") or []):
                        lost[s] += 1
            prods = sorted(sim.products.values(), key=lambda p: (-lost[p.sku], p.abc, p.sku))
            items = [{"id": p.sku, "label": p.name, "sub": f"{p.sku} · {p.category} · classe {p.abc}"
                      + (f" · {lost[p.sku]} rupture(s)" if lost[p.sku] else ""), "etat": "attention" if lost[p.sku] else None}
                     for p in prods[:limit]]
        elif kind == "fournisseur":
            for sid, sup in sim.suppliers.items():
                rows = [_po_row(sim, po) for po in sim.pos_.values() if po["supplier"] == sid]
                late = sum(1 for r in rows if r["retard_j"])
                items.append({"id": sid, "label": sup["name"], "sub": f"{sid} · {len(rows)} bons · {late} en retard",
                              "etat": "attention" if late else None})
        elif kind == "rupture":
            ids = sorted(session.by_type.get("order.backordered", []) + session.by_type.get("demand.lost", []))
            for i in reversed(ids[-limit:]):
                e = session.event(i)
                skus = e[8].get("missing") or e[8].get("skus") or []
                items.append({"id": str(i), "label": f"{'Attente' if e[2] == 'order.backordered' else 'Vente perdue'} · {', '.join(skus[:2])}",
                              "sub": f"{event_dict(sim, e)['at']} · {e[8].get('warehouse') or e[4]}",
                              "etat": "critique" if e[2] == "demand.lost" else "attention"})
        elif kind == "reclamation":
            for i in reversed(session.by_type.get("ticket.opened", [])[-limit:]):
                e = session.event(i)
                items.append({"id": e[4], "label": f"{e[4]} · {e[8].get('reason')}", "sub": f"{event_dict(sim, e)['at']} · {e[8].get('order')}"})
        elif kind == "campagne":
            for i in reversed(session.by_type.get("campaign.started", [])[-limit:]):
                e = session.event(i)
                items.append({"id": e[4], "label": e[8].get("name") or e[4], "sub": f"{event_dict(sim, e)['at'][:10]} · {e[4]}"})
        elif kind == "indicateur":
            C = sim.company.raw
            seen = []
            for dpt in C["departments"]:
                for k in dpt.get("kpis", []):
                    if k not in seen and sim.daily and k in sim.daily[-1]:
                        seen.append(k)
                        items.append({"id": k, "label": k, "sub": dpt["id"]})
        return {"kind": kind, "items": items, "now": sim.now_label()}
