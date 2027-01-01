#!/usr/bin/env bash
# Contrôle déterministe de Data Factory : code de sortie 0 = tout va bien.
# Usage : ./check.sh [--ui]   (--ui ajoute le parcours navigateur Playwright)
set -euo pipefail
cd "$(dirname "$0")"
echo "== dépendances";  uv sync -q
echo "== marqueurs de conflit Git résiduels"
if git grep -nE '^(<{7}|\|{7}|>{7})( |$)' -- ':!*.png'; then echo "ÉCHEC : marqueur de conflit"; exit 1; fi
echo "== tests";        if [[ "${1:-}" == "--ui" ]]; then uv run pytest -q; else uv run pytest -q --ignore=tests/test_ui.py; fi
echo "== simulation de contrôle (découverte, 10 jours, graine 1)"
uv run datafactory run --profile decouverte --days 10 --seed 1 --id check-decouverte > /dev/null
uv run python - <<'PY'
import json, pathlib, sys
m = json.loads(pathlib.Path("runs/check-decouverte/manifest.json").read_text())
assert m["counts"]["orders"] > 1000, m["counts"]
print(f"   {m['counts']['orders']} commandes, {m['counts']['events']} événements, empreinte {m['events_digest']}")
PY
if uv run python -c "import datafactory.platform.build" 2>/dev/null; then
  echo "== plateforme data (construction + réconciliation de chaque KPI avec la vérité du moteur)"
  uv run python - <<'PY'
import sys
from datafactory.platform import build
s = build.build("runs/check-decouverte")
div = {k: v["divergent"] for k, v in s["reconciliation"].items() if v["divergent"]}
q = s["quality"]
print(f"   {s['status']} en {s['seconds']} s ; contrôles {q['réussi']}/{q['total']} réussis, {q['échec']} en échec ; "
      f"KPI divergents : {div or 'aucun'}")
if s["status"] != "succes" or div or q["échec"]:
    sys.exit("plateforme : construction en échec, contrôle qualité en échec ou KPI divergent")
PY
fi
echo "OK"
