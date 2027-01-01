# Projet SQL de la plateforme data

Un modèle = un fichier `SELECT`. Références explicites, à la manière de dbt :
`{{ ref('modele') }}`, `{{ source('systeme', 'table') }}`, `{{ var('start_date') }}`.
Les dépendances sont lues dans le SQL ; le dossier donne le schéma DuckDB.

```
sources.yml          contrats des tables brutes (raw.<système>__<table>), fraîcheur attendue
models.yml           propriétaires, grains, colonnes documentées, tests génériques, glossaire
seeds/*.csv          tables de correspondance (codes de site, mois, motifs de mouvement)
staging/  (19)       typage, unités, codes, dédoublonnage — un modèle par table source
core/     (16)       modèle dimensionnel : dim_* (dont SCD2 produit et client), fact_*
marts/               mart_kpi_daily, mart_department_daily, mart_targets_monthly
marts/kpi/ (15)      un fichier par KPI ; _definitions.lock = empreintes approuvées
tests/    (11)       règles métier et cohérence entre systèmes : SELECT des lignes fautives
```

Exécution : `uv run python -m datafactory.platform build <run_id>` (orchestrateur maison, voir
`src/datafactory/platform/orchestrator.py`).

## Migrer vers dbt (dbt-duckdb)

1. `dbt init` ; copier `staging/`, `core/`, `marts/` dans `models/`, `seeds/` dans `seeds/`, `tests/` dans `tests/`.
2. `sources.yml` : garder `name`/`tables`/`description` ; déclarer `meta: {external_location: "…/raw/<s>/<t>/batch=*.parquet"}`
   (dbt-duckdb lit les fichiers externes) ; traduire `freshness` en `warn_after`/`error_after` + `loaded_at_field: _ingested_at`.
3. `models.yml` : les tests `unique`, `not_null`, `accepted_values`, `relationships` sont identiques ;
   `expression` devient `dbt_utils.expression_is_true`.
4. `kpi_catalog` (produit depuis `platform/kpis.yaml`) devient un seed ou une macro.
5. Ce qui resterait en Python : fabrication des sources, ingestion, réconciliation avec la vérité du moteur, incidents.

## Quand dbt ou Dagster deviendraient utiles

- **dbt** : dès que l'on veut des modèles **incrémentaux** (90 jours × plusieurs scénarios), des macros
  réutilisables, une documentation générée, des tests paramétrés, ou que plusieurs personnes modifient
  le SQL (sélecteurs `state:modified+`). Seuil raisonnable : ~50 modèles ou premier modèle incrémental.
- **Dagster** : quand il faut **planifier** (vraies exécutions nocturnes), **paralléliser** les ingestions
  (aujourd'hui séquentielles : ~40 % de la durée), relancer une partition (un jour) au lieu de tout,
  ou observer des actifs de plusieurs projets. L'orchestrateur maison fait déjà le DAG, la reprise
  depuis l'échec et le journal : ce sont les trois premiers besoins, pas les seuls.
