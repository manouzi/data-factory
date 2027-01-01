"""Compare, ligne à ligne, les tables construites par dbt et celles de l'orchestrateur maison.

Toutes les colonnes doivent être égales. Seule tolérance : 1e-9 en relatif sur les nombres flottants, car une somme
de flottants change au dernier chiffre selon l'ordre dans lequel DuckDB lit les lignes.

    uv run python sql/dbt/comparer.py <entrepot.duckdb> <dbt.duckdb>
"""
import sys

import duckdb

maison, dbt = sys.argv[1:3]
con = duckdb.connect()
con.execute(f"ATTACH '{maison}' AS maison (READ_ONLY); ATTACH '{dbt}' AS dbt (READ_ONLY)")
LISTE = """select table_schema || '.' || table_name from information_schema.tables
           where table_catalog = ? and table_schema in ('staging', 'core', 'marts') order by 1"""
tables, autres = ([r[0] for r in con.execute(LISTE, [c]).fetchall()] for c in ("maison", "dbt"))
if tables != autres:
    sys.exit(f"tables différentes : {sorted(set(tables) ^ set(autres))}")


def signature(catalogue: str, t: str) -> list:
    return con.execute(f"select column_name, column_type from (describe {catalogue}.{t})").fetchall()


ecarts, lignes = [], 0
for t in tables:
    if signature("maison", t) != signature("dbt", t):
        ecarts.append(f"{t} : colonnes ou types différents")
        continue
    lignes += con.execute(f"select count(*) from maison.{t}").fetchone()[0]
    flottants = [c for c, typ in signature("dbt", t) if typ in ("DOUBLE", "FLOAT")]
    exacts = [c for c, typ in signature("dbt", t) if c not in flottants]
    ordre = ", ".join(f'"{c}"' for c in exacts + flottants)
    egal = " and ".join([f'm."{c}" is not distinct from d."{c}"' for c in exacts] + [
        f'(m."{c}" is not distinct from d."{c}" or coalesce(abs(m."{c}" - d."{c}") '
        f'<= 1e-9 * greatest(abs(m."{c}"), abs(d."{c}"), 1), false))' for c in flottants])
    n = con.execute(f"""with m as (select *, row_number() over (order by {ordre}) as _rang from maison.{t}),
                             d as (select *, row_number() over (order by {ordre}) as _rang from dbt.{t})
                        select count(*) from m full join d using (_rang) where not coalesce({egal}, false)
                                                                            or m._rang is null or d._rang is null""").fetchone()[0]
    if n:
        ecarts.append(f"{t} : {n} lignes différentes")
print("\n".join(ecarts) or f"{len(tables)} tables identiques, {lignes:,} lignes comparées".replace(",", " "))
sys.exit(bool(ecarts))
