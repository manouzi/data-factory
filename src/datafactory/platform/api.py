"""API de la plateforme data : ``/api/platform`` (contrat CONTRATS §8).

Inclus par ``datafactory.api.app`` si importable. Toutes les lectures ouvrent DuckDB en
lecture seule ; la console SQL refuse tout ce qui n'est pas une requête de lecture, limite
le nombre de lignes, interrompt les requêtes trop longues et n'autorise l'accès qu'aux
fichiers de l'entrepôt du run.
"""
from __future__ import annotations

import re
import threading
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query

from ..sim.model import ROOT
from .common import read_json, read_jsonl
from .transform import SqlProject, connect, fetch

router = APIRouter(prefix="/api/platform", tags=["plateforme data"])
RUN_ID = re.compile(r"^[\w.\-]{1,80}$")
READ_ONLY = re.compile(r"^\s*(select|with|describe|summarize|show|explain|from|pivot|table)\b", re.I)
FORBIDDEN = re.compile(r"\b(copy|attach|detach|install|load|export|import|pragma|set|reset|call|create|insert|update|delete|"
                       r"drop|alter|checkpoint|vacuum|read_text|read_blob|glob|read_csv\w*|read_json\w*|read_parquet|"
                       r"parquet_scan|sqlite_scan)\b", re.I)
MAX_ROWS = 500
TIMEOUT_S = 8.0


def _run_dir(run_id: str) -> Path:
    if not RUN_ID.match(run_id):
        raise HTTPException(400, "identifiant de run invalide")
    d = ROOT / "runs" / run_id
    if not (d / "manifest.json").exists():
        raise HTTPException(404, f"run inconnu : {run_id}")
    return d


def _wh(run_id: str) -> Path:
    wh = _run_dir(run_id) / "warehouse"
    if not (wh / "warehouse.duckdb").exists():
        raise HTTPException(409, "plateforme non construite pour ce run : POST /api/platform/build {run_id}")
    return wh


def _con(run_id: str):
    try:
        return connect(_wh(run_id) / "warehouse.duckdb", read_only=True)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — base verrouillée pendant une construction
        raise HTTPException(503, f"entrepôt indisponible (construction en cours ?) : {exc}") from exc


def _jsonable(rows):
    return [{k: (v.isoformat() if isinstance(v, date) else v if isinstance(v, (int, float, str, bool)) or v is None else str(v))
             for k, v in r.items()} for r in rows]


@router.post("/build")
def api_build(payload: dict = Body(...)):
    from .build import build
    run_id = payload.get("run_id") or ""
    d = _run_dir(run_id)
    return build(d, resume=bool(payload.get("resume")))


@router.get("/{run_id}/catalog")
def api_catalog(run_id: str):
    c = read_json(_wh(run_id) / "_ops" / "catalog.json")
    if c is None:
        raise HTTPException(404, "catalogue absent (construction incomplète)")
    return c


@router.get("/{run_id}/lineage")
def api_lineage(run_id: str, columns: bool = False):
    lin = read_json(_wh(run_id) / "_ops" / "lineage.json")
    if lin is None:
        raise HTTPException(404, "lignage absent")
    if not columns:
        lin = {k: v for k, v in lin.items() if k != "columns"} | {"column_edges": len(lin.get("columns", []))}
    return lin


@router.get("/{run_id}/quality")
def api_quality(run_id: str):
    con = _con(run_id)
    try:
        res = _jsonable(fetch(con, "select * exclude (sql) from ops.quality_results order by status desc, check_id"))
        rec = _jsonable(fetch(con, """select kpi_id, verdict, count(*) as days, max(abs(diff)) as max_abs_diff,
                                      any_value(rule) as rule from ops.reconciliation group by 1, 2 order by 1, 2"""))
    finally:
        con.close()
    hist = read_jsonl(_wh(run_id) / "_ops" / "quality_history.jsonl")
    return {"results": res, "reconciliation": rec, "history_builds": len({h["build_id"] for h in hist})}


@router.get("/{run_id}/pipeline")
def api_pipeline(run_id: str, history: int = 10):
    wh = _wh(run_id)
    builds = read_jsonl(wh / "_ops" / "builds.jsonl")
    last = builds[-1] if builds else None
    tasks = [t for t in read_jsonl(wh / "_ops" / "task_runs.jsonl") if last and t["build_id"] == last["build_id"]]
    for t in tasks:
        t.pop("traceback", None)
    return {"last_build": last, "tasks": tasks, "dag": read_json(wh / "_ops" / "dag.json"),
            "history": [{k: b.get(k) for k in ("build_id", "label", "status", "seconds", "built_days", "quality", "disk_bytes")}
                        for b in builds[-history:]],
            "ingestion_log_tail": read_jsonl(wh / "_state" / "ingest_log.jsonl")[-40:]}


@router.get("/{run_id}/kpis")
def api_kpis(run_id: str):
    from .kpis import catalog
    con = _con(run_id)
    try:
        rows = _jsonable(fetch(con, "select kpi_id, date_day, value, numerator, denominator from marts.mart_kpi_daily order by kpi_id, date_day"))
    finally:
        con.close()
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r.pop("kpi_id"), []).append(r)
    return {"kpis": [{k2: v for k2, v in k.items() if k2 != "trace"} | {"daily": by.get(k["id"], [])} for k in catalog()]}


@router.get("/{run_id}/kpi/{kpi_id}/trace")
def api_trace(run_id: str, kpi_id: str, day: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
    """Sans `day` : dernier jour dont la valeur est réconciliée (conforme) — le plus récent jour « sûr »."""
    from .kpis import catalog, kpi
    from .lineage import trace_kpi
    try:
        k = kpi(kpi_id)
    except KeyError as exc:
        raise HTTPException(404, f"KPI inconnu de la plateforme : {kpi_id}. Disponibles : "
                                 + ", ".join(c["id"] for c in catalog())) from exc
    lin = read_json(_wh(run_id) / "_ops" / "lineage.json") or {}
    con = _con(run_id)
    try:
        if day is None:
            r = con.execute("""select max(date_day) from ops.reconciliation where kpi_id = ? and verdict = 'conforme'""", [kpi_id]).fetchone()[0] \
                or con.execute("select max(date_day) from marts.mart_kpi_daily where kpi_id = ?", [kpi_id]).fetchone()[0]
            if r is None:
                raise HTTPException(404, "aucune valeur calculée pour ce KPI")
            day = r.isoformat()
        return trace_kpi(con, SqlProject(), k, day, col_edges=lin.get("columns"))
    finally:
        con.close()


@router.get("/{run_id}/sql")
def api_sql(run_id: str, q: str = Query(..., max_length=4000)):
    q = q.strip().rstrip(";")
    if ";" in q:
        raise HTTPException(400, "une seule requête à la fois")
    if not READ_ONLY.match(q) or FORBIDDEN.search(q):
        raise HTTPException(400, "console en lecture seule : SELECT / WITH / DESCRIBE / SUMMARIZE uniquement, sans fonction de fichier")
    con = _con(run_id)
    timer = threading.Timer(TIMEOUT_S, con.interrupt)
    timer.start()
    try:
        cur = con.execute(q)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS + 1)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"erreur SQL : {exc}") from exc
    finally:
        timer.cancel()
        con.close()
    return {"columns": cols, "rows": _jsonable([dict(zip(cols, r)) for r in rows[:MAX_ROWS]]),
            "truncated": len(rows) > MAX_ROWS, "max_rows": MAX_ROWS}


@router.get("/{run_id}/table/{relation}")
def api_table(run_id: str, relation: str, limit: int = Query(20, le=200)):
    if not re.match(r"^(raw|seeds|staging|core|marts|ops)\.\w+$", relation):
        raise HTTPException(400, "relation invalide")
    con = _con(run_id)
    try:
        return {"relation": relation, "rows": _jsonable(fetch(con, f"select * from {relation} limit {int(limit)}")),
                "count": con.execute(f"select count(*) from {relation}").fetchone()[0]}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(404, str(exc)) from exc
    finally:
        con.close()


@router.get("/{run_id}/sources")
def api_sources(run_id: str):
    m = read_json(_run_dir(run_id) / "sources" / "_manifest.json")
    if m is None:
        raise HTTPException(404, "sources non générées")
    return m


@router.get("/{run_id}/incidents")
def api_incidents(run_id: str):
    from .incidents import CATALOG, list_incidents
    return {"catalog": {k: {"name": v["name"], "system": v["system"], "what": v["what"]} for k, v in CATALOG.items()},
            "runs": list_incidents(_run_dir(run_id))}


@router.post("/{run_id}/incidents")
def api_incident_run(run_id: str, payload: dict = Body(default={})):
    from .incidents import CATALOG, run_incident
    kind = payload.get("kind")
    if kind is not None and kind not in CATALOG:
        raise HTTPException(400, f"incident inconnu : {kind}")
    return run_incident(_run_dir(run_id), kind, payload.get("day"), hidden=bool(payload.get("hidden")), seed=payload.get("seed"))


# ------------------------------------------------------------------ enquêtes à cause cachée
def _inv(fn, *a):
    try:
        return fn(*a)
    except KeyError as exc:
        raise HTTPException(404, str(exc).strip("'\"")) from exc


@router.get("/{run_id}/investigations")
def api_investigations(run_id: str):
    """Enquêtes du run (statut, essais, score) et options du formulaire de diagnostic — jamais la cause."""
    from . import investigations as I
    return I.list_all(_run_dir(run_id))


@router.post("/{run_id}/investigations")
def api_investigation_start(run_id: str, payload: dict = Body(default={})):
    """Démarre une enquête : incident tiré au hasard, injecté dans un bac à sable ; renvoie les symptômes neutres."""
    from . import investigations as I
    return I.start(_run_dir(run_id), payload.get("seed"))


@router.get("/{run_id}/investigations/{inv_id}")
def api_investigation(run_id: str, inv_id: str):
    from . import investigations as I
    return _inv(I.view, _run_dir(run_id), inv_id)


@router.post("/{run_id}/investigations/{inv_id}/answer")
def api_investigation_answer(run_id: str, inv_id: str, payload: dict = Body(...)):
    """Diagnostic {kind, table, day} : chaque champ vérifié ; indice au 1er et 2e essai faux, corrigé ensuite."""
    from . import investigations as I
    return _inv(I.answer, _run_dir(run_id), inv_id, payload)


@router.post("/{run_id}/investigations/{inv_id}/reveal")
def api_investigation_reveal(run_id: str, inv_id: str):
    """Abandon : clôt l'enquête (score 0) et renvoie le corrigé."""
    from . import investigations as I
    return _inv(I.reveal, _run_dir(run_id), inv_id)
