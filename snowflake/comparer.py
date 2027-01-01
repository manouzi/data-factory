"""Compare les tables de Snowflake (ou de l'émulateur) à celles de DuckDB pour un même run.

Les nombres sont comparés à 1e-6 près en relatif. Une colonne technique est ignorée : attr_hash, l'empreinte d'une ligne, car les
deux bases n'écrivent pas un nombre en texte de la même façon (1.5 ou 1.50).
"""
from __future__ import annotations

import math
import os
import sys
from datetime import date, datetime
from decimal import Decimal

import duckdb
from charger import connexion

IGNOREES = {"attr_hash"}


def normaliser(v):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    return datetime(v.year, v.month, v.day) if isinstance(v, date) else str(v)


def cle(ligne):
    return tuple((v is None, type(v).__name__, 0 if v is None else round(v, 4) if isinstance(v, float) else v) for v in ligne)


def egal(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
    return a == b


def main(run_id: str) -> None:
    duck = duckdb.connect(f"runs/{run_id}/warehouse/warehouse.duckdb", read_only=True)
    base, ecarts, lignes = os.environ.get("SNOWFLAKE_DATABASE", "OSTRAL"), [], 0
    tables = duck.execute("""select table_schema, table_name from information_schema.tables
                             where table_schema in ('staging', 'core', 'marts') order by 1, 2""").fetchall()
    with connexion() as sf:
        for schema, t in tables:
            cols = [c for (c,) in duck.execute(f"select column_name from (describe {schema}.{t})").fetchall() if c not in IGNOREES]
            requete = f"select {', '.join(cols)} from {{}}{schema}.{t}"
            a = sorted((tuple(map(normaliser, r)) for r in duck.execute(requete.format("")).fetchall()), key=cle)
            b = sorted((tuple(map(normaliser, r)) for r in sf.cursor().execute(requete.format(base + ".")).fetchall()), key=cle)
            faux: dict = {}                             # colonne -> premier exemple d'écart
            for x, y in zip(a, b):
                for i, c in enumerate(cols):
                    if not egal(x[i], y[i]):
                        faux.setdefault(c, (x[i], y[i]))
            lignes += len(a)
            if len(a) != len(b) or faux:
                ecarts.append(f"{schema}.{t} : {len(a)} lignes contre {len(b)}, colonnes différentes : {faux or 'aucune'}")
    print("\n".join(ecarts) or f"{len(tables)} tables identiques, {lignes} lignes comparées")
    sys.exit(bool(ecarts))


if __name__ == "__main__":
    main(sys.argv[1])
