"""Étude de cas 1, zoom : le bon BC-000280 (Kestrel → W-BRV) et les articles PLA-005 / PLA-017.

Reproduction : uv run python web/portal/cas/donnees/cas1_focus.py
Moteur 1.3.0, profil standard, graine 42 ; avance heure par heure jusqu'au jour 45 et relève l'état.
Écrit cas1-focus.json. Données fictives (Ostral).
"""
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

from datafactory.sim.engine import Simulation
from datafactory.sim.params import ENGINE_VERSION

PO, WH, SKUS = "BC-000280", "W-BRV", ["PLA-005", "PLA-017"]
sim = Simulation({"profile": "standard", "seed": 42})
hourly = []
for h in range(45 * 24):
    sim.run_hours(1)
    d = sim.hour // 24
    if 40 <= d <= 44:
        W = sim.W[WH]
        q = list(W["receive_queue"])
        hourly.append({"h": sim.hour, "at": f"{sim.date_of(d).isoformat()} {sim.hour % 24:02d}h",
                       "weekday": sim.date_of(d).weekday(),
                       "queue_items": len(q), "queue_work": round(sum(x["work"] for x in q), 1),
                       "queue_po_items": sum(1 for x in q if x["kind"] == "po" and x["ref"] == PO),
                       "queue_before_po": next((i for i, x in enumerate(q) if x["kind"] == "po" and x["ref"] == PO), None),
                       "on_hand": {s: W["on_hand"].get(s) for s in SKUS},
                       "backorder_qty": {s: W["backorder_qty"].get(s) for s in SKUS}})
po = sim.pos_[PO]
arr_ts = po["arrived_ts"]
rec = [(e[1], e[8]["sku"], e[8]["qty"]) for e in sim.events if e[2] == "stock.received" and (e[8] or {}).get("po") == PO]
# attente à quai de tous les bons, selon le jour d'arrivée (0 = lundi)
arrived, first_rec = {}, {}
for e in sim.events:
    if e[2] == "po.arrived":
        arrived[e[4]] = (e[1], e[8].get("warehouse"))
    elif e[2] == "stock.received" and (e[8] or {}).get("po") in arrived and e[8]["po"] not in first_rec:
        first_rec[e[8]["po"]] = e[1]
byw = defaultdict(list)
for p, (ts, wh) in arrived.items():
    if p in first_rec:
        byw[sim.date_of(ts // 1440).weekday()].append((first_rec[p] - ts) / 60)
W = sim.whs[WH]
out = {"engine_version": ENGINE_VERSION, "seed": 42, "profile": "standard",
       "command": "uv run python web/portal/cas/donnees/cas1_focus.py",
       "po": {k: po.get(k) for k in ("id", "supplier", "warehouse", "units", "status", "arrived_ts", "received_ts",
                                     "expected_h", "confirmed_h")} | {"lines": len(po["lines"])},
       "po_arrived_at": f"{sim.date_of(arr_ts // 1440).isoformat()} {arr_ts % 1440 // 60:02d}:{arr_ts % 60:02d}",
       "po_arrived_weekday": sim.date_of(arr_ts // 1440).weekday(),
       "receptions": [{"h_after_arrival": round((t - arr_ts) / 60, 2), "sku": s, "qty": q} for t, s, q in rec],
       "open_days": W["open_days"], "receivers_per_shift": W["receivers_per_shift"], "receive_rate": W["receive_rate"],
       "recv_cap_per_hour": sim.W[WH]["recv_cap"], "scale": sim.scale,
       "first_line_wait_h_by_arrival_weekday": {str(k): {"n": len(v), "moyenne": round(st.mean(v), 1),
                                                         "mediane": round(st.median(v), 1), "max": round(max(v), 1)}
                                                for k, v in sorted(byw.items())},
       "products": {s: sim.products[s].name for s in SKUS},
       "hourly": hourly}
Path(__file__).with_name("cas1-focus.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k not in ("hourly", "receptions")}, ensure_ascii=False, indent=1, default=str))
print(out["receptions"][:5], len(out["receptions"]))
