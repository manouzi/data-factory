"""Génération des pages du portail consacrées à la plateforme data (web/portal/plateforme/).

Les pages sont *calculées* à partir de runs réels : chaque chiffre affiché sort d'une exécution
(commande et graine indiquées en pied de page). Régénérer après un nouveau build :

    uv run python -m datafactory.platform.portal ref-30j ref-90j
"""
from __future__ import annotations

import html
import json
import sys
from datetime import date
from pathlib import Path

from ..sim.model import ROOT
from . import benchmark
from .common import load_run, read_json, read_jsonl
from .kpis import catalog
from .lineage import trace_kpi, upstream_columns
from .transform import SqlProject, connect, fetch

OUT = ROOT / "web" / "portal" / "plateforme"
E = html.escape
C_BLUE, C_ORANGE, C_GREY, C_GREEN, C_RED = "#2f5d7c", "#c2703d", "#8a8f98", "#3f7f5b", "#a8413a"
LAYER_FR = {"sources": "Sources", "ingestion": "Ingestion", "raw": "Brut", "seeds": "Correspondances", "staging": "Staging",
            "core": "Cœur dimensionnel", "marts": "Marts", "qualite": "Qualité", "gouvernance": "Gouvernance"}

PAGES = [("index.html", "La plateforme data", "Vue d'ensemble"),
         ("06-architecture.html", "06", "Architecture globale"),
         ("07-bases-de-donnees.html", "07", "Bases de données : transactionnel et analytique"),
         ("08-plateforme-analytique.html", "08", "Construire une plateforme analytique"),
         ("09-traitement-par-lots.html", "09", "Traitement par lots"),
         ("12-qualite.html", "12", "Qualité des données"),
         ("13-gouvernance.html", "13", "Gouvernance et traçabilité"),
         ("14-observabilite.html", "14", "Observabilité des traitements")]


# ------------------------------------------------------------------ utilitaires de rendu
def n(x, d=0):
    if x is None:
        return "—"
    if isinstance(x, (int,)) or (isinstance(x, float) and d == 0):
        return f"{x:,.0f}".replace(",", "\u202f")
    return f"{x:,.{d}f}".replace(",", "\u202f").replace(".", ",")


def pct(x, d=1):
    return "—" if x is None else f"{x * 100:.{d}f}".replace(".", ",") + "\u202f%"


def mb(b):
    return f"{b / 1e6:.1f}".replace(".", ",") + "\u202fMo"


def table(cols, rows, cls="donnees"):
    h = "".join(f"<th>{E(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="table-defil"><table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table></div>'


def code(s, lang="sql"):
    return f'<pre class="code"><code class="lang-{lang}">{E(s.strip())}</code></pre>'


def nav(current):
    items = []
    for f, num, title in PAGES:
        label = title if num == "La plateforme data" else f"{num} · {title}"
        items.append(f'<li{" aria-current=\"page\"" if f == current else ""}><a href="{f}">{E(label)}</a></li>')
    return f'<nav class="doc-sommaire" aria-label="Pages de la plateforme data"><ul>{"".join(items)}</ul></nav>'


def page(fname, collection, title, chapo, meta, body, provenance):
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)} — Data Factory</title>
<link rel="stylesheet" href="../../assets/df.css">
<script defer src="../../assets/portal.js"></script>
<style>
  /* compléments locaux, limités aux schémas et tableaux de données de la plateforme */
  .table-defil {{ overflow-x: auto; }}
  table.donnees {{ border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: .92em; }}
  table.donnees th, table.donnees td {{ padding: .25em .6em; border-bottom: 1px solid rgba(128,128,128,.25); text-align: left; vertical-align: top; }}
  pre.code {{ overflow-x: auto; font-size: .85em; }}
  figure.schema svg {{ max-width: 100%; height: auto; }}
  .ok {{ color: {C_GREEN}; }} .ko {{ color: {C_RED}; }} .av {{ color: {C_ORANGE}; }}
</style>
</head>
<body class="df-doc">
<header class="doc-header">
  <p class="doc-collection">{E(collection)}</p>
  <h1>{E(title)}</h1>
  <p class="doc-chapo">{chapo}</p>
  <ul class="doc-meta">{"".join(f"<li>{m}</li>" for m in meta)}</ul>
</header>
{nav(fname)}
<nav class="doc-niveaux" aria-label="Niveau de lecture">
  <button data-niveau="directeur">Directeur</button><button data-niveau="apprenant">Apprenant</button><button data-niveau="architecte">Architecte</button>
</nav>
<main class="doc-body">
{body}
</main>
<footer class="doc-footer">
  <p class="provenance">{provenance}</p>
  <a href="index.html">Plateforme data</a> · <a href="../index.html">Portail</a>
</footer>
</body>
</html>
"""


def niveau(n_, title, content):
    return f'<section class="niveau" data-niveau="{n_}"><h2>{E(title)}</h2>{content}</section>'


def encadre(kind, title, content):
    return f'<aside class="encadre encadre-{kind}"><h3>{E(title)}</h3>{content}</aside>'


def figure(svg, caption, label):
    return f'<figure class="schema">{svg.replace("<svg ", f"<svg role=\"img\" aria-label=\"{E(label)}\" ", 1)}<figcaption>{caption}</figcaption></figure>'


# ------------------------------------------------------------------ schémas SVG
def svg_architecture(f30):
    L = f30["layers"]
    cols = [("Sources", "8 systèmes", f"{mb(f30['disk']['sources'])}", ["OMS · SQLite", "WMS · SQLite", "ERP · CSV ;", "CRM · API JSON",
                                                                     "TMS · fichiers", "HDK · CSV", "FIN · Excel", "APP · JSONL"]),
            ("Ingestion", f"{f30['days']} lots nocturnes", f"{n(L['ingestion']['seconds'], 1)} s", ["filigranes, CDC", "doublons", "tardifs", "schéma", "reprise"]),
            ("Brut (raw)", "Parquet par lot", mb(f30["disk"]["raw"]), ["immuable", "horodaté", "18 tables"]),
            ("Staging", f"{f30['n_models']['staging']} modèles", f"{n(L['staging']['seconds'], 1)} s", ["types", "unités", "codes", "dédoublonnage"]),
            ("Cœur", f"{f30['n_models']['core']} modèles", f"{n(L['core']['seconds'], 1)} s", ["dimensions", "SCD2", "faits"]),
            ("Marts", f"{f30['n_models']['marts']} modèles", f"{n(L['marts']['seconds'], 1)} s", ["15 KPI", "départements", "objectifs"]),
            ("Consommation", "API, portail", "", ["direction", "départements", "console SQL"])]
    w, x0, bw, gap = 1000, 10, 128, 14
    parts = [f'<svg viewBox="0 0 {w} 330" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="12">',
             f'<defs><marker id="fl" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{C_GREY}"/></marker></defs>']
    for i, (t, sub, m, items) in enumerate(cols):
        x = x0 + i * (bw + gap)
        col = C_ORANGE if i in (1,) else C_BLUE
        parts.append(f'<rect x="{x}" y="30" width="{bw}" height="250" rx="8" fill="none" stroke="{col}" stroke-width="1.5"/>')
        parts.append(f'<text x="{x + bw / 2}" y="52" text-anchor="middle" font-weight="700" fill="{col}">{E(t)}</text>')
        parts.append(f'<text x="{x + bw / 2}" y="70" text-anchor="middle" fill="currentColor">{E(sub)}</text>')
        parts.append(f'<text x="{x + bw / 2}" y="86" text-anchor="middle" fill="{C_GREY}">{E(m)}</text>')
        for j, it in enumerate(items):
            parts.append(f'<text x="{x + 10}" y="{112 + j * 20}" fill="currentColor">{E(it)}</text>')
        if i < len(cols) - 1:
            parts.append(f'<line x1="{x + bw}" y1="155" x2="{x + bw + gap}" y2="155" stroke="{C_GREY}" stroke-width="1.5" marker-end="url(#fl)"/>')
    parts.append(f'<rect x="{x0 + 3 * (bw + gap)}" y="292" width="{3 * bw + 2 * gap}" height="30" rx="6" fill="none" stroke="{C_GREEN}" stroke-dasharray="4 3"/>')
    parts.append(f'<text x="{x0 + 3 * (bw + gap) + (3 * bw + 2 * gap) / 2}" y="312" text-anchor="middle" fill="{C_GREEN}">qualité · réconciliation avec la vérité · catalogue · lignage · OpenLineage</text>')
    parts.append(f'<text x="{x0}" y="18" fill="{C_GREY}">DuckDB (un fichier) + Parquet + Polars + SQL versionné, orchestré par un DAG explicite</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_rows_vs_cols():
    cells = [["CMD-1", "CLI-7", "WEB", "210,45"], ["CMD-2", "CLI-3", "MKP", "54,10"], ["CMD-3", "CLI-9", "APP", "98,09"]]
    p = ['<svg viewBox="0 0 900 250" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="12">']
    p.append(f'<text x="20" y="22" font-weight="700" fill="{C_BLUE}">Stockage par lignes (SQLite, OMS)</text>')
    for i, r in enumerate(cells):
        for j, v in enumerate(r):
            x = 20 + (i * 4 + j) * 34
            p.append(f'<rect x="{x}" y="40" width="32" height="28" fill="{C_BLUE}" fill-opacity="{0.25 + 0.2 * i}"/>')
            p.append(f'<text x="{x + 16}" y="58" text-anchor="middle" font-size="9" fill="currentColor">{v}</text>')
    p.append(f'<text x="20" y="92" fill="currentColor">Une commande = un bloc contigu : lire CMD-2 coûte une lecture. Sommer les montants oblige à tout lire.</text>')
    p.append(f'<text x="20" y="132" font-weight="700" fill="{C_ORANGE}">Stockage par colonnes (DuckDB, entrepôt)</text>')
    for j in range(4):
        for i, r in enumerate(cells):
            x = 20 + (j * 3 + i) * 34
            p.append(f'<rect x="{x}" y="150" width="32" height="28" fill="{C_ORANGE}" fill-opacity="{0.25 + 0.2 * j}"/>')
            p.append(f'<text x="{x + 16}" y="168" text-anchor="middle" font-size="9" fill="currentColor">{r[j]}</text>')
    p.append(f'<text x="20" y="202" fill="currentColor">Une colonne = un bloc contigu, compressé : sommer les montants ne lit que la dernière colonne,</text>')
    p.append(f'<text x="20" y="220" fill="currentColor">par paquets de milliers de valeurs (exécution vectorisée). Relire une commande entière coûte plus cher.</text>')
    p.append("</svg>")
    return "".join(p)


def svg_star():
    p = ['<svg viewBox="0 0 900 320" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="12">']
    cx, cy = 450, 160
    dims = [("dim_date", 150, 60), ("dim_product (SCD2)", 750, 60), ("dim_customer (SCD2)", 150, 260), ("dim_warehouse", 750, 260),
            ("dim_channel", 450, 290), ("dim_supplier", 900 - 60, 160)]
    for name, x, y in dims:
        p.append(f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="{C_GREY}"/>')
    for name, x, y in dims:
        p.append(f'<rect x="{x - 80}" y="{y - 16}" width="160" height="32" rx="6" fill="var(--df-fond, #fff)" stroke="{C_BLUE}"/>')
        p.append(f'<text x="{x}" y="{y + 4}" text-anchor="middle" fill="{C_BLUE}">{E(name)}</text>')
    p.append(f'<rect x="{cx - 110}" y="{cy - 40}" width="220" height="80" rx="8" fill="var(--df-fond, #fff)" stroke="{C_ORANGE}" stroke-width="2"/>')
    p.append(f'<text x="{cx}" y="{cy - 14}" text-anchor="middle" font-weight="700" fill="{C_ORANGE}">fact_order_line</text>')
    p.append(f'<text x="{cx}" y="{cy + 6}" text-anchor="middle" fill="currentColor">qty · unit_price · amount</text>')
    p.append(f'<text x="{cx}" y="{cy + 24}" text-anchor="middle" fill="currentColor">cost_amount · commission_amount</text>')
    p.append("</svg>")
    return "".join(p)


def svg_batches(days_sample):
    p = ['<svg viewBox="0 0 900 200" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="11">']
    p.append(f'<line x1="40" y1="100" x2="880" y2="100" stroke="{C_GREY}"/>')
    for i in range(4):
        x = 60 + i * 200
        p.append(f'<rect x="{x}" y="70" width="150" height="30" fill="{C_BLUE}" fill-opacity=".15"/>')
        p.append(f'<text x="{x + 75}" y="90" text-anchor="middle" fill="currentColor">jour {i} : activité</text>')
        bx = x + 165
        p.append(f'<line x1="{bx}" y1="55" x2="{bx}" y2="130" stroke="{C_ORANGE}" stroke-width="2"/>')
        p.append(f'<text x="{bx}" y="48" text-anchor="middle" fill="{C_ORANGE}">lot {i} · 06:30</text>')
        p.append(f'<text x="{bx}" y="146" text-anchor="middle" fill="{C_GREY}">filigrane → LSN max</text>')
    p.append(f'<text x="40" y="180" fill="currentColor">Chaque lot n\'extrait que ce qui était publié avant 06:30 : le fichier transporteur (05:30) entre, un événement publié en retard attend le lot suivant.</text>')
    p.append("</svg>")
    return "".join(p)


def svg_bars(items, unit="s", color=C_BLUE, width=900):
    mx = max(v for _, v in items) or 1
    h = 22 * len(items) + 20
    p = [f'<svg viewBox="0 0 {width} {h}" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="11">']
    for i, (lab, v) in enumerate(items):
        y = 10 + i * 22
        wbar = (width - 330) * v / mx
        p.append(f'<text x="220" y="{y + 12}" text-anchor="end" fill="currentColor">{E(lab)}</text>')
        p.append(f'<rect x="228" y="{y}" width="{wbar:.1f}" height="15" fill="{color}" fill-opacity=".8"/>')
        p.append(f'<text x="{232 + wbar:.1f}" y="{y + 12}" fill="currentColor">{n(v, 2)} {unit}</text>')
    p.append("</svg>")
    return "".join(p)


def svg_trace(steps):
    p = ['<svg viewBox="0 0 900 120" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="11">']
    w = 900 / len(steps)
    for i, (t, s) in enumerate(steps):
        x = i * w + 6
        p.append(f'<rect x="{x}" y="20" width="{w - 18}" height="70" rx="6" fill="none" stroke="{C_BLUE if i < len(steps) - 1 else C_ORANGE}"/>')
        p.append(f'<text x="{x + (w - 18) / 2}" y="46" text-anchor="middle" font-weight="700" fill="currentColor">{E(t)}</text>')
        p.append(f'<text x="{x + (w - 18) / 2}" y="68" text-anchor="middle" fill="{C_GREY}">{E(s)}</text>')
        if i < len(steps) - 1:
            p.append(f'<text x="{x + w - 12}" y="60" text-anchor="middle" fill="{C_GREY}">←</text>')
    p.append("</svg>")
    return "".join(p)


# ------------------------------------------------------------------ collecte des faits
def gather(run30: str, run90: str | None) -> dict:
    f = {}
    for key, rid in (("r30", run30), ("r90", run90)):
        if not rid:
            continue
        ri = load_run(rid)
        wh = ri.run_dir / "warehouse"
        b = read_json(wh / "_ops" / "last_build.json")
        tasks = [t for t in read_jsonl(wh / "_ops" / "task_runs.jsonl") if t["build_id"] == b["build_id"]]
        f[key] = {"run_id": rid, "seed": ri.seed, "days": ri.days, "build": b, "layers": b["layers"], "disk": b["disk_bytes"],
                  "tasks": tasks, "profile": ri.manifest["params"]["profile"], "events": ri.manifest["counts"]["events"],
                  "orders": ri.manifest["counts"]["orders"], "sources": read_json(ri.run_dir / "sources" / "_manifest.json")}
    P = SqlProject()
    f["n_models"] = {l: sum(1 for m in P.models.values() if m.layer == l) for l in ("staging", "core", "marts")}
    f["r30"]["n_models"] = f["n_models"]
    ri = load_run(run30)
    wh = ri.run_dir / "warehouse"
    con = connect(wh / "warehouse.duckdb", read_only=True)
    try:
        f["bench"] = benchmark.run(run30)
        f["bench90"] = benchmark.run(run90) if run90 else None
        sku = fetch(con, "select sku, count(*) as v from core.dim_product group by 1 order by 2 desc, 1 limit 1")[0]["sku"]
        f["scd"] = fetch(con, f"select * exclude (attr_hash) from core.dim_product where sku = '{sku}' order by version_no")
        f["scd_stats"] = fetch(con, """select count(*) as versions, count(distinct sku) as skus,
                                       count(distinct sku) filter (where version_no > 1) as changed from core.dim_product""")[0]
        f["cust_stats"] = fetch(con, """select count(*) as versions, count(distinct customer_id) as customers,
                                        count(*) filter (where version_no > 1) as changes from core.dim_customer""")[0]
        oid = fetch(con, """select o.order_id from core.fact_order o join core.fact_ticket t using (order_id)
                            where o.backordered_at is not null and o.delivered_at is not null order by o.order_id limit 1""")
        oid = oid[0]["order_id"] if oid else fetch(con, "select order_id from core.fact_order where delivered_at is not null limit 1")[0]["order_id"]
        f["order_id"] = oid
        f["order_cdc"] = fetch(con, f"select lsn, commit_ts, op, status, warehouse_id, _batch_id, _ingested_at from raw.oms__cdc_orders where order_id = '{oid}' order by lsn")
        f["order_fact"] = fetch(con, f"select * from core.fact_order where order_id = '{oid}'")[0]
        f["order_events"] = fetch(con, f"select event_id, occurred_at, event_type, app, dept, cause_id from staging.stg_app__events where entity_id = '{oid}' order by event_id")
        f["order_ticket"] = fetch(con, f"select * from core.fact_ticket where order_id = '{oid}'")
        day = fetch(con, "select date_day from core.dim_date where day_index = 12")[0]["date_day"].isoformat()
        f["trace_day"] = day
        lin = read_json(wh / "_ops" / "lineage.json")
        f["trace"] = trace_kpi(con, P, next(k for k in catalog() if k["id"] == "revenue"), day, col_edges=lin["columns"])
        f["trace_otd"] = trace_kpi(con, P, next(k for k in catalog() if k["id"] == "otd_rate"), day)
        f["col_path"] = upstream_columns(lin["columns"], "marts.kpi_revenue.value")
        f["lineage"] = {"nodes": len(lin["nodes"]), "edges": len(lin["edges"]), "columns": len(lin["columns"])}
        f["quality"] = fetch(con, "select check_id, kind, target, severity, status, failing_rows, detail, owner from ops.quality_results order by kind, check_id")
        f["recon"] = fetch(con, """select kpi_id, count(*) filter (where verdict = 'conforme') as ok,
                                   count(*) filter (where verdict = 'écart documenté') as doc,
                                   count(*) filter (where verdict = 'divergent') as div,
                                   max(abs(diff)) filter (where verdict = 'conforme') as maxdiff from ops.reconciliation group by 1""")
        f["kpi_values"] = fetch(con, """select kpi_id, avg(value) as mean, min(value) as mn, max(value) as mx
                                        from marts.mart_kpi_daily group by 1""")
        f["dept"] = fetch(con, f"select dept, kpi_name, value, target, status from marts.mart_department_daily where date_day = DATE '{day}' order by dept, kpi_name")
        f["targets"] = fetch(con, "select * from marts.mart_targets_monthly")
        f["catalog_rows"] = fetch(con, """select table_schema as s, count(*) as t from information_schema.tables
                                          where table_schema in ('raw','seeds','staging','core','marts','ops') group by 1""")
        f["stg_example"] = fetch(con, f"select * from raw.tms__tracking_events where order_ref = replace('{oid}', '-', '') order by event_time")
    finally:
        con.close()
    f["ingest_log"] = read_jsonl(wh / "_state" / "ingest_log.jsonl")
    f["incidents"] = {}
    for d in sorted((ri.run_dir / "incidents").glob("*")) if (ri.run_dir / "incidents").exists() else []:
        r = read_json(d / "incident.json")
        if r:
            f["incidents"][d.name] = r
    f["enquete"] = read_json(ri.run_dir / "incidents" / "enquete-exemple" / "enquete.json")
    ol = read_jsonl(wh / "_ops" / "openlineage" / f"{f['r30']['build']['build_id']}.jsonl")
    f["ol_example"] = next((e for e in ol if e["job"]["name"] == "core.fact_order" and e["eventType"] == "COMPLETE"), ol[0] if ol else None)
    f["ol_count"] = len(ol)
    f["builds_history"] = read_jsonl(wh / "_ops" / "builds.jsonl")[-10:]
    return f


# ------------------------------------------------------------------ pages
def prov(f):
    a = f["r30"]
    s = (f"Chiffres issus d'exécutions réelles : <code>uv run datafactory run --days {a['days']} --id {a['run_id']}</code> "
         f"(profil {a['profile']}, graine {a['seed']}) puis <code>uv run python -m datafactory.platform build {a['run_id']}</code>")
    if "r90" in f:
        s += f" ; et de même pour <code>{f['r90']['run_id']}</code> ({f['r90']['days']} jours, graine {f['r90']['seed']})"
    s += (f". Pages générées le {date.today().isoformat()} par <code>uv run python -m datafactory.platform.portal</code>. "
          "Simulation fictive : ces chiffres illustrent des mécanismes, pas une vérité économique.")
    return s


def p_index(f):
    a, b = f["r30"], f.get("r90")
    rec_ok = sum(1 for r in f["recon"] if r["div"] == 0)
    q = a["build"]["quality"]
    body = niveau("directeur", "Ce que la plateforme garantit", f"""
<p>Chaque chiffre présenté à la direction est <strong>recalculé à partir des applications de l'entreprise</strong>, avec leurs
défauts, puis <strong>comparé à la vérité du simulateur</strong>. Sur le run {E(a['run_id'])}, {rec_ok} indicateurs sur
{len(f['recon'])} concordent jour par jour ; les seuls écarts sont écrits et expliqués dans le catalogue.</p>
{table(["Mesure", a['run_id'], b['run_id'] if b else ""], [
    ["Jours simulés", n(a['days']), n(b['days']) if b else ""],
    ["Événements du moteur", n(a['events']), n(b['events']) if b else ""],
    ["Commandes", n(a['orders']), n(b['orders']) if b else ""],
    ["Durée de construction complète", f"{n(a['build']['seconds'], 1)} s", f"{n(b['build']['seconds'], 1)} s" if b else ""],
    ["Contrôles qualité réussis", f"{q['réussi']} / {q['total']}", f"{b['build']['quality']['réussi']} / {b['build']['quality']['total']}" if b else ""],
    ["Disque : sources / brut / DuckDB", f"{mb(a['disk']['sources'])} / {mb(a['disk']['raw'])} / {mb(a['disk']['duckdb'])}",
     f"{mb(b['disk']['sources'])} / {mb(b['disk']['raw'])} / {mb(b['disk']['duckdb'])}" if b else ""]])}
<p>Par où commencer : <a href="13-gouvernance.html">suivre un chiffre jusqu'aux événements</a> (5 min),
<a href="06-architecture.html">l'architecture</a> (15 min), <a href="12-qualite.html">les incidents data</a> (1 h).</p>""")
    body += niveau("apprenant", "Le parcours d'une donnée", f"""
<p>Une commande naît dans l'OMS. La nuit suivante, à 06:30, un lot lit le journal des transactions de l'OMS et copie les
changements dans la couche <em>brute</em>. Le <em>staging</em> les type et les nettoie (les montants sont en centimes dans
l'OMS). Le <em>cœur</em> assemble commandes, lignes, produits, clients en un modèle dimensionnel. Les <em>marts</em>
calculent les KPI. Chaque étape est un fichier SQL lisible dans <code>sql/</code>.</p>
{encadre("experience", "Expérience", "<p>Lancer <code>uv run python -m datafactory.platform trace ref-30j revenue " + f["trace_day"] + "</code> : la commande affiche la définition, la requête, les lignes de faits, les enregistrements sources (fichier, ligne, lot) et les identifiants d'événements du moteur.</p>")}""")
    body += niveau("architecte", "Décisions", """
<ul><li><strong>DuckDB + Parquet + Polars</strong> : un seul processus, aucun serveur, des volumes de quelques millions de lignes
traités en secondes ; Parquet garde les données lisibles par n'importe quel outil.</li>
<li><strong>SQL versionné au format dbt</strong> (<code>ref</code>, <code>source</code>) exécuté par un <strong>orchestrateur maison</strong> :
le DAG, la reprise et le journal sont visibles en 200 lignes de Python, sans cadre à apprendre d'abord.</li>
<li><strong>Réconciliation avec la vérité</strong> : possible uniquement parce que l'entreprise est simulée ; c'est ce qui permet
d'apprendre sans se tromper sur ce qui est juste.</li></ul>""")
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Un hôpital consolide dossiers patients, laboratoire, pharmacie et facturation : mêmes couches, mêmes défauts (codifications différentes, exports tardifs), même question — « d\'où vient ce taux d\'occupation ? ».</p></section>'
    return page("index.html", "Plateforme data", "La plateforme data d'Ostral",
                "Des huit applications de l'entreprise jusqu'aux indicateurs de la direction, chaque chiffre est traçable et vérifié.",
                ["Lecture : 5 min", "Composants : 8 sources, DuckDB, 53 modèles SQL", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_architecture(f):
    a, b = f["r30"], f.get("r90")
    layers = ["sources", "ingestion", "raw", "staging", "core", "marts", "qualite", "gouvernance"]
    rows = [[LAYER_FR.get(l, l), n(a["layers"].get(l, {}).get("tasks")), f"{n(a['layers'].get(l, {}).get('seconds'), 2)} s",
             n(a["layers"].get(l, {}).get("rows_out")),
             f"{n(b['layers'].get(l, {}).get('seconds'), 2)} s" if b else "", n(b["layers"].get(l, {}).get("rows_out")) if b else ""]
            for l in layers]
    body = figure(svg_architecture(a), f"Architecture de la plateforme, mesurée sur {E(a['run_id'])}.", "Chaîne sources, ingestion, couches brut, staging, cœur, marts")
    body += niveau("directeur", "En une phrase", f"""<p>Huit applications alimentent chaque nuit un entrepôt analytique unique ; la direction lit
des indicateurs dont chaque valeur se justifie jusqu'à la transaction d'origine. Construire toute la plateforme pour
{a['days']} jours d'activité prend {n(a['build']['seconds'], 0)} secondes sur la station{f", {n(b['build']['seconds'], 0)} secondes pour {b['days']} jours" if b else ""}.</p>""")
    body += niveau("apprenant", "Les couches et ce qu'elles coûtent", table(
        ["Couche", "Tâches", f"Durée {a['run_id']}", "Lignes produites", f"Durée {b['run_id']}" if b else "", "Lignes" if b else ""], rows) + f"""
<p>L'ingestion domine la durée : elle rejoue {a['days']} nuits pour huit sources, et lit des formats lents (SQLite ligne à ligne,
JSON). Les durées des tâches d'ingestion s'additionnent ici alors qu'elles s'exécutent en parallèle. Les transformations SQL, elles, traitent plus d'un million de lignes en quelques secondes : c'est le gain du moteur
colonnaire.</p>
{encadre("intuition", "Intuition", "<p>Une couche = une promesse. Le brut promet « rien n'a été perdu ni modifié » ; le staging « tout est au bon type et dans la bonne unité » ; le cœur « une ligne = un fait métier » ; le mart « un chiffre = une définition du catalogue ».</p>")}""")
    body += niveau("architecte", "Pourquoi ces technologies, et quand en changer", f"""
{table(["Besoin", "Choix actuel", "Alternative", "Quand basculer"], [
    ["Moteur analytique", "DuckDB (embarqué, colonnaire)", "PostgreSQL, Spark, ClickHouse", "Plusieurs utilisateurs concurrents en écriture ; données > mémoire d'une machine (≫ 100 Go)"],
    ["Format de stockage", "Parquet (un fichier par lot)", "Iceberg / Delta", "Mises à jour et suppressions de lignes dans le brut, voyage dans le temps, plusieurs moteurs en écriture"],
    ["Transformations", "SQL au format dbt, moteur maison", "dbt-duckdb", "Modèles incrémentaux, macros, documentation générée, ~50 modèles ou plusieurs contributeurs"],
    ["Orchestration", "DAG Python explicite ; ingestions en parallèle (4 processus), SQL en série", "Dagster, Airflow", "Planification réelle, relance par partition, exécution distribuée, actifs multi-projets"],
    ["Transport des événements", "fichiers JSONL horaires", "Kafka / Redpanda", "Latence < minute, plusieurs consommateurs, rejouabilité par décalage"],
    ["Dataframes", "Polars (sources, ingestion)", "pandas", "—"]])}
{encadre("compromis", "Compromis accepté", "<p>Les huit ingestions tournent en parallèle, chacune dans son processus (4 à la fois) : elles ne partagent que des fichiers distincts. Les modèles SQL s'exécutent un par un sur la même base DuckDB, qui parallélise elle-même chaque requête. Passer à Dagster apporterait la planification et la relance par partition, pas la vitesse.</p>")}
{encadre("limite", "Limite du modèle", "<p>Les transformations sont reconstruites entièrement à chaque exécution (« full refresh »). À 90 jours c'est encore rapide ; au-delà, il faudra des modèles incrémentaux, avec le risque classique de dérive entre incrémental et complet.</p>")}""")
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Une collectivité qui rapproche état civil, urbanisme et finances fait le même choix : un entrepôt embarqué suffit longtemps ; le passage au distribué se justifie par la concurrence d\'accès, rarement par le volume.</p></section>'
    return page("06-architecture.html", "Collection 06 — Architecture globale", "Architecture de la plateforme data",
                "Comment huit applications hétérogènes deviennent un entrepôt unique, et pourquoi cette architecture est volontairement simple.",
                ["Lecture : 15 min", "Composants : sources, ingestion, DuckDB, orchestrateur", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_databases(f):
    bm, b90 = f["bench"], f.get("bench90")
    o = f["order_fact"]
    body = niveau("directeur", "Deux bases, deux métiers", f"""<p>L'OMS enregistre les commandes une par une, à chaque clic : il doit être
rapide pour <em>une</em> commande. L'entrepôt répond à des questions sur <em>toutes</em> les commandes : il doit être rapide pour
agréger. Mesuré sur les vraies tables : agréger le chiffre d'affaires par jour et par famille prend
<strong>{n(bm['aggregate_ms']['sqlite'], 1)} ms</strong> dans l'OMS (SQLite) et <strong>{n(bm['aggregate_ms']['duckdb'], 1)} ms</strong> dans l'entrepôt (DuckDB)
sur {n(bm['order_lines'])} lignes{f" ; {n(b90['aggregate_ms']['sqlite'], 1)} ms contre {n(b90['aggregate_ms']['duckdb'], 1)} ms sur {n(b90['order_lines'])} lignes (90 jours)" if b90 else ""}.</p>""")
    body += figure(svg_rows_vs_cols(), "Même donnée, deux dispositions physiques.", "Stockage par lignes contre stockage par colonnes")
    rows = [["Lire une commande par sa clé", f"{n(bm['key_lookup_ms']['sqlite'], 2)} ms", f"{n(bm['key_lookup_ms']['duckdb'], 2)} ms"],
            ["CA par jour × famille (tout l'historique)", f"{n(bm['aggregate_ms']['sqlite'], 1)} ms", f"{n(bm['aggregate_ms']['duckdb'], 1)} ms"]]
    if b90:
        rows.append(["Idem sur 90 jours", f"{n(b90['aggregate_ms']['sqlite'], 1)} ms", f"{n(b90['aggregate_ms']['duckdb'], 1)} ms"])
    body += niveau("apprenant", "La mesure", table(["Question", "SQLite (OMS)", "DuckDB (entrepôt)"], rows) + f"""
<p>Les deux bases donnent le même total ({n(bm['total_revenue'], 2)} ƒ ; concordance vérifiée : {"oui" if bm['same_total'] else "non"}).
Médianes de plusieurs exécutions sur la station ; l'ordre de grandeur compte plus que la valeur exacte, qui dépend de la charge.</p>
<h3>Une commande dans chacune des deux bases</h3>
<p>Dans l'OMS, la commande {E(f['order_id'])} n'est qu'une ligne dont le statut est écrasé ; son histoire n'existe que dans le
journal des transactions, que la plateforme réplique (CDC) :</p>
{table(["LSN", "Validée le", "Opération", "Statut", "Entrepôt", "Lot d'ingestion", "Ingérée le"],
       [[r['lsn'], E(str(r['commit_ts'])), r['op'], r['status'], r['warehouse_id'] or "", r['_batch_id'], E(str(r['_ingested_at']))] for r in f['order_cdc']])}
<p>Dans l'entrepôt, la même commande devient une ligne de <code>core.fact_order</code> où chaque étape est une colonne :
créée {E(str(o['created_at']))}, en attente de stock {E(str(o['backordered_at']))}, affectée {E(str(o['allocated_at']))},
livrée {E(str(o['delivered_at']))} pour une date promise au {E(str(o['promised_date']))} — à l'heure : {E(str(o['is_on_time']))}.</p>
{encadre("experience", "Expérience", "<p>Ouvrir <code>runs/ref-30j/sources/oms/oms.sqlite</code> avec <code>sqlite3</code> et comparer <code>select * from orders where order_id = '" + E(f['order_id']) + "'</code> au journal <code>cdc_orders</code> : la table courante a oublié l'attente de stock.</p>")}""")
    body += niveau("architecte", "Ce qui fait la différence", """<ul>
<li><strong>Disposition</strong> : SQLite range les lignes dans un B-tree (accès par clé en O(log n)) ; DuckDB range les colonnes
par groupes compressés et lit par vecteurs.</li>
<li><strong>Concurrence</strong> : l'OMS doit accepter des milliers de petites écritures ; DuckDB accepte un seul écrivain à la fois
— la plateforme construit, l'API lit en lecture seule.</li>
<li><strong>Cohérence</strong> : l'OMS garantit des transactions ACID ligne par ligne ; l'entrepôt garantit une reconstruction
déterministe, lot par lot.</li></ul>""" + encadre("limite", "Limite de la mesure", "<p>Petites tables : au-delà de quelques millions de lignes l'écart se creuse encore ; la recherche par clé dans DuckDB n'utilise pas d'index ici (balayage des groupes de lignes), ce qui explique qu'elle soit plus lente que SQLite.</p>"))
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Une banque sépare de la même façon le système de tenue de comptes (transactionnel, chaque virement) et l\'infocentre risques (analytique, tous les encours). Le pont entre les deux est, là aussi, un journal de changements.</p></section>'
    return page("07-bases-de-donnees.html", "Collection 07 — Bases de données", "Transactionnel contre analytique",
                "Pourquoi la même information est stockée deux fois, différemment — démontré sur les vraies tables d'Ostral.",
                ["Lecture : 15 min", "Composants : OMS (SQLite), entrepôt (DuckDB)", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_analytique(f):
    scd = f["scd"]
    ss, cs = f["scd_stats"], f["cust_stats"]
    body = niveau("directeur", "Un modèle pensé pour les questions", f"""<p>Au centre, les <strong>faits</strong> (ce qui s'est passé : une ligne
vendue, un colis, un ticket) ; autour, les <strong>dimensions</strong> (qui, quoi, où, quand). Toute question de la direction —
« CA par famille et par entrepôt ce mois-ci » — devient une jointure simple entre un fait et quelques dimensions.</p>""")
    body += figure(svg_star(), "Schéma en étoile autour de <code>core.fact_order_line</code>.", "Schéma en étoile")
    body += niveau("apprenant", "Historiser : la dimension à évolution lente (SCD2)", f"""
<p>L'ERP publie chaque soir son référentiel articles complet ; il ne garde pas l'historique. La plateforme compare chaque
instantané au précédent : un attribut change, une <em>nouvelle version</em> s'ouvre, l'ancienne se ferme. Sur ce run,
{n(ss['skus'])} articles donnent {n(ss['versions'])} versions ; {n(ss['changed'])} articles ont changé au moins une fois
(révision hebdomadaire de la classe ABC, corrections de libellé). Côté clients : {n(cs['customers'])} fiches,
{n(cs['versions'])} versions, {n(cs['changes'])} changements historisés (palier de valeur, passage au statut perdu).</p>
<h3>Un vrai article : {E(scd[0]['sku'])} — {E(scd[0]['product_name'])}</h3>
{table(["Clé de substitution", "Version", "Libellé", "Classe ABC", "Coût standard", "Valide du", "au", "Courante"],
       [[E(r['product_sk']), r['version_no'], E(r['product_name']), r['abc_class'], n(r['unit_cost'], 2), E(str(r['valid_from'])),
         E(str(r['valid_to'])), "oui" if r['is_current'] else ""] for r in scd])}
<p>Une ligne de commande se joint à la version valable <em>à sa date</em> (<code>o.shipped_date between valid_from and valid_to</code>) :
le coût des ventes d'une expédition de mars reste celui de mars, même si l'article change en avril.</p>
{code(open(ROOT / 'sql' / 'core' / 'dim_product.sql', encoding='utf-8').read())}""")
    body += niveau("architecte", "Choix de modélisation", """<ul>
<li><strong>Chiffre d'affaires reconnu à l'expédition</strong> (règle de gestion d'Ostral) : <code>fact_order_line</code> porte les deux dates,
commande et expédition, et deux clés produit (version à la commande, version à l'expédition).</li>
<li><strong>Photo de stock recalculée</strong> : <code>fact_stock_daily</code> cumule les mouvements du WMS et soustrait les réservations de
l'OMS ; aucune source ne fournit le stock disponible à une date passée.</li>
<li><strong>Grain explicite</strong> dans <code>sql/models.yml</code> pour chaque table : c'est la première question d'une revue de modèle.</li></ul>""" +
        encadre("compromis", "Compromis accepté", "<p>La SCD2 est reconstruite entièrement à chaque exécution à partir de tous les instantanés. C'est simple et sûr ; c'est aussi ce qui cessera d'être possible quand les instantanés ne seront plus conservés.</p>"))
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Un assureur historise ses contrats exactement ainsi : le sinistre d\'octobre doit être évalué avec les garanties valables en octobre, pas celles d\'aujourd\'hui.</p></section>'
    return page("08-plateforme-analytique.html", "Collection 08 — Construire une plateforme analytique", "Couches, modèle dimensionnel, historisation",
                "Des tables sources aux faits et dimensions, et comment l'histoire d'un article est conservée.",
                ["Lecture : 20 min", "Composants : staging, core, SCD2", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_batch(f):
    a = f["r30"]
    log = f["ingest_log"]
    agg = {}
    for r in log:
        s = agg.setdefault(r["system"], {"rows": 0, "dup": 0, "late": 0, "batches": set(), "files": 0})
        s["rows"] += r.get("rows", 0)
        s["dup"] += r.get("duplicates", 0)
        s["late"] += r.get("late", 0)
        s["files"] += r.get("files", 0) or 0
        s["batches"].add(r["batch"])
    ex = next((r for r in log if r["system"] == "crm" and r["batch"] == 5 and r["dataset"] == "crm/customers"), None)
    first = next((r for r in log if r["system"] == "crm" and r["batch"] == 0 and r["dataset"] == "crm/customers"), None)
    inc = f["incidents"].get("changement_schema-j12")
    sch = ""
    if inc:
        ev = inc["build"]["ingestion"]["erp"]
        sch = f"<p>Mesuré (incident <code>changement_schema</code>, jour 12) : {n(ev['quarantined'])} lignes mises en quarantaine, source ERP « {E(ev['status'])} ».</p>"
    body = niveau("directeur", "Chaque nuit, à 06:30", f"""<p>La plateforme ne lit pas les applications en continu : elle passe chaque nuit et prend
ce qui est disponible. Conséquence directe pour la direction : le chiffre du matin porte sur la veille, et peut être complété
plus tard si une source a publié en retard.</p>""")
    body += figure(svg_batches(4), "Lots nocturnes et filigranes.", "Chronologie des lots nocturnes")
    body += niveau("apprenant", "Ce que font les lots", table(["Source", "Lots", "Lignes reçues", "Doublons détectés", "Arrivées tardives"],
        [[s.upper(), len(v["batches"]), n(v["rows"]), n(v["dup"]), n(v["late"])] for s, v in agg.items()]) + f"""
<ul><li><strong>Chargement initial puis incrémental</strong> : le premier appel à l'API du CRM a renvoyé {n(first['rows']) if first else '—'} fiches
({E(first['note']) if first else ''}) ; le lot 5 n'en a renvoyé que {n(ex['rows']) if ex else '—'} ({E(ex['note']) if ex else ''}).</li>
<li><strong>CDC</strong> : l'OMS est lu par son journal, LSN après LSN ; aucun état intermédiaire n'est perdu.</li>
<li><strong>Doublons</strong> : le flux d'événements est livré « au moins une fois » ; la clé <code>event_id</code> permet de les retirer
exactement (le test <code>test_dedoublonnage_et_arrivees_tardives</code> le vérifie).</li>
<li><strong>Arrivées tardives</strong> : un événement publié dans le fichier d'une heure postérieure est compté, puis rangé à sa vraie date.</li></ul>
{encadre("experience", "Expérience : interrompre puis reprendre", "<p><code>uv run python -m datafactory.platform build ref-30j --fail-at crm:12</code> interrompt l'ingestion du CRM au lot 12 ; <code>… build ref-30j --resume</code> ne rejoue que ce qui a échoué. Les KPI obtenus sont identiques à ceux d'une exécution sans interruption (test automatisé).</p>")}""")
    body += niveau("architecte", "Politiques", f"""<ul>
<li><strong>Atomicité</strong> : fichier de lot écrit sous un nom temporaire puis renommé ; état de la source validé ensuite. Rejouer un lot
réécrit le même fichier : idempotence.</li>
<li><strong>Schéma</strong> : ajout de colonne accepté et consigné ; disparition ou renommage = quarantaine et blocage de la source.
Mieux vaut un chiffre en retard qu'un chiffre faux.</li>
<li><strong>Filigrane sur <code>updated_at</code></strong> (WMS, CRM) : simple, mais aveugle aux changements qui n'avancent pas la date
— c'est exactement l'incident « historisation incorrecte ».</li></ul>{sch}""" +
        encadre("limite", "Limite du modèle", "<p>Les lots sont rejoués après coup, à partir d'un run terminé : la plateforme « fait comme si » elle avait tourné chaque nuit. Une vraie exploitation ajouterait les pannes de l'ingestion elle-même, la planification et les relances automatiques.</p>"))
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Les opérateurs télécoms facturent encore par lots nocturnes de tickets d\'appel : mêmes filigranes, mêmes tickets tardifs (itinérance), même nécessité de refacturer quand ils arrivent.</p></section>'
    return page("09-traitement-par-lots.html", "Collection 09 — Traitement par lots", "Lots nocturnes, incrémental et reprise",
                "Comment la plateforme extrait chaque nuit ce qui est nouveau, sans rien perdre ni rien compter deux fois.",
                ["Lecture : 20 min", "Composants : ingestion, CDC, filigranes", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def _st(s):
    return {"réussi": '<span class="ok">réussi</span>', "avertissement": '<span class="av">avertissement</span>',
            "échec": '<span class="ko">échec</span>'}.get(s, E(s))


def p_quality(f):
    q = f["quality"]
    kinds = {}
    for r in q:
        k = kinds.setdefault(r["kind"], [0, 0, 0])
        k[0] += 1
        k[1] += r["status"] == "réussi"
        k[2] += r["status"] != "réussi"
    cat = {k["id"]: k for k in catalog()}
    rec_rows = [[E(cat[r["kpi_id"]]["name"]), r["ok"], r["doc"], f'<span class="{"ko" if r["div"] else "ok"}">{r["div"]}</span>',
                 f"{r['maxdiff']:.2g}" if r["maxdiff"] is not None else "—", E(cat[r["kpi_id"]].get("reconciliation_note") or "")]
                for r in sorted(f["recon"], key=lambda r: r["kpi_id"])]
    inc_rows = []
    from .incidents import CATALOG
    for iid, r in sorted(f["incidents"].items()):
        ans = r["answer"]
        det = ", ".join(E(d["check_id"]) for d in r["detected_by"][:4]) or "—"
        eff = ", ".join(f"{E(k)} ({v['days_changed']} j)" for k, v in r["kpi_effects"].items()) or "aucun"
        inc_rows.append([E(ans["name"]), E(ans["system"].upper()), det, eff])
    lend = f["incidents"].get("arrivee_tardive-j12", {}).get("vue_du_lendemain")
    enq = f.get("enquete")
    body = niveau("directeur", "Comment savoir qu'un chiffre est juste", f"""<p>Trois filets : des <strong>contrôles</strong> à chaque construction
({len(q)} sur ce run), une <strong>réconciliation</strong> de chaque indicateur avec la vérité du simulateur, et un
<strong>laboratoire d'incidents</strong> qui vérifie que les contrôles attrapent vraiment les pannes. Sur {len(f['incidents'])} incidents
injectés, {sum(1 for r in f['incidents'].values() if r['detected_by'])} ont été détectés par au moins un contrôle.</p>""")
    body += niveau("apprenant", "Les contrôles et la réconciliation", table(["Famille", "Contrôles", "Réussis", "Signalés"],
        [[E(k), v[0], v[1], v[2]] for k, v in kinds.items()]) +
        "<h3>Contrôles signalés sur le run de référence</h3>" +
        table(["Contrôle", "Statut", "Lignes", "Explication"], [[E(r["check_id"]), _st(r["status"]), n(r["failing_rows"]), E(r["detail"])]
                                                             for r in q if r["status"] != "réussi"]) +
        "<h3>Réconciliation KPI par KPI (jours)</h3>" +
        table(["KPI", "Conformes", "Écarts documentés", "Divergents", "Écart max. (conformes)", "Pourquoi un écart est légitime"], rec_rows))
    body += niveau("architecte", "Le laboratoire d'incidents", table(["Incident (jour 12)", "Source", "Détecté par", "KPI modifiés"], inc_rows) +
        (f"""<h3>L'arrivée tardive, vue du lendemain matin</h3><p>Le build final est juste : le fichier est finalement arrivé. Mais le
matin du jour 13, la direction voyait : {", ".join(f"{E(k)} modifié" for k in lend["kpi_effects"])} ; contrôles déclenchés :
{", ".join(E(d["check_id"]) for d in lend["detected_by"]) or "aucun"}. Un KPI publié peut être <em>révisé</em>.</p>""" if lend else "") +
        (f"""<h3>Mode enquête</h3><p>Un incident tiré au hasard (<code>… incident ref-30j --hidden</code>) ne laisse que des symptômes :
{", ".join(E(d["check_id"]) for d in enq["detected_by"][:5]) or "aucun contrôle"} ; KPI touchés : {", ".join(E(k) for k in enq["kpi_effects"]) or "aucun"}.
Le corrigé est dans un fichier séparé (<code>runs/ref-30j/incidents/enquete-exemple/corrige.json</code>).</p>""" if enq else "") +
        encadre("intuition", "Ce que montrent les résultats", "<p>Les incidents les plus dangereux ne cassent rien : l'historisation incorrecte ne déclenche ni échec de tâche ni retard ; seule une comparaison entre deux systèmes (le CRM et le flux d'événements) la révèle. La définition incohérente de l'OTD est invisible dans les données : seul le contrat de définition la trahit.</p>") +
        encadre("limite", "Limite", "<p>La réconciliation avec la vérité n'existe pas dans une vraie entreprise. Son équivalent réel : rapprocher deux systèmes indépendants (OMS et transporteur, WMS et OMS) — ce que font les règles <code>assert_*</code>.</p>"))
    body += '<section class="transfert"><h2>Ailleurs</h2><p>En pharmacovigilance, une déclaration d\'effet indésirable saisie deux fois dans deux systèmes est un doublon métier que l\'identifiant technique ne voit pas — exactement l\'incident « doublons » du WMS.</p></section>'
    return page("12-qualite.html", "Collection 12 — Qualité des données", "Contrôles, réconciliation, incidents",
                "Comment la plateforme prouve qu'un chiffre est juste, et ce qui se passe quand une source se trompe.",
                ["Lecture : 30 min", "Composants : contrôles, réconciliation, incidents", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_gov(f):
    t = f["trace"]
    fact = next(s for s in t["steps"] if s["table"] == "core.fact_order_line")
    raw = [r for r in t["source_records"]][:6]
    cat = catalog()
    body = niveau("directeur", f"D'où vient le chiffre d'affaires du {t['day']} ?", f"""
<p>Valeur publiée : <strong>{n(t['value'], 2)} ƒ</strong>. Définition : {E(t['definition'])} Propriétaire : {E(t['owner'])}.
Elle résulte de {n(fact['row_count'])} lignes de commande ({n(fact['distinct_keys'])} commandes) dont la somme vaut
{n(fact['contribution_total'], 2)} ƒ — au centime près la valeur publiée. Chaque ligne remonte à un enregistrement du journal
de l'OMS (fichier, lot, LSN) et aux événements du moteur qui l'ont produite.</p>""")
    body += figure(svg_trace([("Mart", "valeur publiée"), ("KPI SQL", "définition"), ("Faits", f"{n(fact['row_count'])} lignes"),
                              ("Staging", "typé, nettoyé"), ("Brut", "lot, fichier, LSN"), ("Événements", f"{len(t['event_ids'])} ids (extrait)")]),
                   "Chemin de traçabilité d'une valeur.", "Traçabilité d'un KPI")
    body += niveau("apprenant", "Le chemin, étape par étape", "".join(
        f"<h3>{E(s['layer'])} — <code>{E(s['table'])}</code></h3><p>{E(s['explanation'])}</p>" for s in t["steps"]) +
        "<h3>Enregistrements sources (extrait)</h3>" +
        table(["Table brute", "Fichier", "Lot", "LSN", "Clé"], [[E(r["table"]), E(str(r["source_file"])), r["batch"], r["lsn"] or "", E(str(r["key"]))] for r in raw]) +
        f"<p>Identifiants d'événements du moteur (extrait) : {', '.join(str(e) for e in t['event_ids'][:12])}.</p>" +
        "<h3>Lignage de colonnes</h3><p>Calculé automatiquement depuis l'arbre syntaxique du SQL (DuckDB <code>json_serialize_sql</code>) : "
        f"{n(f['lineage']['columns'])} liens colonne → colonne. Le CA remonte ainsi :</p><ol>" +
        "".join(f"<li>{', '.join('<code>' + E(c) + '</code>' for c in lvl[:6])}{' …' if len(lvl) > 6 else ''}</li>" for lvl in f["col_path"]) + "</ol>" +
        encadre("experience", "Expérience", f"<p>API : <code>GET /api/platform/ref-30j/kpi/otd_rate/trace?day={t['day']}</code>. La ponctualité de ce jour vaut {pct(f['trace_otd']['value'])} ; la réponse liste les commandes livrées, leurs lignes CDC et leurs événements <code>order.delivered</code>.</p>"))
    body += niveau("architecte", "Catalogue, définitions, contrat", table(["KPI", "Définition", "Grain", "Propriétaire", "Cible"],
        [[E(k["name"]), E(k["definition"]), E(k["grain"]), E(k["owner"]), E(str(k["target"]) if k.get("target") is not None else "—")] for k in cat]) +
        f"""<p>Le catalogue des tables est <strong>calculé</strong> à chaque construction (<code>_ops/catalog.json</code>,
<code>GET /api/platform/&lt;run&gt;/catalog</code>) : description, propriétaire, grain, colonnes et tests, lignes, fraîcheur, amont et aval.
Le graphe de lignage compte {n(f['lineage']['nodes'])} nœuds et {n(f['lineage']['edges'])} arêtes, des systèmes sources aux départements.</p>
<p><strong>Contrat de définition</strong> : l'empreinte du SQL de chaque KPI est comparée à la version approuvée
(<code>sql/marts/kpi/_definitions.lock</code>). Modifier une définition sans l'approuver fait échouer le contrôle
<code>contract.kpi_definitions</code> — démontré par l'incident « définition incohérente ».</p>""")
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Un commissaire aux comptes fait la même descente : du chiffre du bilan à la balance, de la balance aux écritures, des écritures aux pièces. La traçabilité data n\'est qu\'une piste d\'audit automatisée.</p></section>'
    return page("13-gouvernance.html", "Collection 13 — Gouvernance", "Gouvernance et traçabilité d'un chiffre",
                "Catalogue, définitions, propriétaires, lignage : comment un chiffre présenté à la direction a été calculé.",
                ["Lecture : 15 min", "Composants : catalogue, lignage, trace_kpi", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def p_obs(f):
    a, b = f["r30"], f.get("r90")
    top = sorted(a["tasks"], key=lambda t: -(t.get("seconds") or 0))[:12]
    comp = []
    if b:
        t90 = {t["task_id"]: t for t in b["tasks"]}
        for t in top:
            o = t90.get(t["task_id"], {})
            r = (o.get("seconds") or 0) / t["seconds"] if t.get("seconds") else None
            comp.append([E(t["task_id"]), f"{n(t['seconds'], 2)} s", n(t.get("rows_out")), f"{n(o.get('seconds'), 2)} s", n(o.get("rows_out")),
                         f"× {n(r, 1)}" if r else "—"])
    hist = [[E(h["build_id"]), E(h.get("label") or ""), _st("réussi" if h["status"] == "succes" else "échec"), f"{n(h['seconds'], 1)} s",
             f"{h['quality']['réussi']}/{h['quality']['total']}" if h.get("quality") else "—"] for h in f["builds_history"]]
    ol = json.dumps(f["ol_example"], ensure_ascii=False, indent=1)[:1800] if f["ol_example"] else ""
    body = niveau("directeur", "Savoir ce qui a tourné, et combien de temps", f"""<p>Chaque construction laisse un journal : quelles tâches, dans quel ordre,
combien de lignes, combien de temps, quelles erreurs. On peut ainsi répondre à « pourquoi le tableau de bord est-il en retard
ce matin ? » sans deviner. Passer de {a['days']} à {b['days'] if b else '—'} jours multiplie la durée totale par
{n(b['build']['seconds'] / a['build']['seconds'], 1) if b else '—'}.</p>""")
    body += figure(svg_bars([(t["task_id"], t["seconds"]) for t in top]), f"Les 12 tâches les plus longues de la dernière construction de {E(a['run_id'])}.",
                   "Durées des tâches")
    body += niveau("apprenant", "30 jours contre 90 jours", (table(["Tâche", f"Durée {a['run_id']}", "Lignes", f"Durée {b['run_id']}", "Lignes", "Rapport"], comp)
                   if comp else "") + """<p>Ce qui croît plus vite que le volume signale un algorithme à revoir : c'est ainsi que l'extraction des
tâches de préparation du WMS, qui relisait toute la table à chaque lot, a été corrigée pour filtrer dans la base.</p>""" +
        "<h3>Historique des constructions</h3>" + table(["Construction", "Libellé", "Statut", "Durée", "Qualité"], hist))
    body += niveau("architecte", "OpenLineage, sans serveur", f"""<p>Chaque tâche émet des événements <code>START</code> puis <code>COMPLETE</code>
ou <code>FAIL</code> au format OpenLineage ({n(f['ol_count'])} événements pour la dernière construction, dans
<code>warehouse/_ops/openlineage/&lt;build&gt;.jsonl</code>). Un serveur compatible (Marquez) pourrait les relire tels quels.
Exemple :</p>{code(ol, "json")}""" + encadre("compromis", "Compromis accepté", "<p>Pas de Prometheus ni de Grafana : les mesures sont des fichiers JSON lus par le portail et l'API. Ils deviendront utiles quand il faudra des alertes en temps réel et des séries longues.</p>"))
    body += '<section class="transfert"><h2>Ailleurs</h2><p>Une usine trace chaque lot de production (machine, durée, rebuts) pour expliquer un retard de livraison : le journal des tâches est la même idée appliquée aux données.</p></section>'
    return page("14-observabilite.html", "Collection 14 — Observabilité", "Observabilité des traitements",
                "Durées, volumes, statuts et lignage de chaque exécution, comparés d'une exécution à l'autre.",
                ["Lecture : 10 min", "Composants : orchestrateur, journal, OpenLineage", f"Mise à jour : {date.today().isoformat()}"], body, prov(f))


def generate(run30: str = "ref-30j", run90: str | None = "ref-90j") -> list[Path]:
    f = gather(run30, run90)
    OUT.mkdir(parents=True, exist_ok=True)
    out = []
    for fn, gen in (("index.html", p_index), ("06-architecture.html", p_architecture), ("07-bases-de-donnees.html", p_databases),
                    ("08-plateforme-analytique.html", p_analytique), ("09-traitement-par-lots.html", p_batch),
                    ("12-qualite.html", p_quality), ("13-gouvernance.html", p_gov), ("14-observabilite.html", p_obs)):
        p = OUT / fn
        p.write_text(gen(f), encoding="utf-8")
        out.append(p)
    return out


if __name__ == "__main__":
    args = sys.argv[1:] or ["ref-30j", "ref-90j"]
    for p in generate(args[0], args[1] if len(args) > 1 else None):
        print(p)
