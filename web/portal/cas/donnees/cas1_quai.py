"""Étude de cas 1 : ruptures « stock à quai » (moteur 1.3.0, profil standard, graine 42, 90 jours).

Reproduction : uv run python web/portal/cas/donnees/cas1_quai.py
Écrit cas1-quai.json à côté de ce script. Aucune donnée réelle : Ostral est fictive.
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

from datafactory.api.journeys import journey
from datafactory.api.session import LiveSession
from datafactory.sim.params import ENGINE_VERSION

SEED, PROFILE, DAYS = 42, "standard", int(sys.argv[1]) if len(sys.argv) > 1 else 90
t0 = time.perf_counter()
s = LiveSession()
s.new({"profile": PROFILE, "seed": SEED})
s.advance(DAYS * 24)
sim = s.sim
ids = s.by_type.get("order.backordered", [])
quai, total, dur = [], 0, []
for i in ids:
    total += 1
    j = journey(s, "rupture", str(i))
    st = j["status"]["label"]
    facts = {f["label"]: f["value"] for f in j["facts"]}
    if "quai" in st:
        quai.append({"event": i, "summary": j["summary"], "facts": facts,
                     "tables": [t for t in j["tables"] if t["id"] == "bon"],
                     "steps": [{k: x.get(k) for k in ("id", "ts", "type", "role", "entity_id", "dept", "app", "label", "at")}
                               for x in j["steps"]][:40]})
    if "débloquée" in st:
        dur.append(facts.get("Durée de l'attente"))
# file de réception : événements po.arrived -> stock.received, attente à quai
arr = {}
wait = []
for e in sim.events:
    if e[2] == "po.arrived":
        arr[e[4]] = e[1]
    elif e[2] == "stock.received" and (e[8] or {}).get("po") in arr:
        wait.append((round((e[1] - arr[e[8]["po"]]) / 60, 2), e[1] // 1440, e[8].get("warehouse")))
types = Counter(e[2] for e in sim.events if e[2].startswith(("po.", "stock.")))
out = {"engine_version": ENGINE_VERSION, "seed": SEED, "profile": PROFILE, "days": DAYS,
       "command": "uv run python web/portal/cas/donnees/cas1_quai.py",
       "backordered_events": total, "quai_cases": len(quai), "resolved_wait_days": dur,
       "dock_wait_hours": wait, "types": types, "cases": quai,
       "daily": [{k: r.get(k) for k in ("day", "date", "otd_rate", "fill_rate", "backordered", "lines_lost", "stock_days",
                                          "recv_queue_W-BRV", "recv_queue_W-PSG", "recv_queue_W-CLM",
                                          "recv_util_W-BRV", "recv_util_W-PSG", "recv_util_W-CLM", "received_units")} for r in sim.daily],
       "daily_keys": sorted(sim.daily[-1].keys()),
       "seconds": round(time.perf_counter() - t0, 1)}
Path(__file__).with_name("cas1-quai.json").write_text(json.dumps(out, ensure_ascii=False, default=str, separators=(",", ":")), encoding="utf-8")
print(total, "attentes ;", len(quai), "à quai ;", out["seconds"], "s")
