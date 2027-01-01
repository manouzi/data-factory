"""Transactionnel contre analytique, mesuré sur les vraies tables d'un run.

Deux questions posées aux deux bases :
  - « montre-moi la commande CMD-… » (accès par clé : le métier de l'OMS) ;
  - « chiffre d'affaires par jour et par catégorie » (agrégat sur toutes les lignes : le métier de l'entrepôt).
SQLite (stockage par lignes, index B-tree) contre DuckDB (stockage par colonnes, exécution vectorisée).
Chaque requête est exécutée plusieurs fois ; on garde la médiane.
"""
from __future__ import annotations

import sqlite3
import statistics
import time
from pathlib import Path

from .common import load_run
from .transform import connect


def _time(fn, n=5):
    out = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t)
    return statistics.median(out) * 1000


def run(run_dir) -> dict:
    ri = load_run(run_dir)
    oms = sqlite3.connect(f"file:{ri.run_dir / 'sources' / 'oms' / 'oms.sqlite'}?mode=ro", uri=True)
    duck = connect(ri.run_dir / "warehouse" / "warehouse.duckdb", read_only=True)
    oid = oms.execute("select order_id from orders order by order_id limit 1 offset 5000").fetchone()[0]
    q_key_sqlite = "select o.*, l.* from orders o join order_lines l using (order_id) where o.order_id = ?"
    q_key_duck = "select o.*, l.* from core.fact_order o join core.fact_order_line l using (order_id) where o.order_id = ?"
    # même agrégat : CA par jour d'expédition et par famille d'article
    q_agg_sqlite = ("select substr(o.shipped_at, 1, 10) as d, substr(l.sku, 1, 3) as cat, sum(l.qty * l.unit_price_cents) / 100.0 "
                    "from orders o join order_lines l using (order_id) where o.shipped_at is not null group by 1, 2")
    q_agg_duck = ("select shipped_date, category_id, sum(amount) from core.fact_order_line "
                  "where shipped_date is not null group by 1, 2")
    res = {
        "run_id": ri.run_id, "order_lines": oms.execute("select count(*) from order_lines").fetchone()[0],
        "key_lookup_ms": {"sqlite": _time(lambda: oms.execute(q_key_sqlite, (oid,)).fetchall()),
                          "duckdb": _time(lambda: duck.execute(q_key_duck, [oid]).fetchall())},
        "aggregate_ms": {"sqlite": _time(lambda: oms.execute(q_agg_sqlite).fetchall(), 3),
                         "duckdb": _time(lambda: duck.execute(q_agg_duck).fetchall(), 3)},
        "queries": {"key_sqlite": q_key_sqlite, "key_duckdb": q_key_duck, "agg_sqlite": q_agg_sqlite, "agg_duckdb": q_agg_duck},
        "sample_order": oid,
        "sizes_bytes": {"oms.sqlite": (ri.run_dir / "sources" / "oms" / "oms.sqlite").stat().st_size,
                        "warehouse.duckdb": (ri.run_dir / "warehouse" / "warehouse.duckdb").stat().st_size},
    }
    # la même somme des deux côtés : les deux bases disent la même chose, à des vitesses différentes
    a = sum(r[2] for r in oms.execute(q_agg_sqlite).fetchall())
    b = sum(r[2] for r in duck.execute(q_agg_duck).fetchall())
    res["same_total"] = abs(a - b) < 1e-3 * max(1, abs(a))
    res["total_revenue"] = round(b, 2)
    oms.close()
    duck.close()
    return res
