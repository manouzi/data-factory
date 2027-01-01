"""Plateforme data : ce qui, s'il était faux, rendrait un chiffre affiché mensonger.

Le test central est la RÉCONCILIATION : chaque KPI calculé par la plateforme à partir des
sources (avec leurs défauts) doit égaler le calcul direct du moteur sur ses compteurs internes,
sauf écarts documentés dans platform/kpis.yaml.
"""
import json
import shutil

import polars as pl
import pytest

from datafactory.platform import kpis as K
from datafactory.platform.build import build
from datafactory.platform.lineage import trace_kpi
from datafactory.platform.transform import SqlProject, connect, fetch
from datafactory.sim.engine import Simulation
from datafactory.sim.export import RUNS, save_run

RUN_ID = "test-plateforme-decouverte"


@pytest.fixture(scope="module")
def run_dir():
    d = RUNS / RUN_ID
    if d.exists():
        shutil.rmtree(d)
    sim = Simulation({"profile": "decouverte", "seed": 5,
                      "campaigns": [{"id": "CMP-T", "start_day": 4, "days": 4, "uplift": 1.4, "discount": 0.1}]})
    sim.run_days(14)
    d = save_run(sim, RUN_ID, label="test plateforme")
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="module")
def built(run_dir):
    s = build(run_dir)
    assert s["status"] == "succes", s["failed_tasks"]
    return s


@pytest.fixture()
def con(run_dir, built):
    c = connect(run_dir / "warehouse" / "warehouse.duckdb", read_only=True)
    yield c
    c.close()


def test_chaque_kpi_reconcilie_avec_la_verite(built, con):
    div = fetch(con, "select kpi_id, date_day, platform_value, truth_value from ops.reconciliation where verdict = 'divergent'")
    assert div == [], f"KPI divergents : {div[:10]}"
    # chaque KPI du catalogue a été effectivement comparé sur la plupart des jours
    n = {r["kpi_id"]: r["n"] for r in fetch(con, "select kpi_id, count(*) as n from ops.reconciliation where verdict = 'conforme' group by 1")}
    for k in K.catalog():
        assert n.get(k["id"], 0) >= (1 if k.get("only_last_day") else 10), k["id"]


def test_aucun_controle_qualite_en_echec(built, con):
    fails = fetch(con, "select check_id, detail from ops.quality_results where status = 'échec'")
    assert fails == []
    assert built["quality"]["total"] > 80


def test_aucune_donnee_posterieure_a_la_fin_du_run(run_dir, built, con):
    end = json.loads((run_dir / "manifest.json").read_text())["simulated_hours"]
    start = json.loads((run_dir / "manifest.json").read_text())["start_date"]
    late = con.execute(f"""select count(*) from staging.stg_app__events
                           where occurred_at >= timestamp '{start}' + interval {end} hour""").fetchone()[0]
    assert late == 0


def test_dedoublonnage_et_arrivees_tardives(run_dir, built, con):
    man = json.loads((run_dir / "sources" / "_manifest.json").read_text())
    app = man["stats"]["app"]
    raw = con.execute("select count(*) from raw.app__events").fetchone()[0]
    stg = con.execute("select count(*) from staging.stg_app__events").fetchone()[0]
    assert raw - stg == app["duplicates"] > 0          # doublons « au moins une fois » retirés exactement
    assert stg == app["events"]                        # aucun événement perdu malgré les retards
    assert built["ingestion"]["app"]["duplicates"] == app["duplicates"]
    assert built["ingestion"]["app"]["late"] > 0


def test_conservation_du_stock_et_cdc(built, con):
    # le stock reconstitué depuis les mouvements WMS est toujours positif et l'historique CDC est complet
    assert con.execute("select count(*) from core.fact_stock_daily where on_hand < 0").fetchone()[0] == 0
    bad = con.execute("""select count(*) from core.fact_order
                         where status = 'delivered' and (shipped_at is null or picked_at is null or allocated_at is null)""").fetchone()[0]
    assert bad == 0


def test_scd2_produit_sans_trou_ni_chevauchement(con):
    multi = con.execute("select count(distinct sku) from core.dim_product where version_no > 1").fetchone()[0]
    assert multi > 0, "aucun changement historisé : la SCD2 n'est pas exercée"
    cur = con.execute("select count(*), count(distinct sku) from core.dim_product where is_current").fetchone()
    assert cur[0] == cur[1]
    # chaque ligne de commande expédiée trouve sa version d'article à la date d'expédition
    assert con.execute("""select count(*) from core.fact_order_line
                          where shipped_date is not null and product_sk_at_shipment is null""").fetchone()[0] == 0


def test_trace_kpi_jusquaux_evenements(run_dir, built, con):
    day = fetch(con, "select date_day from core.dim_date where day_index = 6")[0]["date_day"].isoformat()
    t = trace_kpi(con, SqlProject(), K.kpi("revenue"), day)
    fact = next(s for s in t["steps"] if s["table"] == "core.fact_order_line")
    assert abs(fact["contribution_total"] - t["value"]) < 1e-6        # les faits expliquent toute la valeur
    assert t["source_records"] and all(r["source_file"] for r in t["source_records"])
    ev = pl.read_parquet(run_dir / "truth" / "events.parquet").filter(pl.col("event_id").is_in(t["event_ids"]))
    assert ev.height == len(t["event_ids"]) > 0                        # ce sont bien des événements du moteur
    assert set(ev["entity_id"]) <= set(t["sample_keys"])


def test_lignage_relie_chaque_kpi_a_une_source(run_dir, built):
    lin = json.loads((run_dir / "warehouse" / "_ops" / "lineage.json").read_text())
    parents = {}
    for e in lin["edges"]:
        parents.setdefault(e["to"], set()).add(e["from"])
    for k in K.catalog():
        seen, todo = set(), [f"kpi:{k['id']}"]
        while todo:
            n = todo.pop()
            for p in parents.get(n, ()):
                if p not in seen:
                    seen.add(p)
                    todo.append(p)
        assert any(s.startswith("system:") for s in seen), k["id"]
    # lignage de colonnes : le CA remonte jusqu'aux prix en centimes de l'OMS
    cols = lin["columns"]
    par = {}
    for e in cols:
        par.setdefault(e["to"], set()).add(e["from"])
    seen, todo = set(), ["marts.kpi_revenue.value"]
    while todo:
        n = todo.pop()
        for p in par.get(n, ()):
            if p not in seen:
                seen.add(p)
                todo.append(p)
    assert "raw.oms__cdc_order_lines.unit_price_cents" in seen


def test_reprise_apres_interruption_idempotente(run_dir, built, tmp_path):
    wh = tmp_path / "wh"
    s1 = build(run_dir, wh_dir=wh, skip_sources=True, fail_at={"system": "crm", "batch": 7})
    assert s1["status"] == "echec"
    s2 = build(run_dir, wh_dir=wh, skip_sources=True, resume=True)
    assert s2["status"] == "succes" and s2["resumed_from"] == s1["build_id"]
    assert s2["ingestion"]["crm"]["resumed_from"] == 7
    a = connect(run_dir / "warehouse" / "warehouse.duckdb", read_only=True)
    b = connect(wh / "warehouse.duckdb", read_only=True)
    q = "select kpi_id, date_day, round(value, 9) as v from marts.mart_kpi_daily order by 1, 2"
    assert fetch(a, q) == fetch(b, q)                 # même résultat qu'une exécution sans interruption
    assert b.execute("select count(*) from raw.crm__customers").fetchone()[0] == \
        a.execute("select count(*) from raw.crm__customers").fetchone()[0]
    a.close(); b.close()


@pytest.mark.parametrize("kind,check", [("doublons", "assert_wms_shipments_match_oms"),
                                        ("historisation_incorrecte", "assert_crm_churn_matches_events"),
                                        ("definition_incoherente", "contract.kpi_definitions")])
def test_incident_detecte_et_mesure(run_dir, built, kind, check):
    from datafactory.platform.incidents import run_incident
    r = run_incident(run_dir, kind, 6)
    assert check in [d["check_id"] for d in r["detected_by"]]
    assert r["kpi_effects"], "l'incident doit modifier au moins un KPI"
    assert r["reconciliation_divergent"]
    # l'original n'est jamais modifié : le build de référence reste conforme
    c = connect(run_dir / "warehouse" / "warehouse.duckdb", read_only=True)
    assert c.execute("select count(*) from ops.reconciliation where verdict = 'divergent'").fetchone()[0] == 0
    c.close()


def test_changement_de_schema_mis_en_quarantaine(run_dir, built):
    from datafactory.platform.incidents import run_incident
    r = run_incident(run_dir, "changement_schema", 5)
    ing = r["build"]["ingestion"]["erp"]
    assert ing["quarantined"] > 0 and "bloquée" in ing["status"]
    assert any(d["check_id"] == "ingestion.erp" for d in r["detected_by"])


def test_enquete_cachee_symptomes_neutres_et_diagnostic_gradue(run_dir, built):
    from datafactory.platform import investigations as I
    from datafactory.platform.incidents import CATALOG, list_incidents
    v = I.start(run_dir, seed=3)
    iid = v["investigation_id"]
    corrige = json.loads((run_dir / "incidents" / iid / "corrige.json").read_text())
    texte = json.dumps(v, ensure_ascii=False).lower()
    # rien dans l'énoncé ne nomme la cause : ni type, ni nom, ni description, ni texte des contrôles
    assert corrige["kind"] not in texte and CATALOG[corrige["kind"]]["name"].lower() not in texte
    assert "solution" not in v and "answer" not in v["symptoms"] and "detail" not in texte
    hist = next(x for x in list_incidents(run_dir) if x["incident_id"] == iid)
    assert hist["kind"] is None and hist["status"] == "en_cours"
    # 1er essai faux : champs signalés + indice ; 2e essai exact : résolu, corrigé ouvert, score pénalisé
    faux = next(k for k in CATALOG if k != corrige["kind"])
    r1 = I.answer(run_dir, iid, {"kind": faux, "table": "app__events", "day": corrige["day"]})
    assert r1["status"] == "en_cours" and r1["hint"] and r1["checks"] == {"kind": False, "table": False, "day": True}
    table = I.TABLES[corrige["kind"]][0]
    r2 = I.answer(run_dir, iid, {"kind": corrige["kind"], "table": f"raw.{table}", "day": corrige["date"]})
    assert r2["status"] == "résolu" and r2["solution"]["kind"] == corrige["kind"]
    assert r2["score"] == 100 - I.PENALTY - 5
    assert next(x for x in list_incidents(run_dir) if x["incident_id"] == iid)["kind"] == corrige["kind"]


def test_variations_relatives_bornees():
    from datafactory.platform.incidents import REL_CAP, _compare
    q = {}
    base = {"quality": q, "kpis": {("op_margin", "d1"): 0.0001, ("op_margin", "d2"): 0.06, ("op_margin", "d3"): 0.07,
                                   ("otd_rate", "d1"): 0.9}, "divergent": {}}
    inc = {"quality": q, "kpis": {("op_margin", "d1"): 0.128, ("op_margin", "d2"): 0.06, ("op_margin", "d3"): 0.07,
                                  ("otd_rate", "d1"): 0.95}, "divergent": {}}
    e = _compare(base, inc)["kpi_effects"]
    assert e["op_margin"]["max_rel_change"] is None          # référence proche de zéro : pas de « 128 000 % »
    assert "non significatif" in e["op_margin"]["max_rel_change_label"]
    assert e["otd_rate"]["max_abs_change_label"] == "+5,00 pts"
    inc["kpis"][("op_margin", "d2")] = 6.0                    # ×100 : borné et signalé
    e = _compare(base, inc)["kpi_effects"]
    assert e["op_margin"]["rel_capped"] and e["op_margin"]["max_rel_change"] == REL_CAP
