"""Port-Sauge, mai : où les commandes ont-elles attendu, et pourquoi ? Refait les chiffres et le graphique de la page.

    uv run datafactory run --days 120 --id ref-120j --platform       # une minute environ
    uv run python analyses/bouchon/analyse.py                        # rejoue aussi trois scénarios (deux minutes)
"""
import json
import subprocess
import tempfile
from datetime import date
from pathlib import Path

import duckdb

ICI = Path(__file__).resolve().parent
RACINE = ICI.parents[1]
RUNS = RACINE / "runs"
con = duckdb.connect(str(RUNS / "ref-120j/warehouse/warehouse.duckdb"), read_only=True)


def montrer(titre: str, sql: str) -> None:
    print(f"\n{titre}")
    for r in con.execute(sql).fetchall():
        print("  ", *[f"{v:.1f}" if isinstance(v, float) else v for v in r], sep="  ")


# 1. les chemins réellement suivis, reconstruits depuis le journal d'événements
montrer("Chemins suivis par les commandes terminées (nombre, %)", """
    with chemins as (
        select entity_id, string_agg(split_part(event_type, '.', 2), ' > ' order by occurred_at, event_id) as chemin
        from staging.stg_app__events
        where event_type like 'order.%' or event_type = 'delivery.failed'
        group by 1)
    select count(*), 100.0 * count(*) / sum(count(*)) over (), chemin from chemins
    where regexp_matches(chemin, '(delivered|rejected|cancelled)$') group by chemin order by 1 desc limit 5""")

# 2. le temps d'attente entre deux étapes, à Port-Sauge
montrer("Port-Sauge, heures moyennes : préparation, quai, transport, % à l'heure (semaine de commande)", """
    select date_trunc('week', created_at)::date, count(*),
           avg(datediff('minute', allocated_at, picked_at)) / 60, avg(datediff('minute', picked_at, shipped_at)) / 60,
           avg(datediff('minute', shipped_at, delivered_at)) / 60, 100 * avg(is_on_time::int)
    from core.fact_order where warehouse_id = 'W-PSG' and created_date between '2026-04-06' and '2026-05-31' group by 1 order by 1""")

# 3. d'où vient l'afflux : commandes d'autres zones servies par Port-Sauge
montrer("Commandes d'autres zones servies par Port-Sauge, par semaine", """
    select date_trunc('week', created_at)::date, count(*) from core.fact_order
    where warehouse_id = 'W-PSG' and zone_id <> 'PSG' and created_date between '2026-04-20' and '2026-05-24' group by 1 order by 1""")
montrer("Semaine du 4 mai, autres zones : entrepôt, commandes, % avec un article manquant à Brévine", """
    select o.warehouse_id, count(*), 100 * avg(exists(
        select 1 from core.fact_order_line l join core.fact_stock_daily s
          on s.sku = l.sku and s.warehouse_id = 'W-BRV' and s.date_day = o.created_date
        where l.order_id = o.order_id and s.available <= 0)::int)
    from core.fact_order o where o.created_date between '2026-05-04' and '2026-05-10' and o.zone_id <> 'PSG'
      and o.warehouse_id in ('W-PSG', 'W-BRV') group by 1 order by 1""")
montrer("Articles sans stock disponible à Brévine le 10 mai, par fournisseur", """
    select supplier_name, count(*) from core.fact_stock_daily s join core.dim_product using (product_sk) join core.dim_supplier using (supplier_id)
    where s.warehouse_id = 'W-BRV' and s.date_day = '2026-05-10' and s.available <= 0 group by 1 order by 2 desc""")
montrer("La commande d'achat en cause", """
    select po_id, supplier_name, units, expected_at::date, arrived_date, late_days from core.fact_purchase_order join core.dim_supplier using (supplier_id)
    where warehouse_id = 'W-BRV' and supplier_name like 'Kestrel%' and expected_at::date between '2026-05-01' and '2026-05-10'""")

# 4. et si ? même simulation, un seul levier change à partir du 4 mai (jour 63)
LEVIERS = {"temoin": {}, "preparation": {"pick_capacity": {"W-PSG": 1.25}}, "transporteur": {"carrier_capacity": {"W-PSG": 1.25}},
           "deux": {"pick_capacity": {"W-PSG": 1.25}, "carrier_capacity": {"W-PSG": 1.25}}}
print("\nCommandes passées du 4 au 17 mai et servies par Port-Sauge : livrées, en retard, % à l'heure")
for nom, levier in LEVIERS.items():
    dossier = RUNS / f"bouchon-{nom}"
    if not (dossier / "manifest.json").exists():
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump({"interventions": [{"day": 63, "set": levier, "label": nom}]} if levier else {}, f)
            f.flush()
            subprocess.run(["uv", "run", "datafactory", "run", "--days", "120", "--scenario", f.name, "--id", f"bouchon-{nom}"],
                           cwd=RACINE, check=True, stdout=subprocess.DEVNULL)
    n, retard = duckdb.execute(f"""select count(*), count(*) filter (where delivered_at::date > promised_date) from '{dossier}/truth/orders.parquet'
                                   where warehouse_id = 'W-PSG' and delivered_at is not null and created_at::date between '2026-05-04' and '2026-05-17'""").fetchall()[0]
    print(f"   {nom:13} {n:>5} {retard:>5}  {100 * (1 - retard / n):.1f} %")

# graphique : les deux files d'attente, en fin de journée
jours = con.execute("""
    select d.date_day,
        count(*) filter (where o.allocated_at < fin and (o.picked_at is null or o.picked_at >= fin)),
        count(*) filter (where o.picked_at < fin and (o.shipped_at is null or o.shipped_at >= fin))
    from (select date_day, date_day + interval 1 day as fin, is_sunday from core.dim_date where date_day between '2026-04-27' and '2026-05-30') d
    cross join core.fact_order o where o.warehouse_id = 'W-PSG' and not d.is_sunday group by 1 order by 1""").fetchall()
L, H, G, D, HAUT, BAS, MAXI = 920, 340, 52, 150, 60, 40, 600
X = lambda i: G + (L - G - D) * i / (len(jours) - 1)
Y = lambda v: HAUT + (H - HAUT - BAS) * (1 - v / MAXI)
POLICE = 'font-family="system-ui, sans-serif"'
T = f'{POLICE} font-size="12" fill="#434b63"'
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {L} {H}" role="img" aria-label="Commandes en attente à Port-Sauge : la file passe de la préparation au quai le 12 mai">',
     f'<rect width="{L}" height="{H}" rx="10" fill="#fff"/>',
     f'<text x="{G}" y="28" {POLICE} font-size="15" font-weight="600" fill="#17234a">Commandes en attente à Port-Sauge, en fin de journée</text>']
for v in range(0, MAXI + 1, 200):
    s += [f'<line x1="{G}" x2="{L - D}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#d5d9e3"/>', f'<text x="{G - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" {T}>{v}</text>']
dates = [j[0] for j in jours]
x = X(dates.index(date(2026, 5, 11)))
s += [f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{HAUT - 8}" y2="{H - BAS}" stroke="#7a8cb3" stroke-dasharray="4 4"/>', f'<text x="{x + 6:.1f}" y="{HAUT + 2}" {T}>11 mai : renfort à la préparation</text>']
for c, couleur, nom in ((1, "#1f5fbf", "à préparer"), (2, "#c8452f", "au quai")):
    s.append(f'<polyline fill="none" stroke="{couleur}" stroke-width="2.5" stroke-linejoin="round" points="{" ".join(f"{X(i):.1f},{Y(j[c]):.1f}" for i, j in enumerate(jours))}"/>')
    s.append(f'<text x="{L - D + 8}" y="{Y(jours[-1][c]) + 4:.1f}" {POLICE} font-size="13" font-weight="600" fill="{couleur}">{nom}</text>')
for d in (date(2026, 4, 27), date(2026, 5, 4), date(2026, 5, 11), date(2026, 5, 18), date(2026, 5, 25)):
    s.append(f'<text x="{X(dates.index(d)):.1f}" y="{H - 14}" text-anchor="middle" {T}>{d:%d/%m}</text>')
(ICI / "files.svg").write_text("\n".join([*s, "</svg>"]) + "\n", encoding="utf-8")
