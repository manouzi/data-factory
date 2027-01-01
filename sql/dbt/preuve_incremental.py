"""Rejoue le chargement incrémental nuit par nuit et vérifie qu'il donne le même résultat qu'un calcul complet.

    sql/dbt/run.sh <run_id> preuve-incremental

Mesure aussi ce qu'aurait perdu un filtre naïf sur la date du scan.
"""
import json
import multiprocessing
import os
import sys

import duckdb
from dbt.cli.main import dbtRunner

variables = json.loads(sys.argv[1])
ENTREPOT, BASE = os.environ["OSTRAL_WAREHOUSE"], os.environ["OSTRAL_DBT_DB"]
COLS = "tracking_no, order_id, warehouse_id, picked_up_at, delivered_at, failed_attempts, parcels, round(billed_amount, 6)"


def sql(requete: str):
    with duckdb.connect() as con:
        con.execute(f"ATTACH '{ENTREPOT}' AS entrepot (READ_ONLY); ATTACH '{BASE}' AS dbt (READ_ONLY)")
        return con.execute(requete).fetchall()


def dbt(*args: str, lot: int) -> None:
    r = dbtRunner().invoke(["--quiet", "run", "--select", "suivi_colis", *args, "--project-dir", "sql", "--profiles-dir", "sql",
                            "--vars", json.dumps({**variables, "lot_max": lot})])
    if not r.success:
        sys.exit(f"dbt a échoué au lot {lot} : {r.exception or r.result}")


lots = [r[0] for r in sql("select distinct _batch_id from entrepot.raw.tms__tracking_events order by 1")]


def rejouer() -> None:
    for i, lot in enumerate(lots):
        dbt(*(["--full-refresh"] if i == 0 else []), lot=lot)
    dbt(lot=lots[-1])                      # relancer la même nuit ne doit rien changer


# dbt garde le fichier DuckDB ouvert : il travaille dans un processus à part, terminé avant la vérification
p = multiprocessing.get_context("fork").Process(target=rejouer)
p.start()
p.join()
if p.exitcode:
    sys.exit(p.exitcode)

ecart = sql(f"""select (select count(*) from (select {COLS} from entrepot.core.fact_shipment except all select {COLS} from dbt.incremental.suivi_colis))
                     + (select count(*) from (select {COLS} from dbt.incremental.suivi_colis except all select {COLS} from entrepot.core.fact_shipment))""")[0][0]
colis = sql("select count(*) from dbt.incremental.suivi_colis")[0][0]
print(f"{len(lots)} nuits rejouées, {colis} colis, {ecart} différence(s) avec le calcul complet")

scans, livraisons = sql("""
with fin as (select _batch_id, max(event_time) as m from entrepot.raw.tms__tracking_events group by 1),
     repere as (select _batch_id, max(m) over (order by _batch_id rows between unbounded preceding and 1 preceding) as vu from fin)
select count(*), count(*) filter (where event = 'DELIVERED')
from entrepot.raw.tms__tracking_events t join repere r using (_batch_id) where t.event_time <= r.vu""")[0]
print(f"un filtre sur la date du scan aurait perdu {scans} scans, dont {livraisons} livraisons")
sys.exit(bool(ecart))
