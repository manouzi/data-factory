"""Plateforme data d'Ostral.

Chaîne complète, locale et explicable :

    truth/ (vérité du simulateur)
      └─ sources.py      fabrique 8 systèmes sources réalistes, avec leurs défauts
         └─ ingest.py    lots nocturnes : initial, incrémental, CDC, reprise, doublons, schéma
            └─ raw/      Parquet brut historisé (un fichier par lot)
               └─ sql/   staging → core (dimensionnel, SCD2) → marts (KPI)   [DuckDB]
                  └─ quality.py / kpis.py   contrôles, réconciliation avec la vérité
                     └─ lineage.py / catalog.py   traçabilité, catalogue, OpenLineage

Point d'entrée : ``build.build(run_dir)`` ou ``uv run python -m datafactory.platform build <run_id>``.
"""
