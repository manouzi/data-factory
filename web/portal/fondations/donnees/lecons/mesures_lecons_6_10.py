# Mesures des leçons 6-10 (A5). Usage : uv run python web/portal/fondations/donnees/lecons/mesures_fork.py <mesure>
import json, sys
from datafactory.sim.engine import Simulation
w=sys.argv[1]; R={}
def wk(s,a,b):
    rows=s.daily[a:b]; S=lambda k: sum(r[k] for r in rows)
    return {"otd":round(S("on_time")/max(1,S("delivered")),4),"cpp":round(S("logistics_cost")/max(1,S("shipped")),2),
            "shipped":S("shipped"),"op_profit":round(S("op_profit")),"margin":round(S("op_profit")/max(1,S("revenue")),4),
            "tickets":S("tickets"),"churned":S("churned"),"orders":S("orders"),"util_BRV":round(S("pick_used_W-BRV")/max(1,S("pick_cap_W-BRV")),3)}
if w=="goodhart":
    for name,m in {"cible_9_5":{"LOG":"cost"},"cible_17_5":{"LOG":"cost","LOG_target":17.5},"cible_19":{"LOG":"cost","LOG_target":19.0}}.items():
        s=Simulation({"seed":42,"managers":m}); s.run_days(60)
        R[name]={"semaines":[wk(s,a,a+7) for a in range(0,56,7)],"j30_60":wk(s,30,60),"lever_end":s.daily[-1]["lever_pick_W-BRV"],"n_dec":len(s.decisions)}
elif w=="promo90":
    camp=[{"id":"CMP-P","name":"Printemps","start_day":7,"days":7,"uplift":1.5,"discount":0.15,"cost":20000}]
    for name,ov in {"base":{},"promo":{"campaigns":camp}}.items():
        s=Simulation({"seed":42,**ov}); s.run_days(90)
        R[name]={"j0_35":wk(s,0,35),"j35_90":wk(s,35,90),"j0_90":wk(s,0,90),"active_end":s.daily[-1]["active_customers"]}
print(json.dumps(R,ensure_ascii=False))
if w=="promo90_seeds":
    camp=[{"id":"CMP-P","name":"Printemps","start_day":7,"days":7,"uplift":1.5,"discount":0.15,"cost":20000}]
    sd=int(sys.argv[2])
    for name,ov in {"base":{},"promo":{"campaigns":camp}}.items():
        s=Simulation({"seed":sd,**ov}); s.run_days(90)
        R[name]={"j0_35":wk(s,0,35),"j35_90":wk(s,35,90),"j0_90":wk(s,0,90),"active_end":s.daily[-1]["active_customers"]}
    print(json.dumps(R,ensure_ascii=False))
