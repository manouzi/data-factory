"""Reproduit deux erreurs du premier jet du moteur pour le musée des erreurs (A5).

Usage : uv run python web/portal/fondations/donnees/reproduire_erreurs.py
On réintroduit l'erreur par substitution (sans modifier le moteur) et on compare à la version corrigée.
"""
import json
from datafactory.sim.engine import Simulation


def fill(s, a, b):
    rows = s.daily[a:b]
    return round(sum(r["allocated_first"] for r in rows) / max(1, sum(r["orders"] - r["rejected"] for r in rows)), 4)


def otd(s, a, b):
    rows = s.daily[a:b]
    return round(sum(r["on_time"] for r in rows) / max(1, sum(r["delivered"] for r in rows)), 4)


R = {}
# 1. Démarrage à froid : aucune commande fournisseur en transit au jour 0
orig = Simulation._initial_pipeline
ok = Simulation({"seed": 42}); ok.run_days(21)
Simulation._initial_pipeline = lambda self, exp: None
froid = Simulation({"seed": 42}); froid.run_days(21)
Simulation._initial_pipeline = orig
R["demarrage_a_froid"] = {
    "corrige_fill_par_semaine": [fill(ok, a, a + 7) for a in (0, 7, 14)],
    "froid_fill_par_semaine": [fill(froid, a, a + 7) for a in (0, 7, 14)],
    "corrige_backorders_j1_7": sum(r["backordered"] for r in ok.daily[:7]),
    "froid_backorders_j1_7": sum(r["backordered"] for r in froid.daily[:7]),
}
# 2. Capacité fournisseur non mise à l'échelle (profil avancé, échelle 4)
# Vider le cache de catalogue : sinon le profil avancé hérite du catalogue standard (bogue P0-1 de la revue).
Simulation._cat_cache.clear()
ok = Simulation({"seed": 42, "profile": "avance"}); ok.run_days(30)
Simulation._cat_cache.clear()
bug = Simulation({"seed": 42, "profile": "avance"})
for sid in bug.suppliers:
    bug.suppliers[sid]["weekly_capacity"] /= bug.scale   # annule la mise à l'échelle
bug.run_days(30)
sat = lambda s: sum(1 for e in s.events if e[2] == "po.delayed" and e[8].get("reason") == "capacité fournisseur saturée")
R["capacite_fournisseur"] = {
    "corrige_otd": otd(ok, 0, 30), "bug_otd": otd(bug, 0, 30),
    "corrige_fill_s4": fill(ok, 21, 28), "bug_fill_s4": fill(bug, 21, 28),
    "corrige_po_satures": sat(ok), "bug_po_satures": sat(bug),
}
print(json.dumps(R, ensure_ascii=False, indent=1))
