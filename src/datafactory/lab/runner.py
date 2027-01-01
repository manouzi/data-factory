"""Exécution d'expériences comparées : scénarios × réplications, résumés statistiques.

Principe
--------
Une expérience compare une *base* et des *variantes*. Chaque scénario est simulé sur
plusieurs graines ; **les mêmes graines servent à tous les scénarios** (nombres aléatoires
communs). On compare donc, graine par graine, deux futurs qui ne diffèrent que par la
décision étudiée : l'écart apparié (variante − base, graine par graine) a une variance bien
plus faible que l'écart de deux moyennes indépendantes. C'est ce qui permet de conclure avec
5 réplications là où il en faudrait des dizaines.

Fenêtre d'observation : les indicateurs sont calculés sur les jours [warmup, days[ ; les
premiers jours (démarrage, stock initial théorique) sont exclus.

Intervalle de confiance à 95 % : t de Student à n−1 degrés de liberté, sur les valeurs par
graine (ou sur les écarts appariés). Il mesure l'incertitude *de la simulation* (le bruit
des tirages), pas la justesse du modèle : un IC étroit ne rend pas un modèle vrai.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..sim.engine import Simulation
from ..sim.model import ROOT
from ..sim.params import ENGINE_VERSION

LAB_DIR = ROOT / "runs" / "lab"
MAX_WORKERS = 4          # CONTRATS §7 : au plus 4 simulations en parallèle
FORMAT = "datafactory.lab.result/1"
DISCLAIMER = ("Simulation fictive : ces chiffres illustrent des mécanismes dans un modèle simplifié "
              "d'une entreprise imaginaire. Ce ne sont ni des prévisions ni des vérités économiques.")

# t de Student bilatéral à 95 % (df = 1..30) ; au-delà, 1,96
_T95 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
        2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
        2.045, 2.042]


def t95(df: int) -> float:
    return _T95[df - 1] if 1 <= df <= 30 else 1.96


def mean_ci(values: list[float]) -> dict:
    """Moyenne et demi-largeur de l'IC95 (None si une seule valeur)."""
    vals = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if not vals:
        return {"mean": None, "ci95": None, "n": 0}
    m = statistics.fmean(vals)
    if len(vals) < 2:
        return {"mean": m, "ci95": None, "n": len(vals)}
    sd = statistics.stdev(vals)
    return {"mean": m, "ci95": t95(len(vals) - 1) * sd / math.sqrt(len(vals)), "n": len(vals)}


# ---------------------------------------------------------------------------
# Indicateurs du laboratoire
# ---------------------------------------------------------------------------

WAREHOUSES = ("W-BRV", "W-PSG", "W-CLM")


def _s(rows, k):
    return sum((r.get(k) or 0) for r in rows)


def _ratio(a, b):
    return a / b if b else None


CUSTOMER_LIFE_YEARS = 2.0   # durée de vie moyenne d'un client, hypothèse documentée (attrition ≈ 50 %/an)


def customer_value(rows) -> float:
    """Valeur d'un client = marge brute annuelle moyenne par client actif × durée de vie moyenne."""
    act = [r["active_customers"] for r in rows if r.get("active_customers")]
    if not rows or not act:
        return 0.0
    per_day = _s(rows, "gross_margin") / len(rows) / statistics.fmean(act)
    return per_day * 365 * CUSTOMER_LIFE_YEARS


def _var(xs):
    return statistics.pvariance(xs) if len(xs) > 1 else 0.0


def bullwhip(rows, bucket: int = 1) -> float | None:
    """Rapport de variances commandes fournisseurs / demande, moyenné sur les fournisseurs.
    bucket = 7 : mêmes calculs sur des semaines (neutralise le simple regroupement des commandes)."""
    sups = sorted({k[len("po_units_"):] for k in rows[0] if k.startswith("po_units_")}) if rows else []
    ratios = []
    for s in sups:
        po = [r["po_units_" + s] for r in rows]
        de = [r["demand_units_" + s] for r in rows]
        if bucket > 1:
            n = len(po) // bucket
            po = [sum(po[i * bucket:(i + 1) * bucket]) for i in range(n)]
            de = [sum(de[i * bucket:(i + 1) * bucket]) for i in range(n)]
        vd = _var(de)
        if vd > 0:
            ratios.append(_var(po) / vd)
    return statistics.fmean(ratios) if ratios else None


def _max_util(rows):
    vals = []
    for w in WAREHOUSES:
        c = _s(rows, "pick_cap_" + w)
        if c:
            vals.append(_s(rows, "pick_used_" + w) / c)
    return max(vals) if vals else None


def _lever_reversals(rows, key):
    """Nombre de changements de sens d'un levier (oscillation des décisions)."""
    xs = [r.get(key) for r in rows if r.get(key) is not None]
    d = [b - a for a, b in zip(xs, xs[1:]) if abs(b - a) > 1e-9]
    return sum(1 for a, b in zip(d, d[1:]) if a * b < 0)


# id → (libellé, unité, département, sens souhaitable, fonction(rows) → valeur)
# sens : +1 plus c'est haut mieux c'est, −1 l'inverse, 0 neutre (descriptif)
KPIS: dict[str, tuple[str, str, str, int, Callable]] = {
    # Direction générale
    "op_profit": ("Résultat opérationnel cumulé", "ƒ", "DG", +1, lambda R: _s(R, "op_profit")),
    "op_margin": ("Marge opérationnelle", "%", "DG", +1, lambda R: _ratio(_s(R, "op_profit"), _s(R, "revenue"))),
    # valeur du parc clients (A5, critique cycle 2, P6) : un client perdu emporte sa marge future
    "customer_value_lost": ("Valeur des clients perdus (marge brute annuelle × 2 ans)", "ƒ", "MKT", -1,
                            lambda R: _s(R, "churned") * customer_value(R)),
    "economic_result": ("Résultat économique (résultat − valeur des clients perdus)", "ƒ", "DG", +1,
                        lambda R: _s(R, "op_profit") - _s(R, "churned") * customer_value(R)),
    "otd_rate": ("Ponctualité des livraisons", "%", "DG", +1, lambda R: _ratio(_s(R, "on_time"), _s(R, "delivered"))),
    "late_days_per_late": ("Retard moyen des commandes en retard", "j", "DG", -1,
                           lambda R: _ratio(_s(R, "late_days_sum"), _s(R, "late"))),
    "otd_published_j1": ("Ponctualité selon une définition erronée (J+1 compté à l'heure)", "%", "DG", +1,
                         lambda R: _ratio(_s(R, "on_time") + _s(R, "late1"), _s(R, "delivered"))),
    "late_days_per_order": ("Jours de retard par commande livrée", "j", "DG", -1,
                            lambda R: _ratio(_s(R, "late_days_sum"), _s(R, "delivered"))),
    # Commerce
    "revenue": ("Chiffre d'affaires expédié", "ƒ", "COM", +1, lambda R: _s(R, "revenue")),
    "orders": ("Commandes reçues", "cmd", "COM", +1, lambda R: _s(R, "orders")),
    "avg_basket": ("Panier moyen", "ƒ", "COM", +1, lambda R: _ratio(_s(R, "order_value"), _s(R, "orders"))),
    "cancelled": ("Commandes annulées (attente de stock)", "cmd", "COM", -1, lambda R: _s(R, "cancelled")),
    # Marketing
    "active_customers": ("Clients actifs (fin)", "clients", "MKT", +1, lambda R: R[-1]["active_customers"]),
    "churned": ("Clients perdus", "clients", "MKT", -1, lambda R: _s(R, "churned")),
    "satisfaction": ("Satisfaction (fin)", "0–1", "MKT", +1, lambda R: R[-1]["satisfaction"]),
    "marketing_cost": ("Dépenses marketing", "ƒ", "MKT", -1, lambda R: _s(R, "marketing")),
    # Approvisionnement
    "fill_rate": ("Taux de service (1re affectation)", "%", "APR", +1,
                  lambda R: _ratio(_s(R, "allocated_first"), _s(R, "alloc_first_attempts"))),
    "stock_days": ("Jours de stock (moyenne)", "j", "APR", 0,
                   lambda R: statistics.fmean([r["stock_days"] for r in R if r["stock_days"] is not None] or [0])),
    "backorders": ("Commandes en attente de stock (moyenne)", "cmd", "APR", -1,
                   lambda R: statistics.fmean([r["backorders"] for r in R])),
    "bullwhip": ("Coup de fouet (variance commandes / demande, jour)", "×", "APR", -1, lambda R: bullwhip(R, 1)),
    "bullwhip_week": ("Coup de fouet (par semaine)", "×", "APR", -1, lambda R: bullwhip(R, 7)),
    # Logistique
    "cost_per_parcel": ("Coût logistique par colis", "ƒ", "LOG", -1,
                        lambda R: _ratio(_s(R, "logistics_cost"), _s(R, "shipped"))),
    "pick_util_max": ("Utilisation de la préparation (entrepôt le plus chargé)", "%", "LOG", 0, _max_util),
    "backlog_lines": ("Lignes en attente de préparation (moyenne)", "lignes", "LOG", -1,
                      lambda R: statistics.fmean([sum(r["backlog_lines_" + w] for w in WAREHOUSES) for r in R])),
    "carrier_left": ("Colis prêts laissés faute de transporteur", "colis", "LOG", -1,
                     lambda R: sum(_s(R, "carrier_left_" + w) for w in WAREHOUSES)),
    "carrier_util_max": ("Utilisation du transporteur (entrepôt le plus chargé)", "%", "LOG", 0,
                         lambda R: max((_s(R, "carrier_used_" + w) / _s(R, "carrier_cap_" + w)) if _s(R, "carrier_cap_" + w)
                                       else 0 for w in WAREHOUSES)),
    "recv_util_max": ("Utilisation de la réception (max)", "%", "LOG", 0,
                      lambda R: max(statistics.fmean([r["recv_util_" + w] or 0 for r in R]) for w in WAREHOUSES)),
    # Service client
    "tickets": ("Réclamations ouvertes", "tickets", "SAV", -1, lambda R: _s(R, "tickets")),
    "response_hours": ("Délai de première réponse", "h", "SAV", -1,
                       lambda R: _ratio(_s(R, "response_h_sum"), _s(R, "tickets_answered"))),
    "resolution_hours": ("Délai de résolution réelle (depuis la 1re réclamation)", "h", "SAV", -1,
                         lambda R: _ratio(_s(R, "resolution_h_sum"), _s(R, "tickets_resolved"))),
    "tickets_unresolved": ("Tickets clos sans résolution", "tickets", "SAV", -1, lambda R: _s(R, "tickets_unresolved")),
    "cs_util": ("Utilisation du service client", "%", "SAV", 0,
                lambda R: _ratio(_s(R, "tickets_resolved") + _s(R, "tickets_unresolved"), _s(R, "cs_capacity"))),
    "tickets_open": ("Tickets en attente (fin)", "tickets", "SAV", -1, lambda R: R[-1]["tickets_open"]),
    "refunds": ("Remboursements et gestes", "ƒ", "SAV", -1, lambda R: _s(R, "refunds")),
    # Ressources humaines
    "staff_cost": ("Coût du personnel (entrepôts + service client)", "ƒ", "RH", 0,
                   lambda R: _s(R, "staff") + _s(R, "temp") + _s(R, "cs")),
    "temp_cost": ("Coût de l'intérim", "ƒ", "RH", -1, lambda R: _s(R, "temp")),
    # Pilotage (descriptif)
    "pick_lever_reversals": ("Revirements des effectifs de préparation", "nb", "DG", -1,
                             lambda R: sum(_lever_reversals(R, "lever_pick_" + w) for w in WAREHOUSES)),
    "pick_lever_peak": ("Pic du levier de préparation (max)", "×", "DG", 0,
                        lambda R: max(max(r["lever_pick_" + w] for r in R) for w in WAREHOUSES)),
    "backlog_peak": ("Pic de lignes en attente de préparation", "lignes", "LOG", -1,
                     lambda R: max(sum(r["backlog_lines_" + w] for w in WAREHOUSES) for r in R)),
    "pick_lever_range": ("Amplitude du levier de préparation (max − min)", "×", "DG", -1,
                         lambda R: max(max(r["lever_pick_" + w] for r in R) - min(r["lever_pick_" + w] for r in R)
                                       for w in WAREHOUSES)),
}

DEPARTMENTS = ["DG", "COM", "MKT", "APR", "LOG", "SAV", "RH"]

# séries quotidiennes conservées (moyenne des réplications) : nom → fonction(row)
SERIES: dict[str, Callable[[dict], Any]] = {
    # champs bruts attendus par la vue laboratoire de A4 (web/app, agrégation sur les sommes)
    **{k: (lambda k: lambda r: r.get(k))(k) for k in (
        "delivered", "on_time", "rejected", "allocated_first", "logistics_cost", "tickets_answered",
        "response_h_sum", "backlog_orders", "op_margin_7d")},
    "orders": lambda r: r["orders"],
    "shipped": lambda r: r["shipped"],
    "revenue": lambda r: r["revenue"],
    "op_profit": lambda r: r["op_profit"],
    "otd_rate": lambda r: r["otd_rate"],
    "fill_rate": lambda r: r["fill_rate"],
    "backorders": lambda r: r["backorders"],
    "backlog_lines": lambda r: sum(r["backlog_lines_" + w] for w in WAREHOUSES),
    "pick_util_W-BRV": lambda r: r["pick_util_W-BRV"],
    "pick_util_W-PSG": lambda r: r["pick_util_W-PSG"],
    "pick_util_W-CLM": lambda r: r["pick_util_W-CLM"],
    "carrier_left": lambda r: sum(r["carrier_left_" + w] for w in WAREHOUSES),
    "carrier_util": lambda r: _ratio(sum(r["carrier_used_" + w] for w in WAREHOUSES),
                                     sum(r["carrier_cap_" + w] for w in WAREHOUSES)),
    "recv_queue": lambda r: sum(r["recv_queue_" + w] for w in WAREHOUSES),
    "stock_days": lambda r: r["stock_days"],
    "stock_units": lambda r: r["stock_units"],
    "tickets": lambda r: r["tickets"],
    "tickets_open": lambda r: r["tickets_open"],
    "response_hours": lambda r: r["response_hours"],
    "tickets_unresolved": lambda r: r["tickets_unresolved"],
    "resolution_hours": lambda r: r["resolution_hours"],
    "active_customers": lambda r: r["active_customers"],
    "satisfaction": lambda r: r["satisfaction"],
    "churned": lambda r: r["churned"],
    "po_units": lambda r: r["po_units"],
    "demand_units": lambda r: r["demand_units"],
    "lever_pick_W-BRV": lambda r: r["lever_pick_W-BRV"],
    "lever_pick_W-PSG": lambda r: r["lever_pick_W-PSG"],
    "lever_z": lambda r: r["lever_z"],
    "lever_cs_rush": lambda r: r["lever_cs_rush"],
    "cost_per_parcel": lambda r: _ratio(r["logistics_cost"], r["shipped"]),
}


def kpi_values(rows: list[dict]) -> dict[str, float | None]:
    out = {}
    for k, (_, _, _, _, fn) in KPIS.items():
        try:
            v = fn(rows)
        except (ZeroDivisionError, ValueError, KeyError, statistics.StatisticsError):
            v = None
        out[k] = None if v is None else float(v)
    return out


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def _simulate(task: tuple) -> dict:
    """Une simulation (exécutée dans un processus de travail)."""
    idx, rep, overrides, days, seed, warmup, windows = task
    t = time.perf_counter()
    sim = Simulation({**overrides, "seed": seed, "record_events": False})
    sim.run_days(days)
    rows = sim.daily
    win = rows[warmup:]
    series = {k: [fn(r) for r in rows] for k, fn in SERIES.items()}
    decisions = [{k: d[k] for k in ("day", "measured_day", "dept", "target", "action", "reason")} for d in sim.decisions]
    by_window = {name: kpi_values(rows[a:b]) for name, (a, b) in (windows or {}).items()}
    return {"idx": idx, "rep": rep, "seed": seed, "kpis": kpi_values(win), "series": series,
            "by_window": by_window, "decisions": decisions, "dates": [r["date"] for r in rows],
            "seconds": time.perf_counter() - t}


def model_fingerprint() -> str:
    """Empreinte du modèle : version du moteur + fiche d'entreprise + paramètres par défaut. Deux résultats de même
    identifiant viennent ainsi du même modèle (en cycle 2, un recalibrage de company.yaml à version égale
    réutilisait des résultats périmés)."""
    from ..sim.params import DEFAULTS
    comp = (ROOT / "companies" / "ostral" / "company.yaml").read_bytes()
    blob = ENGINE_VERSION.encode() + comp + json.dumps(DEFAULTS, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def result_id_for(spec: dict) -> str:
    blob = json.dumps({"engine": ENGINE_VERSION, "model": model_fingerprint(), **spec}, sort_keys=True,
                      ensure_ascii=False, default=str)
    return f"{spec.get('experiment') or 'cmp'}-{hashlib.sha256(blob.encode()).hexdigest()[:10]}"


def _mean_series(list_of_lists: list[list]) -> list:
    out = []
    for vals in zip(*list_of_lists):
        v = [x for x in vals if x is not None]
        out.append(round(statistics.fmean(v), 4) if v else None)
    return out


def run_comparison(base: dict, variants: list[dict], days: int = 60, seed: int = 42, replications: int = 5,
                   warmup: int = 7, profile: str = "decouverte", experiment: str | None = None,
                   params: dict | None = None, workers: int | None = None, save: bool = True,
                   windows: dict[str, tuple[int, int]] | None = None,
                   progress: Callable[[int, int], None] | None = None) -> dict:
    """Simule base + variantes sur `replications` graines communes et résume.

    base / variantes : {"name": str, "label": str (facultatif), "overrides": {…}}.
    windows : fenêtres d'observation supplémentaires {nom: (jour_début, jour_fin)} (ex. court / long terme).
    Retourne le résultat (format datafactory.lab.result/1) et l'écrit dans runs/lab/<result_id>.json.
    """
    if not 1 <= replications <= 30:
        raise ValueError("replications doit être compris entre 1 et 30")
    if not 7 <= days <= 365:
        raise ValueError("days doit être compris entre 7 et 365")
    if profile == "avance" and days > 90:
        raise ValueError("profil avancé limité à 90 jours (CONTRATS §7)")
    warmup = max(0, min(warmup, days - 7))
    scenarios = [base, *variants]
    names = [s["name"] for s in scenarios]
    if len(set(names)) != len(names):
        raise ValueError("noms de scénarios en double")
    seeds = [seed + i for i in range(replications)]
    windows = {k: (max(0, int(a)), min(days, int(b))) for k, (a, b) in (windows or {}).items()}
    spec = {"experiment": experiment, "params": params or {}, "days": days, "warmup": warmup, "profile": profile,
            "seeds": seeds, "windows": windows, "scenarios": [{"name": s["name"], "overrides": s.get("overrides", {})} for s in scenarios]}
    rid = result_id_for(spec)
    tasks = [(i, r, {**s.get("overrides", {}), "profile": profile}, days, sd, warmup, windows)
             for i, s in enumerate(scenarios) for r, sd in enumerate(seeds)]
    t0 = time.perf_counter()
    n_workers = min(MAX_WORKERS, workers or os.cpu_count() or 1, len(tasks))
    outs: list[dict] = []
    if n_workers <= 1:
        for k, t in enumerate(tasks):
            outs.append(_simulate(t))
            if progress:
                progress(k + 1, len(tasks))
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as ex:
            for k, o in enumerate(ex.map(_simulate, tasks)):
                outs.append(o)
                if progress:
                    progress(k + 1, len(tasks))
    wall = time.perf_counter() - t0
    by = {(o["idx"], o["rep"]): o for o in outs}

    res_scen = []
    for i, s in enumerate(scenarios):
        runs = [by[(i, r)] for r in range(replications)]
        summary = {}
        for k in KPIS:
            vals = [o["kpis"][k] for o in runs]
            summary[k] = {**mean_ci(vals), "values": vals}
        # écarts appariés à la base (même graine)
        if i > 0:
            for k in KPIS:
                d = [(o["kpis"][k] - b["kpis"][k]) if o["kpis"][k] is not None and b["kpis"][k] is not None else None
                     for o, b in zip(runs, [by[(0, r)] for r in range(replications)])]
                summary[k]["delta"] = mean_ci(d)
        base_runs = [by[(0, r)] for r in range(replications)]
        by_window = {}
        for wname in windows:
            wsum = {}
            for k in KPIS:
                vals = [o["by_window"][wname][k] for o in runs]
                wsum[k] = {**mean_ci(vals), "values": vals}
                if i > 0:
                    d = [(o["by_window"][wname][k] - b["by_window"][wname][k])
                         if o["by_window"][wname][k] is not None and b["by_window"][wname][k] is not None else None
                         for o, b in zip(runs, base_runs)]
                    wsum[k]["delta"] = mean_ci(d)
            by_window[wname] = wsum
        series_mean = {k: _mean_series([o["series"][k] for o in runs]) for k in SERIES}
        dates = runs[0]["dates"]
        daily = [{"day": d, "date": dates[d], **{k: series_mean[k][d] for k in SERIES}} for d in range(days)]
        res_scen.append({"name": s["name"], "label": s.get("label", s["name"]), "overrides": s.get("overrides", {}),
                         "summary": summary, "summary_by_window": by_window, "daily": daily,
                         "decisions_sample": runs[0]["decisions"][:60],
                         "decisions_count": statistics.fmean([len(o["decisions"]) for o in runs])})

    departments = departments_table(res_scen)
    result = {
        "format": FORMAT, "result_id": rid, "experiment": experiment, "params": params or {},
        "engine_version": ENGINE_VERSION, "model_fingerprint": model_fingerprint(), "created_at": datetime.now().isoformat(timespec="seconds"),
        "profile": profile, "days": days, "warmup": warmup, "seed": seed, "seeds": seeds,
        "windows": {k: list(v) for k, v in windows.items()},
        "replications": replications, "scenarios": res_scen, "departments": departments,
        "kpis": {k: {"label": v[0], "unit": v[1], "dept": v[2], "better": v[3]} for k, v in KPIS.items()},
        "observations": generic_observations(res_scen),
        "timings": {"wall_seconds": round(wall, 2), "sim_seconds": round(sum(o["seconds"] for o in outs), 2),
                    "workers": n_workers, "simulations": len(tasks)},
        "command": reproduce_command(experiment, params, days, seed, replications, profile),
        "disclaimer": DISCLAIMER,
    }
    if save:
        save_result(result)
    return result


def reproduce_command(experiment, params, days, seed, replications, profile) -> str:
    if experiment:
        ps = " ".join(f"--param {k}={json.dumps(v)}" for k, v in (params or {}).items())
        return f"uv run python -m datafactory.lab run {experiment} --seed {seed} --replications {replications} {ps}".strip()
    return f"POST /api/lab/compare (days={days}, seed={seed}, replications={replications}, profile={profile})"


def departments_table(scen: list[dict]) -> dict:
    """{département: {kpi: {label, unit, better, values:{scénario: moyenne}, delta:{variante: écart moyen},
    ci95:{variante: demi-IC de l'écart apparié}, rel:{variante: écart relatif}, significant:{variante: bool}}}}"""
    out = {d: {} for d in DEPARTMENTS}
    base = scen[0]
    for k, (label, unit, dept, better, _) in KPIS.items():
        e = {"label": label, "unit": unit, "better": better, "values": {}, "delta": {}, "ci95": {}, "rel": {},
             "significant": {}}
        for s in scen:
            e["values"][s["name"]] = s["summary"][k]["mean"]
        for s in scen[1:]:
            d = s["summary"][k].get("delta", {})
            e["delta"][s["name"]] = d.get("mean")
            e["ci95"][s["name"]] = d.get("ci95")
            b = base["summary"][k]["mean"]
            e["rel"][s["name"]] = (d["mean"] / abs(b)) if d.get("mean") is not None and b else None
            e["significant"][s["name"]] = significant(d)
        out[dept][k] = e
    return out


def significant(d: dict) -> bool:
    """Écart apparié distinguable du bruit : l'IC95 de l'écart n'inclut pas zéro."""
    if not d or d.get("mean") is None or d.get("ci95") is None:
        return False
    return abs(d["mean"]) > d["ci95"]


# ---------------------------------------------------------------------------
# Observations calculées
# ---------------------------------------------------------------------------

def fmt(v: float | None, unit: str) -> str:
    """Nombre au format français (espace fine pour les milliers, virgule décimale)."""
    if v is None:
        return "—"
    if unit == "%":
        s = f"{v * 100:.1f} %"
    elif unit == "ƒ" and abs(v) < 100:
        s = f"{v:.2f} ƒ"
    elif unit in ("ƒ", "cmd", "clients", "tickets", "colis", "lignes", "nb") or abs(v) >= 1000:
        s = f"{v:,.0f}".replace(",", " ")
        s += f" {unit}" if unit not in ("nb",) else ""
    elif unit == "0–1":
        s = f"{v:.3f}"
    else:
        s = f"{v:.2f} {unit}".strip()
    return s.replace(".", ",")


def fmt_delta(d: dict, unit: str) -> str:
    if not d or d.get("mean") is None:
        return "—"
    m, ci = d["mean"], d.get("ci95")
    if unit == "%":
        core = f"{m * 100:+.1f} pt"
        ci_s = f" ± {ci * 100:.1f}" if ci is not None else ""
    else:
        core = fmt(m, unit)
        core = ("+" if m > 0 else "") + core
        ci_s = f" ± {fmt(ci, unit)}" if ci is not None else ""
    return (core + ci_s).replace(".", ",")


def describe_delta(s: dict, k: str) -> str:
    label, unit, _, better, _ = KPIS[k]
    d = s["summary"][k].get("delta")
    if not d or d.get("mean") is None:
        return f"{label} : non mesurable."
    sig = significant(d)
    if not sig:
        return f"{label} : {fmt_delta(d, unit)} — écart non distinguable du bruit de simulation (IC95 contient 0)."
    sens = "hausse" if d["mean"] > 0 else "baisse"
    jug = ""
    if better:
        jug = " (favorable)" if d["mean"] * better > 0 else " (défavorable)"
    return f"{label} : {sens} de {fmt_delta(d, unit)}{jug}."


GENERIC_KPIS = ["op_profit", "otd_rate", "revenue", "churned", "tickets", "cost_per_parcel", "fill_rate"]


def generic_observations(scen: list[dict]) -> list[str]:
    obs = []
    for s in scen[1:]:
        parts = [describe_delta(s, k) for k in GENERIC_KPIS]
        sig = [k for k in GENERIC_KPIS if significant(s["summary"][k].get("delta"))]
        head = (f"« {s['label']} » par rapport à « {scen[0]['label']} » : "
                f"{len(sig)} indicateur(s) clé(s) sur {len(GENERIC_KPIS)} s'écartent nettement du bruit.")
        obs.append(head + " " + " ".join(parts))
    return obs


# ---------------------------------------------------------------------------
# Stockage
# ---------------------------------------------------------------------------

def save_result(result: dict) -> Path:
    LAB_DIR.mkdir(parents=True, exist_ok=True)
    p = LAB_DIR / f"{result['result_id']}.json"
    p.write_text(json.dumps(result, ensure_ascii=False, default=_json_default), encoding="utf-8")
    return p


def _json_default(o):
    if isinstance(o, float) and math.isnan(o):
        return None
    return str(o)


def load_result(result_id: str) -> dict:
    if "/" in result_id or ".." in result_id:
        raise ValueError("identifiant invalide")
    return json.loads((LAB_DIR / f"{result_id}.json").read_text(encoding="utf-8"))


def list_results() -> list[dict]:
    out = []
    if LAB_DIR.exists():
        for p in sorted(LAB_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            out.append({"result_id": r["result_id"], "experiment": r.get("experiment"), "created_at": r.get("created_at"),
                        "scenarios": [s["name"] for s in r["scenarios"]], "days": r["days"],
                        "replications": r["replications"], "profile": r["profile"], "params": r.get("params", {}),
                        "prediction": r.get("prediction")})
    return out
