"""« La vie d'une commande » : reconstruction de la chaîne causale d'une commande à partir du journal.

La chaîne comprend :
1. les *ancêtres* de la création (campagne ou incident qui a provoqué la commande, s'il y en a) ;
2. tous les événements de la commande (entity_id = identifiant de commande) ;
3. les événements des tickets ouverts pour cette commande (réclamation → réponse → résolution) ;
4. deux étapes *dérivées*, qui ne sont pas des événements du moteur : le traitement analytique et
   l'apparition dans les indicateurs du jour. On les montre avec les valeurs réelles de `sim.daily`,
   en disant explicitement qu'elles sont dérivées.
"""
from __future__ import annotations

from .processes import load_processes
from .session import LiveSession, SessionError, event_dict

STATUS_LABELS = {
    "created": "créée", "rejected": "refusée", "allocated": "réservée", "backordered": "en attente de stock",
    "picked": "préparée", "shipped": "expédiée", "delivered": "livrée", "cancelled": "annulée",
}


def order_view(session: LiveSession, oid: str) -> dict:
    with session.lock:
        sim = session.require()
        session._index()
        o = sim.orders.get(oid)
        if o is None:
            raise SessionError(404, f"Commande introuvable : {oid}")
        procs = load_processes(sim.company.id)
        et = procs["event_types"]
        ids = list(session.by_entity.get(oid, []))
        tickets = session.tickets_of_order.get(oid, [])
        for t in tickets:
            ids += session.by_entity.get(t, [])
        # ancêtres de la création (campagne, incident…)
        ancestors = []
        first = session.event(ids[0]) if ids else None
        cause = first[7] if first else None
        guard = 0
        while cause and guard < 10:
            e = session.event(cause)
            if e is None:
                break
            ancestors.append(e[0])
            cause = e[7]
            guard += 1
        all_ids = sorted(set(ids) | set(ancestors))
        evs = [session.event(i) for i in all_ids]
        evs = [e for e in evs if e is not None]
        evs.sort(key=lambda e: (e[1], e[0]))
        steps = []
        for e in evs:
            d = event_dict(sim, e)
            info = et.get(e[2], {})
            d["role"] = "ancêtre" if e[0] in ancestors else ("ticket" if e[3] == "ticket" else "commande")
            d["step"] = info.get("step") or e[2]
            d["process"] = info.get("process")
            d["business"] = info.get("business")
            d["it"] = info.get("it")
            for k in ("data_produced", "depends_on", "risks", "consequences", "lesson"):
                if info.get(k):
                    d[k] = info[k]
            if ids and e[0] == ids[0]:
                d["role"] = "origine"
            steps.append(d)
        derived = _derived_steps(sim, o)
        prods = sim.products
        lines = [{"sku": s, "name": prods[s].name, "category": prods[s].category, "qty": q,
                  "unit_price": up, "supplier": prods[s].supplier} for s, q, up, _ in o.lines]
        delivered_day = (o.t["delivered"] // 1440) if "delivered" in o.t else None
        return {
            "order": {"id": o.id, "customer": o.customer, "segment": o.segment,
                      "segment_name": sim.segments[o.segment]["name"], "zone": o.zone,
                      "zone_name": sim.zones[o.zone]["name"], "channel": o.channel,
                      "channel_name": sim.channels[o.channel]["name"], "status": o.status,
                      "status_label": STATUS_LABELS.get(o.status, o.status), "value": o.value,
                      "discount": o.discount, "campaign": o.campaign, "warehouse": o.warehouse,
                      "warehouse_name": sim.whs[o.warehouse]["name"] if o.warehouse else None,
                      "promised_date": sim.date_of(o.promised_day).isoformat(), "promised_day": o.promised_day,
                      "delivered_day": delivered_day,
                      "late_days": max(0, delivered_day - o.promised_day) if delivered_day is not None else None,
                      "flags": sorted(set(o.flags)), "delivery_attempts": o.delivery_attempts,
                      "shipment": o.t.get("shipment"), "tickets": tickets, "lines": lines},
            "steps": steps, "derived": derived,
            "processes_source": procs["source"], "processes_error": procs.get("error"),
            "now": sim.now_label(),
        }


def _derived_steps(sim, o) -> list[dict]:
    out = []
    day = None
    if "delivered" in o.t:
        day = o.t["delivered"] // 1440
    elif "shipped" in o.t:
        day = o.t["shipped"] // 1440
    closed = day is not None and day < len(sim.daily)
    row = sim.daily[day] if closed else None
    out.append({
        "step": "Traitement analytique", "derived": True, "dept": "DATA", "app": "DWH",
        "business": "Les données de la commande quittent les systèmes opérationnels pour l'entrepôt de données.",
        "it": "Extraction des tables OMS, WMS, TMS, HDK ; chargement dans les couches brute → standardisée → métier "
              "(plateforme data).",
        "note": "Étape dérivée : le moteur ne la simule pas ; la plateforme data la matérialise à partir d'un run.",
    })
    kpi = {"step": "Apparition dans les indicateurs", "derived": True, "dept": "DG", "app": "BI",
           "business": "La commande compte dans les indicateurs du jour où elle est livrée (ou expédiée).",
           "it": "Agrégation quotidienne (moteur : sim.daily ; plateforme : table de faits et agrégats).",
           "note": "Valeurs lues dans les indicateurs quotidiens calculés par le moteur (référence de réconciliation)."}
    if row:
        kpi["day"] = row["date"]
        contrib = {"commandes livrées ce jour": row["delivered"], "dont à l'heure": row["on_time"],
                   "ponctualité du jour (otd_rate)": row["otd_rate"],
                   "chiffre d'affaires du jour": row["revenue"]}
        if "delivered" in o.t:
            contrib["contribution de cette commande"] = ("à l'heure" if "late" not in o.flags else "en retard")
        kpi["values"] = contrib
    elif day is not None:
        kpi["pending"] = "Le jour n'est pas encore clôturé : l'indicateur sera calculé à minuit virtuel."
    else:
        kpi["pending"] = "La commande n'est ni expédiée ni livrée : elle n'apparaît pas encore dans ces indicateurs."
    out.append(kpi)
    return out


FILTERS = {
    "recentes": lambda o: True,
    "en_cours": lambda o: o.status in ("created", "allocated", "picked", "shipped", "backordered"),
    "en_retard": lambda o: "late" in o.flags,
    "reclamation": lambda o: "claim" in o.flags,
    "attente_stock": lambda o: o.status == "backordered" or "backordered" in o.t,
    "livrees": lambda o: o.status == "delivered",
    "retour": lambda o: "return" in o.flags,
}


def orders_list(session: LiveSession, flt: str = "recentes", q: str | None = None, limit: int = 30) -> dict:
    limit = max(1, min(int(limit), 200))
    with session.lock:
        sim = session.require()
        pred = FILTERS.get(flt)
        if pred is None:
            raise SessionError(422, f"Filtre inconnu : {flt} (valeurs : {', '.join(FILTERS)})")
        qq = (q or "").strip().upper()
        out = []
        scanned = 0
        for o in reversed(sim.orders.values()):
            scanned += 1
            if scanned > 200000:
                break
            if qq and qq not in o.id and qq not in o.customer:
                continue
            if not pred(o):
                continue
            out.append({"id": o.id, "status": o.status, "status_label": STATUS_LABELS.get(o.status, o.status),
                        "zone": o.zone, "warehouse": o.warehouse, "value": o.value, "lines": len(o.lines),
                        "created": event_dict(sim, (0, o.created, "", "", "", "", "", None, {}))["at"],
                        "flags": sorted(set(o.flags))})
            if len(out) >= limit:
                break
        return {"filter": flt, "orders": out, "filters": list(FILTERS)}
