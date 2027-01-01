#!/usr/bin/env bash
# Construit l'entrepôt d'un run avec dbt, puis le compare à celui de l'orchestrateur maison.
# Usage : sql/dbt/run.sh <run_id> [commande dbt, « build » par défaut]
# Le run doit déjà exister : uv run datafactory run --days 30 --id ref-30j --platform
set -euo pipefail
cd "$(dirname "$0")/../.."
run="${1:?indiquer un run, par exemple ref-30j}"; shift
export OSTRAL_WAREHOUSE="$PWD/runs/$run/warehouse/warehouse.duckdb" OSTRAL_DBT_DB="$PWD/var/dbt/$run.duckdb"
[[ -f "$OSTRAL_WAREHOUSE" ]] || { echo "entrepôt introuvable : $OSTRAL_WAREHOUSE"; exit 1; }
export DBT_TARGET_PATH="$PWD/var/dbt/target" DBT_LOG_PATH="$PWD/var/dbt/logs"
mkdir -p var/dbt
OSTRAL_TZ="$(uv run python -c 'from datafactory.platform.common import DUCKDB_LOCAL_TZ as z; print(z)')"; export OSTRAL_TZ
vars="$(uv run python - "$run" <<'PY'
import json, sys
from datetime import timedelta
from datafactory.platform.common import load_run
from datafactory.sim.engine import HOLDING_RATE_YEAR
r = load_run(f"runs/{sys.argv[1]}")
print(json.dumps({"start_date": r.start.date().isoformat(), "end_date": (r.start + timedelta(days=r.days)).date().isoformat(),
                  "holding_rate": (r.manifest.get("params") or {}).get("holding_rate") or HOLDING_RATE_YEAR}))
PY
)"
uv run --group dbt dbt "${@:-build}" --project-dir sql --profiles-dir sql --vars "$vars"
if [[ "${1:-build}" == build ]]; then uv run python sql/dbt/comparer.py "$OSTRAL_WAREHOUSE" "$OSTRAL_DBT_DB"; fi
