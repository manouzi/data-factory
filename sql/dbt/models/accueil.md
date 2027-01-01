{% docs __overview__ %}
# Ostral, les modèles dbt

Ostral est une entreprise de distribution simulée. Ces modèles transforment les données brutes de huit systèmes en quinze indicateurs.

- **staging** : une table par source, typée et dédoublonnée.
- **core** : dimensions (dont produits et clients historisés) et tables de faits.
- **marts** : les indicateurs, un fichier par indicateur.

Pour commencer, ouvrir `mart_kpi_daily`, puis cliquer sur le bouton en bas à droite : le schéma remonte jusqu'aux sources.

Le code et les analyses sont sur [GitHub](https://github.com/manouzi/data-factory).
{% enddocs %}
