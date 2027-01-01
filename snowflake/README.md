# Le même projet sur Snowflake

Le SQL de `sql/` est écrit pour DuckDB. `traduire.py` le convertit et écrit un projet dbt complet dans `projet/`. Une seule source, deux
bases.

## Ce qui change vraiment d'une base à l'autre

Convertir la syntaxe ne suffit pas. Les différences dangereuses sont celles qui ne provoquent aucune erreur :

| DuckDB | Snowflake | Ce qui arriverait sans correction |
|---|---|---|
| `arg_max(x, t) filter (where …)` | la condition va sur `t`, pas sur `x` | la valeur devient vide si la dernière ligne ne remplit pas la condition |
| `concat_ws` ignore les valeurs vides | `CONCAT_WS` renvoie vide dès qu'un élément l'est | l'historique des clients rate des changements |
| heure avec fuseau convertie en heure locale | la conversion doit être écrite | les fiches clients sont décalées d'une heure |
| division décimale | précision limitée entre deux `NUMBER` | les taux sont arrondis |
| `weekofyear` suit la norme ISO | dépend d'un réglage du compte | la semaine change selon le compte |
| noms de colonnes sans casse | majuscules, sauf entre guillemets | « Commande » est introuvable |

Trois modèles sont réécrits à la main (`surcharges/`) : les deux qui déplient le JSON du CRM, et le calendrier.

## Lancer sur un vrai compte

```bash
export SNOWFLAKE_ACCOUNT=… SNOWFLAKE_USER=… SNOWFLAKE_PASSWORD=… SNOWFLAKE_WAREHOUSE=…
uv run --group snowflake python snowflake/charger.py ref-30j
uv run --group snowflake dbt build --project-dir snowflake/projet --profiles-dir snowflake --vars "$(uv run python sql/dbt/variables.py ref-30j)"
uv run --group snowflake python snowflake/comparer.py ref-30j
```

Aucun identifiant n'est écrit dans le dépôt. Le chargement crée une base `OSTRAL` (ou `SNOWFLAKE_DATABASE`).

## Ce qui est vérifié, et ce qui ne l'est pas

`essai_local.sh` exécute tout sur [fakesnow](https://github.com/tekumara/fakesnow), un émulateur local : 53 modèles, 79 tests, puis comparaison
des 53 tables avec celles de DuckDB. Elles sont identiques (109 793 lignes, 10 jours simulés).

**Pas encore fait : l'exécution sur un vrai compte Snowflake.** L'émulateur s'appuie sur DuckDB : il prouve la logique de la traduction, pas la
compatibilité complète, ni les performances, ni le coût.

Le modèle incrémental `suivi_colis` n'est pas traduit.
