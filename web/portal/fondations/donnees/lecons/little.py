# Mesure des leçons systémiques (A5). Usage : uv run python web/portal/fondations/donnees/lecons/little.py [args]
import statistics as st, json
from datafactory.sim.engine import Simulation
s=Simulation({"seed":42}); s.run_days(10)
L=[]
while s.hour < 30*24:
    s.run_hours(1); L.append(sum(len(W["pick_queue"]) for W in s.W.values()))
a,b=10*1440,30*1440
done=[o for o in s.orders.values() if "picked" in o.t and a<=o.t["picked"]<b]
lam=len(done)/20
W=st.mean((o.t["picked"]-o.t["allocated"])/1440 for o in done)
print(json.dumps({"L_mesure_moy":round(st.mean(L),1),"lambda_cmd_j":round(lam,1),"W_j":round(W,3),"lambdaW":round(lam*W,1),"L_max":max(L),"L_min":min(L)}))
