# Mesure des leçons systémiques (A5). Usage : uv run python web/portal/fondations/donnees/lecons/com.py [args]
import json,sys
from datafactory.sim.engine import Simulation
dm=float(sys.argv[1]); R={}
for name,ov in {"sans":{},"COM":{"managers":{"COM":"revenue","COM_target":4800000}}}.items():
    s=Simulation({"seed":42,"demand_multiplier":dm,**ov}); s.run_days(60)
    rows=s.daily; S=lambda k,a=0: sum(r[k] for r in rows[a:])
    R[name]={"promos":sum(1 for d in s.decisions if d["dept"]=="COM"),"revenue":round(S("revenue")),"op_profit":round(S("op_profit")),
      "otd":round(S("on_time")/S("delivered"),4),"orders":S("orders"),"churned":S("churned"),"tickets":S("tickets"),
      "promo_days":[d["day"] for d in s.decisions if d["dept"]=="COM"]}
print(json.dumps(R))
