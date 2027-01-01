"""Export d'une simulation vers un « run » sur disque (contrat datafactory.run/1).

runs/<run_id>/
  manifest.json          paramètres, version, graine, empreinte des événements
  snapshot.pkl           état complet (reprise, branchement)
  truth/                 « vérité » du simulateur (Parquet) — n'est PAS une source de la plateforme data :
    events.parquet       journal causal complet
    daily.parquet        indicateurs quotidiens calculés par le moteur (référence de réconciliation)
    orders.parquet, order_lines.parquet, customers.parquet, products.parquet,
    purchase_orders.parquet, po_lines.parquet, shipments.parquet, tickets.parquet,
    stock_movements.parquet, decisions.parquet, warehouses.parquet
La plateforme data (datafactory.platform) construit ses propres systèmes sources
à partir de ce run, avec leurs défauts réalistes, puis les ingère.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from .engine import Simulation
from .model import ROOT
from .params import ENGINE_VERSION

RUNS = ROOT / "runs"


def ts_of(sim: Simulation, minutes: int | None):
    if minutes is None:
        return None
    return datetime.combine(sim.start, datetime.min.time()) + timedelta(minutes=int(minutes))


def events_frame(sim: Simulation) -> pl.DataFrame:
    ev = sim.events
    t0 = datetime.combine(sim.start, datetime.min.time())
    return pl.DataFrame({
        "event_id": [e[0] for e in ev],
        "ts": [t0 + timedelta(minutes=e[1]) for e in ev],
        "ts_min": [e[1] for e in ev],
        "type": [e[2] for e in ev],
        "entity": [e[3] for e in ev],
        "entity_id": [e[4] for e in ev],
        "dept": [e[5] for e in ev],
        "app": [e[6] for e in ev],
        "cause_id": [e[7] for e in ev],
        "data": [json.dumps(e[8], ensure_ascii=False, default=str) for e in ev],
    }, schema_overrides={"cause_id": pl.Int64})


def events_digest(sim: Simulation) -> str:
    h = hashlib.sha256()
    for e in sim.events:
        h.update(repr(e).encode())
    return h.hexdigest()[:16]


def frames(sim: Simulation) -> dict[str, pl.DataFrame]:
    T = lambda m: ts_of(sim, m)  # noqa: E731
    orders, lines = [], []
    for o in sim.orders.values():
        orders.append({
            "order_id": o.id, "customer_id": o.customer, "segment": o.segment, "zone": o.zone,
            "channel": o.channel, "created_at": T(o.created), "validated_at": T(o.t.get("validated")),
            "allocated_at": T(o.t.get("allocated")), "backordered_at": T(o.t.get("backordered")),
            "picked_at": T(o.t.get("picked")), "shipped_at": T(o.t.get("shipped")),
            "delivered_at": T(o.t.get("delivered")), "cancelled_at": T(o.t.get("cancelled")),
            "promised_date": sim.date_of(o.promised_day), "warehouse_id": o.warehouse, "status": o.status,
            "value": o.value, "discount": o.discount, "campaign_id": o.campaign,
            "flags": ",".join(o.flags), "delivery_attempts": o.delivery_attempts, "shipment_id": o.t.get("shipment"),
        })
        for i, (sku, q, up, uc) in enumerate(o.lines):
            lines.append({"order_id": o.id, "line_no": i + 1, "sku": sku, "qty": q, "unit_price": up, "unit_cost": uc})
    customers = [{"customer_id": c.id, "segment": c.segment, "zone": c.zone, "channel": c.channel,
                  "satisfaction": round(c.sat, 4), "active": c.active, "n_orders": c.n_orders,
                  "acquired_day": c.acquired_day, "churned_day": c.churned_day} for c in sim.customers.values()]
    products = [{"sku": p.sku, "name": p.name, "category": p.category, "supplier_id": p.supplier,
                 "price": p.price, "cost": p.cost, "weight_kg": p.weight, "abc": p.abc} for p in sim.company.products]
    pos, polines = [], []
    for po in sim.pos_.values():
        pos.append({"po_id": po["id"], "supplier_id": po["supplier"], "warehouse_id": po["warehouse"],
                    "sent_at": T(po["ts"]), "expected_at": T(po.get("confirmed_h", po["expected_h"]) * 60),
                    "planned_arrival_at": T(po["expected_h"] * 60), "arrived_at": T(po.get("arrived_ts")),
                    "received_at": T(po.get("received_ts")), "status": po["status"], "units": po["units"],
                    "lead_days": po["lead_days"], "delay_reason": po["delay_reason"], "initial": po.get("initial", False)})
        for i, ln in enumerate(po["lines"]):
            polines.append({"po_id": po["id"], "line_no": i + 1, "sku": ln["sku"], "qty": ln["qty"]})
    shipments = [{"shipment_id": s["id"], "order_id": s["order"], "warehouse_id": s["warehouse"], "zone": s["zone"],
                  "shipped_at": T(s["ts"]), "weight_kg": s["weight"], "carrier_id": s["carrier"]} for s in sim.shipments.values()]
    tickets = [{"ticket_id": t["id"], "order_id": t["order"], "customer_id": t["customer"], "reason": t["reason"],
                "created_at": T(t["created"]), "answered_at": T(t["answered"]), "resolved_at": T(t["resolved"]),
                "outcome": t["outcome"]} for t in sim.tickets.values()
               if "ev" in t]   # tickets dont l'ouverture est encore à venir : pas encore exportés
    moves = [{"ts": T(m[0]), "warehouse_id": m[1], "sku": m[2], "qty": m[3], "reason": m[4], "ref": m[5]}
             for m in sim.movements]
    whs = [{"warehouse_id": w, "name": sim.whs[w]["name"], "zone": sim.whs[w]["zone"],
            "pick_capacity_h": W["pick_cap"], "receive_capacity_h": W["recv_cap"], "carrier_capacity_d": W["carrier_cap"],
            "storage_capacity": W["storage"]} for w, W in sim.W.items()]
    daily = pl.DataFrame([{k: (json.dumps(v) if isinstance(v, list) else v) for k, v in r.items()} for r in sim.daily],
                         infer_schema_length=None) if sim.daily else pl.DataFrame()
    out = {
        "orders": pl.DataFrame(orders, infer_schema_length=None),
        "order_lines": pl.DataFrame(lines),
        "customers": pl.DataFrame(customers),
        "products": pl.DataFrame(products),
        "purchase_orders": pl.DataFrame(pos, infer_schema_length=None),
        "po_lines": pl.DataFrame(polines),
        "shipments": pl.DataFrame(shipments),
        "tickets": pl.DataFrame(tickets, infer_schema_length=None),
        "stock_movements": pl.DataFrame(moves),
        "decisions": pl.DataFrame(sim.decisions) if sim.decisions else pl.DataFrame({"day": []}),
        "warehouses": pl.DataFrame(whs),
        "daily": daily,
        "events": events_frame(sim),
    }
    # Schéma stable : une colonne d'horodatage entièrement vide (ex. aucune annulation sur un run court)
    # serait typée Null par Polars et casserait les consommateurs. On la type explicitement.
    for name, df in out.items():
        nulls = [c for c, t in df.schema.items() if t == pl.Null and (c.endswith("_at") or c == "ts")]
        if nulls:
            out[name] = df.with_columns([pl.col(c).cast(pl.Datetime("us")) for c in nulls])
    return out


def save_run(sim: Simulation, run_id: str | None = None, label: str = "", parent: str | None = None) -> Path:
    t0 = time.time()
    run_id = run_id or f"{datetime.now():%Y%m%d-%H%M%S}-{sim.fingerprint}"
    d = RUNS / run_id
    (d / "truth").mkdir(parents=True, exist_ok=True)
    for name, df in frames(sim).items():
        df.write_parquet(d / "truth" / f"{name}.parquet")
    (d / "snapshot.pkl").write_bytes(sim.snapshot())
    manifest = {
        "format": "datafactory.run/1", "run_id": run_id, "label": label, "parent": parent,
        "engine_version": ENGINE_VERSION, "company": sim.company.id, "params": sim.params,
        "fingerprint": sim.fingerprint, "seed": sim.params["seed"], "start_date": sim.start.isoformat(),
        "simulated_days": sim.hour // 24, "simulated_hours": sim.hour, "now": sim.now_label(),
        "counts": {"events": len(sim.events), "orders": len(sim.orders), "customers": len(sim.customers),
                   "purchase_orders": len(sim.pos_), "tickets": len(sim.tickets)},
        "events_digest": events_digest(sim), "created_at": datetime.now().isoformat(timespec="seconds"),
        "export_seconds": round(time.time() - t0, 2),
        "disclaimer": "Résultats d'une simulation fictive : ils illustrent des mécanismes, pas une vérité économique.",
    }
    (d / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return d


def load_snapshot(run_id: str) -> Simulation:
    return Simulation.restore((RUNS / run_id / "snapshot.pkl").read_bytes())


def list_runs() -> list[dict]:
    out = []
    if RUNS.exists():
        for m in sorted(RUNS.glob("*/manifest.json")):
            try:
                out.append(json.loads(m.read_text(encoding="utf-8")))
            except Exception:
                pass
    return out
