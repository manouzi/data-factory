"""Exporteur du paquet ouvert ``datafactory.export/1`` (spécification : docs/formats/export-v1.md).

Un paquet décrit une entreprise simulée et son histoire, dans des formats ouverts (YAML, JSON,
Parquet, CSV, SQLite), pour qu'un autre outil puisse s'en servir sans dépendre de Data Factory.
Les **corrigés** (vérité du simulateur, causes des incidents) sont rangés à part, dans
``solutions/``, pour qu'un exercice puisse être distribué sans eux.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from ..sim.model import COMPANIES
from .common import FORMAT_EXPORT, PLATFORM_VERSION, SQL_DIR, PLATFORM_DIR, load_run, now_iso, read_json, write_json


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def export_bundle(run_dir, out: Path | str | None = None) -> dict:
    ri = load_run(run_dir)
    out = Path(out) if out else ri.run_dir / "export"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    wh = ri.run_dir / "warehouse"
    comp = COMPANIES / ri.manifest.get("company", "ostral")
    # 1. entreprise
    for f in ("company.yaml", "processes.yaml", "README.md"):
        if (comp / f).exists():
            _link(comp / f, out / "company" / f)
    # 2. scénario
    write_json(out / "scenario" / "scenario.json", {
        "engine_version": ri.manifest.get("engine_version"), "seed": ri.seed, "params": ri.manifest.get("params"),
        "start_date": ri.manifest.get("start_date"), "simulated_days": ri.days, "fingerprint": ri.manifest.get("fingerprint"),
        "events_digest": ri.manifest.get("events_digest")})
    # 3. historique d'événements (journal causal complet : ce que l'entreprise a vécu)
    _link(ri.run_dir / "truth" / "events.parquet", out / "events" / "events.parquet")
    # 4. systèmes sources (tels que la plateforme les reçoit ; la base interne du CRM simulé est exclue)
    src = ri.run_dir / "sources"
    for p in src.rglob("*"):
        if p.is_file() and "_backend" not in p.parts:
            _link(p, out / "sources" / p.relative_to(src))
    # 5. dictionnaires et définitions
    _link(PLATFORM_DIR / "kpis.yaml", out / "dictionaries" / "kpis.yaml")
    _link(SQL_DIR / "sources.yml", out / "dictionaries" / "sources.yml")
    _link(SQL_DIR / "models.yml", out / "dictionaries" / "models.yml")
    cat = read_json(wh / "_ops" / "catalog.json")
    if cat:
        write_json(out / "dictionaries" / "catalog.json", cat)
    # 6. données analytiques (couches core et marts)
    for p in sorted((wh / "parquet").rglob("*.parquet")) if (wh / "parquet").exists() else []:
        _link(p, out / "analytics" / p.relative_to(wh / "parquet"))
    # 7. corrigés, séparés
    for name in ("daily", "orders", "customers", "tickets"):
        _link(ri.run_dir / "truth" / f"{name}.parquet", out / "solutions" / "truth" / f"{name}.parquet")
    inc = ri.run_dir / "incidents"
    if inc.exists():
        for d in sorted(inc.iterdir()):
            for f in ("corrige.json", "incident.json"):
                if (d / f).exists():
                    _link(d / f, out / "solutions" / "incidents" / d.name / f)
            if (d / "enquete.json").exists():
                _link(d / "enquete.json", out / "exercises" / "incidents" / d.name / "enquete.json")
    # manifeste
    files = []
    for p in sorted(out.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(out))
            files.append({"path": rel, "bytes": p.stat().st_size, "sha256": _sha(p),
                          "role": rel.split("/", 1)[0], "format": p.suffix.lstrip(".") or "txt"})
    manifest = {"format": FORMAT_EXPORT, "format_version": "1.0.0", "producer": f"datafactory.platform {PLATFORM_VERSION}",
                "created_at": now_iso(), "company": ri.manifest.get("company"), "run_id": ri.run_id,
                "disclaimer": "Entreprise et données entièrement fictives, issues d'une simulation : elles illustrent des "
                              "mécanismes, pas une vérité économique.",
                "sections": {"company": "description de l'entreprise (datafactory.company/1)",
                             "scenario": "paramètres, graine et version du moteur (reproductibilité)",
                             "events": "journal causal complet des événements",
                             "sources": "systèmes sources avec leurs défauts (datafactory.sources/1)",
                             "dictionaries": "définitions des KPI, contrats des sources, modèles, catalogue",
                             "analytics": "tables core et marts en Parquet",
                             "exercises": "énoncés (symptômes seulement)",
                             "solutions": "corrigés : vérité du simulateur, causes des incidents — à distribuer séparément"},
                "files": files, "total_bytes": sum(f["bytes"] for f in files)}
    (out / "bundle.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": str(out), "files": len(files), "total_bytes": manifest["total_bytes"]}
