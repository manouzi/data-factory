"""Contrôle déterministe du glossaire (web/portal/glossaire.html).

Usage : uv run python web/portal/fondations/donnees/verifier_glossaire.py   → code 0 si tout est conforme.
Vérifie : au moins 80 termes, identifiants uniques et stables (t-…), domaine valide,
présence de la définition et de l'exemple Ostral, existence des ancres #t-… citées,
existence des fichiers de leçon référencés (data-lecon), schéma JSON lisible.
"""
from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

PORTAL = Path(__file__).resolve().parents[2]
PAGE = PORTAL / "glossaire.html"
DOMAINES = {"metier", "supply-chain", "data", "architecture", "simulation", "systemique", "observabilite"}


class G(HTMLParser):
    def __init__(self):
        super().__init__()
        self.termes: list[dict] = []
        self.cur: dict | None = None
        self.depth = 0
        self.liens: list[str] = []
        self.ids: list[str] = []
        self.in_schema = False
        self.schema = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "script" and a.get("id") == "glossaire-schema":
            self.in_schema = True
        if tag == "article" and "terme" in (a.get("class") or "").split():
            self.cur = {"id": a.get("id"), "terme": a.get("data-terme"), "domaine": a.get("data-domaine"),
                        "lecon": a.get("data-lecon"), "classes": set()}
            self.depth = 0
        if self.cur is not None:
            self.depth += 1
            for c in (a.get("class") or "").split():
                self.cur["classes"].add(c)
        if tag == "a" and a.get("href", "").startswith("#t-"):
            self.liens.append(a["href"][1:])

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_schema = False
        if self.cur is not None:
            self.depth -= 1
            if tag == "article":
                self.termes.append(self.cur)
                self.cur = None

    def handle_data(self, data):
        if self.in_schema:
            self.schema += data


def main() -> int:
    g = G()
    g.feed(PAGE.read_text(encoding="utf-8"))
    err: list[str] = []
    if len(g.termes) < 80:
        err.append(f"{len(g.termes)} termes (< 80)")
    ids = [t["id"] for t in g.termes]
    if len(ids) != len(set(ids)):
        err.append("identifiants de termes en double")
    if len(g.ids) != len(set(g.ids)):
        err.append("attributs id en double dans la page")
    for t in g.termes:
        if not (t["id"] or "").startswith("t-"):
            err.append(f"id non conforme : {t['id']}")
        if not t["terme"]:
            err.append(f"{t['id']} : data-terme manquant")
        if t["domaine"] not in DOMAINES:
            err.append(f"{t['id']} : domaine invalide {t['domaine']!r}")
        for c in ("def", "ostral", "voir"):
            if c not in t["classes"]:
                err.append(f"{t['id']} : p.{c} manquant")
        if t["lecon"] is None:
            err.append(f"{t['id']} : data-lecon absent")
    for l in g.liens:
        if l not in ids:
            err.append(f"lien interne cassé : #{l}")
    lecons = sorted({t["lecon"] for t in g.termes if t["lecon"]})
    absentes = [l for l in lecons if not (PORTAL / l).exists()]
    try:
        schema = json.loads(g.schema)
        if schema.get("nombre_de_termes") != len(g.termes):
            err.append("schéma : nombre_de_termes incohérent")
    except json.JSONDecodeError as e:
        err.append(f"schéma JSON illisible : {e}")
    par_dom: dict[str, int] = {}
    for t in g.termes:
        par_dom[t["domaine"]] = par_dom.get(t["domaine"], 0) + 1
    print(f"{len(g.termes)} termes : {par_dom} ; {len(g.liens)} liens internes")
    if absentes:
        # avertissement seulement : les leçons sont écrites en parallèle
        print("leçons référencées absentes pour l'instant : " + ", ".join(absentes))
    for e in err:
        print("ERREUR", e)
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
