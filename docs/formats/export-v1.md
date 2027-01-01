# Paquet d'export `datafactory.export/1` (version 1.0.0)

Objectif : décrire une entreprise simulée **et son histoire** dans des formats ouverts, lisibles sans
Data Factory, pour une intégration future avec d'autres projets. Aucun projet tiers n'est consulté ni
requis : ce document est le seul contrat.

Production : `uv run python -m datafactory.platform export <run_id> [--out DOSSIER]`
(par défaut `runs/<run_id>/export/`). Les fichiers sont des liens physiques quand c'est possible.

## Arborescence

```
bundle.json                      manifeste (ci-dessous)
company/company.yaml             entreprise (format datafactory.company/1) ; processes.yaml et README.md si présents
scenario/scenario.json           version du moteur, graine, paramètres, date de départ, durée, empreintes
events/events.parquet            journal causal complet (event_id, ts, ts_min, type, entity, entity_id, dept, app, cause_id, data JSON)
sources/…                        systèmes sources tels que reçus par la plateforme (datafactory.sources/1, docs/formats/sources.md)
dictionaries/kpis.yaml           définitions des KPI (formule, grain, propriétaire, seuils, règles de réconciliation)
dictionaries/sources.yml         contrats des tables brutes (colonnes, types, fraîcheur attendue)
dictionaries/models.yml          modèles, propriétaires, colonnes documentées, tests ; glossaire métier
dictionaries/catalog.json        catalogue calculé (tables, colonnes, volumes, amont/aval) — datafactory.catalog/1
analytics/core/*.parquet         modèle dimensionnel (dim_*, fact_*)
analytics/marts/*.parquet        KPI quotidiens et tableaux par département
exercises/incidents/<id>/enquete.json   énoncés d'enquête : symptômes uniquement
solutions/truth/*.parquet        vérité du simulateur (daily, orders, customers, tickets)
solutions/incidents/<id>/…       corrigés (cause, jour, mécanisme, détection attendue)
```

**Séparation des corrigés** : tout ce qui révèle la vérité (compteurs internes du moteur, cause d'un
incident) est sous `solutions/`. Un exercice se distribue en retirant ce dossier.

## `bundle.json`

| Champ | Type | Sens |
|---|---|---|
| `format` | `"datafactory.export/1"` | identifiant du format ; un consommateur refuse un majeur inconnu |
| `format_version` | semver | évolutions additives = mineur ; rupture = nouveau majeur (`/2`) |
| `producer` | texte | producteur et version |
| `created_at` | ISO 8601 local | date de production |
| `company`, `run_id` | texte | entreprise et run exportés |
| `disclaimer` | texte | rappel : données fictives, pas une vérité économique |
| `sections` | objet | description de chaque dossier de premier niveau |
| `files[]` | liste | `path`, `bytes`, `sha256`, `role` (dossier de premier niveau), `format` (extension) |
| `total_bytes` | entier | taille totale |

## Règles de compatibilité

1. Les champs et fichiers ne sont **qu'ajoutés** au sein d'un même majeur.
2. Un consommateur ignore les champs qu'il ne connaît pas.
3. L'intégrité se vérifie par `sha256`.
4. Les horodatages sont en heure d'Ilvane (UTC+1 fixe), sans fuseau, sauf mention contraire dans la
   source (CRM : UTC suffixé `Z` ; événements JSONL : `+01:00`).
5. La monnaie est le florin (ƒ), fictif.
