"""Systèmes sources d'Ostral, fabriqués à partir de la vérité du simulateur.

Une vraie plateforme data ne lit jamais « la vérité » : elle lit des applications,
chacune avec sa technologie, sa codification, son fuseau horaire, son rythme de
publication et ses défauts. Ce module fabrique huit systèmes sources *différents*
à partir de ``runs/<id>/truth/`` :

==========  ===========================================  ==================================
Système     Support                                      Extraction par la plateforme
==========  ===========================================  ==================================
OMS         base SQLite (transactionnelle)               CDC : journal ``cdc_*`` par LSN
WMS         base SQLite                                  filigrane sur ``movement_id`` ;
                                                         ``updated_at`` pour les tâches
ERP         exports CSV « à la française » (; et ,)      fichiers quotidiens + instantanés
CRM         API JSON paginée (simulée)                   ``updated_since`` + curseur
TMS         fichiers du transporteur, un par jour        nouveaux fichiers
HDK         export CSV quotidien (en-têtes en français)  nouveaux fichiers, dédoublonnage
FIN         classeur Excel saisi à la main               rechargement si l'empreinte change
APP         événements applicatifs JSONL, un par heure   nouveaux fichiers, au moins une fois
==========  ===========================================  ==================================

Défauts *de base* (toujours présents, gérés par le staging — c'est le métier du
data engineer) : montants en centimes (OMS), codes de site propres au WMS,
décimales à virgule et dates jj/mm/aaaa (ERP, HDK), UTC dans le CRM, références
de commande sans tiret et scans tardifs (TMS), exports cumulatifs qui se
recouvrent (HDK), classeur avec titre, unités en milliers et ligne de total (FIN),
événements dupliqués et en retard (APP).

Règle d'or : aucune source ne révèle une information postérieure à la fin du run
(la vérité du moteur contient par exemple des tickets datés du lendemain).

Les défauts *d'incident* (qui cassent quelque chose) sont injectés ensuite par
``incidents.py``.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import yaml

from ..sim.engine import PARCEL_MAX_KG
from ..sim.model import COMPANIES
from .common import (LOCAL_UTC_OFFSET, SITE_CODES, RunInfo, load_run, now_iso, sha, timer,
                     write_json, dir_size)

SOURCES_FORMAT = "datafactory.sources/1"

# Noms des jeux de données, coordonnés avec companies/ostral/processes.yaml (section source_systems).
SYSTEMS = {
    "oms": {"name": "Gestion des commandes", "app": "OMS", "owner": "COM", "support": "SQLite (transactionnel)",
            "datasets": ["oms.orders", "oms.order_lines"], "extraction": "cdc",
            "quirks": ["montants en centimes (entiers)", "horodatages texte en heure locale",
                       "historique complet uniquement dans le journal CDC"]},
    "wms": {"name": "Gestion d'entrepôt", "app": "WMS", "owner": "LOG", "support": "SQLite (transactionnel)",
            "datasets": ["wms.sites", "wms.stock_movements", "wms.pick_tasks"], "extraction": "filigrane",
            "quirks": ["codes de site BRV01/PSG01/CLM01 différents des codes W-xxx du reste du SI",
                       "codes de mouvement abrégés (INIT, RCPT, SHIP, RTRN)"]},
    "erp": {"name": "Progiciel de gestion", "app": "ERP", "owner": "APR", "support": "exports CSV",
            "datasets": ["erp.items", "erp.suppliers", "erp.channels", "erp.purchase_orders",
                         "erp.po_lines", "erp.credit_notes", "erp.gl_entries"], "extraction": "fichiers",
            "quirks": ["séparateur ; et décimales à virgule", "dates jj/mm/aaaa", "BOM UTF-8",
                       "référentiel articles publié en instantané complet chaque soir",
                       "commandes d'achat : un fichier des commandes modifiées dans la journée"]},
    "crm": {"name": "Relation client", "app": "CRM", "owner": "MKT", "support": "API REST JSON paginée (simulée)",
            "datasets": ["crm.customers", "crm.satisfaction"], "extraction": "api_updated_since",
            "quirks": ["horodatages UTC (suffixe Z)", "pagination par curseur (500 par page)",
                       "états intermédiaires entre deux appels invisibles",
                       "score de satisfaction publié seulement par le calcul de fin de période"]},
    "tms": {"name": "Transport (Messageries Ravel)", "app": "TMS", "owner": "LOG", "support": "fichiers CSV du transporteur",
            "datasets": ["tms.tracking_events"], "extraction": "fichiers",
            "quirks": ["références de commande sans tiret (CMD0000123)", "un fichier par jour publié à 05:30",
                       "environ 1,5 % des scans de livraison arrivent dans le fichier du lendemain"]},
    "hdk": {"name": "Service client (Helpdesk)", "app": "HDK", "owner": "SAV", "support": "export CSV",
            "datasets": ["hdk.tickets"], "extraction": "fichiers",
            "quirks": ["en-têtes en français avec accents et espaces", "dates jj/mm/aaaa HH:MM",
                       "chaque export contient les tickets créés OU modifiés dans la journée : recouvrements"]},
    "fin": {"name": "Contrôle de gestion", "app": "ERP", "owner": "DG", "support": "classeur Excel saisi à la main",
            "datasets": ["fin.targets"], "extraction": "fichier_complet",
            "quirks": ["ligne de titre et ligne vide avant l'en-tête", "montants en milliers (kƒ)",
                       "mois écrits en toutes lettres", "ligne « Total » à exclure", "cellule de commentaire"]},
    "app": {"name": "Événements applicatifs", "app": "*", "owner": "DSI", "support": "JSONL compressé, un fichier par heure",
            "datasets": ["app.events"], "extraction": "fichiers",
            "quirks": ["livraison « au moins une fois » : ~0,3 % de doublons",
                       "~0,5 % des événements publiés 1 à 6 h en retard", "horodatages ISO avec décalage +01:00"]},
}

REASON_CODES = {"stock_initial": "INIT", "stock_initial_plafonne": "INIT", "reception_fournisseur": "RCPT",
                "expedition": "SHIP", "retour_client_remis_en_stock": "RTRN",
                "blocage_qualite": "QBLK", "deblocage_qualite": "QREL"}     # blocage qualité : moteur 1.3.0
MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


# --------------------------------------------------------------------------- utilitaires
def _txt(col: str) -> pl.Expr:
    return pl.col(col).dt.strftime("%Y-%m-%d %H:%M:%S")


def _utc_z(col: str) -> pl.Expr:
    return (pl.col(col) - pl.duration(hours=1)).dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fr_date(col: str) -> pl.Expr:
    return pl.col(col).dt.strftime("%d/%m/%Y")


def _fr_dt(col: str) -> pl.Expr:
    return pl.col(col).dt.strftime("%d/%m/%Y %H:%M")


def _write_fr_csv(df: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_csv(path, separator=";", decimal_comma=True, include_bom=True, quote_style="necessary")


def _sqlite_write(con: sqlite3.Connection, table: str, df: pl.DataFrame, ddl: str) -> None:
    con.execute(ddl)
    cols = ",".join(df.columns)
    ph = ",".join("?" * len(df.columns))
    con.executemany(f"INSERT INTO {table} ({cols}) VALUES ({ph})", df.iter_rows())


def _events(ri: RunInfo) -> pl.DataFrame:
    ev = ri.truth("events")
    return ev.filter(pl.col("ts") < ri.end)


# --------------------------------------------------------------------------- OMS
def build_oms(ri: RunInfo, out: Path, ev: pl.DataFrame) -> dict:
    o = ri.truth("orders").filter(pl.col("created_at") < ri.end)
    li = ri.truth("order_lines")
    rej = ev.filter(pl.col("type") == "order.rejected").select(
        pl.col("entity_id").alias("order_id"), pl.col("ts").alias("rejected_at"))
    o = o.join(rej, on="order_id", how="left")
    steps = [("created", "created_at", 0), ("validated", "validated_at", 1), ("rejected", "rejected_at", 1),
             ("backordered", "backordered_at", 2), ("allocated", "allocated_at", 3), ("picked", "picked_at", 4),
             ("shipped", "shipped_at", 5), ("delivered", "delivered_at", 6), ("cancelled", "cancelled_at", 7)]
    header = o.select(
        "order_id", pl.col("customer_id").alias("customer_ref"), "channel", "zone",
        (pl.col("value") * 100).round(0).cast(pl.Int64).alias("total_cents"),
        (pl.col("discount") * 100).round(1).alias("discount_pct"),
        pl.col("campaign_id").cast(pl.Utf8), pl.col("promised_date").cast(pl.Utf8))
    parts = []
    for status, col, rank in steps:
        sub = o.filter(pl.col(col).is_not_null()).select(
            "order_id", pl.lit(status).alias("status"), pl.col(col).alias("at"), pl.lit(rank).alias("rank"),
            pl.when(pl.lit(status).is_in(["allocated", "backordered"])).then(pl.col("warehouse_id")).otherwise(None).alias("warehouse_id"),
            pl.when(pl.lit(status) == "shipped").then(pl.col("shipment_id")).otherwise(None).alias("shipment_ref"))
        parts.append(sub)
    tr = pl.concat(parts).filter(pl.col("at") < ri.end)
    tr = tr.with_columns(pl.when(pl.col("status") == "created").then(pl.lit("c")).otherwise(pl.lit("u")).alias("op"))
    tr = tr.join(header, on="order_id", how="left").with_columns(
        *[pl.when(pl.col("op") == "c").then(pl.col(c)).otherwise(None).alias(c)
          for c in ["customer_ref", "channel", "zone", "total_cents", "discount_pct", "campaign_id", "promised_date"]])
    lines = li.join(o.select("order_id", "created_at"), on="order_id").select(
        "order_id", "line_no", "sku", "qty", (pl.col("unit_price") * 100).round(0).cast(pl.Int64).alias("unit_price_cents"),
        pl.col("created_at").alias("at"))
    # LSN commun aux deux tables : ordre de validation des transactions
    allcdc = pl.concat([
        tr.select("order_id", "at", (pl.col("rank") * 10).alias("k"), pl.lit("orders").alias("tbl"), pl.lit(0, dtype=pl.Int64).alias("line_no")),
        lines.select("order_id", "at", pl.lit(5).alias("k"), pl.lit("order_lines").alias("tbl"), "line_no"),
    ]).sort(["at", "order_id", "k", "line_no"]).with_row_index("lsn", offset=1).with_columns(pl.col("lsn").cast(pl.Int64))
    tr = tr.with_columns((pl.col("rank") * 10).alias("k")).join(
        allcdc.filter(pl.col("tbl") == "orders").select("order_id", "k", "lsn"), on=["order_id", "k"])
    lines = lines.join(allcdc.filter(pl.col("tbl") == "order_lines").select("order_id", "line_no", "lsn"),
                       on=["order_id", "line_no"])
    # état final des tables (ce qu'on voit en ouvrant la base « maintenant »)
    last = tr.sort("lsn").group_by("order_id").agg(pl.col("status").last(), pl.col("at").max().alias("updated_at"))
    final = o.select("order_id", pl.col("customer_id").alias("customer_ref"), "channel", "zone", "warehouse_id",
                     (pl.col("value") * 100).round(0).cast(pl.Int64).alias("total_cents"),
                     pl.col("promised_date").cast(pl.Utf8),
                     *[_txt(c).alias(c) for c in ["created_at", "validated_at", "allocated_at", "picked_at", "shipped_at",
                                                  "delivered_at", "cancelled_at"]],
                     pl.col("shipment_id").alias("shipment_ref")).join(last, on="order_id").with_columns(_txt("updated_at").alias("updated_at"))
    out.mkdir(parents=True, exist_ok=True)
    db = out / "oms.sqlite"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    _sqlite_write(con, "orders", final, """CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer_ref TEXT NOT NULL,
        channel TEXT, zone TEXT, warehouse_id TEXT, total_cents INTEGER, promised_date TEXT, created_at TEXT,
        validated_at TEXT, allocated_at TEXT, picked_at TEXT, shipped_at TEXT, delivered_at TEXT, cancelled_at TEXT,
        shipment_ref TEXT, status TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    _sqlite_write(con, "order_lines", lines.select("order_id", "line_no", "sku", "qty", "unit_price_cents"),
                  """CREATE TABLE order_lines (order_id TEXT, line_no INTEGER, sku TEXT, qty INTEGER,
                  unit_price_cents INTEGER, PRIMARY KEY (order_id, line_no))""")
    _sqlite_write(con, "cdc_orders", tr.sort("lsn").select(
        "lsn", _txt("at").alias("commit_ts"), "op", "order_id", "status", "warehouse_id", "shipment_ref",
        "customer_ref", "channel", "zone", "total_cents", "discount_pct", "campaign_id", "promised_date"),
        """CREATE TABLE cdc_orders (lsn INTEGER PRIMARY KEY, commit_ts TEXT NOT NULL, op TEXT NOT NULL,
        order_id TEXT NOT NULL, status TEXT, warehouse_id TEXT, shipment_ref TEXT, customer_ref TEXT, channel TEXT,
        zone TEXT, total_cents INTEGER, discount_pct REAL, campaign_id TEXT, promised_date TEXT)""")
    _sqlite_write(con, "cdc_order_lines", lines.sort("lsn").select(
        "lsn", _txt("at").alias("commit_ts"), pl.lit("c").alias("op"), "order_id", "line_no", "sku", "qty", "unit_price_cents"),
        """CREATE TABLE cdc_order_lines (lsn INTEGER PRIMARY KEY, commit_ts TEXT NOT NULL, op TEXT NOT NULL,
        order_id TEXT NOT NULL, line_no INTEGER, sku TEXT, qty INTEGER, unit_price_cents INTEGER)""")
    con.execute("CREATE INDEX ix_orders_customer ON orders(customer_ref)")
    con.execute("CREATE INDEX ix_orders_updated ON orders(updated_at)")
    con.commit()
    con.close()
    return {"tables": {"orders": final.height, "order_lines": lines.height, "cdc_orders": tr.height,
                       "cdc_order_lines": lines.height}}


# --------------------------------------------------------------------------- WMS
def build_wms(ri: RunInfo, out: Path, company: dict) -> dict:
    wh = ri.truth("warehouses")
    whs = {w["id"]: w for w in company["warehouses"]}
    sites = wh.select(
        pl.col("warehouse_id").replace_strict(SITE_CODES).alias("site_code"), pl.col("name").alias("site_name"),
        pl.col("zone").alias("zone_code"), pl.col("storage_capacity").round(0).cast(pl.Int64).alias("storage_capacity_units"),
        pl.col("warehouse_id").map_elements(lambda w: ",".join(str(x) for x in whs[w]["open_days"]), return_dtype=pl.Utf8).alias("open_days"),
        pl.col("warehouse_id").map_elements(lambda w: whs[w]["carrier_cutoff_hour"], return_dtype=pl.Int64).alias("carrier_cutoff_hour"))
    mv = ri.truth("stock_movements").filter(pl.col("ts") < ri.end).with_row_index("seq").sort(["ts", "seq"])
    mv = mv.with_row_index("movement_id", offset=1).select(
        pl.col("movement_id").cast(pl.Int64), pl.col("warehouse_id").replace_strict(SITE_CODES).alias("site_code"), "sku",
        "qty", pl.col("reason").replace_strict(REASON_CODES).alias("reason_code"), pl.col("ref").alias("ref"),
        _txt("ts").alias("moved_at"), _txt("ts").alias("recorded_at"))
    o = ri.truth("orders").filter(pl.col("allocated_at").is_not_null() & (pl.col("allocated_at") < ri.end))
    nl = ri.truth("order_lines").group_by("order_id").agg(pl.len().alias("n_lines"), pl.col("qty").sum().alias("units"))
    tasks = o.join(nl, on="order_id").sort("allocated_at").with_row_index("task_id", offset=1).select(
        pl.col("task_id").cast(pl.Int64), pl.col("order_id").alias("order_ref"),
        pl.col("warehouse_id").replace_strict(SITE_CODES).alias("site_code"), "n_lines", "units",
        _txt("allocated_at").alias("created_at"),
        pl.when(pl.col("picked_at") < ri.end).then(_txt("picked_at")).otherwise(None).alias("completed_at"))
    out.mkdir(parents=True, exist_ok=True)
    db = out / "wms.sqlite"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    _sqlite_write(con, "sites", sites, """CREATE TABLE sites (site_code TEXT PRIMARY KEY, site_name TEXT, zone_code TEXT,
        storage_capacity_units INTEGER, open_days TEXT, carrier_cutoff_hour INTEGER)""")
    _sqlite_write(con, "stock_movements", mv, """CREATE TABLE stock_movements (movement_id INTEGER PRIMARY KEY,
        site_code TEXT NOT NULL, sku TEXT NOT NULL, qty INTEGER NOT NULL, reason_code TEXT NOT NULL, ref TEXT,
        moved_at TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    _sqlite_write(con, "pick_tasks", tasks, """CREATE TABLE pick_tasks (task_id INTEGER PRIMARY KEY, order_ref TEXT,
        site_code TEXT, n_lines INTEGER, units INTEGER, created_at TEXT, completed_at TEXT)""")
    con.commit()
    con.close()
    return {"tables": {"sites": sites.height, "stock_movements": mv.height, "pick_tasks": tasks.height}}


# --------------------------------------------------------------------------- ERP
def _abc_history(ri: RunInfo, products: pl.DataFrame) -> dict[int, dict[str, str]]:
    """Classification ABC revue chaque lundi sur les ventes glissantes de 28 jours (calcul de l'ERP)."""
    o = ri.truth("orders").filter(pl.col("shipped_at").is_not_null()).select("order_id", pl.col("shipped_at"))
    li = ri.truth("order_lines").join(o, on="order_id")
    hist = {0: dict(zip(products["sku"], products["abc"]))}
    cur = dict(hist[0])
    for d in range(1, ri.days):
        if ri.day_date(d).weekday() != 0:
            continue
        lo, hi = ri.start + timedelta(days=max(0, d - 28)), ri.start + timedelta(days=d)
        sales = (li.filter((pl.col("shipped_at") >= lo) & (pl.col("shipped_at") < hi))
                 .group_by("sku").agg((pl.col("qty") * pl.col("unit_price")).sum().alias("ca")))
        p = products.join(sales, on="sku", how="left").with_columns(pl.col("ca").fill_null(0))
        new = {}
        for cat in p["category"].unique().to_list():
            sub = p.filter(pl.col("category") == cat).sort(["ca", "sku"], descending=[True, False])
            n = sub.height
            for r, sku in enumerate(sub["sku"]):
                new[sku] = "A" if r < max(1, round(0.2 * n)) else ("B" if r < round(0.5 * n) else "C")
        if new != cur:
            hist[d] = new
            cur = new
    return hist


def build_erp(ri: RunInfo, out: Path, company: dict, ev: pl.DataFrame) -> dict:
    rng = np.random.default_rng(ri.seed + 101)
    pr = ri.truth("products").sort("sku")
    abc = _abc_history(ri, pr)
    created = {s: (datetime(2012, 1, 1) + timedelta(days=int(rng.integers(0, 4900)))).date() for s in pr["sku"]}
    renamed = {}
    skus = pr["sku"].to_list()
    for k, d in ((0, 10), (1, 17)):
        if d < ri.days:
            renamed[skus[int(rng.integers(len(skus)))]] = d
    counts = {"products_snapshots": 0}
    labels = dict(zip(pr["sku"], pr["name"]))
    last_mod = {s: created[s] for s in skus}
    cur_abc = dict(abc[0])
    prev_row = {}
    for d in range(ri.days):
        if d in abc:
            cur_abc = abc[d]
        rows = []
        for r in pr.iter_rows(named=True):
            s = r["sku"]
            lab = labels[s] + (" (nouvelle édition)" if s in renamed and d >= renamed[s] else "")
            key = (lab, cur_abc[s])
            if prev_row.get(s) is not None and prev_row[s] != key:
                last_mod[s] = ri.day_date(d)
            prev_row[s] = key
            rows.append({"code_article": s, "libelle": lab, "famille": r["category"], "fournisseur": r["supplier_id"],
                         "prix_vente": r["price"], "prix_achat": r["cost"], "poids_kg": r["weight_kg"],
                         "classe_abc": cur_abc[s], "date_creation": created[s].strftime("%d/%m/%Y"),
                         "date_modif": last_mod[s].strftime("%d/%m/%Y")})
        _write_fr_csv(pl.DataFrame(rows), out / "articles" / f"articles_{ri.day_date(d):%Y%m%d}.csv")
        counts["products_snapshots"] += 1
    sup = pl.DataFrame([{"code_fournisseur": s["id"], "raison_sociale": s["name"], "origine": s["origin"],
                         "delai_jours": float(s["lead_days"]), "fiabilite": s["reliability"], "minimum_commande": s["moq"]}
                        for s in company["suppliers"]])
    _write_fr_csv(sup, out / "referentiels" / "fournisseurs.csv")
    ch = pl.DataFrame([{"code_canal": c["id"], "libelle": c["name"], "taux_commission": c["commission"],
                        "delai_promis_jours": c["promise_days"]} for c in company["channels"]])
    _write_fr_csv(ch, out / "referentiels" / "canaux.csv")
    # commandes d'achat : fichier des commandes créées ou modifiées dans la journée, état en fin de journée
    po = ri.truth("purchase_orders").filter(pl.col("sent_at") < ri.end)
    pol = ri.truth("po_lines")
    po = po.with_columns([pl.when(pl.col(c) < ri.end).then(pl.col(c)).otherwise(None).alias(c)
                          for c in ["arrived_at", "received_at"]])
    n_po = 0
    for d in range(ri.days):
        eod = ri.start + timedelta(days=d + 1)
        sod = eod - timedelta(days=1)
        changed = po.filter(pl.any_horizontal([(pl.col(c) >= sod) & (pl.col(c) < eod) for c in ["sent_at", "arrived_at", "received_at"]]))
        if changed.height:
            snap = changed.select(
                pl.col("po_id").alias("num_commande"), pl.col("supplier_id").alias("fournisseur"),
                pl.col("warehouse_id").alias("site"), _fr_dt("sent_at").alias("date_envoi"), _fr_dt("expected_at").alias("date_prevue"),
                pl.when(pl.col("arrived_at") < eod).then(_fr_dt("arrived_at")).otherwise(None).alias("date_arrivee"),
                pl.when(pl.col("received_at") < eod).then(_fr_dt("received_at")).otherwise(None).alias("date_reception"),
                pl.when(pl.col("received_at") < eod).then(pl.lit("RECUE")).when(pl.col("arrived_at") < eod).then(pl.lit("ARRIVEE"))
                .otherwise(pl.lit("ENVOYEE")).alias("statut"),
                pl.col("units").alias("unites"), pl.col("lead_days").alias("delai_jours"), pl.col("delay_reason").alias("motif_retard"))
            _write_fr_csv(snap, out / "achats" / f"ca_{ri.day_date(d):%Y%m%d}.csv")
            n_po += snap.height
        sent = po.filter((pl.col("sent_at") >= sod) & (pl.col("sent_at") < eod)).select("po_id")
        if sent.height:
            ln = pol.join(sent, on="po_id").select(pl.col("po_id").alias("num_commande"), pl.col("line_no").alias("ligne"),
                                                   pl.col("sku").alias("code_article"), pl.col("qty").alias("quantite"))
            _write_fr_csv(ln, out / "achats" / f"ca_lignes_{ri.day_date(d):%Y%m%d}.csv")
    # avoirs (remboursements) : événements refund.issued de la journée
    rf = ev.filter(pl.col("type") == "refund.issued").sort("event_id").with_row_index("n", offset=1).select(
        pl.format("AV-{}", pl.col("n").cast(pl.Utf8).str.zfill(7)).alias("num_avoir"), pl.col("entity_id").alias("commande"),
        pl.col("ts"), pl.col("data").str.json_path_match("$.amount").cast(pl.Float64).alias("montant"),
        pl.col("data").str.json_path_match("$.reason").alias("motif"))
    for d in range(ri.days):
        sod = ri.start + timedelta(days=d)
        sub = rf.filter((pl.col("ts") >= sod) & (pl.col("ts") < sod + timedelta(days=1)))
        if sub.height:
            _write_fr_csv(sub.select("num_avoir", "commande", _fr_dt("ts").alias("date_avoir"), "montant", "motif"),
                          out / "avoirs" / f"avoirs_{ri.day_date(d):%Y%m%d}.csv")
    # écritures analytiques : coûts non observables dans les transactions (paie, intérim, structure…)
    daily = ri.truth("daily")
    accounts = [("staff", "641100", "Salaires équipes d'entrepôt", "LOG"), ("temp", "621100", "Personnel intérimaire", "LOG"),
                ("cs", "641200", "Salaires service client", "SAV"), ("marketing", "623100", "Campagnes marketing", "MKT"),
                ("fixed", "613000", "Loyers, informatique et structure", "DG"),
                ("purchasing", "624100", "Frais de passation des commandes fournisseurs", "APR"),
                ("carrier_reserved", "624200", "Transport : capacité réservée hors contrat", "LOG")]
    # capacité transporteur réservée au-delà du contrat (facture forfaitaire du transporteur, moteur 1.2.0) :
    # ce que le moteur a payé en transport au-delà de la facturation colis par colis
    shp = ri.truth("shipments").filter(pl.col("shipped_at") < ri.end).join(_parcels_by_order(ri), on="order_id", how="left") \
        .with_columns(pl.col("shipped_at").dt.date().alias("d"), pl.col("nb_parcels").alias("nb"))
    per_parcel = company["carriers"][0]["cost_per_parcel"]
    billed = {d.isoformat(): v for d, v in shp.group_by("d").agg((per_parcel * pl.col("nb") + 0.35 * pl.col("weight_kg")).sum())
              .iter_rows()}
    n_gl = 0
    for r in daily.iter_rows(named=True):
        extra = float(r.get("shipping") or 0) - billed.get(r["date"], 0.0)
        r = {**r, "carrier_reserved": round(extra, 2) if extra > 0.5 else 0}
        rows = [{"date_piece": datetime.fromisoformat(r["date"]).strftime("%d/%m/%Y"), "compte": acc, "libelle": lab,
                 "centre_cout": cc, "montant": float(r[k])} for k, acc, lab, cc in accounts if r.get(k)]
        if rows:
            _write_fr_csv(pl.DataFrame(rows), out / "ecritures" / f"ecritures_{datetime.fromisoformat(r['date']):%Y%m%d}.csv")
            n_gl += len(rows)
    return {"files": {"articles": counts["products_snapshots"]}, "rows": {"purchase_orders": n_po, "refunds": rf.height,
            "gl_entries": n_gl}, "abc_reviews": sorted(int(k) for k in abc if k > 0), "renamed": renamed}


# --------------------------------------------------------------------------- CRM
def _crm_versions(ri: RunInfo, ev: pl.DataFrame) -> pl.DataFrame:
    """Versions successives de chaque fiche client, telles que le CRM les enregistre."""
    rng = np.random.default_rng(ri.seed + 202)
    cu = ri.truth("customers")
    acq = ev.filter(pl.col("type") == "customer.acquired").select(pl.col("entity_id").alias("customer_id"), pl.col("ts").alias("acq_ts"))
    ch = ev.filter(pl.col("type") == "customer.churned").select(
        pl.col("entity_id").alias("customer_id"), pl.col("ts").alias("churn_ts"),
        pl.col("data").str.json_path_match("$.reason").alias("churn_reason"))
    cu = cu.join(acq, on="customer_id", how="left").join(ch, on="customer_id", how="left")
    n = cu.height
    past = [ri.start - timedelta(days=int(x), minutes=int(m)) for x, m in zip(rng.integers(30, 5000, n), rng.integers(0, 1440, n))]
    cu = cu.with_columns(pl.Series("past_ts", past)).with_columns(
        pl.coalesce("acq_ts", "past_ts").alias("created_ts")).filter(pl.col("created_ts") < ri.end)
    base = cu.select("customer_id", "segment", "zone", "channel", "created_ts", "churn_ts", "churn_reason")
    # paliers de valeur : recalculés par le CRM à la 1re, 2e et 4e commande
    o = ri.truth("orders").filter(pl.col("created_at") < ri.end).select("customer_id", "created_at").sort("created_at")
    o = o.with_columns(pl.col("created_at").rank("ordinal").over("customer_id").alias("k"))
    tiers = o.filter(pl.col("k").is_in([1, 2, 4])).select(
        "customer_id", pl.col("created_at").alias("vts"),
        pl.col("k").replace_strict({1: "nouveau", 2: "régulier", 4: "fidèle"}, return_dtype=pl.Utf8).alias("tier"))
    v0 = base.select("customer_id", pl.col("created_ts").alias("vts"), pl.lit("prospect").alias("tier"))
    vs = pl.concat([v0, tiers])
    churn = base.filter(pl.col("churn_ts").is_not_null() & (pl.col("churn_ts") < ri.end)).select(
        "customer_id", pl.col("churn_ts").alias("vts"), pl.lit(None, dtype=pl.Utf8).alias("tier"))
    vs = pl.concat([vs, churn]).sort(["customer_id", "vts"]).with_columns(
        pl.col("tier").forward_fill().over("customer_id"))
    vs = vs.join(base, on="customer_id").with_columns(
        pl.when(pl.col("churn_ts").is_not_null() & (pl.col("churn_ts") <= pl.col("vts"))).then(pl.lit("perdu")).otherwise(pl.lit("actif")).alias("statut"),
        pl.when(pl.col("churn_ts") <= pl.col("vts")).then(pl.col("churn_ts")).otherwise(None).alias("churned_ts"),
        pl.when(pl.col("churn_ts") <= pl.col("vts")).then(pl.col("churn_reason")).otherwise(None).alias("motif_perte"))
    return vs.select("customer_id", "vts", "segment", "zone", "channel", "tier", "statut", "created_ts", "churned_ts", "motif_perte")


class CrmApiSimulator:
    """API REST simulée du CRM : ``GET /v2/customers?updated_since=…&cursor=…&limit=500``.

    Le simulateur répond *comme si* on l'interrogeait à l'heure ``now`` : il ne
    connaît que les versions enregistrées avant cet instant et ne renvoie que la
    dernière version de chaque fiche (les états intermédiaires sont perdus).
    """

    PAGE = 500

    def __init__(self, source_dir: Path):
        self.dir = Path(source_dir)
        self.versions = pl.read_parquet(self.dir / "_backend" / "customer_versions.parquet")
        sp = self.dir / "_backend" / "satisfaction.parquet"
        self.satisfaction = pl.read_parquet(sp) if sp.exists() else None
        cfg = self.dir / "_backend" / "config.json"
        self.config = json.loads(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
        self._cache: dict = {}

    def _status(self, now: datetime):
        for w in self.config.get("outages", []):
            if datetime.fromisoformat(w["from"]) <= now < datetime.fromisoformat(w["to"]):
                return 503
        return 200

    def get(self, path: str, params: dict, now: datetime) -> tuple[int, dict]:
        if (st := self._status(now)) != 200:
            return st, {"error": "service indisponible", "retry_after_s": 3600}
        cursor = int(params.get("cursor") or 0)
        limit = min(int(params.get("limit") or self.PAGE), self.PAGE)
        if path == "/v2/customers":
            since = params.get("updated_since")
            ck = (since, now)
            if self._cache.get("k") != ck:        # résultat de la requête conservé pendant la pagination
                v = self.versions.filter(pl.col("vts") <= now)
                frz = self.config.get("freeze_updated_at_from")
                if frz:
                    # défaut d'incident : le CRM ne met plus à jour updated_at ; la fiche change, sa date non
                    f = datetime.fromisoformat(frz)
                    v = v.sort(["customer_id", "vts"]).with_columns(
                        pl.when(pl.col("vts") >= f).then(None).otherwise(pl.col("vts")).alias("rts"))
                    v = v.with_columns(pl.col("rts").forward_fill().over("customer_id"))
                    v = v.with_columns(pl.coalesce("rts", "created_ts").alias("vts"))
                if since:
                    s = datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ") + LOCAL_UTC_OFFSET
                    v = v.filter(pl.col("vts") > s)
                last = v.sort("vts", maintain_order=True).group_by("customer_id", maintain_order=True).last().sort(["vts", "customer_id"])
                self._cache.update(k=ck, v=last)
            last = self._cache["v"]
            page = last.slice(cursor, limit).with_columns(
                _z_expr("created_ts", self.config), _z_expr("churned_ts", self.config), _z_expr("vts", self.config))
            ren = self.config.get("rename_fields", {})
            data = []
            for r in page.iter_rows(named=True):
                rec = {"id": r["customer_id"], "segment": r["segment"], "zone": r["zone"], "preferred_channel": r["channel"],
                       "value_tier": r["tier"], "status": r["statut"],
                       "created_at": r["created_ts"], "churned_at": r["churned_ts"],
                       "churn_reason": r["motif_perte"], "updated_at": r["vts"]}
                for a, b in ren.items():
                    if a in rec:
                        rec[b] = rec.pop(a)
                data.append(rec)
            nxt = cursor + limit if cursor + limit < last.height else None
            return 200, {"data": data, "paging": {"next_cursor": nxt, "total": last.height}, "server_time": _z(now, {})}
        if path == "/v2/satisfaction":
            if self.satisfaction is None:
                return 200, {"data": [], "paging": {"next_cursor": None, "total": 0}}
            if self._cache.get("sk") != now:      # idem : un seul filtrage pour toutes les pages
                self._cache["sk"], self._cache["s"] = now, self.satisfaction.filter(pl.col("computed_ts") <= now)
            s = self._cache["s"]
            page = s.slice(cursor, limit).with_columns(_z_expr("computed_ts", self.config))
            data = [{"customer_id": r["customer_id"], "score": r["score"], "computed_at": r["computed_ts"]}
                    for r in page.iter_rows(named=True)]
            nxt = cursor + limit if cursor + limit < s.height else None
            return 200, {"data": data, "paging": {"next_cursor": nxt, "total": s.height}}
        return 404, {"error": f"ressource inconnue : {path}"}


def _z_expr(col: str, cfg: dict) -> pl.Expr:
    """Version vectorisée de `_z` (même résultat, calculée par Polars pour toute la page)."""
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    utc = (pl.col(col) - pl.duration(seconds=int(LOCAL_UTC_OFFSET.total_seconds()))).dt.strftime(fmt)
    if cfg.get("local_time_as_utc_from"):
        f = datetime.fromisoformat(cfg["local_time_as_utc_from"])
        return pl.when(pl.col(col) >= f).then(pl.col(col).dt.strftime(fmt)).otherwise(utc).alias(col)
    return utc.alias(col)


def _z(ts: datetime | None, cfg: dict) -> str | None:
    if ts is None:
        return None
    if cfg.get("local_time_as_utc_from") and ts >= datetime.fromisoformat(cfg["local_time_as_utc_from"]):
        return ts.strftime("%Y-%m-%dT%H:%M:%SZ")   # défaut d'incident : heure locale étiquetée UTC
    return (ts - LOCAL_UTC_OFFSET).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_crm(ri: RunInfo, out: Path, ev: pl.DataFrame) -> dict:
    vs = _crm_versions(ri, ev)
    (out / "_backend").mkdir(parents=True, exist_ok=True)
    vs.write_parquet(out / "_backend" / "customer_versions.parquet")
    cu = ri.truth("customers").filter(pl.col("active"))
    sat = cu.select("customer_id", pl.col("satisfaction").round(3).alias("score"),
                    pl.lit(ri.end - timedelta(hours=1)).alias("computed_ts"))
    sat.write_parquet(out / "_backend" / "satisfaction.parquet")
    write_json(out / "_backend" / "config.json", {"note": "configuration du simulateur d'API (incidents)"})
    write_json(out / "README.json", {"api": ["GET /v2/customers?updated_since=&cursor=&limit=",
                                              "GET /v2/satisfaction?cursor=&limit="],
                                      "note": "Le dossier _backend est la base interne du CRM : la plateforme ne le lit "
                                              "jamais directement, elle passe par CrmApiSimulator.get()."})
    return {"versions": vs.height, "customers": vs["customer_id"].n_unique(), "satisfaction_scores": sat.height}


# --------------------------------------------------------------------------- TMS
def _parcels_by_order(ri: RunInfo) -> pl.DataFrame:
    """Nombre de colis de chaque commande, tel que le transporteur l'a compté.

    Si le moteur exporte `parcels` dans truth/shipments, on le prend tel quel. Sinon on refait son calcul :
    somme des poids des lignes, dans leur ordre, par sum() de Python, puis ceil(poids / 30 kg).
    Refaire ce calcul à l'identique compte : 5 lignes pesant 30 kg « ronds » donnent 30,000000000000004 kg,
    donc 2 colis (check-decouverte, CMD-0000485). Une somme vectorisée ou un poids arrondi en donne 1.
    """
    sh = ri.truth("shipments")
    if "parcels" in sh.columns:
        return sh.select("order_id", pl.col("parcels").cast(pl.Int64).alias("nb_parcels")).unique("order_id")
    w = dict(ri.truth("products").select("sku", "weight_kg").iter_rows())
    parts: dict[str, list[float]] = {}
    for oid, sku, q in ri.truth("order_lines").sort(["order_id", "line_no"]).select("order_id", "sku", "qty").iter_rows():
        parts.setdefault(oid, []).append(w[sku] * q)
    # sum() et non une addition en boucle : depuis Python 3.12, sum() de flottants est compensée (Neumaier),
    # exactement comme le calcul du moteur ; une boucle « + » donne 30,0 au lieu de 30,000000000000004
    tot = {oid: sum(v) for oid, v in parts.items()}
    return pl.DataFrame({"order_id": list(tot), "nb_parcels": [max(1, math.ceil(v / PARCEL_MAX_KG)) for v in tot.values()]},
                        schema={"order_id": pl.Utf8, "nb_parcels": pl.Int64})


def build_tms(ri: RunInfo, out: Path, ev: pl.DataFrame, company: dict) -> dict:
    rng = np.random.default_rng(ri.seed + 303)
    car = company["carriers"][0]
    sh = ri.truth("shipments").filter(pl.col("shipped_at") < ri.end)
    o = ri.truth("orders").select("order_id", "delivered_at")
    sh = sh.join(o, on="order_id", how="left")
    ref = pl.col("order_id").str.replace("-", "")
    trk = pl.format("RV{}", pl.col("shipment_id").str.slice(4))
    # une expédition part en ceil(poids / 30 kg) colis (moteur 1.2.0) ; le transporteur facture chaque colis
    # et le poids total : 6,4 ƒ × colis + 0,35 ƒ/kg
    sh = sh.join(_parcels_by_order(ri), on="order_id", how="left")
    nb = pl.col("nb_parcels")
    pick = sh.select(trk.alias("tracking_no"), ref.alias("order_ref"), pl.col("warehouse_id").alias("depot"),
                     pl.lit("PICKUP").alias("event"), pl.col("shipped_at").alias("event_time"), pl.col("weight_kg"),
                     nb.alias("nb_colis"),
                     (car["cost_per_parcel"] * nb + 0.35 * pl.col("weight_kg")).round(2).alias("billed_amount"))
    fail = ev.filter(pl.col("type") == "delivery.failed").select(pl.col("entity_id").alias("order_id"), pl.col("ts"))
    fail = fail.join(sh.select("order_id", "shipment_id", "warehouse_id", "weight_kg"), on="order_id").select(
        trk.alias("tracking_no"), ref.alias("order_ref"), pl.col("warehouse_id").alias("depot"), pl.lit("FAILED").alias("event"),
        pl.col("ts").alias("event_time"), pl.col("weight_kg"), pl.lit(None, dtype=pl.Int64).alias("nb_colis"),
        pl.lit(None, dtype=pl.Float64).alias("billed_amount"))
    dl = sh.filter(pl.col("delivered_at").is_not_null() & (pl.col("delivered_at") < ri.end)).select(
        trk.alias("tracking_no"), ref.alias("order_ref"), pl.col("warehouse_id").alias("depot"), pl.lit("DELIVERED").alias("event"),
        pl.col("delivered_at").alias("event_time"), pl.col("weight_kg"), pl.lit(None, dtype=pl.Int64).alias("nb_colis"),
        pl.lit(None, dtype=pl.Float64).alias("billed_amount"))
    allx = pl.concat([pick, fail, dl]).with_columns(pl.col("event_time").dt.date().alias("d"))
    # scans tardifs : une partie des livraisons est transmise dans le fichier du lendemain
    late = pl.Series(rng.random(allx.height) < 0.015)
    allx = allx.with_columns(pl.when(late & (pl.col("event") == "DELIVERED")).then(pl.col("d") + pl.duration(days=1))
                             .otherwise(pl.col("d")).alias("file_date"))
    n_files = 0
    last_day = ri.day_date(ri.days - 1)
    for (fd,), g in allx.group_by("file_date"):
        fd = min(fd, last_day + timedelta(days=1))
        p = out / f"RAVEL_{fd:%Y%m%d}.csv"
        g = g.sort("event_time").select("tracking_no", "order_ref", "depot", "event",
                                        pl.col("event_time").dt.strftime("%Y-%m-%dT%H:%M"), "weight_kg", "nb_colis", "billed_amount")
        if p.exists():
            g = pl.concat([pl.read_csv(p, schema=g.schema), g])
        out.mkdir(parents=True, exist_ok=True)
        g.write_csv(p)
        n_files += 1
    return {"files": len(list(out.glob("RAVEL_*.csv"))), "scans": allx.height, "late_scans": int(late.sum())}


# --------------------------------------------------------------------------- HDK
def build_hdk(ri: RunInfo, out: Path) -> dict:
    tk = ri.truth("tickets").filter(pl.col("created_at") < ri.end)
    tk = tk.with_columns([pl.when(pl.col(c) < ri.end).then(pl.col(c)).otherwise(None).alias(c) for c in ["answered_at", "resolved_at"]])
    n = 0
    for d in range(ri.days):
        sod = ri.start + timedelta(days=d)
        eod = sod + timedelta(days=1)
        sub = tk.filter(pl.any_horizontal([(pl.col(c) >= sod) & (pl.col(c) < eod) for c in ["created_at", "answered_at", "resolved_at"]]))
        if not sub.height:
            continue
        sub = sub.select(
            pl.col("ticket_id").alias("N° ticket"), pl.col("order_id").alias("Commande"), pl.col("customer_id").alias("Client"),
            pl.col("reason").alias("Motif"), _fr_dt("created_at").alias("Créé le"),
            pl.when(pl.col("answered_at") < eod).then(_fr_dt("answered_at")).otherwise(None).alias("Répondu le"),
            pl.when(pl.col("resolved_at") < eod).then(_fr_dt("resolved_at")).otherwise(None).alias("Résolu le"),
            pl.when(pl.col("resolved_at") < eod).then(pl.col("outcome")).otherwise(None).alias("Issue"),
            pl.when(pl.col("resolved_at") < eod).then(pl.lit("Résolu")).when(pl.col("answered_at") < eod).then(pl.lit("En cours"))
            .otherwise(pl.lit("Nouveau")).alias("Statut"))
        _write_fr_csv(sub, out / f"export_tickets_{ri.day_date(d):%Y%m%d}.csv")
        n += sub.height
    return {"tickets": tk.height, "exported_rows": n}


# --------------------------------------------------------------------------- FIN (Excel)
def build_fin(ri: RunInfo, out: Path) -> dict:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    daily = ri.truth("daily")
    # budget : construit par le contrôle de gestion à partir des 14 premiers jours + ambition de croissance.
    # C'est une hypothèse de saisie fabriquée, documentée comme telle (pas une vérité économique).
    head = daily.head(14)
    ca_j = float(head["revenue"].mean()) * 1.04
    cmd_j = float(head["orders"].mean()) * 1.04
    months = sorted({(ri.day_date(d).year, ri.day_date(d).month) for d in range(ri.days)})
    wb = Workbook()
    ws = wb.active
    ws.title = "Objectifs 2026"
    ws["A1"] = "OSTRAL — Objectifs commerciaux mensuels (saisie contrôle de gestion)"
    ws.append([])
    ws.append(["Mois", "Chiffre d'affaires (kƒ)", "Commandes", "Ponctualité cible", "Marge op. cible", "Jours de stock max"])
    import calendar
    tot_ca = tot_cmd = 0
    for y, m in months:
        nd = calendar.monthrange(y, m)[1]
        ca = round(ca_j * nd / 1000, 0)
        cmd = int(round(cmd_j * nd, -2))
        ws.append([f"{MONTHS_FR[m - 1]} {y}", ca, cmd, 0.92, 0.08, 15])
        tot_ca += ca
        tot_cmd += cmd
    ws.append(["Total", tot_ca, tot_cmd, None, None, None])
    ws["B3"].comment = Comment("Montants en milliers de florins (kƒ).", "contrôle de gestion")
    ws.append([])
    ws.append(["Source : budget 2026 v3, validé en comité de direction (donnée fictive)."])
    out.mkdir(parents=True, exist_ok=True)
    wb.save(out / "objectifs_commerciaux.xlsx")
    return {"months": len(months), "hypothese": "budget = moyenne des 14 premiers jours × 1,04 × jours du mois"}


# --------------------------------------------------------------------------- APP (événements)
def build_app(ri: RunInfo, out: Path, ev: pl.DataFrame) -> dict:
    rng = np.random.default_rng(ri.seed + 404)
    n = ev.height
    dup = rng.random(n) < 0.003
    late_h = np.where(rng.random(n) < 0.005, rng.integers(1, 7, n), 0)
    ev = ev.with_columns(pl.Series("late_h", late_h))
    rec = ev.select(
        "event_id", pl.col("ts").dt.strftime("%Y-%m-%dT%H:%M:00+01:00").alias("occurred_at"), "type", "entity", "entity_id",
        "dept", "app", "cause_id", "data", (pl.col("ts").dt.truncate("1h") + pl.duration(hours=pl.col("late_h"))).alias("hour"))
    dups = rec.filter(pl.Series(dup)).with_columns(pl.col("hour") + pl.duration(hours=pl.Series(rng.integers(0, 2, int(dup.sum())))))
    allr = pl.concat([rec, dups]).filter(pl.col("hour") < ri.end + timedelta(hours=6)).sort(["hour", "event_id"])
    # une ligne JSON par événement, composée par Polars (vectorisé) : `data` est déjà un document JSON
    def js(c):
        return pl.when(pl.col(c).is_null()).then(pl.lit("null")).otherwise(
            pl.concat_str([pl.lit('"'), pl.col(c).cast(pl.Utf8).str.replace_all("\\", "\\\\", literal=True)
                           .str.replace_all('"', '\\"', literal=True), pl.lit('"')]))
    line = pl.concat_str([
        pl.lit('{"event_id": '), pl.col("event_id").cast(pl.Utf8),
        pl.lit(', "occurred_at": '), js("occurred_at"), pl.lit(', "type": '), js("type"),
        pl.lit(', "entity": '), js("entity"), pl.lit(', "entity_id": '), js("entity_id"),
        pl.lit(', "dept": '), js("dept"), pl.lit(', "app": '), js("app"),
        pl.lit(', "cause_id": '), pl.col("cause_id").cast(pl.Utf8).fill_null("null"),
        pl.lit(', "payload": '), pl.col("data").fill_null("{}"), pl.lit("}")])
    allr = allr.with_columns(line.alias("_line"))
    n_files = 0
    for (h,), g in allr.group_by("hour", maintain_order=True):
        p = out / f"{h:%Y-%m-%d}" / f"{h:%H}.jsonl.gz"
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wt", encoding="utf-8", compresslevel=5) as f:
            f.write("\n".join(g["_line"].to_list()) + "\n")
        n_files += 1
    return {"files": n_files, "events": n, "duplicates": int(dup.sum()), "late": int((late_h > 0).sum())}


# --------------------------------------------------------------------------- orchestration
def _generator() -> str:
    """Empreinte du code générateur : des sources fabriquées par une autre version sont refaites."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]


def generate_sources(run_dir: Path | str, force: bool = False) -> dict:
    """Fabrique ``runs/<id>/sources/``. Idempotent : ne refait rien si le manifeste correspond au run."""
    ri = load_run(run_dir)
    out = ri.run_dir / "sources"
    man_p = out / "_manifest.json"
    if man_p.exists() and not force:
        man = json.loads(man_p.read_text(encoding="utf-8"))
        if man.get("events_digest") == ri.manifest.get("events_digest") and man.get("generator") == _generator():
            return man
    if out.exists():
        shutil.rmtree(out)
    company = yaml.safe_load((COMPANIES / ri.manifest.get("company", "ostral") / "company.yaml").read_text(encoding="utf-8"))
    ev = _events(ri)
    stats, durations = {}, {}
    builders = [("oms", lambda: build_oms(ri, out / "oms", ev)), ("wms", lambda: build_wms(ri, out / "wms", company)),
                     ("erp", lambda: build_erp(ri, out / "erp", company, ev)), ("crm", lambda: build_crm(ri, out / "crm", ev)),
                     ("tms", lambda: build_tms(ri, out / "tms", ev, company)), ("hdk", lambda: build_hdk(ri, out / "hdk")),
                     ("fin", lambda: build_fin(ri, out / "fin")), ("app", lambda: build_app(ri, out / "app" / "events", ev))]

    def run(item):
        name, fn = item
        with timer() as t:
            r = fn()
        return name, r, round(t["seconds"], 2)

    # les huit systèmes sont indépendants (graines distinctes, dossiers distincts) : fabrication en parallèle
    with ThreadPoolExecutor(max_workers=min(4, len(builders))) as pool:
        for name, r, sec in pool.map(run, builders):
            stats[name], durations[name] = r, sec
    man = {"format": SOURCES_FORMAT, "run_id": ri.run_id, "events_digest": ri.manifest.get("events_digest"),
           "generator": _generator(), "generated_at": now_iso(), "run_end": ri.end.isoformat(), "systems": SYSTEMS, "stats": stats,
           "durations_s": durations, "bytes": {k: dir_size(out / k) for k in SYSTEMS}, "incidents": []}
    write_json(man_p, man)
    return man


# ---------------------------------------------------------------- disponibilité des fichiers
def file_available_at(system: str, path: Path, ri: RunInfo) -> datetime:
    """Heure à laquelle un fichier de source devient visible pour la plateforme."""
    name = path.name
    if system == "tms":
        d = datetime.strptime(name[6:14], "%Y%m%d")
        return d + timedelta(days=1, hours=5, minutes=30)
    if system == "hdk":
        return datetime.strptime(name[15:23], "%Y%m%d") + timedelta(hours=23, minutes=45)
    if system == "app":
        h = datetime.strptime(f"{path.parent.name} {name[:2]}", "%Y-%m-%d %H")
        return h + timedelta(hours=1, minutes=5)
    if system == "erp":
        digits = "".join(c for c in name if c.isdigit())
        if len(digits) >= 8:
            return datetime.strptime(digits[-8:], "%Y%m%d") + timedelta(hours=23, minutes=30)
        return ri.start                                     # référentiels : disponibles dès le départ
    if system == "fin":
        return ri.start
    return ri.start


def source_id_for_raw(sha_input: str) -> str:
    return sha(sha_input, 12)
