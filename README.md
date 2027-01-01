# Data Factory

[![dbt](https://github.com/manouzi/data-factory/actions/workflows/dbt.yml/badge.svg)](https://github.com/manouzi/data-factory/actions/workflows/dbt.yml)

Ostral est une entreprise de distribution qui n'existe pas. Je l'ai fait simuler heure par heure, avec ses clients, ses entrepôts et ses
retards, pour disposer de ce qu'on n'a jamais en mission : des données réalistes que je peux publier, et la vérité pour vérifier
mes chiffres.

**[Voir en ligne](https://manouzi.dev/data-factory/)** · **[Explorer les modèles dbt](https://manouzi.dev/data-factory/dbt/)**

```mermaid
flowchart LR
    S["8 systèmes sources<br/>commandes, stock, ERP, CRM…"] --> B["Données brutes<br/>un lot par nuit"]
    B --> T["staging<br/>19 modèles"] --> C["core<br/>16 dimensions et faits"] --> M["marts<br/>15 indicateurs"]
    M --> A["Analyses"]
    V["Vérité du simulateur"] -. "contrôle chaque indicateur" .-> M
```

## Deux histoires à lire

**[Port-Sauge, mai : l'enquête](analyses/bouchon/).** Un entrepôt s'effondre. On renforce une équipe, la file disparaît… et se reforme à l'étape
suivante. La cause était un fournisseur, dans un autre entrepôt.

**[La ponctualité baisse : vrai problème ou hasard ?](analyses/ponctualite/)** Un jeudi à −7 points peut être normal, et un mardi stable
peut être une alerte. Le test classique alerte 39 jours sur 51.

## Trois choix, et ce qu'ils coûtent

| Choix | Pourquoi | Ce que ça coûte |
|---|---|---|
| **Le chargement incrémental suit les lots, pas les dates** | Le transporteur envoie des scans en retard. Un filtre sur la date aurait perdu 504 livraisons en un mois, sans erreur. [Détail](sql/README.md#charger-seulement-les-nouveautés) | Il faut relire l'historique des colis touchés. |
| **Les prix et les clients sont historisés** | La marge utilise le coût valable le jour de l'expédition, pas celui d'aujourd'hui. | Chaque jointure doit tenir compte de la date. |
| **Un seul SQL pour DuckDB et Snowflake** | La version Snowflake est traduite automatiquement, donc elle ne dérive pas. [Les pièges rencontrés](snowflake/README.md) | Trois modèles restent écrits à la main. |

## Ce qui est vérifié

- dbt construit 54 modèles et passe 82 tests à chaque modification. Un test reste en avertissement, et il est
  [expliqué](sql/README.md#le-même-projet-exécuté-par-dbt).
- Les tables de dbt sont comparées ligne à ligne à celles d'un second moteur. Chaque indicateur est comparé à la vérité du simulateur.
- La version Snowflake tourne sur un émulateur local, avec les mêmes résultats. **Elle n'a pas encore tourné sur un vrai compte.**

## Démarrer

Il faut [uv](https://docs.astral.sh/uv/), qui installe Python 3.14 au besoin.

```bash
uv sync
uv run datafactory run --days 30 --id ref-30j --platform   # simule 30 jours et construit l'entrepôt
sql/dbt/run.sh ref-30j                                     # reconstruit tout avec dbt, puis compare
uv run datafactory serve                                   # l'interface, sur http://127.0.0.1:8470/
```

`./check.sh` lance les tests et une simulation de contrôle.

## Où sont les choses

| Dossier | Contenu |
|---|---|
| [`sql/`](sql/) | les modèles dbt, des sources aux indicateurs |
| [`analyses/`](analyses/) | les deux histoires, avec leur code |
| [`snowflake/`](snowflake/) | le même projet, traduit pour Snowflake |
| [`powerbi/`](powerbi/) | les tables préparées pour un modèle en étoile |
| `src/datafactory/` | `sim` : le simulateur ; `platform` : l'ingestion et les contrôles ; `lab` : les expériences |
| `companies/ostral/` | la description de l'entreprise |
| `web/` | l'interface et le livre |

## À propos

J'ai écrit le cahier des charges et dirigé le travail. Le dépôt ne contient pas les documents de travail : quelques commentaires citent
encore des fichiers absents (`CONTRACTS.md`, `CONTRATS.md`, mandat).

Entreprise, personnes et données sont fictives. © Hamza Manouzi. Aucune licence de réutilisation n'est accordée pour l'instant. Les
polices et bibliothèques tierces gardent leur propre licence.
