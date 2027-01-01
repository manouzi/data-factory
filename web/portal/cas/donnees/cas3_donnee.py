"""Étude de cas 3 : une donnée fausse qui fait mal décider (expérience 10, moteur 1.3.0).

Reproduction : uv run python web/portal/cas/donnees/cas3_donnee.py
Rejoue, pour la graine 42 en profil découverte, les deux futurs de l'expérience 10 avec ses réglages par défaut
(demande +12 % au jour 14, définition fausse de la ponctualité à partir du jour 21, 75 jours), avec le journal
d'événements, pour suivre la chaîne data.distorted → manager.decision. Écrit cas3-donnee.json.
Les effets moyens (10 réplications, 120 jours) viennent de :
  uv run python -m datafactory.lab run donnee-fausse --seed 42 --replications 10 --param days=120
"""
import json
from pathlib import Path

from datafactory.lab.experiments import _b10
from datafactory.sim.engine import Simulation
from datafactory.sim.params import ENGINE_VERSION

P = {"demand_uplift": 12, "incident_day": 21, "days": 75}
spec = _b10(P)
out = {"engine_version": ENGINE_VERSION, "seed": 42, "profile": "decouverte", "params": P, "futures": {}}
for fut in [spec["base"]] + spec["variants"]:
    sim = Simulation({**fut["overrides"], "profile": "decouverte", "seed": 42, "record_events": True})
    sim.run_days(P["days"])
    ev = {e[0]: e for e in sim.events}
    distorted = [{"id": e[0], "day": e[1] // 1440, "kpi": e[8]["kpi"], "true": e[8]["true"], "observed": e[8]["observed"]}
                 for e in sim.events if e[2] == "data.distorted"]
    decisions = []
    for d in sim.decisions:
        e = ev.get(d["event"])
        c = ev.get(e[7]) if e and e[7] else None
        decisions.append({k: d[k] for k in ("day", "measured_day", "dept", "target", "action", "reason")}
                         | {"event": d["event"], "cause_type": c[2] if c else None})
    out["futures"][fut["name"]] = {
        "label": fut["label"], "distorted": distorted, "decisions": decisions,
        "daily": [{"day": r["day"], "otd_real": (r["on_time"] / r["delivered"]) if r["delivered"] else None,
                   "otd_j1": ((r["on_time"] + r.get("late1", 0)) / r["delivered"]) if r["delivered"] else None,
                   "delivered": r["delivered"], "tickets": r["tickets"], "staff": r["staff"],
                   "backlog": sum(r["backlog_lines_" + w] for w in sim.W), "churned": r["churned"],
                   "lever_pick": max(r["lever_pick_" + w] for w in sim.W)} for r in sim.daily]}
    print(fut["name"], len(distorted), "déformations ;", len(decisions), "décisions")
    for d in decisions[:30]:
        print("   ", d["day"], d["dept"], d["target"], d["action"], "|", d["reason"], "|", d["cause_type"])
Path(__file__).with_name("cas3-donnee.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
