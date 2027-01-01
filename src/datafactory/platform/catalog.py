"""Catalogue des données : tables, colonnes, propriétaires, volumes, fraîcheur, amont et aval.

Le catalogue est *calculé* à chaque construction (jamais saisi à la main) : les descriptions
viennent du SQL (commentaire d'en-tête) et de ``sql/models.yml`` / ``sql/sources.yml`` ; les
volumes, types et fraîcheurs viennent de DuckDB. Un catalogue rédigé à la main finit toujours
par mentir ; un catalogue calculé peut seulement être incomplet.
"""
from __future__ import annotations

from pathlib import Path

from .common import RunInfo, dir_size
from .transform import SqlProject, fetch

LAYER_OF_SCHEMA = {"raw": "raw", "seeds": "seeds", "staging": "staging", "core": "core", "marts": "marts", "ops": "ops"}


def build_catalog(con, project: SqlProject, kpis: list[dict], wh: Path, ri: RunInfo) -> dict:
    meta = {m["name"]: m for m in project.meta.get("models", [])}
    src = {t["relation"]: t for t in project.source_tables()}
    downstream: dict[str, set] = {}
    upstream: dict[str, list] = {}
    for n, m in project.models.items():
        ups = [f"raw.{a}__{b}" for a, b in m.sources] + [project.resolve(r) for r in m.refs]
        upstream[m.relation] = ups
        for u in ups:
            downstream.setdefault(u, set()).add(m.relation)
    cols = fetch(con, """select table_schema, table_name, column_name, data_type, ordinal_position
                         from information_schema.columns
                         where table_schema in ('raw','seeds','staging','core','marts','ops')
                         order by table_schema, table_name, ordinal_position""")
    by_rel: dict[str, list] = {}
    for c in cols:
        by_rel.setdefault(f"{c['table_schema']}.{c['table_name']}", []).append(c)
    kpi_owner = {k["model"]: k["owner"] for k in kpis}      # un modèle kpi_* appartient au propriétaire du KPI
    tables = []
    for rel, cl in sorted(by_rel.items()):
        schema, name = rel.split(".", 1)
        m = project.models.get(name)
        mm = meta.get(name, {})
        s = src.get(rel)
        try:
            rows = con.execute(f"select count(*) from {rel}").fetchone()[0]
        except Exception:  # noqa: BLE001
            rows = None
        fresh = None
        if schema == "raw":
            try:
                fresh = con.execute(f"select max(_ingested_at) from {rel}").fetchone()[0]
            except Exception:  # noqa: BLE001
                fresh = None
        col_meta = (mm.get("columns") or {})
        declared = (s or {}).get("columns", {})
        tables.append({
            "relation": rel, "layer": LAYER_OF_SCHEMA.get(schema, schema), "name": name,
            "description": (m.description if m else (s["description"] if s else _ops_desc(rel))),
            "owner": (mm.get("owner") or (s or {}).get("owner") or kpi_owner.get(name)
                      or ("DATA" if schema in ("ops", "seeds") else None)),
            "grain": mm.get("grain"), "rows": rows, "last_loaded_at": str(fresh) if fresh else None,
            "source_system": (s or {}).get("system"),
            "file": m.file if m else None,
            "upstream": upstream.get(rel, []), "downstream": sorted(downstream.get(rel, [])),
            "columns": [{"name": c["column_name"], "type": c["data_type"],
                         "description": (col_meta.get(c["column_name"]) or {}).get("description"),
                         "tests": [t if isinstance(t, str) else next(iter(t)) for t in
                                   ((col_meta.get(c["column_name"]) or {}).get("tests") or [])],
                         "declared_type": declared.get(c["column_name"])} for c in cl],
            "parquet_bytes": _pq(wh, schema, name),
        })
    return {"format": "datafactory.catalog/1", "run_id": ri.run_id, "tables": tables,
            "glossary": project.meta.get("glossary", []),
            "kpis": [{k2: k[k2] for k2 in ("id", "name", "definition", "formula", "grain", "unit", "owner", "sources",
                                           "direction", "target", "alert", "model") if k2 in k} |
                     {"reconciliation_note": k.get("reconciliation_note")} for k in kpis],
            "sizes": {"raw_bytes": dir_size(wh / "raw"), "parquet_bytes": dir_size(wh / "parquet")}}


def _pq(wh: Path, schema: str, name: str):
    p = wh / "parquet" / schema / f"{name}.parquet"
    return p.stat().st_size if p.exists() else None


def _ops_desc(rel: str) -> str:
    return {"ops.quality_results": "Résultats des contrôles de qualité de la dernière construction.",
            "ops.reconciliation": "Comparaison, jour par jour, de chaque KPI à la vérité du simulateur.",
            "seeds.kpi_catalog": "Catalogue des KPI (chargé depuis platform/kpis.yaml).",
            "seeds.map_sites": "Correspondance codes de site WMS → identifiants d'entrepôt du SI.",
            "seeds.map_months_fr": "Mois en toutes lettres → numéro (lecture du classeur Excel).",
            "seeds.map_movement_reasons": "Codes de mouvement WMS → motifs."}.get(rel, "")
