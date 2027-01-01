"""Prépare les tables du modèle Power BI à partir de l'entrepôt d'un run (tables core et marts construites par dbt).

    uv run python powerbi/preparer.py <run_id>

Une étoile : 3 tables de faits, 4 dimensions, et une table de contrôle qui porte les chiffres calculés par dbt.
Les identifiants texte deviennent des entiers : les fichiers et le modèle sont plus légers.
"""
import sys
from pathlib import Path

import duckdb
import yaml

RACINE = Path(__file__).resolve().parents[1]
DEST = RACINE / "powerbi" / "donnees"

TABLES = {
    "calendrier": """
        select date_day as "Date", day_index + 1 as "Jour du run", iso_weekday as "Jour n°", weekday_name as "Jour",
               iso_week as "Semaine", month_start as "Mois", is_sunday as "Dimanche"
        from core.dim_date order by 1""",
    "produits": """
        select k.cle as "Produit clé", p.sku as "Référence", p.product_name as "Produit", f.nom as "Famille",
               s.supplier_name as "Fournisseur", s.origin as "Origine", p.abc_class as "Classe ABC", p.version_no::int as "Version",
               p.list_price as "Prix catalogue", p.unit_cost as "Coût standard", p.valid_from as "Valable du",
               p.valid_to as "Valable au", p.is_current as "Version courante"
        from core.dim_product p join cles_produit k using (product_sk) join familles f on f.id = p.category_id
        left join core.dim_supplier s using (supplier_id) order by 1""",
    "entrepots": """
        select warehouse_id as "Entrepôt clé", warehouse_name as "Entrepôt", storage_capacity_units as "Capacité (unités)"
        from core.dim_warehouse order by 1""",
    "canaux": """
        select channel_id as "Canal clé", channel_name as "Canal", commission_rate as "Commission", promise_days as "Délai promis (jours)"
        from core.dim_channel order by 1""",
    "ventes": """
        select l.shipped_date as "Date expédition", k.cle as "Produit clé", l.warehouse_id as "Entrepôt clé", l.channel_id as "Canal clé",
               l.qty::int as "Quantité", l.amount as "Montant", l.cost_amount as "Coût", l.commission_amount as "Commission"
        from core.fact_order_line l join cles_produit k on k.product_sk = l.product_sk_at_shipment
        where l.shipped_date is not null order by 1, 2, 3, 4""",
    "commandes": """
        select created_date as "Date commande", delivered_date as "Date livraison", warehouse_id as "Entrepôt clé", channel_id as "Canal clé",
               order_value as "Valeur", is_on_time::int as "À l'heure", late_days::int as "Jours de retard"
        from core.fact_order order by 1, 2, 3, 4""",
    "stock": """
        select s.date_day as "Date", s.warehouse_id as "Entrepôt clé", k.cle as "Produit clé", s.available::int as "Disponible",
               s.stock_value as "Valeur de stock", s.is_stockout::int as "Rupture"
        from core.fact_stock_daily s join cles_produit k using (product_sk) order by 1, 2, 3""",
    "controle": """
        select date_day as "Date", kpi_id as "Indicateur", numerator as "Numérateur", denominator as "Dénominateur", value as "Valeur dbt"
        from marts.mart_kpi_daily where kpi_id in ('revenue', 'orders', 'otd_rate', 'stockout_skus') order by 2, 1""",
}


def main(run_id: str) -> None:
    con = duckdb.connect(str(RACINE / f"runs/{run_id}/warehouse/warehouse.duckdb"), read_only=True)
    con.execute("create temp table cles_produit as select product_sk, row_number() over (order by sku, version_no)::int as cle from core.dim_product")
    societe = yaml.safe_load((RACINE / "companies/ostral/company.yaml").read_text(encoding="utf-8"))
    familles = next(v for v in societe.values() if isinstance(v, list) and any(isinstance(x, dict) and x.get("id") == "ELE" for x in v))
    con.execute("create temp table familles (id varchar, nom varchar)")
    con.executemany("insert into familles values (?, ?)", [(f["id"], f["name"]) for f in familles])
    DEST.mkdir(parents=True, exist_ok=True)
    for nom, requete in TABLES.items():
        f = DEST / f"{nom}.parquet"
        con.execute(f"COPY ({requete}) TO '{f}' (FORMAT parquet, COMPRESSION snappy, PARQUET_VERSION V1)")
        n = con.execute(f"select count(*) from '{f}'").fetchall()[0][0]
        print(f"{nom:12} {n:>8} lignes  {f.stat().st_size / 1e3:>8.0f} ko")


if __name__ == "__main__":
    main(sys.argv[1])
