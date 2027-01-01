# Usage : uv run python web/portal/fondations/donnees/mesures_a5_lot1.py <mesure>  (voir la fin du fichier pour la liste)
"""Mesures A5 : comportement du modèle Ostral (graine 42, profil standard sauf mention)."""
import json, sys, time, statistics as st
import numpy as np
from datafactory.sim.engine import Simulation

def summ(s, a=0, b=None):
    rows = s.daily[a:b]
    S = lambda k: sum(r[k] for r in rows)
    out = {
        "orders": S("orders"), "delivered": S("delivered"),
        "otd": round(S("on_time")/max(1,S("delivered")),4),
        "fill": round(S("allocated_first")/max(1,S("orders")-S("rejected")),4),
        "revenue": round(S("revenue")), "op_profit": round(S("op_profit")),
        "op_margin": round(S("op_profit")/max(1,S("revenue")),4),
        "errors": S("errors"), "tickets": S("tickets"), "churned": S("churned"), "acquired": S("acquired"),
        "cancelled": S("cancelled"), "backordered": S("backordered"),
        "active_end": rows[-1]["active_customers"], "sat_end": rows[-1]["satisfaction"],
        "stock_days_end": rows[-1]["stock_days"],
        "resp_h": round(S("response_h_sum")/max(1,S("tickets_answered")),1),
    }
    for w in s.W:
        out["util_"+w] = round(sum(r["pick_used_"+w] for r in rows)/max(1,sum(r["pick_cap_"+w] for r in rows)),3)
        out["storage_max_"+w] = max(r["storage_util_"+w] for r in rows)
        out["backlog_end_"+w] = rows[-1]["backlog_lines_"+w]
    return out

which = sys.argv[1]
R = {}
if which == "base90":
    t=time.time(); s = Simulation({"seed":42,"days":90}); s.run_days(90); R["secs"]=round(time.time()-t,1)
    R["m1"]=summ(s,0,30); R["m2"]=summ(s,30,60); R["m3"]=summ(s,60,90)
    R["events"]=len(s.events); R["orders"]=len(s.orders)
    # biais d'échantillonnage de la satisfaction
    allsat=[s.customers[c].sat for l in s.active.values() for c in l]
    samp=[s.customers[c].sat for l in s.active.values() for c in l[:300]]
    R["sat_true"]=round(float(np.mean(allsat)),4); R["sat_sampled"]=round(float(np.mean(samp)),4)
    new=[s.customers[c] for l in s.active.values() for c in l if s.customers[c].acquired_day>=0]
    R["n_new_active"]=len(new); R["sat_new"]=round(float(np.mean([c.sat for c in new])),4) if new else None
    R["share_sat_ge_075"]=round(float(np.mean([x>=0.75 for x in allsat])),3)
    R["weekly_sat"]=[s.daily[d]["satisfaction"] for d in range(6,90,7)]
    R["weekly_active"]=[s.daily[d]["active_customers"] for d in range(6,90,7)]
    R["weekly_otd"]=[round(sum(r["on_time"] for r in s.daily[d-6:d+1])/max(1,sum(r["delivered"] for r in s.daily[d-6:d+1])),3) for d in range(6,90,7)]
    R["decisions"]=len(s.decisions)
elif which == "demande":
    for dm in (1.0,1.15,1.3,1.45):
        s=Simulation({"seed":42,"demand_multiplier":dm}); s.run_days(30); R[str(dm)]=summ(s)
elif which == "cache":
    # bug potentiel : _cat_cache est un attribut de CLASSE partagé entre instances
    a=Simulation({"seed":42,"profile":"standard"}); a.run_days(3)
    sk_a=set(l[0] for o in a.orders.values() for l in o.lines)
    Simulation._cat_cache.clear()
    d=Simulation({"seed":42,"profile":"decouverte"}); d.run_days(1)
    b=Simulation({"seed":42,"profile":"standard"}); b.run_days(3)
    sk_b=set(l[0] for o in b.orders.values() for l in o.lines)
    R={"skus_standard_seul":len(sk_a),"skus_standard_apres_decouverte":len(sk_b),
       "max_index_apres":max(int(x.split('-')[1]) for x in sk_b),"orders_a":len(a.orders),"orders_b":len(b.orders)}
elif which == "recv":
    a=Simulation({"seed":42}); a.run_days(30)
    b=Simulation({"seed":42,"receive_capacity":{"W-BRV":3.0,"W-PSG":3.0,"W-CLM":3.0}}); b.run_days(30)
    R={"staff_base":round(sum(r["staff"] for r in a.daily)),"staff_recv_x3":round(sum(r["staff"] for r in b.daily)),
       "base":summ(a),"recv3":summ(b)}
elif which == "crn":
    a=Simulation({"seed":42}); a.run_days(30)
    b=Simulation({"seed":42,"pick_capacity":{"W-BRV":0.8}}); b.run_days(30)
    ca=[(e[4]) for e in a.events if e[2]=="order.created"]; cb=[(e[4]) for e in b.events if e[2]=="order.created"]
    k=next((i for i,(x,y) in enumerate(zip(ca,cb)) if x!=y), min(len(ca),len(cb)))
    R={"first_divergence_index":k,"n_a":len(ca),"n_b":len(cb),
       "divergence_day": (a.orders[ca[k]].created//1440) if k<len(ca) else None,
       "daily_orders_a":[r["orders"] for r in a.daily],"daily_orders_b":[r["orders"] for r in b.daily]}
    # variance inter-graines de la ponctualité
    otds=[]
    for sd in (1,2,3,4,5):
        s=Simulation({"seed":sd}); s.run_days(30); otds.append(summ(s)["otd"])
    R["otd_5_seeds"]=otds
elif which == "promo":
    camp=[{"id":"CMP-P","name":"Printemps","start_day":7,"days":7,"uplift":1.5,"discount":0.15,"cost":20000}]
    a=Simulation({"seed":42}); a.run_days(35)
    b=Simulation({"seed":42,"campaigns":camp}); b.run_days(35)
    R={"base_pre":summ(a,0,7),"promo_pre":summ(b,0,7),"base_during":summ(a,7,14),"promo_during":summ(b,7,14),
       "base_after":summ(a,14,35),"promo_after":summ(b,14,35),"base_all":summ(a),"promo_all":summ(b)}
elif which == "bullwhip":
    for name,ov in {"base":{},"adjust3":{"adjust_days":3.0},"info3":{"info_delay_days":3},"alpha06":{"forecast_alpha":0.6}}.items():
        s=Simulation({"seed":42,**ov}); s.run_days(60)
        dem=[r["demand_units"] for r in s.daily[10:]]; po=[r["po_units"] for r in s.daily[10:]]
        R[name]={"cv_demand":round(st.pstdev(dem)/st.mean(dem),3),"cv_po":round(st.pstdev(po)/st.mean(po),3),
                 "var_ratio":round(st.pvariance(po)/st.pvariance(dem),2),**{k:v for k,v in summ(s).items() if k in("otd","fill","stock_days_end","op_margin")}}
elif which == "goodhart":
    for name,ov in {"aucun":{},"LOG_cout":{"managers":{"LOG":"cost"}},"LOG_service":{"managers":{"LOG":"service"}},
                    "APR_stock":{"managers":{"APR":"stock","APR_target":12}},"DG_global":{"managers":{"DG":"global"}}}.items():
        s=Simulation({"seed":42,**ov}); s.run_days(60)
        cpp=sum(r["logistics_cost"] for r in s.daily[30:])/max(1,sum(r["shipped"] for r in s.daily[30:]))
        R[name]={**summ(s,30,60),"cost_per_parcel":round(cpp,2),"n_decisions":len(s.decisions),
                 "lever_pick_BRV_end":s.daily[-1]["lever_pick_W-BRV"],"z_end":s.daily[-1]["lever_z"]}
elif which == "congestion":
    for isd in (None,20,30):
        s=Simulation({"seed":42,"initial_stock_days":isd}); s.run_days(20)
        R[str(isd)]=summ(s)
print(json.dumps(R,ensure_ascii=False))
