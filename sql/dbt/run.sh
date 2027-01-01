#!/usr/bin/env bash
# Construit l'entrepôt d'un run avec dbt, puis le compare à celui de l'orchestrateur maison.
# Usage : sql/dbt/run.sh <run_id> [commande dbt, « build » par défaut | preuve-incremental]
# Le run doit déjà exister : uv run datafactory run --days 30 --id ref-30j --platform
set -euo pipefail
cd "$(dirname "$0")/../.."
run="${1:?indiquer un run, par exemple ref-30j}"; shift
export OSTRAL_WAREHOUSE="$PWD/runs/$run/warehouse/warehouse.duckdb" OSTRAL_DBT_DB="$PWD/var/dbt/$run.duckdb"
[[ -f "$OSTRAL_WAREHOUSE" ]] || { echo "entrepôt introuvable : $OSTRAL_WAREHOUSE"; exit 1; }
export DBT_TARGET_PATH="$PWD/var/dbt/target" DBT_LOG_PATH="$PWD/var/dbt/logs"
mkdir -p var/dbt
OSTRAL_TZ="$(uv run python -c 'from datafactory.platform.common import DUCKDB_LOCAL_TZ as z; print(z)')"; export OSTRAL_TZ
vars="$(uv run python sql/dbt/variables.py "$run")"
if [[ "${1:-}" == preuve-incremental ]]; then exec uv run --group dbt python sql/dbt/preuve_incremental.py "$vars"; fi
uv run --group dbt dbt "${@:-build}" --project-dir sql --profiles-dir sql --vars "$vars"
if [[ "${1:-build}" == build ]]; then uv run python sql/dbt/comparer.py "$OSTRAL_WAREHOUSE" "$OSTRAL_DBT_DB"; fi
