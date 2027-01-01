# Le rapport Power BI d'Ostral

Un modèle en étoile branché sur les tables construites par dbt, au format PBIP : tout est lisible en texte.

## Ouvrir

1. Télécharger le dépôt (bouton **Code**, puis **Download ZIP**) et le décompresser.
2. Ouvrir `powerbi/Ostral.pbip` avec Power BI Desktop.
3. Cliquer sur **Actualiser**. Si une connexion est demandée, choisir **Anonyme**.
4. Regarder la carte **Accord avec dbt** : elle doit afficher **OK**.

Les données (120 jours, moins de 3 Mo) sont lues sur GitHub, dans une version figée. Aucun chemin à régler.

## Le modèle

```mermaid
flowchart LR
    Calendrier --> Ventes & Commandes & Stock
    Produits --> Ventes & Stock
    Entrepôts --> Ventes & Commandes & Stock
    Canaux --> Ventes & Commandes
```

| Choix | Raison |
|---|---|
| Trois tables de faits, une par grain | Une ligne expédiée, une commande et une photo de stock ne s'additionnent pas ensemble. |
| `Produits` garde une ligne par version d'article | La marge utilise le coût valable le jour de l'expédition, pas le coût d'aujourd'hui. |
| `Commandes` a deux dates | La relation sur la date de commande est active. Celle sur la livraison est activée dans les mesures, avec `USERELATIONSHIP`. |
| Stock « semi-additif » | On prend le dernier jour de la période. Additionner 30 photos de stock n'a pas de sens. |
| Mesures implicites interdites | Chaque chiffre du rapport passe par une mesure nommée et documentée. |
| `Contrôle dbt` dans le modèle | Les mesures DAX sont comparées aux chiffres de dbt, dans le rapport lui-même. |

`Ponctualité habituelle` compare un jeudi aux autres jeudis. La raison est expliquée dans
[l'analyse de la ponctualité](../analyses/ponctualite/).

## Ce qui est vérifié, et ce qui ne l'est pas

`powerbi/verifier.py` contrôle que chaque table, colonne et mesure citée existe, que les types correspondent aux fichiers, que les
relations n'ont ni doublon ni ligne perdue, et que les données redonnent les chiffres de dbt. Les fichiers du rapport sont
conformes aux schémas publiés par Microsoft.

**Pas encore fait : l'ouverture dans Power BI Desktop.** Le DAX n'a donc pas encore été exécuté.

Refaire les données : `uv run python powerbi/preparer.py <run_id>`.
