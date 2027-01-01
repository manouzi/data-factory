"""Cohérence de companies/ostral/processes.yaml avec le moteur et avec company.yaml.

Si ces tests échouent, « La vie d'une commande » et le jumeau numérique afficheraient
des étapes non documentées ou des références vers des départements, applications
ou processus qui n'existent pas.
"""
import re
from collections import defaultdict
from pathlib import Path

import pytest
import yaml

from datafactory.sim.engine import Simulation

ROOT = Path(__file__).resolve().parents[1]
PROC = yaml.safe_load((ROOT / "companies/ostral/processes.yaml").read_text(encoding="utf-8"))
COMP = yaml.safe_load((ROOT / "companies/ostral/company.yaml").read_text(encoding="utf-8"))
DEPTS = {d["id"] for d in COMP["departments"]}
APPS = {a["id"] for a in COMP["applications"]}
KPIS = {k for d in COMP["departments"] for k in d["kpis"]}
PROCESSES = {p["id"]: p for p in PROC["processes"]}
STEPS = PROC["steps"]
EVENTS = PROC["event_types"]
REQUIRED = ["step", "step_id", "process", "dept", "app", "business", "it", "data_produced",
            "depends_on", "risks", "consequences", "lesson"]

# Scénario découverte de 10 jours qui exerce un maximum de mécanismes :
# campagne, pannes OMS et TMS (à l'heure de coupure), retard fournisseur, pilotage, intérim.
SCENARIO = {
    "profile": "decouverte", "seed": 42,
    "campaigns": [{"id": "CMP-TEST", "start_day": 2, "days": 3, "uplift": 1.5, "discount": 0.1, "cost": 500}],
    "incidents": [
        {"id": "INC-OMS", "kind": "app_down", "target": "OMS", "start_day": 3, "start_hour": 10, "hours": 3},
        {"id": "INC-TMS", "kind": "app_down", "target": "TMS", "start_day": 4, "start_hour": 15, "hours": 4},
        {"id": "INC-SUP", "kind": "supplier_delay", "target": "SUP-NOR", "start_day": 1, "hours": 72, "magnitude": 1.5},
    ],
    "managers": {"LOG": "service", "APR": "service", "COM": "revenue", "DG": "global"},
    "temp_staff": {"enabled": True, "threshold_days": 0.2, "delay_days": 2, "extra": 0.5, "duration_days": 3},
}


@pytest.fixture(scope="module")
def sim():
    s = Simulation(SCENARIO)
    s.run_days(8)
    s = s.branch({"demand_multiplier": 1.1})
    s.run_days(2)
    return s


def test_chaque_type_emis_par_le_code_est_documente():
    src = (ROOT / "src/datafactory/sim/engine.py").read_text(encoding="utf-8")
    emitted = set(re.findall(r'emit\(\s*"([a-z_]+\.[a-z_]+)"', src))
    assert emitted, "aucun appel emit trouvé : l'expression régulière est à revoir"
    assert emitted - set(EVENTS) == set(), f"types émis non documentés : {sorted(emitted - set(EVENTS))}"
    # une fiche peut anticiper un type d'une version ultérieure du moteur (since_engine)
    orphans = {e for e in set(EVENTS) - emitted if not EVENTS[e].get("since_engine")}
    assert orphans == set(), f"types documentés jamais émis : {sorted(orphans)}"


def test_chaque_type_emis_en_simulation_est_documente_et_correctement_attribue(sim):
    seen = defaultdict(set)
    for _, _, etype, _, _, dept, app, _, _ in sim.events:
        seen[etype].add((dept, app))
    assert len(seen) >= 30, f"le scénario de test n'exerce que {len(seen)} types"
    missing = set(seen) - set(EVENTS)
    assert not missing, f"types émis non documentés : {sorted(missing)}"
    for etype, pairs in seen.items():
        doc = EVENTS[etype]
        if doc.get("dept_varies"):
            continue
        assert pairs == {(doc["dept"], doc["app"])}, (etype, pairs, doc["dept"], doc["app"])


def test_fiches_completes_et_lecons_substantielles():
    for etype, doc in EVENTS.items():
        for k in REQUIRED:
            assert doc.get(k), f"{etype} : champ {k} vide"
        n = len(doc["lesson"].split())
        assert 80 <= n <= 200, f"{etype} : leçon de {n} mots (attendu 80 à 200)"
        assert isinstance(doc["data_produced"], list)


def test_references_evenements():
    for etype, doc in EVENTS.items():
        assert doc["dept"] in DEPTS, (etype, doc["dept"])
        assert doc["app"] in APPS, (etype, doc["app"])
        assert doc["process"] in PROCESSES, (etype, doc["process"])
        assert doc["step_id"] in STEPS, (etype, doc["step_id"])
        assert STEPS[doc["step_id"]]["process"] == doc["process"], etype
        assert STEPS[doc["step_id"]]["name"] == doc["step"], etype


def test_references_processus_et_etapes():
    for pid, p in PROCESSES.items():
        assert p["dept"] in DEPTS, pid
        assert set(p["apps"]) <= APPS, (pid, set(p["apps"]) - APPS)
        assert set(p["kpis"]) <= KPIS, (pid, set(p["kpis"]) - KPIS)
        for sid in p["steps"]:
            assert sid in STEPS and STEPS[sid]["process"] == pid, (pid, sid)
        for k in ("inputs", "outputs", "risks"):
            assert p[k], (pid, k)
    for sid, s in STEPS.items():
        assert s["process"] in PROCESSES and s["dept"] in DEPTS and s["app"] in APPS, sid
    # toute étape est utilisée par au moins un processus ou un type d'événement
    used = {s for p in PROCESSES.values() for s in p["steps"]} | {d["step_id"] for d in EVENTS.values()}
    assert set(STEPS) <= used, set(STEPS) - used


def test_interactions_et_systemes_sources():
    for it in PROC["interactions"]:
        assert it["from"] in DEPTS and it["to"] in DEPTS, it["id"]
        assert it["via"] in APPS, it["id"]
        assert isinstance(it["modeled"], bool), it["id"]
    assert APPS <= set(PROC["source_systems"]), APPS - set(PROC["source_systems"])
    for sys_id, s in PROC["source_systems"].items():
        assert s["owner_dept"] in DEPTS and s["business_owner"] in DEPTS, sys_id
        assert s["tables"] and s["quirks"], sys_id
    # chaque table citée par un type d'événement appartient à un système décrit
    prefixes = {t.split(".")[0] for s in PROC["source_systems"].values() for t in s["tables"]}
    for etype, doc in EVENTS.items():
        for d in doc["data_produced"]:
            head = d.split(" ")[0]
            if "." in head:
                assert head.split(".")[0] in prefixes, (etype, d)


JOURNEY_KINDS = {"product", "supplier", "stockout", "claim", "campaign", "kpi"}
MATCHES = ("entity_id", "descendants", "ancestors")


def test_parcours_la_vie_de():
    J = PROC["journeys"]
    assert JOURNEY_KINDS <= set(J), JOURNEY_KINDS - set(J)
    for kind, j in J.items():
        for k in ("title", "entity", "pick", "find", "stages", "departments", "apps", "questions",
                  "pitfalls", "lesson", "elsewhere"):
            assert j.get(k), f"{kind} : champ {k} vide"
        assert set(j["departments"]) <= DEPTS and set(j["apps"]) <= APPS, kind
        n = len(j["lesson"].split())
        assert 120 <= n <= 320, f"{kind} : leçon de {n} mots"
        assert j["elsewhere"].get("sector") and j["elsewhere"].get("text"), kind
        for f in j["find"]:
            assert set(f["event_types"]) <= set(EVENTS), (kind, f)
            m = f["match"]
            assert m in MATCHES or m.startswith("data."), (kind, m)
        ids = [s["id"] for s in j["stages"]]
        assert len(ids) == len(set(ids)), kind
        for st in j["stages"]:
            assert st["dept"] in DEPTS and st["app"] in APPS, (kind, st["id"])
            assert set(st["event_types"]) <= set(EVENTS), (kind, st["id"])
            assert st.get("question"), (kind, st["id"])
