"""Charge les tables brutes d'un run dans Snowflake : DuckDB -> Parquet -> stage interne -> COPY INTO.

    uv run --group snowflake python snowflake/charger.py <run_id>

Connexion par variables d'environnement : SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PASSWORD, SNOWFLAKE_WAREHOUSE,
et SNOWFLAKE_DATABASE (OSTRAL par défaut). Rien n'est écrit dans le dépôt.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import duckdb
import snowflake.connector

TYPES = {"BIGINT": "NUMBER(38,0)", "INTEGER": "NUMBER(38,0)", "DOUBLE": "FLOAT", "VARCHAR": "VARCHAR", "TIMESTAMP": "TIMESTAMP_NTZ"}
MORCEAU = int(os.environ.get("CRM_MORCEAU", "0"))


def connexion():
    env = os.environ
    return snowflake.connector.connect(
        account=env["SNOWFLAKE_ACCOUNT"], user=env["SNOWFLAKE_USER"], password=env["SNOWFLAKE_PASSWORD"],
        warehouse=env.get("SNOWFLAKE_WAREHOUSE"), role=env.get("SNOWFLAKE_ROLE"),
        **({"host": env["SNOWFLAKE_HOST"], "port": int(env["SNOWFLAKE_PORT"]), "protocol": "http"} if "SNOWFLAKE_HOST" in env else {}))


def nom(c: str) -> str:
    """Snowflake met en majuscules tout nom sans guillemets : « Commande » et « Créé le » doivent garder les leurs."""
    return c if c.isidentifier() and c.isascii() and c.islower() else f'"{c}"'


def main(run_id: str) -> None:
    src = duckdb.connect(f"runs/{run_id}/warehouse/warehouse.duckdb", read_only=True)
    base = os.environ.get("SNOWFLAKE_DATABASE", "OSTRAL")
    with connexion() as sf, tempfile.TemporaryDirectory() as tmp:
        c = sf.cursor()
        c.execute(f"CREATE DATABASE IF NOT EXISTS {base}")
        c.execute(f"CREATE SCHEMA IF NOT EXISTS {base}.raw")
        c.execute(f"USE SCHEMA {base}.raw")
        c.execute("CREATE OR REPLACE TEMPORARY STAGE depot FILE_FORMAT = (TYPE = PARQUET)")
        for (table,) in src.execute("select view_name from duckdb_views() where schema_name = 'raw' order by 1").fetchall():
            cols = src.execute(f"select column_name, column_type from (describe raw.{table})").fetchall()
            fichier = Path(tmp) / f"{table}.parquet"
            # une structure (réponse JSON du CRM) voyage en texte, un horodatage aussi : aucune ambiguïté de type à l'arrivée
            select = ", ".join(f'to_json("{n}")::varchar as "{n}"' if t.startswith("STRUCT") else
                               f'"{n}"::varchar as "{n}"' if t == "TIMESTAMP" else f'"{n}"' for n, t in cols)
            origine = f"raw.{table}"
            if MORCEAU and "response" in dict(cols):        # mêmes données, pages plus courtes : pour l'émulateur seulement
                n = f"range(0, len(response.data), {MORCEAU})"
                origine = (f"(select * replace (struct_pack(data := response.data[i + 1 : i + {MORCEAU}], paging := response.paging) as response) "
                           f"from (select *, unnest({n}) as i from raw.{table}))")
            src.execute(f"COPY (select {select} from {origine}) TO '{fichier}' (FORMAT parquet)")
            ddl = ", ".join(f"{nom(n)} {TYPES.get(t, 'VARIANT')}" for n, t in cols)
            lecture = ", ".join(f'PARSE_JSON($1:"{n}"::VARCHAR)' if t.startswith("STRUCT") else f'$1:"{n}"::{TYPES[t]}' for n, t in cols)
            c.execute(f"CREATE OR REPLACE TABLE {table} ({ddl})")
            c.execute(f"PUT 'file://{fichier}' @depot AUTO_COMPRESS = FALSE OVERWRITE = TRUE")
            c.execute(f"COPY INTO {table} FROM (SELECT {lecture} FROM @depot/{fichier.name}) FILE_FORMAT = (TYPE = PARQUET)")
            attendu = src.execute(f"select count(*) from {origine}").fetchall()[0][0]
            obtenu = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table:28} {obtenu:>9} lignes", "" if obtenu == attendu else f"ATTENDU {attendu}")
            if obtenu != attendu:
                sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
