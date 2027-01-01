"""Construction complète de la plateforme data d'un run : ``build(run_dir)``.

DAG exécuté par l'orchestrateur maison :

    sources ─┬─ ingest.oms ─┐
             ├─ ingest.wms ─┤
             ├─ …  (8)      ├─ raw.views ─┐
             └─ ingest.app ─┘             ├─ staging.* ─ core.* ─ marts.* ─┬─ quality ─┬─ governance
                             seeds ───────┘                                └─ reconcile┘   (catalogue, lignage)
                                                                            export.parquet

Tout est écrit dans ``runs/<id>/warehouse/`` :
  raw/            Parquet brut, un fichier par lot (+ JSON compressé pour l'API CRM)
  warehouse.duckdb  schémas raw (vues), seeds, staging, core, marts, ops
  parquet/        export Parquet des couches core et marts (lecture par Polars, Spark, etc.)
  _state/         état d'ingestion par source (filigranes, fichiers vus, schémas)
  _ops/           journal des tâches, historique qualité, OpenLineage, catalogue, lignage, builds
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..sim.engine import HOLDING_RATE_YEAR
from .common import (PLATFORM_VERSION, SQL_DIR, append_jsonl, dir_size, load_run, read_json, read_jsonl,
                     write_json)
from .ingest import ingest_in_process, SYSTEM_ORDER, Ingestor
from .orchestrator import Orchestrator, Task
from .transform import SqlProject, connect, create_raw_views, load_seeds, run_model
from . import kpis as K
from . import quality as Q


def warehouse_dir(run_dir: Path) -> Path:
    return Path(run_dir) / "warehouse"


def build(run_dir: Path | str, *, resume: bool = False, fresh: bool = True, sources_dir: Path | None = None,
          wh_dir: Path | None = None, sql_overlay: Path | None = None, fail_at: dict | None = None,
          skip_sources: bool = False, label: str = "", until_day: int | None = None) -> dict:
    """Construit (ou reconstruit) la plateforme d'un run et renvoie le résumé de l'exécution.

    resume      : reprendre la dernière exécution en échec (les tâches réussies ne sont pas rejouées,
                  l'ingestion repart de son état enregistré).
    fresh       : repartir d'un entrepôt vide (ignoré si resume).
    fail_at     : {"system": "crm", "batch": 12} pour simuler une interruption d'ingestion.
    sql_overlay : dossier de modèles SQL qui remplacent ceux de sql/ (incidents de définition).
    until_day   : ne rejouer les lots que jusqu'au matin qui suit ce jour (« ce que la direction voyait ce jour-là »).
    """
    t_start = time.perf_counter()
    ri = load_run(run_dir)
    wh = Path(wh_dir) if wh_dir else warehouse_dir(ri.run_dir)
    src = Path(sources_dir) if sources_dir else ri.run_dir / "sources"
    ops = wh / "_ops"
    prev = None
    if resume:
        builds = read_jsonl(ops / "builds.jsonl")
        prev = builds[-1]["build_id"] if builds else None
    elif fresh and wh.exists():
        keep = read_jsonl(ops / "builds.jsonl"), read_jsonl(ops / "task_runs.jsonl"), read_jsonl(ops / "quality_history.jsonl")
        shutil.rmtree(wh)
        # l'historique des exécutions survit aux reconstructions : c'est lui qui permet de comparer
        for name, rows in zip(("builds", "task_runs", "quality_history"), keep):
            for r in rows:
                append_jsonl(ops / f"{name}.jsonl", r)
    wh.mkdir(parents=True, exist_ok=True)
    build_id = datetime.now().strftime("B%Y%m%d-%H%M%S-%f")[:-3]
    project = SqlProject(SQL_DIR, overlay=sql_overlay)
    catalog = K.catalog()
    n_days = ri.days if until_day is None else min(ri.days, until_day + 1)
    # taux de possession du stock : hypothèse financière du scénario (paramètre holding_rate, 20 %/an par défaut)
    holding_rate = (ri.manifest.get("params") or {}).get("holding_rate") or HOLDING_RATE_YEAR
    variables = {"start_date": ri.start.date().isoformat(), "end_date": (ri.start + timedelta(days=n_days)).date().isoformat(),
                 "holding_rate": holding_rate}
    con = connect(wh / "warehouse.duckdb")
    shared: dict = {"con": con, "counts": {}}
    orch = Orchestrator(ops, build_id, shared)
    ing = Ingestor(ri, wh, src)

    # ---------------------------------------------------------------- tâches Python
    def t_sources(ctx):
        if skip_sources and (src / "_manifest.json").exists():
            return {"details": "sources existantes conservées"}
        from .sources import generate_sources
        m = generate_sources(ri.run_dir)
        return {"rows_out": sum(v for s in m["stats"].values() for v in _ints(s)), "details": m["durations_s"]}

    orch.add(Task("sources", t_sources, layer="sources", description="Fabriquer les 8 systèmes sources à partir de truth/",
                  inputs=["truth"], outputs=[f"sources/{s}" for s in SYSTEM_ORDER]))

    # ingestion : une source par processus (4 au plus) ; DATAFACTORY_INGEST_PROCESSES=0 pour tout faire en série
    use_proc = int(os.environ.get("DATAFACTORY_INGEST_PROCESSES", "4")) > 0

    def make_ingest(system):
        def t(ctx):
            fa = fail_at.get("batch") if fail_at and fail_at.get("system") == system else None
            if use_proc:
                r = ingest_in_process(str(ri.run_dir), str(wh), str(ing.src), system, fa, n_days - 1)
            else:
                r = ing.ingest_system(system, fail_at=fa, until_batch=n_days - 1)
            return {"rows_in": r["rows"], "rows_out": r["rows"] - r["quarantined"], "details": r}
        return t

    for s in SYSTEM_ORDER:
        orch.add(Task(f"ingest.{s}", make_ingest(s), deps=["sources"], layer="ingestion", parallel=True,
                      description=f"Lots nocturnes de la source {s.upper()} vers raw/{s}",
                      inputs=[f"sources/{s}"], outputs=[f"raw/{s}"]))

    def t_raw(ctx):
        info = create_raw_views(con, project, wh)
        return {"rows_out": len(info), "details": info}

    orch.add(Task("raw.views", t_raw, deps=[f"ingest.{s}" for s in SYSTEM_ORDER], layer="raw",
                  description="Exposer les fichiers bruts comme vues DuckDB (raw.<source>__<table>)",
                  outputs=[t["relation"] for t in project.source_tables()]))

    def t_seeds(ctx):
        r = load_seeds(con, project, catalog)
        return {"rows_out": sum(r.values()), "details": r}

    orch.add(Task("seeds", t_seeds, layer="seeds", description="Tables de correspondance et catalogue des KPI",
                  outputs=[f"seeds.{n}" for n in [*project.seeds, "kpi_catalog"]]))

    # ---------------------------------------------------------------- modèles SQL
    for name in project.order():
        m = project.models[name]

        def t_model(ctx, name=name):
            n = run_model(con, project, name, variables)
            shared["counts"][project.models[name].relation] = n
            rin = sum(shared["counts"].get(project.resolve(r), 0) for r in project.models[name].refs)
            return {"rows_out": n, "rows_in": rin or None}

        deps = [f"{project.models[d].layer}.{d}" for d in project.deps(name)]
        if m.sources:
            deps.append("raw.views")
        if any(r not in project.models for r in m.refs):
            deps.append("seeds")
        orch.add(Task(m.relation, t_model, deps=sorted(set(deps)), kind="sql", layer=m.layer, description=m.description,
                      inputs=[f"raw.{a}__{b}" for a, b in m.sources] + [project.resolve(r) for r in m.refs],
                      outputs=[m.relation], sql=project.render(name, variables)))

    marts = [project.models[n].relation for n in project.models if project.models[n].layer == "marts"]
    all_models = [project.models[n].relation for n in project.models]

    # ---------------------------------------------------------------- qualité, réconciliation, gouvernance
    def t_quality(ctx):
        res = Q.generic_tests(con, project) + Q.singular_tests(con, project, variables)
        res += Q.freshness(con, project, ri.cutoff(n_days - 1))
        res += Q.volumes(read_jsonl(wh / "_state" / "ingest_log.jsonl"), n_days, ri.start.weekday())
        res += Q.definition_contract(project, SQL_DIR / "marts" / "kpi" / "_definitions.lock")
        Q.store(con, res, build_id, ops)
        shared["quality"] = res
        s = Q.summary(res)
        return {"rows_out": len(res), "details": s}

    orch.add(Task("quality.checks", t_quality, deps=all_models, kind="qualite", layer="qualite",
                  description="Tests génériques, règles métier, fraîcheur, volumes, contrat de définition",
                  inputs=all_models, outputs=["ops.quality_results"]))

    def t_recon(ctx):
        rec = K.reconcile(con, ri.run_dir, n_days)
        shared["recon"] = rec
        s = K.summarize(rec)
        return {"rows_out": len(rec), "details": s}

    orch.add(Task("quality.reconciliation", t_recon, deps=marts, kind="qualite", layer="qualite",
                  description="Comparer chaque KPI du mart à la vérité du simulateur",
                  inputs=["marts.mart_kpi_daily", "truth/daily.parquet"], outputs=["ops.reconciliation"]))

    def t_export(ctx):
        out = wh / "parquet"
        n = 0
        for layer in ("core", "marts"):
            (out / layer).mkdir(parents=True, exist_ok=True)
            for name, m in project.models.items():
                if m.layer == layer:
                    con.execute(f"COPY {m.relation} TO '{out / layer / (name + '.parquet')}' (FORMAT parquet, COMPRESSION zstd)")
                    n += 1
        return {"rows_out": n}

    orch.add(Task("export.parquet", t_export, deps=all_models, layer="marts",
                  description="Exporter core et marts en Parquet (format ouvert)",
                  inputs=all_models, outputs=["parquet/core", "parquet/marts"]))

    def t_gov(ctx):
        from .catalog import build_catalog
        from .lineage import build_lineage
        cat = build_catalog(con, project, catalog, wh, ri)
        lin = build_lineage(project, catalog, orch, con=con, variables=variables)
        write_json(ops / "catalog.json", cat)
        write_json(ops / "lineage.json", lin)
        return {"rows_out": len(cat["tables"]), "details": {"tables": len(cat["tables"]), "nodes": len(lin["nodes"]),
                                                            "edges": len(lin["edges"]),
                                                            "column_edges": len(lin.get("columns", []))}}

    orch.add(Task("governance.catalog", t_gov, deps=["quality.checks", "quality.reconciliation"], layer="gouvernance",
                  description="Catalogue des tables, dictionnaire, graphe de lignage",
                  inputs=all_models, outputs=["_ops/catalog.json", "_ops/lineage.json"]))

    write_json(ops / "dag.json", orch.dag())
    results = orch.run(resume_from=prev)
    con.execute("CHECKPOINT")
    con.close()

    # ---------------------------------------------------------------- résumé
    status = "succes" if all(r["status"] in ("succes", "repris") for r in results) else "echec"
    by_layer: dict[str, dict] = {}
    for r in results:
        b = by_layer.setdefault(r["layer"], {"tasks": 0, "seconds": 0.0, "rows_out": 0})
        b["tasks"] += 1
        b["seconds"] = round(b["seconds"] + (r.get("seconds") or 0), 3)
        b["rows_out"] += r.get("rows_out") or 0
    qres = shared.get("quality", [])
    summary = {
        "format": "datafactory.platform.build/1", "platform_version": PLATFORM_VERSION, "build_id": build_id,
        "label": label, "run_id": ri.run_id, "resumed_from": prev, "status": status,
        "started_at": results[0]["started_at"] if results else None, "seconds": round(time.perf_counter() - t_start, 2),
        "simulated_days": ri.days, "built_days": n_days, "layers": by_layer,
        "tables": {k: v for k, v in shared["counts"].items()},
        "quality": Q.summary(qres) if qres else None,
        "reconciliation": K.summarize(shared["recon"]) if shared.get("recon") else None,
        "failed_tasks": [{"task": r["task_id"], "error": r["error"]} for r in results if r["status"] == "echec"],
        "disk_bytes": {"sources": dir_size(src), "raw": dir_size(wh / "raw"),
                       "duckdb": (wh / "warehouse.duckdb").stat().st_size if (wh / "warehouse.duckdb").exists() else 0,
                       "parquet": dir_size(wh / "parquet")},
        "ingestion": {r["task_id"].split(".")[1]: {k: r["details"].get(k) for k in ("rows", "duplicates", "late", "quarantined",
                                                                                   "unavailable", "status", "schema_events", "resumed_from")}
                      for r in results if r["layer"] == "ingestion" and isinstance(r.get("details"), dict)},
    }
    append_jsonl(ops / "builds.jsonl", summary)
    write_json(ops / "last_build.json", summary)
    return summary


def _ints(d):
    for v in d.values():
        if isinstance(v, dict):
            yield from _ints(v)
        elif isinstance(v, int) and not isinstance(v, bool):
            yield v


def last_build(run_dir: Path | str) -> dict | None:
    return read_json(warehouse_dir(load_run(run_dir).run_dir) / "_ops" / "last_build.json")
