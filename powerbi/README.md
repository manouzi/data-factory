# Les tables pour Power BI

`preparer.py` exporte une étoile depuis les tables construites par dbt : trois tables de faits (`ventes`, `commandes`, `stock`), quatre
dimensions (`calendrier`, `produits`, `entrepots`, `canaux`) et une table de contrôle avec les chiffres de dbt.

```bash
uv run python powerbi/preparer.py ref-120j
```

Les fichiers de `donnees/` couvrent 120 jours simulés. L'[analyse de la ponctualité](../analyses/ponctualite/) les utilise aussi.

Le modèle et le rapport Power BI sont en préparation sur la branche
[`power-bi`](https://github.com/manouzi/data-factory/tree/power-bi/powerbi).
