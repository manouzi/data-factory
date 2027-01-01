"""Catalogue des KPI et réconciliation avec la vérité du simulateur.

La réconciliation est la preuve que la plateforme ne ment pas : chaque valeur du
mart est recalculée à partir de ``truth/daily.parquet`` (les compteurs internes du
moteur) et comparée. Trois verdicts :

- ``conforme``        : écart dans la tolérance ;
- ``écart documenté`` : jour exclu par une règle écrite dans le catalogue
                         (cohorte pas encore mûre, instantané unique…) ;
- ``divergent``       : écart inexpliqué — un test échoue.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from .common import PLATFORM_DIR
from .transform import fetch, insert_rows


@lru_cache(maxsize=1)
def _catalog_cached(mtime: float) -> dict:
    return yaml.safe_load((PLATFORM_DIR / "kpis.yaml").read_text(encoding="utf-8"))


def catalog() -> list[dict]:
    p = PLATFORM_DIR / "kpis.yaml"
    return _catalog_cached(p.stat().st_mtime)["kpis"]


def kpi(kpi_id: str) -> dict:
    for k in catalog():
        if k["id"] == kpi_id:
            return k
    raise KeyError(f"KPI inconnu : {kpi_id}")


def _q(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def register_truth(con, run_dir: Path) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS truth")
    for name in ("daily", "events", "purchase_orders"):
        p = Path(run_dir) / "truth" / f"{name}.parquet"
        con.execute(f"CREATE OR REPLACE VIEW truth.{name} AS SELECT * FROM read_parquet({_q(str(p))})")


def reconcile(con, run_dir: Path, days: int) -> list[dict]:
    """Compare chaque KPI du mart au calcul direct sur la vérité. Écrit ops.reconciliation."""
    register_truth(con, run_dir)
    out = []
    for k in catalog():
        if "truth_sql" in k:
            tsql = k["truth_sql"].replace("truth_events", "truth.events").replace("truth_purchase_orders", "truth.purchase_orders")
        else:
            tsql = f"select cast(date as date) as date_day, ({k['truth']})::double as value from truth.daily"
        rows = fetch(con, f"""
            with t as ({tsql}),
                 m as (select date_day, value from marts.mart_kpi_daily where kpi_id = {_q(k['id'])}),
                 d as (select date_day, day_index from core.dim_date)
            select d.date_day, d.day_index, m.value as platform_value, t.value as truth_value
            from d left join m using (date_day) left join t using (date_day)
            order by d.date_day""")
        tol = float(k.get("tolerance", 0) or 0)
        rtol = float(k.get("rel_tolerance", 0) or 0)
        for r in rows:
            p, t = r["platform_value"], r["truth_value"]
            excluded = None
            if k.get("only_last_day") and r["day_index"] != days - 1:
                excluded = "instantané publié uniquement le dernier jour"
            if k.get("skip_last_days") and r["day_index"] >= days - int(k["skip_last_days"]):
                excluded = f"cohorte non mûre (derniers {k['skip_last_days']} jours)"
            if p is None and t is None:
                verdict, diff = "conforme", 0.0
            elif p is None or t is None:
                verdict, diff = ("écart documenté" if excluded else "divergent"), None
            else:
                diff = float(p) - float(t)
                ok = abs(diff) <= max(tol, rtol * abs(float(t))) + 1e-12
                verdict = "conforme" if ok else ("écart documenté" if excluded else "divergent")
            if excluded and p is None and t is not None:
                verdict = "écart documenté"
            out.append({"kpi_id": k["id"], "date_day": r["date_day"], "platform_value": p, "truth_value": t,
                        "diff": diff, "verdict": verdict, "rule": excluded})
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute("""CREATE OR REPLACE TABLE ops.reconciliation (kpi_id VARCHAR, date_day DATE, platform_value DOUBLE,
                   truth_value DOUBLE, diff DOUBLE, verdict VARCHAR, rule VARCHAR)""")
    insert_rows(con, "ops.reconciliation",
                    [(r["kpi_id"], r["date_day"], r["platform_value"], r["truth_value"], r["diff"], r["verdict"], r["rule"])
                     for r in out])
    return out


def summarize(recon: list[dict]) -> dict:
    by: dict[str, dict] = {}
    for r in recon:
        b = by.setdefault(r["kpi_id"], {"conforme": 0, "écart documenté": 0, "divergent": 0, "max_abs_diff": 0.0})
        b[r["verdict"]] += 1
        if r["verdict"] == "conforme" and r["diff"] is not None:
            b["max_abs_diff"] = max(b["max_abs_diff"], abs(r["diff"]))
    return by
