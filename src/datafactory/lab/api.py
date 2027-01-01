"""Routeur FastAPI `/api/lab` (CONTRATS §8).

Un calcul estimé à moins de 60 s est exécuté immédiatement (réponse = résultat). Au-delà, il part en
tâche de fond (un fil d'exécution qui pilote au plus 4 processus) et la réponse est
`{job_id, status: "running", estimated_seconds}` ; on interroge `GET /api/lab/jobs/{job_id}`.
Une seule tâche longue à la fois : le laboratoire ne doit pas saturer la machine.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from . import experiments as X
from . import incidents as INC
from .report import write_report
from .runner import MAX_WORKERS, list_results, load_result, run_comparison, save_result

router = APIRouter(prefix="/api/lab", tags=["laboratoire"])

SYNC_LIMIT_S = 60
MAX_JOB_S = 900          # au-delà : refusé (pas de calcul massif incontrôlé)
# secondes de calcul par jour simulé et par simulation (mesuré, moteur 1.2.0, machine peu chargée)
COST_PER_DAY = {"decouverte": 0.03, "standard": 0.2, "avance": 0.6}

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def estimate_seconds(days: int, n_sims: int, profile: str) -> float:
    w = min(MAX_WORKERS, os.cpu_count() or 1, n_sims) or 1
    waves = -(-n_sims // w)
    return round(waves * days * COST_PER_DAY.get(profile, 0.2) + 2, 1)


class RunBody(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)
    replications: int | None = None
    seed: int = 42
    prediction: str | None = None
    profile: str | None = None
    background: bool | None = None       # forcer le mode (None = automatique)


class Scenario(BaseModel):
    name: str
    label: str | None = None
    overrides: dict[str, Any] = Field(default_factory=dict)


class CompareBody(BaseModel):
    base: Scenario = Field(default_factory=lambda: Scenario(name="base"))
    variants: list[Scenario]
    days: int = 60
    seed: int = 42
    replications: int = 5
    warmup: int = 7
    profile: str = "decouverte"
    background: bool | None = None


class ReportBody(BaseModel):
    result_id: str


def _running() -> bool:
    return any(j["status"] == "running" for j in _jobs.values())


def _launch(fn, est: float) -> dict:
    if est > MAX_JOB_S:
        raise HTTPException(422, f"calcul estimé à {est:.0f} s (> {MAX_JOB_S} s) : réduisez la durée, les réplications ou le profil")
    with _lock:
        if _running():
            raise HTTPException(409, "un calcul long est déjà en cours : attendez sa fin (GET /api/lab/jobs)")
        jid = uuid.uuid4().hex[:12]
        job = {"job_id": jid, "status": "running", "progress": [0, 0], "estimated_seconds": est,
               "started_at": time.time(), "result_id": None, "error": None}
        _jobs[jid] = job

    def prog(k, n):
        job["progress"] = [k, n]

    def work():
        try:
            res = fn(prog)
            job.update(status="done", result_id=res["result_id"])
        except Exception as e:  # noqa: BLE001 — l'erreur est rendue au client
            job.update(status="error", error=f"{type(e).__name__}: {e}")
        job["seconds"] = round(time.time() - job["started_at"], 1)

    threading.Thread(target=work, daemon=True, name=f"lab-{jid}").start()
    return {k: v for k, v in job.items() if k != "started_at"}


@router.get("/experiments")
def experiments_list():
    return {"experiments": X.list_experiments()}


@router.get("/experiments/{exp_id}")
def experiment_detail(exp_id: str):
    try:
        e = X.get(exp_id)
    except KeyError:
        raise HTTPException(404, f"expérience inconnue : {exp_id}")
    d = e.describe()
    n = len(d["scenarios"]) * e.replications
    d["estimated_seconds"] = estimate_seconds(int(e.build(e.defaults())["days"]), n, e.profile)
    return d


@router.post("/experiments/{exp_id}/run")
def experiment_run(exp_id: str, body: RunBody):
    try:
        e = X.get(exp_id)
        prm = e.clean_params(body.params)
    except KeyError:
        raise HTTPException(404, f"expérience inconnue : {exp_id}")
    except ValueError as err:
        raise HTTPException(422, str(err))
    reps = body.replications or e.replications
    if not 1 <= reps <= 30:
        raise HTTPException(422, "replications entre 1 et 30")
    spec = e.build(prm)
    profile = body.profile or e.profile
    if profile not in COST_PER_DAY:
        raise HTTPException(422, "profil inconnu")
    est = estimate_seconds(int(spec["days"]), (1 + len(spec["variants"])) * reps, profile)
    bg = body.background if body.background is not None else est > SYNC_LIMIT_S
    run = lambda prog=None: e.run(prm, reps, body.seed, body.prediction, save=True, progress=prog, profile=profile)
    if bg:
        return _launch(run, est)
    try:
        return run()
    except ValueError as err:
        raise HTTPException(422, str(err))


@router.post("/compare")
def compare(body: CompareBody):
    n = (1 + len(body.variants)) * body.replications
    if not body.variants:
        raise HTTPException(422, "au moins une variante")
    if body.profile not in COST_PER_DAY:
        raise HTTPException(422, "profil inconnu")
    est = estimate_seconds(body.days, n, body.profile)
    bg = body.background if body.background is not None else est > SYNC_LIMIT_S

    def run(prog=None):
        return run_comparison(base=body.base.model_dump(), variants=[v.model_dump() for v in body.variants],
                              days=body.days, seed=body.seed, replications=body.replications, warmup=body.warmup,
                              profile=body.profile, save=True, progress=prog)
    if bg:
        return _launch(run, est)
    try:
        return run()
    except ValueError as err:
        raise HTTPException(422, str(err))


@router.get("/jobs")
def jobs():
    return {"jobs": [{k: v for k, v in j.items() if k != "started_at"} for j in _jobs.values()]}


@router.get("/jobs/{job_id}")
def job(job_id: str):
    j = _jobs.get(job_id)
    if not j:
        raise HTTPException(404, "tâche inconnue")
    out = {k: v for k, v in j.items() if k != "started_at"}
    if j["status"] == "running":
        out["elapsed_seconds"] = round(time.time() - j["started_at"], 1)
    return out


@router.get("/results")
def results():
    return {"results": list_results()}


@router.get("/results/{result_id}")
def result(result_id: str):
    try:
        return load_result(result_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "résultat inconnu")


@router.post("/report")
def report(body: ReportBody):
    try:
        res = load_result(body.result_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "résultat inconnu")
    p = write_report(res)
    return {"url": f"/reports/{p.name}", "path": str(p)}


# ---------------------------------------------------------------------------
# Incidents et enquêtes (CONTRATS §8, /api/lab/incidents)
# ---------------------------------------------------------------------------

class IncidentBody(BaseModel):
    kind: str
    target: str | None = None
    start_day: int = 14
    start_hour: int | None = None
    hours: float | None = None
    magnitude: float | None = None
    days: int = 45
    seed: int = 42
    profile: str = "decouverte"
    background: bool | None = None


class InvestigationBody(BaseModel):
    seed: int | None = None
    profile: str = "decouverte"
    difficulty: str = "normal"


class AnswerBody(BaseModel):
    kind: str
    target: str | None = None
    start_day: int | None = None


@router.get("/incidents")
def incidents_catalogue():
    return {"incidents": INC.catalogue()}


@router.post("/incidents/run")
def incidents_run(body: IncidentBody):
    spec = {k: v for k, v in body.model_dump().items()
            if k in ("kind", "target", "start_day", "start_hour", "hours", "magnitude") and v is not None}
    try:
        INC.normalize(spec)
    except ValueError as err:
        raise HTTPException(422, str(err))
    if body.profile not in ("decouverte", "standard"):
        raise HTTPException(422, "profil decouverte ou standard")
    est = round(body.days * COST_PER_DAY[body.profile] * 1.6 + 3, 1)     # deux runs en parallèle, journal complet
    bg = body.background if body.background is not None else est > SYNC_LIMIT_S
    run = lambda prog=None: INC.run_incident(spec, days=body.days, seed=body.seed, profile=body.profile)
    if bg:
        return _launch(run, est)
    try:
        return run()
    except ValueError as err:
        raise HTTPException(422, str(err))


@router.get("/investigations")
def investigations():
    return {"investigations": INC.list_investigations()}


@router.post("/investigations")
def investigation_new(body: InvestigationBody):
    try:
        return INC.create_investigation(body.seed, body.profile, body.difficulty)
    except ValueError as err:
        raise HTTPException(422, str(err))


def _inv(fn, *a, **k):
    try:
        return fn(*a, **k)
    except FileNotFoundError:
        raise HTTPException(404, "enquête inconnue")
    except ValueError as err:
        raise HTTPException(422, str(err))


@router.get("/investigations/{iid}")
def investigation(iid: str):
    return _inv(INC.get_investigation, iid)


@router.get("/investigations/{iid}/clues/{kind}")
def investigation_clue(iid: str, kind: str, day: str | None = None, type: str | None = None,
                       app: str | None = None, limit: int = 200):
    return _inv(INC.clue, iid, kind, day, type, app, limit)


@router.post("/investigations/{iid}/answer")
def investigation_answer(iid: str, body: AnswerBody):
    return _inv(INC.answer, iid, body.kind, body.target, body.start_day)


@router.get("/investigations/{iid}/solution")
def investigation_solution(iid: str):
    return _inv(INC.solution, iid)


@router.get("/predictions")
def predictions():
    """Journal des prédictions (runs/lab/predictions.jsonl) : base d'une page « Mon calibrage »."""
    rows = X.list_predictions()
    judged = [r for r in rows if r.get("verdict") in ("compatible", "incompatible")]
    return {"predictions": rows, "summary": {
        "total": len(rows), "compatible": sum(r["verdict"] == "compatible" for r in judged),
        "incompatible": sum(r["verdict"] == "incompatible" for r in judged),
        "indetermine": sum(r.get("verdict") == "indéterminé" for r in rows)}}
