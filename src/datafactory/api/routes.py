"""Routeurs `/api/sim/*` (session vivante) et `/api/runs/*` (runs sauvegardés) — CONTRATS §8."""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, Query
from fastapi.responses import JSONResponse

from ..sim.export import RUNS
from .knowledge import entity
from .orders import order_view, orders_list
from .processes import load_processes
from .session import LiveSession, SessionError, _jsonable, resources, runs_listing

SESSION = LiveSession()

sim_router = APIRouter(prefix="/api/sim", tags=["simulation vivante"])
runs_router = APIRouter(prefix="/api/runs", tags=["runs"])


def _err(exc: SessionError):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


def guarded(fn):
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except SessionError as exc:
            return _err(exc)
    return wrapper


@sim_router.post("/new")
@guarded
def sim_new(body: dict = Body(default={})):
    return SESSION.new(body.get("overrides") or {})


@sim_router.post("/replay")
@guarded
def sim_replay(body: dict = Body(default={})):
    """Relance un run avec ses paramètres et sa graine, moteur actuel, jusqu'au même jour."""
    return SESSION.replay(body.get("run_id") or "", bool(body.get("advance", True)))


@sim_router.get("/state")
@guarded
def sim_state():
    return SESSION.state()


@sim_router.get("/poll")
@guarded
def sim_poll(since: int = 0, limit: int = Query(1500, ge=0, le=20000)):
    return SESSION.poll(since, limit)


@sim_router.post("/advance")
@guarded
def sim_advance(body: dict = Body(default={})):
    return SESSION.advance(int(body.get("hours", 1)))


@sim_router.post("/play")
@guarded
def sim_play(body: dict = Body(default={})):
    return SESSION.play(body.get("speed_hours_per_s"))


@sim_router.post("/speed")
@guarded
def sim_speed(body: dict = Body(default={})):
    return SESSION.set_speed(float(body.get("speed_hours_per_s", 6)))


@sim_router.post("/pause")
@guarded
def sim_pause():
    return SESSION.pause()


@sim_router.get("/events")
@guarded
def sim_events(since: int = 0, limit: int = 500, type: str | None = None, entity_id: str | None = None,
               before: int | None = None):
    return SESSION.events(since, limit, type, entity_id, before)


@sim_router.get("/daily")
@guarded
def sim_daily(fields: str | None = None):
    return {"daily": SESSION.daily(fields.split(",") if fields else None)}


@sim_router.get("/orders")
@guarded
def sim_orders(filter: str = "recentes", q: str | None = None, limit: int = 30):
    return orders_list(SESSION, filter, q, limit)


@sim_router.get("/order/{oid}")
@guarded
def sim_order(oid: str):
    return order_view(SESSION, oid)


@sim_router.get("/entity/{kind}/{eid}")
@guarded
def sim_entity(kind: str, eid: str):
    return entity(SESSION, kind, eid)


@sim_router.get("/chain/{eid}")
@guarded
def sim_chain(eid: int, depth: int = 6, max_nodes: int = 400):
    """Ascendants et descendants causaux d'un événement (une passe bornée vers l'avant)."""
    from .journeys import chain
    return chain(SESSION, eid, depth, max_nodes)


@sim_router.get("/journeys/{kind}")
@guarded
def sim_journey_candidates(kind: str, limit: int = 40):
    """Entités proposées pour « La vie de… » (produits, fournisseurs, ruptures, réclamations, campagnes, indicateurs)."""
    from .journeys import candidates
    return candidates(SESSION, kind, limit)


@sim_router.get("/journey/{kind}/{oid}")
@guarded
def sim_journey(kind: str, oid: str):
    """« La vie de… » une entité : frise causale, faits, séries, tableaux, textes pédagogiques."""
    from .journeys import journey
    return journey(SESSION, kind, oid)


@sim_router.get("/company")
@guarded
def sim_company():
    """Description statique de l'entreprise (company.yaml) et des processus, pour dessiner la carte."""
    from ..sim.model import COMPANIES
    import yaml
    with SESSION.lock:
        sim = SESSION.sim
        cid = sim.company.id if sim else "ostral"
    raw = yaml.safe_load((COMPANIES / cid / "company.yaml").read_text(encoding="utf-8"))
    procs = load_processes(cid)
    et = {k: {f: v.get(f) for f in ("step", "step_id", "process", "dept", "app")} for k, v in procs["event_types"].items()}
    steps = dict(procs.get("steps") or {})
    if not steps:  # repli : une étape par type d'événement
        for k, v in et.items():
            steps[k] = {"name": v.get("step") or k, "process": v.get("process"), "dept": v.get("dept"), "app": v.get("app")}
            v["step_id"] = k
    return {"company": raw, "processes": procs["processes"], "processes_source": procs["source"], "event_types": et,
            "steps": steps, "interactions": procs.get("interactions") or [],
            "source_systems": procs.get("source_systems") or {}}


@sim_router.get("/event/{eid}")
@guarded
def sim_event(eid: int):
    """Un événement, sa cause et ses effets directs (recherche des effets bornée aux 20 000 suivants)."""
    from .session import event_dict
    with SESSION.lock:
        sim = SESSION.require()
        e = SESSION.event(eid)
        if e is None:
            raise SessionError(404, f"Événement introuvable : {eid}")
        cause = SESSION.event(e[7]) if e[7] else None
        effects = [event_dict(sim, x) for x in sim.events[eid:eid + 20000] if x[7] == eid][:50]
        return {"event": event_dict(sim, e), "cause": event_dict(sim, cause) if cause else None, "effects": effects}


@sim_router.post("/save")
@guarded
def sim_save(body: dict = Body(default={})):
    return SESSION.save(str(body.get("label", ""))[:80])


@sim_router.post("/load")
@guarded
def sim_load(body: dict = Body(default={})):
    return SESSION.load(str(body.get("run_id", "")))


@sim_router.post("/branch")
@guarded
def sim_branch(body: dict = Body(default={})):
    return SESSION.branch(body.get("changes") or {})


@sim_router.get("/system")
def sim_system():
    return resources()


# ------------------------------------------------------------------ runs
@runs_router.get("")
def runs_list():
    return {"runs": runs_listing()}


def _run_dir(run_id: str):
    if not run_id or "/" in run_id or ".." in run_id or not (RUNS / run_id / "manifest.json").exists():
        raise SessionError(404, f"Run introuvable : {run_id}")
    return RUNS / run_id


@runs_router.get("/{run_id}")
@guarded
def run_manifest(run_id: str):
    d = _run_dir(run_id)
    return json.loads((d / "manifest.json").read_text(encoding="utf-8"))


@runs_router.get("/{run_id}/daily")
@guarded
def run_daily(run_id: str, fields: str | None = None):
    import polars as pl
    d = _run_dir(run_id)
    f = d / "truth" / "daily.parquet"
    if not f.exists():
        raise SessionError(404, "Ce run ne contient pas d'indicateurs quotidiens.")
    df = pl.read_parquet(f)
    if fields:
        keep = [c for c in ["day", "date", *fields.split(",")] if c in df.columns]
        df = df.select(list(dict.fromkeys(keep)))
    return {"run_id": run_id, "daily": _jsonable(df.to_dicts())}


@runs_router.get("/{run_id}/platform-progress")
@guarded
def run_platform_progress(run_id: str):
    """Avancement d'une construction de plateforme en cours (lecture des journaux écrits par A3).

    La construction (POST /api/platform/build) est synchrone ; le navigateur interroge ceci en parallèle.
    Tâches terminées de la construction courante = lignes de task_runs.jsonl dont le build_id n'est pas
    encore dans builds.jsonl. Total attendu = nombre de tâches de la dernière construction terminée (ou du DAG)."""
    ops = _run_dir(run_id) / "warehouse" / "_ops"

    def jl(name):
        f = ops / name
        if not f.exists():
            return []
        out = []
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    builds = jl("builds.jsonl")
    done_ids = {b.get("build_id") for b in builds}
    tasks = jl("task_runs.jsonl")
    current = [t for t in tasks if t.get("build_id") not in done_ids]
    expected, source = None, None
    if builds:
        last = builds[-1].get("build_id")
        expected, source = sum(1 for t in tasks if t.get("build_id") == last), "dernière construction"
    elif (ops / "dag.json").exists():
        expected, source = len(json.loads((ops / "dag.json").read_text(encoding="utf-8")).get("nodes", [])), "DAG"
    last_task = current[-1] if current else None
    return {"running_tasks_done": len(current), "expected": expected or None, "expected_source": source,
            "last_task": last_task and {k: last_task.get(k) for k in ("task_id", "layer", "status", "seconds")},
            "built": (ops / "last_build.json").exists(), "builds": len(builds)}


@runs_router.get("/{run_id}/incidents/{incident_id}/corrige")
@guarded
def run_incident_answer(run_id: str, incident_id: str):
    """Corrigé d'une enquête « cause cachée » (écrit par la plateforme, révélé à la demande)."""
    if not incident_id or "/" in incident_id or ".." in incident_id:
        raise SessionError(400, "identifiant d'incident invalide")
    f = _run_dir(run_id) / "incidents" / incident_id / "corrige.json"
    if not f.exists():
        f = _run_dir(run_id) / "incidents" / incident_id / "incident.json"
        if not f.exists():
            raise SessionError(404, "aucun corrigé pour cet incident")
        return json.loads(f.read_text(encoding="utf-8")).get("answer") or {}
    return json.loads(f.read_text(encoding="utf-8"))
