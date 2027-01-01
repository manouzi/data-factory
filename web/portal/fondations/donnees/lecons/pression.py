# Mesure des leçons systémiques (A5). Usage : uv run python web/portal/fondations/donnees/lecons/pression.py [args]
import json
from datafactory.sim.engine import Simulation
R={}
for dm in (1.0,1.3):
    s=Simulation({"seed":42,"demand_multiplier":dm}); mx={w:0.0 for w in s.W}; full={w:0.0 for w in s.W}
    while s.hour<30*24:
        s.run_hours(1)
        if 6<=s.hour%24<22:
            for w,W in s.W.items():
                cap8=max(W["pick_cap"]*8,1); q=list(W["pick_queue"])
                p400=sum(len(s.orders[x].lines)-s.orders[x].picked_lines for x in q[:400])/cap8
                pall=sum(len(s.orders[x].lines)-s.orders[x].picked_lines for x in q)/cap8
                mx[w]=max(mx[w],p400); full[w]=max(full[w],pall)
    lines=sum(len(o.lines) for o in s.orders.values())
    R[str(dm)]={"pression_max_tronquee":{w:round(v,2) for w,v in mx.items()},"pression_max_reelle":{w:round(v,2) for w,v in full.items()},
        "erreurs":sum(r["errors"] for r in s.daily),"erreurs_par_1000_lignes_preparees":round(1000*sum(r["errors"] for r in s.daily)/max(1,sum(len(o.lines) for o in s.orders.values() if "picked" in o.t)),2)}
print(json.dumps(R))
