"""Écrit les fichiers YAML de dbt à partir des contrats du projet.

sources.yml, models.yml et kpis.yaml restent la seule source de vérité ; les fichiers produits ne se
modifient pas à la main. `--check` échoue si l'un d'eux n'est plus à jour.

    uv run python sql/dbt/contrats.py [--check]
"""
from __future__ import annotations

import csv
import io
import re
import sys
from pathlib import Path

import yaml

SQL = Path(__file__).resolve().parents[1]
ENTETE = "# Fichier produit par sql/dbt/contrats.py. Modifier sources.yml ou models.yml, puis relancer le script.\n"


def _lire(nom: str) -> dict:
    return yaml.safe_load((SQL / nom).read_text(encoding="utf-8"))


def _yaml(contenu: dict) -> str:
    return ENTETE + yaml.safe_dump(contenu, allow_unicode=True, sort_keys=False, width=110)


def _test(t):
    """Traduit un test du contrat vers la syntaxe de dbt."""
    if isinstance(t, str):
        return t
    (nom, arg), = t.items()
    if nom == "accepted_values":
        return {nom: {"arguments": {"values": arg}}}
    if nom == "relationships":
        return {nom: {"arguments": {"to": f"ref('{arg['to']}')", "field": arg["field"]}}}
    if nom == "expression":
        return {nom: {"arguments": {"condition": arg}}}
    raise ValueError(f"test inconnu : {nom}")


def sources() -> str:
    out = []
    for s in _lire("sources.yml")["sources"]:
        tables = []
        for t in s["tables"]:
            f = t["freshness"] if "freshness" in t else s.get("freshness")
            tables.append({"name": t["name"], "identifier": f"{s['name']}__{t['name']}", "description": t.get("description", ""),
                           "config": {"loaded_at_field": "_ingested_at", "freshness": f and {
                               "warn_after": {"count": f["warn_after_hours"], "period": "hour"},
                               "error_after": {"count": f["error_after_hours"], "period": "hour"}}}})
        out.append({"name": s["name"], "database": "entrepot", "schema": "raw", "description": s.get("description", ""),
                    "config": {"meta": {"systeme": s["system"], "proprietaire": s["owner"]}}, "tables": tables})
    return _yaml({"version": 2, "sources": out})


def modeles(couche: str) -> str:
    fichiers = {p.stem for p in (SQL / couche).rglob("*.sql")}
    out = []
    for m in _lire("models.yml")["models"]:
        if m["name"] not in fichiers:
            continue
        cols = []
        for nom, c in (m.get("columns") or {}).items():
            col = {"name": nom}
            if c.get("description"):
                col["description"] = c["description"]
            if c.get("tests"):
                col["data_tests"] = [_test(t) for t in c["tests"]]
            cols.append(col)
        mod = {"name": m["name"], "description": f"Grain : {m['grain']}.", "config": {"meta": {"proprietaire": m["owner"]}}}
        if cols:
            mod["columns"] = cols
        out.append(mod)
    return _yaml({"version": 2, "models": out})


def regles() -> str:
    """La sévérité des règles métier est écrite en commentaire en tête de chaque fichier de tests/."""
    out = []
    for p in sorted((SQL / "tests").glob("*.sql")):
        sev = re.search(r"--\s*severity:\s*(\w+)", p.read_text(encoding="utf-8"))
        out.append({"name": p.stem, "config": {"severity": sev.group(1) if sev else "error"}})
    return _yaml({"version": 2, "data_tests": out})


def catalogue_kpi() -> str:
    from datafactory.platform import kpis
    champs = ["id", "name", "owner", "unit", "direction", "target", "alert", "grain", "definition"]
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["kpi_id", *champs[1:]])
    w.writerows([[k.get(c) for c in champs] for k in kpis.catalog()])
    return f.getvalue()


def fichiers() -> dict[Path, str]:
    return {SQL / "staging/_sources.yml": sources(),
            **{SQL / c / f"_{c}.yml": modeles(c) for c in ("staging", "core", "marts")},
            SQL / "tests/_regles.yml": regles(),
            SQL / "dbt/seeds/kpi_catalog.csv": catalogue_kpi()}


if __name__ == "__main__":
    perimes = [p for p, t in fichiers().items() if not p.exists() or p.read_text(encoding="utf-8") != t]
    if "--check" in sys.argv:
        sys.exit(f"à régénérer : {[str(p.relative_to(SQL)) for p in perimes]}" if perimes else 0)
    for p in perimes:
        p.write_text(fichiers()[p], encoding="utf-8")
        print("écrit", p.relative_to(SQL))
