# Data Factory

Ostral, une entreprise de distribution fictive simulée heure par heure, avec sa plateforme de données et un laboratoire d'expériences.

**À lire en ligne : https://manouzi.dev/data-factory/**

## Démarrer

Il faut [uv](https://docs.astral.sh/uv/), qui installe Python 3.14 au besoin.

```bash
uv sync
uv run datafactory run --days 30 --id ref-30j --platform
uv run datafactory serve
```

Puis ouvrir http://127.0.0.1:8470/. `./check.sh` lance les tests et une simulation de contrôle.

## Où sont les choses

- `src/datafactory/sim` : le moteur de simulation ; `platform` : la plateforme de données ; `lab` : les expériences
- `sql/` : les transformations, des sources aux indicateurs, exécutables aussi [avec dbt](sql/README.md)
- `powerbi/` : [un modèle en étoile et un rapport Power BI](powerbi/README.md)
- `snowflake/` : [le même projet dbt, traduit pour Snowflake](snowflake/README.md)
- `analyses/` : [la ponctualité baisse, vrai problème ou hasard ?](analyses/ponctualite/README.md)
- `companies/ostral/` : la description de l'entreprise
- `web/` : l'interface et le livre

## Comment c'est fait

J'ai écrit le cahier des charges et dirigé le travail.

Ce dépôt contient le code sans son historique ni ses documents de travail. Quelques commentaires citent encore des documents internes (`CONTRACTS.md`, `CONTRATS.md`, mandat) qui n'y figurent pas.

Les données, entreprises et personnes sont fictives.

© Hamza Manouzi. Aucune licence de réutilisation n'est accordée pour l'instant. Les polices et bibliothèques tierces gardent leur propre licence.
