#!/usr/bin/env bash
# Exécute le projet Snowflake sur fakesnow, un émulateur local, puis compare les 53 tables à celles de DuckDB.
# Ce n'est pas Snowflake : l'essai prouve la logique de la traduction, pas la compatibilité complète.
# Usage : snowflake/essai_local.sh <run_id>   (prendre un petit run : l'émulateur est gourmand en mémoire)
set -euo pipefail
cd "$(dirname "$0")/.."
run="${1:?indiquer un run}"; tmp="$(mktemp -d)"; port="${PORT:-8899}"
lancer() { uv run --group snowflake "$@"; }
mkdir -p "$tmp/profil"
lancer fakesnow -s -p "$port" > "$tmp/fakesnow.log" 2>&1 &
serveur=$!; trap 'kill $serveur 2>/dev/null || true; rm -rf "$tmp"' EXIT
for _ in $(seq 60); do (echo > "/dev/tcp/127.0.0.1/$port") 2>/dev/null && break; sleep 0.5; done
export SNOWFLAKE_ACCOUNT=fakesnow SNOWFLAKE_USER=fake SNOWFLAKE_PASSWORD=snow SNOWFLAKE_ROLE=SYSADMIN SNOWFLAKE_WAREHOUSE=wh
export SNOWFLAKE_HOST=127.0.0.1 SNOWFLAKE_PORT="$port" NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export CRM_MORCEAU=20      # l'émulateur recopie toute la page JSON pour chaque client déplié
export DBT_TARGET_PATH="$tmp/target" DBT_LOG_PATH="$tmp/logs"
sed "s/^      threads: 4/      threads: 1\n      host: 127.0.0.1\n      port: $port\n      protocol: http\n      connect_retries: 0/" snowflake/profiles.yml > "$tmp/profil/profiles.yml"
lancer python snowflake/charger.py "$run"
vars="$(uv run python sql/dbt/variables.py "$run")"
lancer dbt build --project-dir snowflake/projet --profiles-dir "$tmp/profil" --vars "$vars"
lancer python snowflake/comparer.py "$run"
