# ADR-001 — Noyau déterministe, plateforme en couches, technologies lourdes en expériences

Date : 2027-01-01 · Statut : acceptée · Décideur : Lead

## Contexte
Le mandat cite une vingtaine de technologies. Machine unique (6c/12t, 30 Gio), partagée, sans Node.
Objectif prioritaire : apprendre à penser en systèmes, pas empiler des outils.

## Décision
1. **Moteur Python déterministe** (pas horaire + échéancier d'événements discrets), journal d'événements causal
   comme source de vérité, flux aléatoires séparés (nombres aléatoires communs entre scénarios).
2. **Plateforme DuckDB + Parquet + Polars**, transformations SQL versionnées (une requête = un modèle, prêt pour dbt),
   orchestrateur maison explicite (DAG visible, mesures).
3. **FastAPI local (127.0.0.1:8470)** et interface **HTML/JS modules natifs + SVG**, sans étape de construction.
4. Technologies lourdes (PostgreSQL, Redpanda, Spark, Dagster, OpenTelemetry/Prometheus/Grafana) introduites
   **une à une, comme expériences comparatives** répondant à une question mesurable (livraison 6).

## Conséquences
+ Tout le système tient dans un `uv sync` ; démarrage en secondes ; reproductible ; lisible de bout en bout.
+ Chaque technologie ajoutée plus tard aura une justification mesurée (avant/après).
− Pas d'expérience « distribuée » tant que la livraison 6 n'est pas faite.
− Interface sans framework : discipline nécessaire sur la structure des modules JS.

## Alternatives écartées
Pile complète d'emblée (coût de maintenance, opacité, la technologie masque le mécanisme) ;
monolithe statique (pas de plateforme data crédible). Détail : web/portal/fondations/alternatives.html.
