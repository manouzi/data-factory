"""Enquêtes à cause cachée : symptômes neutres, diagnostic soumis, corrigé graduel.

Déroulé : `start` injecte un incident tiré au hasard dans un bac à sable (incidents.run_incident, mode caché).
L'apprenant ne voit que des symptômes d'analyste (contrôles en anomalie, tables, ampleur, KPI qui bougent).
Il soumet un diagnostic {kind, table, day} ; chaque champ est vérifié séparément. Tant qu'il se trompe :
1er essai faux → indice 1 (où chercher), 2e → indice 2 (que comparer), 3e → solution. Un diagnostic juste,
ou l'abandon (`reveal`), clôt l'enquête et ouvre le corrigé. L'état est dans `investigation.json`.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .common import load_run, now_iso, read_json, write_json

# table première touchée (clé normalisée : système__table, ou nom du modèle pour une erreur de transformation)
TABLES = {
    "donnees_manquantes": ["hdk__tickets"],
    "doublons": ["wms__stock_movements"],
    "changement_schema": ["erp__items"],
    "retard_alimentation": ["crm__customers"],
    "mauvaise_unite": ["oms__cdc_order_lines", "oms__order_lines"],
    "fuseau_horaire": ["oms__cdc_orders", "oms__cdc_order_lines", "oms__orders", "oms__order_changes"],
    "arrivee_tardive": ["tms__tracking_events"],
    "historisation_incorrecte": ["crm__customers"],
    "definition_incoherente": ["kpi_otd_rate"],
}
HINTS = {
    "donnees_manquantes": ("Cherchez du côté du Helpdesk (HDK).",
                           "Comparez, lot par lot, le nombre de fichiers et de lignes reçus aux mêmes jours des autres semaines."),
    "doublons": ("Cherchez du côté de l'entrepôt (WMS).",
                 "Comptez les sorties de stock par commande et rapprochez-les des expéditions de l'OMS ; regardez les identifiants."),
    "changement_schema": ("Cherchez du côté de l'ERP, référentiel articles.",
                          "Comparez les colonnes des exports reçus avant et après le jour suspect (journal d'ingestion, quarantaine)."),
    "retard_alimentation": ("Cherchez du côté du CRM.",
                            "Depuis quel lot les fiches clients n'arrivent-elles plus dans la couche brute ?"),
    "mauvaise_unite": ("Cherchez du côté de l'OMS, lignes de commande.",
                       "Comparez, article par article, les prix unitaires reçus avant et après le jour suspect."),
    "fuseau_horaire": ("Cherchez du côté de l'OMS, horodatages des transactions.",
                       "Pour les mêmes colis, comparez l'heure d'expédition de l'OMS et l'heure d'enlèvement du transporteur."),
    "arrivee_tardive": ("Cherchez du côté du transporteur (TMS).",
                        "Pour chaque fichier du transporteur, comparez sa date et le lot qui l'a chargé."),
    "historisation_incorrecte": ("Cherchez du côté du CRM.",
                                 "Comparez les départs de clients selon le flux d'événements et selon le CRM ; regardez les dates de mise à jour reçues."),
    "definition_incoherente": ("Aucune source n'est en cause : regardez les transformations.",
                               "Comparez le SQL de chaque indicateur à la version approuvée (sql/marts/kpi/_definitions.lock)."),
}
POINTS = {"kind": 50, "table": 30, "day": 20}
PENALTY = 10          # par essai supplémentaire
DAY_TOLERANCE = 1     # un horodatage décalé peut faire apparaître l'effet à J ± 1


def _dir(run_dir, iid: str) -> Path:
    if not re.match(r"^[\w.\-]{1,80}$", iid):
        raise KeyError("identifiant d'enquête invalide")
    d = load_run(run_dir).run_dir / "incidents" / iid
    if not (d / "enquete.json").exists():
        raise KeyError(f"enquête inconnue : {iid}")
    return d


def state(d: Path) -> dict:
    return read_json(d / "investigation.json") or {"status": "en_cours", "attempts": [], "hints": [], "score": None}


def options(run_dir) -> dict:
    """Ce qu'il faut pour remplir un diagnostic, sans rien révéler de l'enquête en cours."""
    from .incidents import CATALOG
    ri = load_run(run_dir)
    return {"kinds": [{"kind": k, "name": v["name"]} for k, v in sorted(CATALOG.items(), key=lambda x: x[1]["name"])],
            "tables": sorted({t for ts in TABLES.values() for t in ts} | {"oms__cdc_orders", "wms__pick_tasks", "erp__purchase_orders",
                                                                           "crm__satisfaction", "app__events", "fin__targets"}),
            "days": {"first": 0, "last": ri.days - 1, "start_date": ri.start.date().isoformat()},
            "scoring": {"points": POINTS, "penalty_per_extra_attempt": PENALTY, "day_tolerance": DAY_TOLERANCE}}


def start(run_dir, seed: int | None = None) -> dict:
    from .incidents import run_incident
    r = run_incident(run_dir, hidden=True, seed=seed)
    d = _dir(run_dir, r["incident_id"])
    write_json(d / "investigation.json", state(d))
    return view(run_dir, r["incident_id"])


def view(run_dir, iid: str) -> dict:
    d = _dir(run_dir, iid)
    st = state(d)
    out = {"investigation_id": iid, "symptoms": read_json(d / "enquete.json"), **st}
    if st["status"] != "en_cours":
        c = read_json(d / "corrige.json") or {}
        out["solution"] = {k: v for k, v in c.items() if k != "full_symptoms"}
    return out


def list_all(run_dir) -> dict:
    ri = load_run(run_dir)
    root = ri.run_dir / "incidents"
    items = []
    for d in sorted(root.glob("*")) if root.exists() else []:
        if (d / "enquete.json").exists():
            st = state(d)
            e = read_json(d / "enquete.json") or {}
            items.append({"investigation_id": d.name, "created_at": e.get("created_at"), "status": st["status"],
                          "attempts": len(st["attempts"]), "score": st["score"]})
    return {"investigations": items, "options": options(run_dir)}


def _norm_table(t: str | None) -> str:
    t = (t or "").strip().lower()
    t = t.split("/")[-1].removesuffix(".sql")
    t = t.split(".")[-1]
    return re.sub(r"^(raw_|stg_)", "", t)


def _to_day(v, start: date) -> int | None:
    if v is None or v == "":
        return None
    if isinstance(v, int) or (isinstance(v, str) and v.isdigit()):
        return int(v)
    try:
        return (date.fromisoformat(str(v)[:10]) - start).days
    except ValueError:
        return None


def answer(run_dir, iid: str, diagnosis: dict) -> dict:
    d = _dir(run_dir, iid)
    st = state(d)
    if st["status"] != "en_cours":
        return {**view(run_dir, iid), "message": "enquête close : le corrigé est disponible"}
    c = read_json(d / "corrige.json")
    ri = load_run(run_dir)
    day = _to_day(diagnosis.get("day"), ri.start.date())
    checks = {
        "kind": diagnosis.get("kind") == c["kind"],
        "table": _norm_table(diagnosis.get("table")) in TABLES[c["kind"]],
        "day": day is not None and abs(day - c["day"]) <= DAY_TOLERANCE,
    }
    n = len(st["attempts"]) + 1
    st["attempts"].append({"at": now_iso(), "diagnosis": {"kind": diagnosis.get("kind"), "table": diagnosis.get("table"),
                                                          "day": diagnosis.get("day")}, "checks": checks})
    out: dict = {"investigation_id": iid, "attempt": n, "checks": checks}
    if all(checks.values()):
        st["status"] = "résolu"
        st["score"] = max(0, sum(POINTS.values()) - PENALTY * (n - 1) - 5 * len(st["hints"]))
        out["message"] = "Diagnostic exact."
    elif n >= 3:
        st["status"] = "corrigé_donné"
        st["score"] = max(0, sum(p for k, p in POINTS.items() if checks[k]) - PENALTY * (n - 1) - 5 * len(st["hints"]))
        out["message"] = "Trois essais : le corrigé est ouvert."
    else:
        h = HINTS[c["kind"]][n - 1]
        st["hints"].append(h)
        out["hint"] = h
        out["message"] = "Diagnostic incomplet : les champs faux sont signalés, un indice est donné."
    write_json(d / "investigation.json", st)
    out["status"] = st["status"]
    out["score"] = st["score"]
    if st["status"] != "en_cours":
        out["solution"] = view(run_dir, iid)["solution"]
    return out


def reveal(run_dir, iid: str) -> dict:
    d = _dir(run_dir, iid)
    st = state(d)
    if st["status"] == "en_cours":
        st["status"] = "abandonné"
        st["score"] = 0
        write_json(d / "investigation.json", st)
    return view(run_dir, iid)

