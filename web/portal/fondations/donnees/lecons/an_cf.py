# Mesure des leçons systémiques (A5). Usage : uv run python web/portal/fondations/donnees/lecons/an_cf.py [args]
import json, time
from datafactory.sim.engine import Simulation
R={}
for name,ov in {"ref":{},"capacite":{"pick_capacity":{"W-BRV":1.5,"W-PSG":1.5,"W-CLM":1.5},"carrier_capacity":{"W-BRV":1.4,"W-PSG":1.4,"W-CLM":1.4}}}.items():
    t=time.time(); s=Simulation({"seed":42,"record_events":False,**ov}); s.run_days(365)
    q=lambda k:[sum(r[k] for r in s.daily[a:a+91]) for a in (0,91,182,273)]
    R[name]={"secs":round(time.time()-t,1),"orders_q":q("orders"),
      "otd_q":[round(a/b,3) for a,b in zip(q("on_time"),q("delivered"))],
      "margin_q":[round(a/b,4) for a,b in zip(q("op_profit"),q("revenue"))],
      "active_q":[s.daily[a+90]["active_customers"] for a in (0,91,182,273)],
      "churned_q":q("churned"),"acquired_q":q("acquired")}
print(json.dumps(R))
