"""Étude de cas 2 : une panne du TMS et sa propagation (laboratoire des incidents, moteur 1.3.0).

Reproduction : uv run python web/portal/cas/donnees/cas2_tms.py
Trois pannes de même nature, comparées chacune au même run sans incident (même graine, nombres aléatoires
communs) : 10 h à partir de 9 h (réglage par défaut du laboratoire), 6 h à partir de 9 h, 6 h à partir de 13 h.
Profil standard, graine 42, 45 jours, panne le jour 14 (lundi 16 mars 2026). Écrit cas2-tms.json.
Équivalent CLI du premier cas : uv run python -m datafactory.lab incident app_down --target TMS --hours 10
  --start-day 14 --days 45 --seed 42 --profile standard
"""
import json
from pathlib import Path

from datafactory.lab.incidents import run_incident

CASES = [("10h-9h", {"kind": "app_down", "target": "TMS", "hours": 10, "start_day": 14, "start_hour": 9}),
         ("6h-9h", {"kind": "app_down", "target": "TMS", "hours": 6, "start_day": 14, "start_hour": 9}),
         ("6h-13h", {"kind": "app_down", "target": "TMS", "hours": 6, "start_day": 14, "start_hour": 13})]
KEEP = ("otd_rate", "late", "tickets", "backlog_lines", "shipped", "delivered", "op_profit", "satisfaction", "churned",
        "revenue", "orders", "parcels")

def main():
    out = {"seed": 42, "profile": "standard", "days": 45, "runs": {}}
    for name, spec in CASES:
        r = run_incident(spec, days=45, seed=42, profile="standard", save=False)
        out["engine_version"] = r["engine_version"]
        out["runs"][name] = {
            "incident": r["incident"], "command": r["command"], "observations": r["observations"],
            "recovery": r["recovery"], "timings": r["timings"],
            "propagation": {k: r["propagation"][k] for k in ("caused_events", "max_depth", "by_type", "components",
                                                              "departments", "chain_example")},
            "timeline": r["propagation"]["timeline"][:20],
            "kpis": [{k: v for k, v in x.items() if k not in ("base", "incident")} | {
                "base_13_24": x["base"][13:25], "incident_13_24": x["incident"][13:25]} for x in r["kpis"]],
            "dates": r["dates"][13:25]}
        print(name, r["timings"])
        for o in r["observations"]:
            print("  •", o)
    Path(__file__).with_name("cas2-tms.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
