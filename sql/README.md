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

## Le même projet, exécuté par dbt

Les fichiers SQL sont aussi un projet dbt (`dbt_project.yml`, adaptateur dbt-duckdb). Rien n'est recopié : les deux
moteurs lisent les mêmes modèles.

```bash
uv run datafactory run --days 30 --id ref-30j --platform   # simule l'entreprise et construit l'entrepôt
sql/dbt/run.sh ref-30j                                     # dbt build, puis comparaison des deux résultats
sql/dbt/run.sh ref-30j docs generate                       # documentation et lignage
```

dbt construit 54 modèles et 4 tables de correspondance, puis lance 82 tests. Il écrit dans `var/dbt/`, sans toucher à
l'entrepôt d'origine. `dbt/comparer.py` compare ensuite les 53 tables communes ligne à ligne. Sur le run de 30 jours, elles sont
identiques (1 468 308 lignes). Une tolérance de 1e-9 ne s'applique qu'aux nombres flottants, dont la somme dépend de
l'ordre de lecture.

Un test reste en avertissement, et c'est attendu : 28 commandes livrées selon l'OMS n'ont pas encore leur scan de
livraison, car le fichier du transporteur pour le dernier jour arrive le lendemain.

| Fichier | Rôle |
|---|---|
| `dbt/contrats.py` | produit les YAML de dbt (`_sources.yml`, `_core.yml`…) depuis `sources.yml` et `models.yml` |
| `dbt/macros/` | nom du schéma selon le dossier, test générique `expression` |
| `dbt/run.sh` | lit les dates du run, lance dbt, puis la comparaison |

**Limites.** Un seul modèle est incrémental, les autres sont reconstruits en entier. La fabrication des sources, l'ingestion et la
réconciliation avec la vérité du simulateur restent en Python.

### Charger seulement les nouveautés

`dbt/models/suivi_colis.sql` met à jour le suivi des colis nuit après nuit. La difficulté : le transporteur envoie une partie de
ses scans en retard. Filtrer sur la date du scan paraît naturel, mais les perdrait pour toujours. Le modèle se repère donc sur
le lot de chargement, et recalcule en entier chaque colis cité dans un nouveau lot.

```bash
sql/dbt/run.sh ref-30j preuve-incremental
```

Cette commande rejoue les 30 nuits une par une, relance la dernière une seconde fois, puis compare au calcul complet : 39 581 colis,
aucune différence. Un filtre sur la date du scan aurait perdu 504 livraisons.

La limite : chaque nuit relit encore les scans bruts pour retrouver l'historique des colis touchés. Ce qui est économisé, c'est le calcul
et l'écriture, pas la lecture.

### Sur Snowflake

Voir [`snowflake/`](../snowflake/).

## Quand Dagster deviendrait utile

- **Dagster** : quand il faut **planifier** (vraies exécutions nocturnes), **paralléliser** les ingestions
  (aujourd'hui séquentielles : ~40 % de la durée), relancer une partition (un jour) au lieu de tout,
  ou observer des actifs de plusieurs projets. L'orchestrateur maison fait déjà le DAG, la reprise
  depuis l'échec et le journal : ce sont les trois premiers besoins, pas les seuls.
