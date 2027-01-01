"""Laboratoire des incidents métier et techniques (livraison 5) et mode enquête.

Un run AVEC incident est comparé au MÊME run SANS incident (même graine : nombres aléatoires communs ;
avant l'incident les deux runs sont identiques à l'événement près). La propagation est calculée :
  * par le graphe causal : descendants de l'événement `incident.started` (champ `cause` des événements) ;
  * par l'écart de volume d'événements par département et par application, jour après jour ;
  * par l'écart quotidien des indicateurs (premier jour hors seuil, pic, retour à la normale).
Format de résultat : `datafactory.lab.incident/1` (CONTRATS §8, sous-section /api/lab/incidents).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

from ..sim.engine import Simulation
from ..sim.params import ENGINE_VERSION
from .runner import DISCLAIMER, LAB_DIR, WAREHOUSES, model_fingerprint

FORMAT = "datafactory.lab.incident/1"
INV_DIR = LAB_DIR / "investigations"
INC_ID = "INC-LAB"

CATS = [("CUI", "Cuisine"), ("MAI", "Maison & textile"), ("JAR", "Jardin"), ("PLA", "Plein air"),
        ("ELE", "Petit électroménager"), ("PAP", "Cadeaux & papeterie")]
SUPS = [("SUP-FER", "Atelier Ferrand (local)"), ("SUP-NOR", "Nordhalle Textiles (importateur maritime)"),
        ("SUP-VER", "Verdane Jardin"), ("SUP-KES", "Kestrel Outdoor (importateur maritime)"),
        ("SUP-LUM", "Lumio Électro (import terrestre)"), ("SUP-BRU", "Papeterie Brune (local)")]
WHS = [("W-BRV", "Brévine"), ("W-PSG", "Port-Sauge"), ("W-CLM", "Clairmont")]
APPS = [("OMS", "Gestion des commandes"), ("WMS", "Gestion d'entrepôt"), ("TMS", "Transport"),
        ("ERP", "Achats et comptabilité"), ("HDK", "Service client")]


def _p(name, label, mn, mx, step, default, unit=""):
    return {"name": name, "label": label, "min": mn, "max": mx, "step": step, "default": default, "unit": unit}


def _hours(default, mx=720, mn=24, step=24):
    return _p("hours", "Durée", mn, mx, step, default, "h")


CATALOGUE = [
    {"kind": "stock_block", "label": "Rupture : blocage qualité d'une catégorie", "family": "métier", "dept": "APR", "app": "WMS",
     "description": "Un défaut qualité bloque une part du stock libre d'une catégorie dans les trois entrepôts.",
     "targets": [{"id": c, "label": n} for c, n in CATS],
     "params": [_p("magnitude", "Part du stock bloquée", 0.2, 1.0, 0.1, 0.9), _hours(168, 504)],
     "expected_path": ["APR", "LOG", "COM", "SAV"],
     "mechanism": "Le stock libre disparaît : les commandes de la catégorie partent en attente ou sont perdues ; "
                  "le réapprovisionnement voit une position basse et commande davantage, qui arrive après le délai "
                  "fournisseur ; au déblocage, l'entrepôt se retrouve en surstock."},
    {"kind": "supplier_delay", "label": "Retard d'un fournisseur", "family": "métier", "dept": "APR", "app": "ERP",
     "description": "Les bons en cours et nouveaux du fournisseur arrivent plus tard que prévu (grève, congestion portuaire).",
     "targets": [{"id": s, "label": n} for s, n in SUPS],
     "params": [_p("magnitude", "Multiplicateur de délai", 1.2, 4.0, 0.1, 2.0, "×"), _hours(240)],
     "expected_path": ["APR", "LOG", "COM", "SAV"],
     "mechanism": "Le stock de sécurité couvre un retard court ; au-delà, les ruptures apparaissent quelques jours "
                  "après le début du retard, d'abord sur les articles à forte rotation, puis les retards de "
                  "livraison, les réclamations et les départs de clients."},
    {"kind": "demand_spike", "label": "Pic de demande", "family": "métier", "dept": "COM", "app": "OMS",
     "description": "Une hausse brutale de la demande (article viral, concurrent en panne) pendant quelques jours.",
     "targets": [], "params": [_p("magnitude", "Multiplicateur de demande", 1.1, 3.0, 0.1, 1.6, "×"), _hours(96, 336)],
     "expected_path": ["COM", "LOG", "APR", "SAV"],
     "mechanism": "La préparation sature, la file grossit plus vite que la charge, la ponctualité chute ; le stock "
                  "s'épuise plus vite que prévu ; la file met plusieurs jours à se vider après le pic."},
    {"kind": "warehouse_capacity", "label": "Saturation d'un entrepôt (capacité réduite)", "family": "métier", "dept": "LOG", "app": "WMS",
     "description": "Panne du convoyeur, absentéisme massif : la capacité de préparation d'un entrepôt baisse.",
     "targets": [{"id": w, "label": n} for w, n in WHS],
     "params": [_p("magnitude", "Capacité restante", 0.1, 0.9, 0.1, 0.5, "×"), _hours(72, 336)],
     "expected_path": ["LOG", "COM", "SAV"],
     "mechanism": "Les commandes affectées à l'entrepôt s'accumulent dans sa file ; l'affectation ne les redirige "
                  "pas (elle suit le stock, pas la charge) ; les retards apparaissent dès le lendemain."},
    {"kind": "carrier_capacity", "label": "Capacité transporteur réduite", "family": "métier", "dept": "LOG", "app": "TMS",
     "description": "Le transporteur n'enlève qu'une partie des colis prévus (grève, véhicules indisponibles).",
     "targets": [{"id": w, "label": n} for w, n in WHS],
     "params": [_p("magnitude", "Capacité restante", 0.1, 0.9, 0.1, 0.5, "×"), _hours(72, 336)],
     "expected_path": ["LOG", "SAV", "COM"],
     "mechanism": "Les colis prêts restent à quai ; la préparation continue, la file se déplace vers l'expédition ; "
                  "les retards de livraison précèdent les réclamations de deux à trois jours."},
    {"kind": "unplanned_campaign", "label": "Campagne mal anticipée", "family": "métier", "dept": "MKT", "app": "CRM",
     "description": "Le marketing lance une promotion sans prévenir la logistique ni les achats.",
     "targets": [], "params": [_p("magnitude", "Hausse de la fréquence d'achat", 1.2, 3.0, 0.1, 1.8, "×"), _hours(120, 336, 24)],
     "expected_path": ["MKT", "COM", "LOG", "APR", "SAV"],
     "mechanism": "La demande monte sans que le plan de charge (qui regarde la semaine passée) ni les achats ne "
                  "l'aient prévue ; la remise réduit la marge de toutes les commandes éligibles."},
    {"kind": "forecast_bias", "label": "Mauvaise prévision", "family": "métier", "dept": "APR", "app": "ERP",
     "description": "Un paramétrage erroné sous-estime (ou surestime) la prévision de demande des achats.",
     "targets": [], "params": [_p("magnitude", "Prévision ÷ réalité", 0.3, 1.8, 0.1, 0.5, "×"), _hours(336, 720)],
     "expected_path": ["APR", "LOG", "COM", "SAV"],
     "mechanism": "Sous-estimée, la prévision fait commander trop peu : les ruptures n'apparaissent qu'après "
                  "épuisement du stock existant, longtemps après l'erreur — l'effet est décalé de sa cause."},
    {"kind": "rule_change", "label": "Règle modifiée : délai promis", "family": "métier", "dept": "DG", "app": "OMS",
     "description": "Le délai de livraison promis au client est modifié (en jours ouvrés), sans changer l'exécution.",
     "targets": [], "params": [_p("magnitude", "Jours ajoutés au délai promis", -2, 3, 1, -1, "j"), _hours(240)],
     "expected_path": ["COM", "LOG", "SAV"],
     "mechanism": "La même exécution est jugée contre une autre promesse : raccourcir la promesse fabrique des "
                  "retards sans qu'aucune opération ne change — un indicateur dépend de sa règle autant que du réel."},
    {"kind": "app_down", "label": "Application indisponible", "family": "technique", "dept": "DSI", "app": None,
     "description": "Une application est arrêtée (panne, mise à jour ratée).",
     "targets": [{"id": a, "label": f"{a} — {n}"} for a, n in APPS],
     "params": [_hours(8, 72, 1, 1)],
     "expected_path": ["DSI", "…selon l'application"],
     "mechanism": "OMS : les commandes ne sont plus prises (ventes perdues). WMS : plus de préparation ni de "
                  "réception, les équipes restent payées. TMS : plus d'enlèvement. ERP : plus de bons d'achat, "
                  "l'effet arrive un délai fournisseur plus tard. HDK : les réclamations attendent."},
    {"kind": "app_slow", "label": "Latence applicative", "family": "technique", "dept": "DSI", "app": None,
     "description": "Une application répond lentement : le débit des opérations qui l'utilisent baisse.",
     "targets": [{"id": "OMS", "label": "OMS — commandes (abandons de panier)"}, {"id": "WMS", "label": "WMS — scans de préparation"}],
     "params": [_p("magnitude", "Débit restant", 0.2, 0.95, 0.05, 0.6, "×"), _hours(24, 168, 4, 4)],
     "expected_path": ["DSI", "COM ou LOG", "SAV"],
     "mechanism": "Une lenteur ne déclenche aucune alerte « panne » : elle se lit dans un débit réduit (moins de "
                  "commandes, moins de lignes préparées par heure) et dans des files qui grossissent."},
]
BY_KIND = {c["kind"]: c for c in CATALOGUE}

# indicateurs suivis : (clé, libellé, unité, département, sens, type de seuil, valeur)
TRACK = [
    ("otd_rate", "Ponctualité des livraisons", "%", "LOG", 1, "abs", 0.03),
    ("fill_rate", "Taux de service (1re affectation)", "%", "APR", 1, "abs", 0.02),
    ("orders", "Commandes", "cmd", "COM", 1, "rel", 0.10),
    ("revenue", "Chiffre d'affaires expédié", "ƒ", "COM", 1, "rel", 0.12),
    ("op_profit", "Résultat opérationnel", "ƒ", "DG", 1, "revpct", 0.04),
    ("backlog_lines", "Lignes en attente de préparation", "lignes", "LOG", -1, "rel", 0.25),
    ("backorders", "Commandes en attente de stock", "cmd", "APR", -1, "count", 0.5),
    ("lines_lost", "Lignes perdues (rupture)", "lignes", "COM", -1, "count", 0.5),
    ("carrier_left", "Colis laissés faute de transporteur", "colis", "LOG", -1, "count", 0.5),
    ("tickets", "Réclamations ouvertes", "tickets", "SAV", -1, "rel", 0.30),
    ("tickets_open", "Réclamations en attente", "tickets", "SAV", -1, "rel", 0.30),
    ("satisfaction", "Satisfaction moyenne", "", "COM", 1, "abs", 0.005),
    ("active_customers", "Clients actifs", "clients", "MKT", 1, "rel", 0.003),
    ("stock_days", "Jours de stock", "j", "APR", 0, "rel", 0.15),
]
DEPTS = ["DG", "COM", "MKT", "APR", "LOG", "SAV", "RH", "DSI"]


def _row_value(r, k):
    if k == "backlog_lines":
        return sum(r["backlog_lines_" + w] for w in WAREHOUSES)
    if k == "carrier_left":
        return sum(r["carrier_left_" + w] for w in WAREHOUSES)
    return r.get(k)


def catalogue() -> list[dict]:
    return [{k: v for k, v in c.items()} for c in CATALOGUE]


def normalize(spec: dict) -> dict:
    kind = spec.get("kind")
    if kind not in BY_KIND:
        raise ValueError(f"incident inconnu : {kind}")
    c = BY_KIND[kind]
    inc = {"id": INC_ID, "kind": kind}
    if c["targets"]:
        tgt = spec.get("target") or c["targets"][0]["id"]
        if tgt not in {t["id"] for t in c["targets"]}:
            raise ValueError(f"cible invalide pour {kind} : {tgt}")
        inc["target"] = tgt
    for p in c["params"]:
        v = spec.get(p["name"], p["default"])
        v = float(v)
        if not p["min"] <= v <= p["max"]:
            raise ValueError(f"{p['name']} doit être compris entre {p['min']} et {p['max']}")
        inc[p["name"]] = int(v) if p["name"] == "hours" or kind == "rule_change" else v
    if kind == "app_down":
        inc["magnitude"] = None
    inc["start_day"] = int(spec.get("start_day", 14))
    inc["start_hour"] = int(spec.get("start_hour", 0 if inc.get("hours", 24) >= 24 else 9))
    return inc


# ---------------------------------------------------------------------------
# Simulation et analyse (exécutées dans un processus de travail)
# ---------------------------------------------------------------------------

def _simulate(task):
    overrides, days, seed, incident, want_events = task
    t = time.perf_counter()
    ov = {**overrides, "seed": seed, "record_events": True}
    if incident:
        ov["incidents"] = list(overrides.get("incidents", [])) + [incident]
    sim = Simulation(ov)
    sim.run_days(days)
    ev = sim.events
    hourly = defaultdict(Counter)        # app → heure → nb d'événements
    day_dept = defaultdict(Counter)      # jour → département → nb
    day_app = defaultdict(Counter)
    for e in ev:
        h = e[1] // 60
        hourly[e[6]][h] += 1
        day_dept[e[1] // 1440][e[5]] += 1
        day_app[e[1] // 1440][e[6]] += 1
    out = {"daily": sim.daily, "hourly": {a: dict(c) for a, c in hourly.items()},
           "day_dept": {d: dict(c) for d, c in day_dept.items()}, "day_app": {d: dict(c) for d, c in day_app.items()},
           "start": sim.start.isoformat(), "seconds": 0.0}
    if incident:
        out["causal"] = _causal(ev)
        if want_events:
            out["events"] = _scrub(ev)
            out["hourly_types"] = _hourly_types(ev)
    elif want_events:
        out["hourly_types"] = _hourly_types(ev)
    out["seconds"] = round(time.perf_counter() - t, 2)
    return out


def _hourly_types(ev):
    c = defaultdict(Counter)
    for e in ev:
        c[e[2]][e[1] // 60] += 1
    return {k: dict(v) for k, v in c.items()}


def _causal(ev) -> dict:
    """Descendants de incident.started dans le graphe causal."""
    root = next((e[0] for e in ev if e[2] == "incident.started" and e[4] == INC_ID), None)
    if root is None:
        return {"caused_events": 0, "max_depth": 0, "by_type": {}, "per_day": {}, "chain": []}
    idx = {e[0]: i for i, e in enumerate(ev)}
    depth = {root: 0}
    parent = {}
    by_type, per_day_dept, per_day_app = Counter(), defaultdict(Counter), defaultdict(Counter)
    first_dept, first_app = {}, {}
    deepest = root
    # les causes précèdent toujours leurs effets dans le journal : un seul passage suffit
    for e in ev[idx[root]:]:
        c = e[7]
        if e[0] == root:
            d = 0
        elif c is not None and c in depth:
            d = depth[c] + 1
            depth[e[0]] = d
            parent[e[0]] = c
        else:
            continue
        day = e[1] // 1440
        by_type[e[2]] += 1
        per_day_dept[day][e[5]] += 1
        per_day_app[day][e[6]] += 1
        first_dept.setdefault(e[5], day)
        first_app.setdefault(e[6], day)
        if d > depth[deepest]:
            deepest = e[0]
    chain = []
    x = deepest
    while x is not None:
        chain.append(x)
        x = parent.get(x)
    chain = list(reversed(chain))
    if len(chain) > 14:
        chain = chain[:7] + chain[-7:]
    return {"caused_events": sum(by_type.values()) - 1, "max_depth": depth[deepest], "by_type": dict(by_type.most_common()),
            "per_day_dept": {d: dict(v) for d, v in per_day_dept.items()},
            "per_day_app": {d: dict(v) for d, v in per_day_app.items()},
            "first_dept": first_dept, "first_app": first_app,
            "chain": [_ev_public(ev[idx[i]]) for i in chain]}


def _ev_public(e):
    return {"id": e[0], "ts_min": e[1], "type": e[2], "entity": e[3], "entity_id": e[4], "dept": e[5], "app": e[6],
            "cause": e[7]}


def _scrub(ev):
    """Événements sans ce qui nommerait l'incident (mode enquête)."""
    out = []
    for e in ev:
        if e[2].startswith("incident."):
            continue
        data = {k: v for k, v in (e[8] or {}).items() if "incident" not in k and v != INC_ID and k != "kind"}
        out.append((e[0], e[1], e[2], e[4], e[5], e[6], data))
    return out


# ---------------------------------------------------------------------------
# Comparaison
# ---------------------------------------------------------------------------

def _ts(start: str, minute: int) -> str:
    from datetime import date, timedelta
    d = date.fromisoformat(start) + timedelta(days=minute // 1440)
    m = minute % 1440
    return f"{d.isoformat()}T{m // 60:02d}:{m % 60:02d}"


def _threshold(kind, val, base_vals, base_rev, scale):
    m = statistics.fmean([abs(v) for v in base_vals if v is not None] or [0.0])
    if kind == "abs":
        return val
    if kind == "rel":
        return max(val * m, 1e-9)
    if kind == "revpct":
        return val * statistics.fmean([v for v in base_rev if v is not None] or [1.0])
    if kind == "count":
        return max(val * m, 3 * max(scale, 0.15))
    return val


def compare(base: dict, inc_run: dict, incident: dict, days: int, scale: float) -> dict:
    B, I = base["daily"], inc_run["daily"]
    start_day = incident["start_day"]
    end_day = min(days - 1, (start_day * 24 + incident.get("start_hour", 0) + incident.get("hours", 24)) // 24)
    rev = [r["revenue"] for r in B]
    kpis, off_by_day = [], defaultdict(list)
    for k, label, unit, dept, better, tk, tv in TRACK:
        b = [_row_value(r, k) for r in B]
        x = [_row_value(r, k) for r in I]
        d = [(xi - bi) if xi is not None and bi is not None else None for xi, bi in zip(x, b)]
        thr = _threshold(tk, tv, b[:start_day] or b, rev, scale)
        off = [dd is not None and abs(dd) > thr for dd in d]
        first = next((i for i, o in enumerate(off) if o), None)
        peak_day, peak = None, 0.0
        for i, dd in enumerate(d):
            if dd is not None and abs(dd) > abs(peak):
                peak_day, peak = i, dd
        recovered = None
        if first is not None:
            for i in range(max(end_day, first), days - 6):
                if not any(off[i:i + 7]):
                    recovered = i
                    break
        for i, o in enumerate(off):
            if o:
                off_by_day[i].append(k)
        kpis.append({"id": k, "label": label, "unit": unit, "dept": dept, "better": better,
                     "base": b, "incident": x, "delta": [round(v, 4) if v is not None else None for v in d],
                     "threshold": round(thr, 4), "first_off_day": first, "peak_day": peak_day,
                     "peak_delta": round(peak, 4), "recovered_day": recovered,
                     "recovery_days": (recovered - end_day) if recovered is not None else None,
                     "cumulative_delta": round(sum(v for v in d if v is not None), 2)})
    # propagation : graphe causal + écart de volume d'événements par département
    ca = inc_run["causal"]
    div_first = {}
    timeline = []
    for day in range(days):
        bd, xd = base["day_dept"].get(day, {}), inc_run["day_dept"].get(day, {})
        divergent = []
        for dept in DEPTS:
            a, c = bd.get(dept, 0), xd.get(dept, 0)
            if abs(c - a) > max(10 * scale, 0.15 * a):
                divergent.append(dept)
                div_first.setdefault(dept, day)
        cd = ca.get("per_day_dept", {}).get(day, {})
        capp = ca.get("per_day_app", {}).get(day, {})
        if cd or divergent or off_by_day.get(day):
            timeline.append({"day": day, "departments": cd, "components": capp, "divergent_departments": divergent,
                             "kpis_off": off_by_day.get(day, [])})
    fd, fa = ca.get("first_dept", {}), ca.get("first_app", {})
    depts = []
    for dept in DEPTS:
        days_ = [x for x in (fd.get(dept), div_first.get(dept)) if x is not None]
        if not days_:
            continue
        via = "+".join(v for v, ok in (("causal", dept in fd), ("écart", dept in div_first)) if ok)
        n = sum(v.get(dept, 0) for v in ca.get("per_day_dept", {}).values())
        depts.append({"id": dept, "first_day": min(days_), "events": n, "via": via})
    depts.sort(key=lambda x: (x["first_day"], -x["events"]))
    comps = []
    for app, first in fa.items():
        n = sum(v.get(app, 0) for v in ca.get("per_day_app", {}).values())
        comps.append({"id": app, "first_day": first, "events": n})
    for day in range(days):
        ba, xa = base["day_app"].get(day, {}), inc_run["day_app"].get(day, {})
        for app in set(ba) | set(xa):
            if app not in {c["id"] for c in comps} and abs(xa.get(app, 0) - ba.get(app, 0)) > max(10 * scale, 0.15 * ba.get(app, 0)):
                comps.append({"id": app, "first_day": day, "events": 0, "via": "écart"})
    comps.sort(key=lambda x: (x["first_day"], -x["events"]))
    went_off = [k for k in kpis if k["first_off_day"] is not None]
    not_rec = [k["id"] for k in went_off if k["recovered_day"] is None]
    rec_days = [k["recovered_day"] for k in went_off if k["recovered_day"] is not None]
    recovery = {"incident_end_day": end_day,
                "recovered_day": max(rec_days) if went_off and not not_rec else None,
                "recovery_days": (max(rec_days) - end_day) if went_off and not not_rec else None,
                "not_recovered": not_rec}
    chain = [{**c, "ts": _ts(inc_run["start"], c.pop("ts_min"))} for c in [dict(x) for x in ca.get("chain", [])]]
    prop = {"caused_events": ca.get("caused_events", 0), "max_depth": ca.get("max_depth", 0),
            "by_type": ca.get("by_type", {}), "components": comps, "departments": depts,
            "timeline": timeline, "chain_example": chain}
    return {"kpis": kpis, "propagation": prop, "recovery": recovery}


def _fmtv(v, unit):
    if unit == "%":
        return f"{v * 100:+.1f} pt".replace(".", ",")
    if unit in ("cmd", "lignes", "colis", "tickets", "clients") or abs(v) >= 100:
        return f"{v:+,.0f}".replace(",", " ") + (f" {unit}" if unit else "")
    return f"{v:+.2f}".replace(".", ",") + (f" {unit}" if unit else "")


def observations(res: dict) -> list[str]:
    inc, prop, rec = res["incident"], res["propagation"], res["recovery"]
    o = [f"Incident « {inc['label']} »{' sur ' + inc['target'] if inc.get('target') else ''} du jour {inc['start_day']} "
         f"au jour {rec['incident_end_day']} ; comparaison avec la même graine sans incident ({res['days']} jours, profil {res['profile']})."]
    if prop["caused_events"]:
        o.append(f"Graphe causal : {prop['caused_events']} événements descendent directement de l'incident, sur "
                 f"{prop['max_depth']} niveaux de causalité ; types les plus fréquents : "
                 + ", ".join(f"{t} ({n})" for t, n in [x for x in prop["by_type"].items() if not x[0].startswith("incident.")][:3]) + "."
                 + (" Le journal ne relie directement à l'incident que ses premiers effets ; la suite passe par l'état "
                    "(stock, files, délais) et se lit dans les écarts." if prop["max_depth"] <= 2 else ""))
    else:
        o.append("Aucun événement n'est rattaché causalement à l'incident dans le journal : ses effets passent par "
                 "l'état (capacité, stock, délais) et se lisent dans les écarts ci-dessous — c'est le cas typique "
                 "d'une cause invisible dans les données.")
    if prop["departments"]:
        o.append("Ordre d'atteinte des départements : " + " → ".join(
            f"{d['id']} (j{d['first_day']}, {d['via']})" for d in prop["departments"]) + ".")
    offs = sorted([k for k in res["kpis"] if k["first_off_day"] is not None], key=lambda k: k["first_off_day"])
    if offs:
        o.append("Indicateurs qui s'écartent, dans l'ordre : " + " ; ".join(
            f"{k['label'].lower()} dès j{k['first_off_day']} (pic {_fmtv(k['peak_delta'], k['unit'])} à j{k['peak_day']})"
            for k in offs[:6]) + ".")
        lag = offs[-1]["first_off_day"] - inc["start_day"] if offs else 0
        if lag >= 3:
            o.append(f"Le dernier indicateur touché ne bouge que {lag} jours après le début de l'incident : "
                     "plus on s'éloigne de la cause, plus l'effet est tardif.")
    else:
        o.append("Aucun indicateur suivi ne dépasse son seuil : le système a absorbé l'incident (marges suffisantes), "
                 "ou l'incident était trop faible pour se distinguer du fonctionnement normal.")
    if rec["recovered_day"] is not None:
        o.append(f"Retour à la normale de tous les indicateurs au jour {rec['recovered_day']}, soit {rec['recovery_days']} "
                 "jours après la fin de l'incident.")
    elif rec["not_recovered"]:
        labels = {k["id"]: k["label"].lower() for k in res["kpis"]}
        o.append("Pas de retour complet à la normale dans l'horizon simulé pour : " + ", ".join(labels[x] for x in rec["not_recovered"])
                 + ". Un incident court peut laisser une trace durable (clients perdus, stock déséquilibré).")
    return o


def run_incident(spec: dict, days: int = 45, seed: int = 42, profile: str = "decouverte",
                 overrides: dict | None = None, want_events: bool = False, save: bool = True) -> dict:
    if not 14 <= days <= 120:
        raise ValueError("days doit être compris entre 14 et 120")
    if profile == "standard" and days > 60:
        raise ValueError("profil standard limité à 60 jours pour les incidents (journal d'événements complet, deux runs)")
    if profile not in ("decouverte", "standard"):
        raise ValueError("profil decouverte ou standard")
    inc = normalize(spec)
    if not 1 <= inc["start_day"] <= days - 7:
        raise ValueError("start_day doit laisser au moins 7 jours d'observation")
    ov = {**(overrides or {}), "profile": profile}
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=2) as ex:
        fb = ex.submit(_simulate, (ov, days, seed, None, want_events))
        fi = ex.submit(_simulate, (ov, days, seed, inc, want_events))
        base, run = fb.result(), fi.result()
    scale = 0.15 if profile == "decouverte" else 1.0
    cmp_ = compare(base, run, inc, days, scale)
    label = BY_KIND[inc["kind"]]["label"]
    key = json.dumps({"inc": inc, "days": days, "seed": seed, "profile": profile, "ov": overrides or {},
                      "v": ENGINE_VERSION, "m": model_fingerprint()}, sort_keys=True)
    res = {"format": FORMAT, "result_id": "incident-" + hashlib.sha256(key.encode()).hexdigest()[:10],
           "engine_version": ENGINE_VERSION, "created_at": datetime.now().isoformat(timespec="seconds"),
           "incident": {**inc, "label": label, "end_day": cmp_["recovery"]["incident_end_day"]},
           "days": days, "seed": seed, "profile": profile,
           "dates": [r["date"] for r in run["daily"]], **cmp_,
           "timings": {"wall_seconds": round(time.perf_counter() - t0, 2), "sim_seconds": base["seconds"] + run["seconds"]},
           "command": (f"uv run python -m datafactory.lab incident {inc['kind']}"
                       + (f" --target {inc['target']}" if inc.get("target") else "")
                       + f" --start-day {inc['start_day']} --hours {inc.get('hours')}"
                       + (f" --magnitude {inc['magnitude']}" if inc.get("magnitude") is not None else "")
                       + f" --days {days} --seed {seed} --profile {profile}"),
           "disclaimer": DISCLAIMER}
    res["observations"] = observations(res)
    if want_events:
        res["_raw"] = {"base": base, "run": run}
    if save:
        LAB_DIR.mkdir(parents=True, exist_ok=True)
        (LAB_DIR / f"{res['result_id']}.json").write_text(
            json.dumps({k: v for k, v in res.items() if k != "_raw"}, ensure_ascii=False), encoding="utf-8")
    return res


# ---------------------------------------------------------------------------
# Mode enquête
# ---------------------------------------------------------------------------

POOL = {
    "facile": [("supplier_delay", {"target": ["SUP-KES", "SUP-NOR"], "magnitude": 3.0, "hours": 336}),
               ("warehouse_capacity", {"target": ["W-BRV", "W-PSG", "W-CLM"], "magnitude": 0.4, "hours": 96}),
               ("carrier_capacity", {"target": ["W-BRV", "W-PSG", "W-CLM"], "magnitude": 0.4, "hours": 96}),
               ("app_down", {"target": ["WMS", "TMS", "OMS"], "hours": 10}),
               ("demand_spike", {"magnitude": 1.8, "hours": 96})],
}
POOL["normal"] = POOL["facile"] + [
    ("stock_block", {"target": ["JAR", "PLA", "CUI", "MAI"], "magnitude": 0.9, "hours": 168}),
    ("unplanned_campaign", {"magnitude": 2.0, "hours": 120}),
    ("forecast_bias", {"magnitude": 0.4, "hours": 336}),
    ("rule_change", {"magnitude": -1, "hours": 240}),
    ("app_slow", {"target": ["WMS"], "magnitude": 0.5, "hours": 48}),
    ("app_down", {"target": ["ERP", "HDK"], "hours": 24}),
    ("supplier_delay", {"target": ["SUP-VER", "SUP-LUM"], "magnitude": 2.5, "hours": 240}),
]

APP_MSG = {"OMS": "prise de commandes", "WMS": "scans d'entrepôt", "TMS": "enlèvements transporteur",
           "ERP": "transactions d'achat et de réception", "HDK": "traitements du service client",
           "CRM": "opérations marketing", "BI": "traitements décisionnels"}


def _logs(base, run, start: str, days: int) -> list[dict]:
    """Journaux de supervision : débit horaire de chaque application comparé à la référence habituelle,
    plus quelques alertes métier tirées des événements (retards annoncés, ruptures)."""
    logs = []
    bh, xh = base["hourly"], run["hourly"]
    for app in sorted(set(bh) | set(xh)):
        for h in range(days * 24):
            a, c = bh.get(app, {}).get(h, 0), xh.get(app, {}).get(h, 0)
            if a >= 5 and c <= 0.05 * a:
                logs.append({"ts_h": h, "app": app, "level": "ERROR", "message": f"{app} : aucun(e) {APP_MSG.get(app, 'opération')} depuis une heure (habituellement {a})"})
            elif a >= 8 and c < 0.7 * a:
                logs.append({"ts_h": h, "app": app, "level": "WARN", "message": f"{app} : débit de {APP_MSG.get(app, 'opérations')} réduit ({c} au lieu de ≈ {a})"})
            elif a >= 8 and c > 1.6 * a:
                logs.append({"ts_h": h, "app": app, "level": "INFO", "message": f"{app} : activité inhabituelle ({c} au lieu de ≈ {a})"})
    ht = run.get("hourly_types", {})
    for typ, lvl, msg in (("po.delayed", "WARN", "ERP : retard annoncé sur un bon d'achat"),
                          ("order.backordered", "WARN", "WMS : commande en attente de stock"),
                          ("demand.lost", "INFO", "OMS : commandes non abouties (clients perdus)")):
        bt = base.get("hourly_types", {}).get(typ, {})
        for h, n in ht.get(typ, {}).items():
            if n > max(2, 2 * bt.get(h, 0)):
                logs.append({"ts_h": int(h), "app": msg.split(" ")[0], "level": lvl, "message": f"{msg} ({n} dans l'heure)"})
    logs.sort(key=lambda x: (x["ts_h"], x["app"]))
    for lg in logs:
        lg["ts"] = _ts(start, lg.pop("ts_h") * 60)
        lg["day"] = lg["ts"][:10]
    return logs


def _briefing(res) -> str:
    offs = [k for k in res["kpis"] if k["first_off_day"] is not None]
    if not offs:
        return ("Rien d'alarmant dans les tableaux de bord, et pourtant l'équipe a signalé « quelque chose d'étrange » "
                "pendant la période. Trouvez ce qui s'est passé.")
    worst = max(offs, key=lambda k: abs(k["peak_delta"]) / (k["threshold"] or 1))
    d = res["dates"][worst["peak_day"]]
    return (f"Le {d}, l'indicateur « {worst['label'].lower()} » s'écarte nettement de ce qui était attendu "
            f"({_fmtv(worst['peak_delta'], worst['unit'])}). La direction veut savoir ce qui s'est passé, où, et depuis "
            "quand. Vous disposez des indicateurs, des files d'attente, des événements et des journaux applicatifs.")


def create_investigation(seed: int | None = None, profile: str = "decouverte", difficulty: str = "normal") -> dict:
    if difficulty not in POOL:
        raise ValueError("difficulty : facile ou normal")
    seed = int(seed if seed is not None else random.SystemRandom().randrange(1, 10 ** 6))
    rnd = random.Random(seed)
    kind, tmpl = rnd.choice(POOL[difficulty])
    spec = {"kind": kind, **{k: (rnd.choice(v) if isinstance(v, list) else v) for k, v in tmpl.items()}}
    spec["start_day"] = rnd.randint(10, 18)
    days = 35
    res = run_incident(spec, days=days, seed=seed, profile=profile, want_events=True, save=False)
    raw = res.pop("_raw")
    iid = "enq-" + hashlib.sha256(f"{seed}|{profile}|{difficulty}|{ENGINE_VERSION}".encode()).hexdigest()[:10]
    c = BY_KIND[kind]
    public = {"investigation_id": iid, "created_at": datetime.now().isoformat(timespec="seconds"), "status": "open",
              "attempts": 0, "seed": seed, "profile": profile, "difficulty": difficulty, "days": days,
              "observation_day": days - 1, "briefing": _briefing(res), "clues": ["kpis", "queues", "events", "logs"],
              "answer_schema": {"kinds": [{"kind": x["kind"], "label": x["label"]} for x in CATALOGUE],
                                "targets": {x["kind"]: [t["id"] for t in x["targets"]] for x in CATALOGUE if x["targets"]}},
              "engine_version": ENGINE_VERSION}
    B, R = raw["base"]["daily"], raw["run"]["daily"]
    clues = {
        "kpis": {"days": res["dates"], "series": {k["id"]: {"label": k["label"], "unit": k["unit"], "observed": k["incident"],
                                                            "expected": k["base"]} for k in res["kpis"]}},
        "queues": {"days": res["dates"], "series": {
            **{f"backlog_lines_{w}": [r["backlog_lines_" + w] for r in R] for w in WAREHOUSES},
            **{f"recv_queue_{w}": [r["recv_queue_" + w] for r in R] for w in WAREHOUSES},
            **{f"carrier_left_{w}": [r["carrier_left_" + w] for r in R] for w in WAREHOUSES},
            "backorders": [r["backorders"] for r in R], "tickets_open": [r["tickets_open"] for r in R]}},
        "logs": _logs(raw["base"], raw["run"], raw["run"]["start"], days),
    }
    start = raw["run"]["start"]
    counts = defaultdict(Counter)
    evs = []
    for (eid, ts, typ, ent_id, dept, app, data) in raw["run"]["events"]:
        d = _ts(start, ts)[:10]
        counts[d][typ] += 1
        evs.append([eid, _ts(start, ts), typ, dept, app, ent_id, data])
    clues["events_counts"] = {d: dict(c) for d, c in counts.items()}
    solution = {"incident": res["incident"], "propagation": res["propagation"], "recovery": res["recovery"],
                "observations": res["observations"], "mechanism": c["mechanism"], "command": res["command"]}
    INV_DIR.mkdir(parents=True, exist_ok=True)
    (INV_DIR / f"{iid}.json").write_text(json.dumps({**public, "clue_data": clues}, ensure_ascii=False), encoding="utf-8")
    (INV_DIR / f"{iid}.events.json").write_text(json.dumps(evs, ensure_ascii=False), encoding="utf-8")
    (INV_DIR / f"{iid}.solution.json").write_text(json.dumps(solution, ensure_ascii=False), encoding="utf-8")
    return public


def _load(iid: str) -> dict:
    if "/" in iid or ".." in iid:
        raise ValueError("identifiant invalide")
    return json.loads((INV_DIR / f"{iid}.json").read_text(encoding="utf-8"))


def _save(doc: dict):
    (INV_DIR / f"{doc['investigation_id']}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def get_investigation(iid: str) -> dict:
    d = _load(iid)
    return {k: v for k, v in d.items() if k != "clue_data"}


def clue(iid: str, kind: str, day: str | None = None, type_: str | None = None, app: str | None = None,
         limit: int = 200) -> dict:
    d = _load(iid)
    cd = d["clue_data"]
    if kind in ("kpis", "queues"):
        return cd[kind]
    if kind == "logs":
        logs = [x for x in cd["logs"] if (not app or x["app"] == app) and (not day or x["day"] == day)]
        return {"logs": logs[:max(1, min(limit, 2000))], "total": len(logs)}
    if kind == "events":
        evs = json.loads((INV_DIR / f"{iid}.events.json").read_text(encoding="utf-8"))
        sel = [e for e in evs if (not day or e[1][:10] == day) and (not type_ or e[2] == type_) and (not app or e[4] == app)]
        lim = max(1, min(limit, 1000))
        return {"counts_by_day_type": cd["events_counts"], "total": len(sel),
                "events": [{"id": e[0], "ts": e[1], "type": e[2], "dept": e[3], "app": e[4], "entity_id": e[5], "data": e[6]}
                           for e in sel[:lim]]}
    raise ValueError("indice inconnu : kpis, queues, events ou logs")


def answer(iid: str, kind: str, target: str | None = None, start_day: int | None = None) -> dict:
    d = _load(iid)
    sol = json.loads((INV_DIR / f"{iid}.solution.json").read_text(encoding="utf-8"))
    inc = sol["incident"]
    checks = {"kind": kind == inc["kind"]}
    if inc.get("target"):
        checks["target"] = target == inc["target"]
    checks["start_day"] = start_day is not None and abs(int(start_day) - inc["start_day"]) <= 2
    correct = all(checks.values())
    d["attempts"] += 1
    d["status"] = "answered"
    _save(d)
    if correct:
        fb = "Diagnostic exact : la cause, le lieu et le moment sont justes."
    elif checks["kind"]:
        fb = "Bonne nature d'incident, mais " + " et ".join(
            x for x, ok in (("pas la bonne cible", checks.get("target", True)), ("pas le bon moment (±2 jours)", checks["start_day"])) if not ok) + "."
    else:
        fb = (f"Ce n'était pas « {BY_KIND.get(kind, {}).get('label', kind)} ». Relisez l'ordre dans lequel les "
              "indicateurs se sont écartés : le premier touché est souvent le plus proche de la cause.")
    return {"correct": correct, "checks": checks, "feedback": fb, "solution": inc, "explanation": sol["mechanism"],
            "observations": sol["observations"], "propagation": sol["propagation"], "attempts": d["attempts"]}


def solution(iid: str) -> dict:
    d = _load(iid)
    d["status"] = "revealed"
    _save(d)
    return json.loads((INV_DIR / f"{iid}.solution.json").read_text(encoding="utf-8"))


def list_investigations() -> list[dict]:
    out = []
    if INV_DIR.exists():
        for p in sorted(INV_DIR.glob("enq-*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.name.count(".") > 1:
                continue
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            out.append({"investigation_id": d["investigation_id"], "created_at": d["created_at"], "status": d["status"],
                        "difficulty": d.get("difficulty"), "attempts": d.get("attempts", 0)})
    return out
