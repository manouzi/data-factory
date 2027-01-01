"""Orchestrateur maison, volontairement petit et explicite.

Un **DAG** de tâches déclarées (identifiant, dépendances, fonction, entrées, sorties).
Pour chaque tâche : début, fin, durée, lignes lues et écrites, statut, erreur. Les tâches
dont un amont a échoué sont marquées ``amont_en_echec`` et ne s'exécutent pas.

Reprise : ``run(resume_from=<build précédent>)`` saute les tâches réussies lors de
l'exécution précédente (leurs tables sont encore dans DuckDB) et reprend à la
première tâche en échec — c'est le « retry from failure » de Dagster ou Airflow.

Chaque exécution de tâche émet des événements **OpenLineage** (START, COMPLETE ou FAIL)
dans ``_ops/openlineage/<build_id>.jsonl``, sans serveur : un outil compatible (Marquez…)
pourrait les relire plus tard.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .common import PLATFORM_VERSION, append_jsonl, read_jsonl

OL_NAMESPACE = "datafactory.ostral"
OL_PRODUCER = f"urn:datafactory:platform:{PLATFORM_VERSION}"
OL_SCHEMA = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/definitions/RunEvent"


@dataclass
class Task:
    id: str
    fn: Callable[["TaskContext"], dict | None]
    deps: list[str] = field(default_factory=list)
    kind: str = "python"                     # python | sql | qualite
    layer: str = ""                          # sources, ingestion, raw, staging, core, marts, qualite, gouvernance
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    description: str = ""
    sql: str | None = None
    parallel: bool = False                   # peut s'exécuter en même temps que d'autres tâches parallèles


@dataclass
class TaskContext:
    task: Task
    build_id: str
    shared: dict


class Orchestrator:
    def __init__(self, ops_dir: Path, build_id: str, shared: dict | None = None):
        self.ops = Path(ops_dir)
        self.build_id = build_id
        self.tasks: dict[str, Task] = {}
        self.shared = shared if shared is not None else {}

    def add(self, task: Task) -> Task:
        if task.id in self.tasks:
            raise ValueError(f"tâche en double : {task.id}")
        self.tasks[task.id] = task
        return task

    def order(self) -> list[str]:
        seen, out = set(), []

        def visit(n, stack=()):
            if n in seen:
                return
            if n in stack:
                raise ValueError(f"cycle : {' → '.join(stack + (n,))}")
            for d in self.tasks[n].deps:
                if d not in self.tasks:
                    raise KeyError(f"{n} dépend de {d}, inconnue")
                visit(d, stack + (n,))
            seen.add(n)
            out.append(n)
        for n in self.tasks:
            visit(n)
        return out

    def dag(self) -> dict:
        return {"nodes": [{"id": t.id, "kind": t.kind, "layer": t.layer, "description": t.description,
                           "inputs": t.inputs, "outputs": t.outputs} for t in self.tasks.values()],
                "edges": [{"from": d, "to": t.id} for t in self.tasks.values() for d in t.deps]}

    # ---------------------------------------------------------------- OpenLineage
    def _ol(self, t: Task, run_id: str, event: str, stats: dict | None = None, error: str | None = None) -> None:
        ev = {"eventType": event, "eventTime": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
              "producer": OL_PRODUCER, "schemaURL": OL_SCHEMA,
              "run": {"runId": run_id, "facets": {"parent": {"_producer": OL_PRODUCER, "_schemaURL": OL_SCHEMA,
                      "job": {"namespace": OL_NAMESPACE, "name": "build"},
                      "run": {"runId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"datafactory/{self.build_id}"))}}}},
              "job": {"namespace": OL_NAMESPACE, "name": t.id,
                      "facets": ({"sql": {"_producer": OL_PRODUCER, "_schemaURL": OL_SCHEMA, "query": t.sql}} if t.sql else {})},
              "inputs": [{"namespace": "duckdb://warehouse" if "." in i else "file://sources", "name": i} for i in t.inputs],
              "outputs": [{"namespace": "duckdb://warehouse" if "." in o else "file://warehouse", "name": o,
                           **({"outputFacets": {"outputStatistics": {"_producer": OL_PRODUCER, "_schemaURL": OL_SCHEMA,
                                                                     "rowCount": stats.get("rows_out")}}}
                              if stats and stats.get("rows_out") is not None else {})} for o in t.outputs]}
        if error:
            ev["run"]["facets"]["errorMessage"] = {"_producer": OL_PRODUCER, "_schemaURL": OL_SCHEMA,
                                                  "message": error[:2000], "programmingLanguage": "python"}
        append_jsonl(self.ops / "openlineage" / f"{self.build_id}.jsonl", ev)

    # ---------------------------------------------------------------- exécution
    def _execute(self, t: Task, rec: dict) -> str:
        run_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"datafactory/{self.build_id}/{t.id}"))
        self._ol(t, run_id, "START")
        t0 = time.perf_counter()
        try:
            out = t.fn(TaskContext(t, self.build_id, self.shared)) or {}
            rec.update(status="succes", error=None, rows_in=out.get("rows_in"), rows_out=out.get("rows_out"),
                       details=out.get("details"))
            self._ol(t, run_id, "COMPLETE", out)
        except Exception as exc:  # noqa: BLE001 — on consigne toute erreur de tâche
            err = f"{type(exc).__name__}: {exc}"
            rec.update(status="echec", error=err, rows_in=None, rows_out=None,
                       traceback=traceback.format_exc(limit=4)[-3000:])
            self._ol(t, run_id, "FAIL", error=err)
        rec["seconds"] = round(time.perf_counter() - t0, 4)
        rec["ended_at"] = datetime.now().isoformat(timespec="milliseconds")
        return rec["status"]

    def run(self, resume_from: str | None = None, stop_on_failure: bool = False, max_workers: int = 4) -> list[dict]:
        """Exécute le DAG dans l'ordre topologique.

        Les tâches marquées ``parallel`` (ingestions : fichiers et états distincts) dont les dépendances
        sont satisfaites s'exécutent ensemble, dans un groupe de fils ; les autres (SQL sur la connexion
        DuckDB partagée) une par une. L'ordre du journal reste l'ordre topologique.
        """
        done_before = set()
        if resume_from:
            done_before = {r["task_id"] for r in read_jsonl(self.ops / "task_runs.jsonl")
                           if r["build_id"] == resume_from and r["status"] in ("succes", "repris")}
        status: dict[str, str] = {}
        results = []
        order = self.order()
        pending = list(order)
        pool = ThreadPoolExecutor(max_workers=max_workers) if max_workers > 1 else None
        try:
            while pending:
                tid = pending[0]
                t = self.tasks[tid]
                group = [tid]
                if t.parallel and pool:
                    # toutes les tâches parallèles déjà prêtes (dépendances terminées) partent ensemble
                    group = [x for x in pending if self.tasks[x].parallel and all(d in status for d in self.tasks[x].deps)]
                recs, to_run = {}, []
                for x in group:
                    tx = self.tasks[x]
                    rec = {"build_id": self.build_id, "task_id": x, "kind": tx.kind, "layer": tx.layer,
                           "deps": tx.deps, "started_at": datetime.now().isoformat(timespec="milliseconds")}
                    recs[x] = rec
                    if any(status.get(d) in ("echec", "amont_en_echec") for d in tx.deps):
                        rec.update(status="amont_en_echec", seconds=0.0, rows_in=None, rows_out=None,
                                   error="une tâche amont a échoué", ended_at=rec["started_at"])
                        status[x] = "amont_en_echec"
                    elif x in done_before:
                        rec.update(status="repris", seconds=0.0, rows_in=None, rows_out=None, error=None,
                                   ended_at=rec["started_at"], note=f"réussie lors de {resume_from} : non rejouée")
                        status[x] = "repris"
                    else:
                        to_run.append(x)
                if len(to_run) > 1:
                    futs = {x: pool.submit(self._execute, self.tasks[x], recs[x]) for x in to_run}
                    for x, f in futs.items():
                        status[x] = f.result()
                        recs[x]["parallel_group"] = len(to_run)
                elif to_run:
                    status[to_run[0]] = self._execute(self.tasks[to_run[0]], recs[to_run[0]])
                for x in group:
                    append_jsonl(self.ops / "task_runs.jsonl", recs[x])
                    results.append(recs[x])
                    pending.remove(x)
                if stop_on_failure and any(status[x] == "echec" for x in group):
                    break
        finally:
            if pool:
                pool.shutdown(wait=True)
        return results
