"""Projet SQL : découverte des modèles, rendu, dépendances, exécution dans DuckDB.

Conventions (identiques à dbt, pour qu'une migration soit un copier-coller) :
  - un modèle = un fichier ``sql/<couche>/<nom>.sql`` contenant **un seul SELECT** ;
  - ``{{ ref('nom') }}`` référence un autre modèle ou une table de correspondance (``sql/seeds/*.csv``) ;
  - ``{{ source('systeme', 'table') }}`` référence une table brute déclarée dans ``sql/sources.yml`` ;
  - ``{{ var('nom') }}`` insère une variable du lot (dates du run).
Les dépendances ne sont pas déclarées à la main : elles sont **lues dans le SQL** (comme dbt).
La couche (dossier de premier niveau) donne le schéma DuckDB : staging, core, marts.

Ce que ce petit moteur ne fait PAS (et qui justifierait dbt) : macros Jinja, matérialisations
incrémentales, tests génériques paramétrables, documentation générée, packages, sélecteurs de graphe.
"""
from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import yaml

from .common import DUCKDB_LOCAL_TZ, SQL_DIR

REF = re.compile(r"\{\{\s*ref\(\s*['\"]([\w]+)['\"]\s*\)\s*\}\}")
SRC = re.compile(r"\{\{\s*source\(\s*['\"](\w+)['\"]\s*,\s*['\"](\w+)['\"]\s*\)\s*\}\}")
VAR = re.compile(r"\{\{\s*var\(\s*['\"](\w+)['\"]\s*\)\s*\}\}")
LAYERS = ["staging", "core", "marts"]


@dataclass
class Model:
    name: str
    layer: str
    path: Path
    sql: str
    refs: list[str] = field(default_factory=list)
    sources: list[tuple[str, str]] = field(default_factory=list)

    @property
    def relation(self) -> str:
        return f"{self.layer}.{self.name}"

    @property
    def file(self) -> str:
        """Chemin lisible du fichier (relatif au dépôt, ou au bac à sable pour une surcharge)."""
        parts = Path(self.path).resolve().parts
        for anchor in ("sql_overlay", "sql"):
            if anchor in parts:
                i = len(parts) - 1 - parts[::-1].index(anchor)
                return "/".join(parts[i:])
        return str(self.path)

    @property
    def description(self) -> str:
        lines = []
        for ln in self.sql.splitlines():
            if ln.startswith("--"):
                lines.append(ln[2:].strip())
            elif ln.strip():
                break
        return " ".join(lines)


class SqlProject:
    def __init__(self, sql_dir: Path = SQL_DIR, overlay: Path | None = None):
        self.dir = Path(sql_dir)
        self.overlay = Path(overlay) if overlay else None
        self.models: dict[str, Model] = {}
        for layer in LAYERS:
            for p in sorted((self.dir / layer).rglob("*.sql")):
                self._add(layer, p)
        if self.overlay and self.overlay.exists():      # surcharge locale (incidents de définition)
            for layer in LAYERS:
                for p in sorted((self.overlay / layer).rglob("*.sql")):
                    self._add(layer, p)
        self.seeds = {p.stem: p for p in sorted((self.dir / "seeds").glob("*.csv"))}
        self.sources_cfg = yaml.safe_load((self.dir / "sources.yml").read_text(encoding="utf-8"))
        self.tests_dir = self.dir / "tests"
        self.meta = yaml.safe_load((self.dir / "models.yml").read_text(encoding="utf-8")) if (self.dir / "models.yml").exists() else {}

    def _add(self, layer: str, p: Path) -> None:
        sql = p.read_text(encoding="utf-8")
        self.models[p.stem] = Model(p.stem, layer, p, sql, sorted(set(REF.findall(sql))), sorted(set(SRC.findall(sql))))

    # -------------------------------------------------------------- sources déclarées
    def source_tables(self) -> list[dict]:
        out = []
        for s in self.sources_cfg["sources"]:
            for t in s["tables"]:
                fresh = t["freshness"] if "freshness" in t else s.get("freshness")
                out.append({"source": s["name"], "table": t["name"], "relation": f"raw.{s['name']}__{t['name']}",
                            "system": s.get("system"), "owner": s.get("owner"), "format": t.get("format", "parquet"),
                            "description": t.get("description", ""), "source_description": s.get("description", ""),
                            "columns": t.get("columns", {}), "json_columns": t.get("json_columns"), "freshness": fresh})
        return out

    # -------------------------------------------------------------- rendu et graphe
    def resolve(self, name: str) -> str:
        if name in self.models:
            return self.models[name].relation
        if name in self.seeds or name == "kpi_catalog":
            return f"seeds.{name}"
        raise KeyError(f"ref('{name}') : modèle ou table de correspondance inconnu")

    def render(self, name: str, variables: dict) -> str:
        m = self.models[name]
        sql = REF.sub(lambda g: self.resolve(g.group(1)), m.sql)
        sql = SRC.sub(lambda g: f"raw.{g.group(1)}__{g.group(2)}", sql)
        sql = VAR.sub(lambda g: str(variables[g.group(1)]), sql)
        return sql

    def deps(self, name: str) -> list[str]:
        return [r for r in self.models[name].refs if r in self.models]

    def order(self) -> list[str]:
        """Tri topologique (Kahn) ; lève une erreur en cas de cycle."""
        indeg = {n: len(self.deps(n)) for n in self.models}
        children: dict[str, list[str]] = {n: [] for n in self.models}
        for n in self.models:
            for d in self.deps(n):
                children[d].append(n)
        ready = sorted([n for n, k in indeg.items() if k == 0], key=lambda n: (LAYERS.index(self.models[n].layer), n))
        out = []
        while ready:
            n = ready.pop(0)
            out.append(n)
            for c in children[n]:
                indeg[c] -= 1
                if indeg[c] == 0:
                    ready.append(c)
            ready.sort(key=lambda n: (LAYERS.index(self.models[n].layer), n))
        if len(out) != len(self.models):
            raise ValueError(f"cycle dans les modèles : {sorted(set(self.models) - set(out))}")
        return out


def connect(db_path: Path | str, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db_path), read_only=read_only)
    con.execute(f"SET TimeZone = '{DUCKDB_LOCAL_TZ}'")
    con.execute("SET threads = 4")            # machine partagée : on borne le parallélisme
    con.execute("SET memory_limit = '4GB'")
    return con


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def create_raw_views(con, project: SqlProject, wh: Path) -> dict:
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    info = {}
    for t in project.source_tables():
        d = Path(wh) / "raw" / t["source"] / t["table"]
        rel = t["relation"]
        if t["format"] == "json":
            files = sorted(d.glob("batch=*.json.gz")) if d.exists() else []
            if files:
                cols = "{" + ", ".join(f"{_q(k)}: {_q(v)}" for k, v in t["json_columns"].items()) + "}"
                con.execute(f"CREATE OR REPLACE VIEW {rel} AS SELECT * FROM read_json({_q(str(d / 'batch=*.json.gz'))}, "
                            f"format='newline_delimited', columns={cols})")
            else:
                cols = ", ".join(f"CAST(NULL AS {v}) AS {k}" for k, v in t["json_columns"].items())
                con.execute(f"CREATE OR REPLACE VIEW {rel} AS SELECT {cols} WHERE false")
        else:
            files = sorted(d.glob("batch=*.parquet")) if d.exists() else []
            if files:
                con.execute(f"CREATE OR REPLACE VIEW {rel} AS SELECT * FROM read_parquet({_q(str(d / 'batch=*.parquet'))}, union_by_name=true)")
            else:
                cols = ", ".join(f'CAST(NULL AS {v}) AS "{k}"' for k, v in t["columns"].items())
                meta = "CAST(NULL AS VARCHAR) AS _source_file, CAST(NULL AS BIGINT) AS _source_row, " \
                       "CAST(NULL AS INTEGER) AS _batch_id, CAST(NULL AS TIMESTAMP) AS _ingested_at"
                con.execute(f"CREATE OR REPLACE VIEW {rel} AS SELECT {cols}, {meta} WHERE false")
        info[rel] = {"files": len(files)}
    return info


def insert_rows(con, table: str, rows: list[tuple]) -> None:
    """Insertion en masse dans une table existante (executemany de DuckDB traite ligne à ligne : ~5 ms/ligne
    sur une base volumineuse). Les lignes passent par une table Polars enregistrée comme vue."""
    if not rows:
        return
    import polars as pl
    cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
    df = pl.DataFrame(rows, schema=cols, orient="row", infer_schema_length=None)
    path = Path(tempfile.mkstemp(suffix=".parquet")[1])
    try:
        df.write_parquet(path)
        con.execute(f"INSERT INTO {table} SELECT * FROM read_parquet({_q(str(path))})")
    finally:
        path.unlink(missing_ok=True)


def load_seeds(con, project: SqlProject, kpis: list[dict]) -> dict:
    con.execute("CREATE SCHEMA IF NOT EXISTS seeds")
    out = {}
    for name, p in project.seeds.items():
        con.execute(f"CREATE OR REPLACE TABLE seeds.{name} AS SELECT * FROM read_csv({_q(str(p))}, header=true, all_varchar=false)")
        out[name] = con.execute(f"SELECT count(*) FROM seeds.{name}").fetchone()[0]
    con.execute("""CREATE OR REPLACE TABLE seeds.kpi_catalog (kpi_id VARCHAR, name VARCHAR, owner VARCHAR, unit VARCHAR,
                   direction VARCHAR, target DOUBLE, alert DOUBLE, grain VARCHAR, definition VARCHAR)""")
    insert_rows(con, "seeds.kpi_catalog",
                    [(k["id"], k["name"], k["owner"], k["unit"], k["direction"], k.get("target"), k.get("alert"),
                      k["grain"], k["definition"]) for k in kpis])
    out["kpi_catalog"] = len(kpis)
    return out


def run_model(con, project: SqlProject, name: str, variables: dict) -> int:
    m = project.models[name]
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {m.layer}")
    sql = project.render(name, variables)
    con.execute(f"CREATE OR REPLACE TABLE {m.relation} AS\n{sql}")
    return con.execute(f"SELECT count(*) FROM {m.relation}").fetchone()[0]


def fetch(con, sql: str, params=None, limit: int | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    rows = cur.fetchmany(limit) if limit else cur.fetchall()
    return [dict(zip(cols, r)) for r in rows]
