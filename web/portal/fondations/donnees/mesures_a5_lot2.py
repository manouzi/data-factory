# Usage : uv run python web/portal/fondations/donnees/mesures_a5_lot1.py <mesure>  (voir la fin du fichier pour la liste)
import json, sys, time, statistics as st, resource
import numpy as np
from datafactory.sim.engine import Simulation
def summ(s, a=0, b=None):
    rows = s.daily[a:b]; S = lambda k: sum(r[k] for r in rows)
    return {"orders":S("orders"),"otd":round(S("on_time")/max(1,S("delivered")),4),
            "fill":round(S("allocated_first")/max(1,S("orders")-S("rejected")),4),
            "revenue":round(S("revenue")),"op_profit":round(S("op_profit")),
            "op_margin":round(S("op_profit")/max(1,S("revenue")),4),"tickets":S("tickets"),"churned":S("churned"),
            "backordered":S("backordered"),"cancelled":S("cancelled"),"errors":S("errors"),
            "resp_h":round(S("response_h_sum")/max(1,S("tickets_answered")),1),
            "stock_days_end":rows[-1]["stock_days"]}
w = sys.argv[1]; R = {}
if w == "seuil":
    for dm in (1.0,1.05,1.1,1.15,1.2,1.25,1.3,1.4):
        r=[]
        for sd in (42,7):
            s=Simulation({"seed":sd,"demand_multiplier":dm}); s.run_days(30); r.append(summ(s))
        R[str(dm)]={k:round(st.mean(x[k] for x in r),4) for k in ("otd","op_margin","revenue","tickets","resp_h","errors","churned")}
        R[str(dm)]["otd_seeds"]=[x["otd"] for x in r]
elif w == "goulot":
    for name,ov in {"base13":{"demand_multiplier":1.3},
                    "pick15":{"demand_multiplier":1.3,"pick_capacity":{"W-BRV":1.5,"W-PSG":1.5,"W-CLM":1.5}},
                    "pick15_carrier":{"demand_multiplier":1.3,"pick_capacity":{"W-BRV":1.5,"W-PSG":1.5,"W-CLM":1.5},"carrier_capacity":{"W-BRV":1.4,"W-PSG":1.4,"W-CLM":1.4}}}.items():
        s=Simulation({"seed":42,**ov}); s.run_days(30)
        out=summ(s)
        for wid,W in s.W.items():
            sh=sum(1 for x in s.shipments.values() if x["warehouse"]==wid and x["ts"]>=10*1440)
            days=sum(1 for d in range(10,30) if s.weekday(d) in s.whs[wid]["open_days"])
            out["carrier_util_"+wid]=round(sh/(W["carrier_cap"]*s.params["carrier_capacity"].get(wid,1.0)*days),3)
            out["pick_util_"+wid]=round(sum(r["pick_used_"+wid] for r in s.daily[10:])/sum(r["pick_cap_"+wid] for r in s.daily[10:]),3)
            out["ready_end_"+wid]=s.daily[-1]["ready_"+wid]
            out["backlog_end_"+wid]=s.daily[-1]["backlog_lines_"+wid]
            out["recv_util_"+wid]=round(st.mean(r["recv_util_"+wid] or 0 for r in s.daily[10:]),3)
        out["tickets_resp"]=out["resp_h"]
        R[name]=out
elif w == "resilience":
    inc=[{"id":"INC-PORT","kind":"supplier_delay","target":"SUP-NOR","start_day":10,"hours":24*6,"magnitude":2.0},
         {"id":"INC-PORT2","kind":"supplier_delay","target":"SUP-KES","start_day":10,"hours":24*6,"magnitude":2.0}]
    for z in (0.8,1.65,2.5):
        for name,ov in {"calme":{},"greve":{"incidents":inc}}.items():
            r=[]
            for sd in (42,7):
                s=Simulation({"seed":sd,"safety_z":z,**ov}); s.run_days(40); r.append(summ(s,8,40))
            R[f"z{z}_{name}"]={k:round(st.mean(x[k] for x in r),4) for k in ("otd","fill","op_margin","op_profit","stock_days_end","backordered","cancelled","churned")}
elif w == "delais":
    for dly in (1,3,7):
        s=Simulation({"seed":42,"demand_multiplier":1.25,"temp_staff":{"enabled":True,"delay_days":dly,"threshold_days":0.5}}); s.run_days(30)
        R[f"interim_{dly}j"]={**summ(s),"n_temp":sum(1 for e in s.events if e[2]=="hr.temp_arrived")}
    s=Simulation({"seed":42,"demand_multiplier":1.25}); s.run_days(30); R["sans_interim"]=summ(s)
    for dd in (0,7):
        s=Simulation({"seed":42,"demand_multiplier":1.2,"managers":{"DG":"global"},"decision_delay_days":dd}); s.run_days(60)
        R[f"DG_delai_{dd}"]={**summ(s,20,60),"n_dec":len(s.decisions)}
elif w == "little":
    s=Simulation({"seed":42}); s.run_days(30)
    waits=[(o.t["picked"]-o.t["allocated"])/1440 for o in s.orders.values() if "picked" in o.t and o.created>=10*1440]
    rows=s.daily[10:30]
    R["attente_mesuree_j"]=round(st.mean(waits),3)
    # loi de Little : en-cours moyen (commandes en file de préparation) / débit (commandes préparées par jour)
    picked_per_day=sum(1 for o in s.orders.values() if "picked" in o.t and 10*1440<=o.t["picked"]<30*1440)/20
    R["debit_prep_cmd_j"]=round(picked_per_day,1)
    R["cycle_creation_livraison_j"]=round(st.mean((o.t["delivered"]-o.created)/1440 for o in s.orders.values() if "delivered" in o.t and o.created>=10*1440),2)
    # stock : flux entrants / sortants cumulés
    inflow=sum(m[3] for m in s.movements if m[4]=="reception_fournisseur"); outflow=-sum(m[3] for m in s.movements if m[4]=="expedition")
    init=sum(m[3] for m in s.movements if m[4]=="stock_initial")
    R["stock_initial"]=init; R["entrees"]=inflow; R["sorties"]=outflow
    R["stock_final"]=sum(sum(W["on_hand"].values()) for W in s.W.values())
    R["en_commande_final"]=sum(sum(W["on_order"].values()) for W in s.W.values())
    R["pipeline_vs_stock"]=round(R["en_commande_final"]/R["stock_final"],2)
    R["po_count"]=len(s.pos_)
    R["ticket_reasons"]={k:sum(1 for t in s.tickets.values() if t["reason"]==k) for k in ("retard de livraison","erreur de préparation","colis endommagé")}
elif w == "an":
    t=time.time(); s=Simulation({"seed":42}); s.run_days(365)
    R={"secs":round(time.time()-t,1),"events":len(s.events),"orders":len(s.orders),"rss_mb":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024,
       "otd_q":[round(sum(r["on_time"] for r in s.daily[a:a+91])/sum(r["delivered"] for r in s.daily[a:a+91]),3) for a in (0,91,182,273)],
       "margin_q":[round(sum(r["op_profit"] for r in s.daily[a:a+91])/sum(r["revenue"] for r in s.daily[a:a+91]),4) for a in (0,91,182,273)],
       "orders_q":[sum(r["orders"] for r in s.daily[a:a+91]) for a in (0,91,182,273)],
       "sat_q":[s.daily[a+90]["satisfaction"] for a in (0,91,182,273)],
       "active_q":[s.daily[a+90]["active_customers"] for a in (0,91,182,273)]}
elif w == "decouverte":
    t=time.time(); s=Simulation({"seed":42,"profile":"decouverte"}); s.run_days(30)
    R={"secs":round(time.time()-t,2),"events":len(s.events),"orders":len(s.orders),"rss_mb":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024,**summ(s)}
print(json.dumps(R,ensure_ascii=False))
