"""Ligne de commande de la plateforme data.

    uv run python -m datafactory.platform build ref-30j [--resume] [--until-day 12]
    uv run python -m datafactory.platform trace ref-30j revenue 2026-03-14
    uv run python -m datafactory.platform sql ref-30j "select * from marts.mart_kpi_daily limit 5"
    uv run python -m datafactory.platform incident ref-30j doublons --day 12
    uv run python -m datafactory.platform incident ref-30j --hidden            # enquête à cause cachée
    uv run python -m datafactory.platform enquete ref-30j                      # symptômes neutres d'un incident caché
    uv run python -m datafactory.platform diagnostic ref-30j <id> --kind doublons --table wms__stock_movements --day 12
    uv run python -m datafactory.platform export ref-30j                       # paquet datafactory.export/1
    uv run python -m datafactory.platform approve-definitions "motif"          # acte de gouvernance
"""
from __future__ import annotations

import argparse
import json
import sys


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m datafactory.platform", description="Plateforme data d'Ostral")
    sp = p.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build", help="construire la plateforme d'un run")
    b.add_argument("run")
    b.add_argument("--resume", action="store_true", help="reprendre la dernière exécution en échec")
    b.add_argument("--until-day", type=int, help="vue « du lendemain matin » de ce jour")
    b.add_argument("--fail-at", help="simuler une interruption : systeme:lot, ex. crm:12")
    t = sp.add_parser("trace", help="expliquer le calcul d'un KPI pour un jour")
    t.add_argument("run"); t.add_argument("kpi"); t.add_argument("day")
    q = sp.add_parser("sql", help="requête en lecture seule sur l'entrepôt")
    q.add_argument("run"); q.add_argument("query")
    i = sp.add_parser("incident", help="injecter un incident data dans un bac à sable")
    i.add_argument("run"); i.add_argument("kind", nargs="?")
    i.add_argument("--day", type=int); i.add_argument("--hidden", action="store_true"); i.add_argument("--seed", type=int)
    q2 = sp.add_parser("enquete", help="démarrer une enquête à cause cachée")
    q2.add_argument("run"); q2.add_argument("--seed", type=int)
    q3 = sp.add_parser("diagnostic", help="soumettre un diagnostic d'enquête")
    q3.add_argument("run"); q3.add_argument("id"); q3.add_argument("--kind"); q3.add_argument("--table"); q3.add_argument("--day")
    q3.add_argument("--abandon", action="store_true")
    e = sp.add_parser("export", help="exporter un paquet ouvert datafactory.export/1")
    e.add_argument("run"); e.add_argument("--out")
    a = sp.add_parser("approve-definitions", help="approuver les définitions SQL actuelles des KPI")
    a.add_argument("note")
    args = p.parse_args(argv)

    if args.cmd == "build":
        from .build import build
        fa = None
        if args.fail_at:
            s, _, n = args.fail_at.partition(":")
            fa = {"system": s, "batch": int(n)}
        r = build(args.run, resume=args.resume, until_day=args.until_day, fail_at=fa)
        _print({k: r[k] for k in ("build_id", "status", "seconds", "built_days", "quality", "failed_tasks", "disk_bytes")})
        return 0 if r["status"] == "succes" else 1
    if args.cmd == "trace":
        from .build import warehouse_dir
        from .common import load_run, read_json
        from .kpis import kpi
        from .lineage import trace_kpi
        from .transform import SqlProject, connect
        wh = warehouse_dir(load_run(args.run).run_dir)
        con = connect(wh / "warehouse.duckdb", read_only=True)
        lin = read_json(wh / "_ops" / "lineage.json") or {}
        r = trace_kpi(con, SqlProject(), kpi(args.kpi), args.day, col_edges=lin.get("columns"))
        for s in r["steps"]:
            s["sql"] = s["sql"][:300]
        _print(r)
        return 0
    if args.cmd == "sql":
        from fastapi import HTTPException
        from .api import api_sql
        from .common import load_run
        try:
            _print(api_sql(load_run(args.run).run_id, args.query))
        except HTTPException as exc:
            print(exc.detail, file=sys.stderr)
            return 2
        return 0
    if args.cmd == "incident":
        from .incidents import run_incident
        r = run_incident(args.run, args.kind, args.day, hidden=args.hidden, seed=args.seed)
        if args.hidden:
            print(f"Enquête {r['incident_id']} : symptômes dans enquete.json ; corrigé (ne pas ouvrir trop tôt) : {r['corrige_path']}")
            _print({"detected_by": [d["check_id"] for d in r["enquete"]["detected_by"]],
                    "kpi_effects": r["enquete"]["kpi_effects"]})
        else:
            _print({k: r[k] for k in ("incident_id", "detected_by", "kpi_effects", "reconciliation_divergent", "answer")})
        return 0
    if args.cmd == "enquete":
        from .investigations import start
        _print(start(args.run, args.seed))
        return 0
    if args.cmd == "diagnostic":
        from . import investigations as I
        _print(I.reveal(args.run, args.id) if args.abandon else
               I.answer(args.run, args.id, {"kind": args.kind, "table": args.table, "day": args.day}))
        return 0
    if args.cmd == "export":
        from .export_bundle import export_bundle
        _print(export_bundle(args.run, args.out))
        return 0
    if args.cmd == "approve-definitions":
        from .common import SQL_DIR
        from .quality import approve_definitions
        from .transform import SqlProject
        _print(approve_definitions(SqlProject(), SQL_DIR / "marts" / "kpi" / "_definitions.lock", args.note))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
