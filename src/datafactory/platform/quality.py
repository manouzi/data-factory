"""Contrôles de qualité des données.

Cinq familles, toutes historisées (``ops.quality_results`` + ``_ops/quality_history.jsonl``) :

1. **tests génériques** déclarés dans ``sql/models.yml`` : unique, not_null, accepted_values,
   relationships (intégrité référentielle), expression (règle ligne à ligne) ;
2. **règles métier et de cohérence entre systèmes** : ``sql/tests/*.sql``, chaque fichier est un
   SELECT qui renvoie les lignes fautives (convention des « singular tests » de dbt) ;
3. **fraîcheur** des sources : âge du dernier lot reçu à l'heure du dernier lot attendu ;
4. **volumes** : nombre de lignes par lot comparé à la médiane des lots de la source ;
5. **contrat de définition des KPI** : empreinte du SQL de chaque KPI comparée à l'empreinte
   approuvée (``sql/marts/kpi/_definitions.lock``) — une définition ne change pas en silence.

La **réconciliation** avec la vérité du simulateur (kpis.py) complète ces contrôles.
"""
from __future__ import annotations

import hashlib
import re
import statistics
from datetime import datetime
from pathlib import Path

import yaml

from .common import append_jsonl, read_jsonl
from .transform import SqlProject, fetch, insert_rows

SEV = {"error": "échec", "warn": "avertissement"}


def _res(check_id, kind, target, severity, failing, detail, sql=None, sample=None, owner=None):
    status = "réussi" if failing == 0 else SEV[severity]
    return {"check_id": check_id, "kind": kind, "target": target, "severity": severity, "status": status,
            "failing_rows": int(failing), "detail": detail, "sql": sql, "sample": sample or [], "owner": owner}


def generic_tests(con, project: SqlProject) -> list[dict]:
    out = []
    for m in project.meta.get("models", []):
        name = m["name"]
        if name not in project.models:
            continue
        rel = project.models[name].relation
        for col, spec in (m.get("columns") or {}).items():
            for t in (spec or {}).get("tests", []) or []:
                if t == "unique":
                    sql = f"select {col}, count(*) as n from {rel} where {col} is not null group by 1 having count(*) > 1"
                    cid, det = f"unique.{name}.{col}", f"{col} est unique"
                elif t == "not_null":
                    sql = f"select * from {rel} where {col} is null"
                    cid, det = f"not_null.{name}.{col}", f"{col} n'est jamais nul"
                elif isinstance(t, dict) and "accepted_values" in t:
                    vals = ", ".join("'" + v + "'" for v in t["accepted_values"])
                    sql = f"select {col}, count(*) as n from {rel} where {col} is not null and {col} not in ({vals}) group by 1"
                    cid, det = f"accepted_values.{name}.{col}", f"{col} ∈ {{{', '.join(t['accepted_values'])}}}"
                elif isinstance(t, dict) and "relationships" in t:
                    r = t["relationships"]
                    to = project.resolve(r["to"])
                    sql = (f"select c.{col}, count(*) as n from {rel} c left join {to} p on p.{r['field']} = c.{col} "
                           f"where c.{col} is not null and p.{r['field']} is null group by 1")
                    cid, det = f"relationships.{name}.{col}", f"{col} existe dans {r['to']}.{r['field']}"
                elif isinstance(t, dict) and "expression" in t:
                    sql = f"select * from {rel} where not ({t['expression']})"
                    cid, det = f"expression.{name}.{col}", t["expression"]
                else:
                    continue
                try:
                    n = con.execute(f"select count(*) from ({sql})").fetchone()[0]
                    sample = fetch(con, sql, limit=5) if n else []
                    out.append(_res(cid, "générique", f"{rel}.{col}", "error", n, det, sql, sample, m.get("owner")))
                except Exception as exc:  # noqa: BLE001
                    out.append({**_res(cid, "générique", f"{rel}.{col}", "error", 1, f"contrôle impossible : {exc}", sql),
                                "status": "échec"})
    return out


def singular_tests(con, project: SqlProject, variables: dict) -> list[dict]:
    out = []
    for p in sorted(project.tests_dir.glob("*.sql")):
        raw = p.read_text(encoding="utf-8")
        sev = re.search(r"--\s*severity:\s*(\w+)", raw)
        owner = re.search(r"--\s*owner:\s*(\w+)", raw)
        desc = " ".join(ln[2:].strip() for ln in raw.splitlines() if ln.startswith("--") and ":" not in ln[:14])
        sql = re.sub(r"\{\{\s*ref\(\s*['\"](\w+)['\"]\s*\)\s*\}\}", lambda g: project.resolve(g.group(1)), raw)
        sev = sev.group(1) if sev else "error"
        try:
            n = con.execute(f"select count(*) from ({sql})").fetchone()[0]
            sample = fetch(con, sql, limit=5) if n else []
            out.append(_res(p.stem, "règle métier", ", ".join(re.findall(r"ref\('(\w+)'\)", raw)), sev, n, desc, sql,
                            sample, owner.group(1) if owner else None))
        except Exception as exc:  # noqa: BLE001
            out.append({**_res(p.stem, "règle métier", "", "error", 1, f"contrôle impossible : {exc}", sql), "status": "échec"})
    return out


def freshness(con, project: SqlProject, expected_now: datetime) -> list[dict]:
    out = []
    for t in project.source_tables():
        f = t["freshness"]
        if not f:
            continue
        col = "_ingested_at"
        try:
            last = con.execute(f"select max({col}) from {t['relation']}").fetchone()[0]
        except Exception:  # noqa: BLE001
            last = None
        if last is None:
            out.append(_res(f"freshness.{t['source']}.{t['table']}", "fraîcheur", t["relation"], "error", 1,
                            "aucune donnée reçue", owner=t["owner"]))
            continue
        age = (expected_now - last).total_seconds() / 3600
        sev = "error" if age > f["error_after_hours"] else "warn"
        failing = 1 if age > f["warn_after_hours"] else 0
        det = f"dernier lot reçu {last:%Y-%m-%d %H:%M}, âge {age:.1f} h (alerte > {f['warn_after_hours']} h, échec > {f['error_after_hours']} h)"
        out.append(_res(f"freshness.{t['source']}.{t['table']}", "fraîcheur", t["relation"], sev, failing, det, owner=t["owner"]))
    return out


WARMUP_BATCHES = 8
DAILY_DATASETS = {"oms/cdc_orders", "oms/cdc_order_lines", "wms/stock_movements", "tms/tracking_events", "app/events",
                  "erp/items", "erp/gl_entries", "hdk/tickets"}


def volumes(ingest_log: list[dict], days: int, start_weekday: int = 0) -> list[dict]:
    """Lignes reçues par lot, comparées à la médiane des lots du même jour de semaine (hors chargement initial).

    Comparer un dimanche à un mardi produirait de fausses alertes : l'activité d'Ostral a une forte
    saisonnalité hebdomadaire (entrepôts fermés le dimanche, sauf Calmeterre).
    """
    out = []
    by: dict[str, dict[int, int]] = {}
    for r in ingest_log:
        if r.get("dataset") in DAILY_DATASETS and r.get("status") == "ok":
            by.setdefault(r["dataset"], {})
            by[r["dataset"]][r["batch"]] = by[r["dataset"]].get(r["batch"], 0) + r["rows"]
    for ds, b in sorted(by.items()):
        # 1re semaine exclue : démarrage à froid (les réclamations n'atteignent leur régime qu'après une semaine de livraisons)
        series = {i: b.get(i, 0) for i in range(WARMUP_BATCHES, days)}
        if not series:
            continue
        bad, meds = [], {}
        for i, v in series.items():
            wd = (start_weekday + i) % 7
            same = [x for j, x in series.items() if (start_weekday + j) % 7 == wd and j != i]
            ref = same if len(same) >= 2 else [x for j, x in series.items() if j != i]
            med = statistics.median(ref) if ref else 0
            meds[i] = med
            if med and (v < 0.5 * med or v > 2.0 * med):
                bad.append((i, v, med))
        zero = [i for i, v, _ in bad if v == 0]
        sev = "error" if zero else "warn"
        det = ("lots comparés à la médiane des mêmes jours de semaine ; lots anormaux : " +
               (", ".join(f"n°{i} ({v} lignes, médiane {m:.0f})" for i, v, m in bad) if bad else "aucun"))
        out.append(_res(f"volume.{ds.replace('/', '.')}", "volume", f"raw.{ds.replace('/', '__')}", sev, len(bad), det,
                        sample=[{"batch": i, "rows": v, "median": m} for i, v, m in bad[:10]]))
    return out


def kpi_definition_fingerprints(project: SqlProject) -> dict[str, str]:
    return {n: hashlib.sha256(m.sql.encode()).hexdigest()[:16] for n, m in sorted(project.models.items())
            if n.startswith("kpi_")}


def approve_definitions(project: SqlProject, lock_path: Path, note: str = "") -> dict:
    """Enregistre les empreintes actuelles comme approuvées (acte de gouvernance, à faire consciemment)."""
    data = {"approved": kpi_definition_fingerprints(project), "approved_at": datetime.now().isoformat(timespec="seconds"),
            "note": note or "définitions approuvées par l'équipe Data"}
    lock_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=True), encoding="utf-8")
    return data


def definition_contract(project: SqlProject, lock_path: Path) -> list[dict]:
    if not lock_path.exists():
        return [_res("contract.kpi_definitions", "contrat", "sql/marts/kpi", "warn", 1, "aucune empreinte approuvée")]
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))["approved"]
    cur = kpi_definition_fingerprints(project)
    changed = [n for n in cur if lock.get(n) != cur[n]]
    det = ("définitions identiques aux versions approuvées" if not changed else
           f"définition(s) modifiée(s) sans approbation : {changed}")
    return [_res("contract.kpi_definitions", "contrat", "sql/marts/kpi", "error", len(changed), det,
                 sample=[{"model": n, "approved": lock.get(n), "current": cur[n]} for n in changed])]


def store(con, results: list[dict], build_id: str, ops_dir: Path) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute("""CREATE OR REPLACE TABLE ops.quality_results (build_id VARCHAR, check_id VARCHAR, kind VARCHAR, target VARCHAR,
                   severity VARCHAR, status VARCHAR, failing_rows BIGINT, detail VARCHAR, owner VARCHAR, sql VARCHAR)""")
    insert_rows(con, "ops.quality_results",
                    [(build_id, r["check_id"], r["kind"], r["target"], r["severity"], r["status"], r["failing_rows"],
                      r["detail"], r.get("owner"), r.get("sql")) for r in results])
    for r in results:
        append_jsonl(ops_dir / "quality_history.jsonl", {"build_id": build_id, "check_id": r["check_id"], "status": r["status"],
                                                         "failing_rows": r["failing_rows"], "kind": r["kind"]})


def summary(results: list[dict]) -> dict:
    s = {"total": len(results), "réussi": 0, "avertissement": 0, "échec": 0}
    for r in results:
        s[r["status"]] = s.get(r["status"], 0) + 1
    s["score"] = round(s["réussi"] / s["total"], 4) if s["total"] else None
    return s


def history(ops_dir: Path) -> list[dict]:
    return read_jsonl(ops_dir / "quality_history.jsonl")
