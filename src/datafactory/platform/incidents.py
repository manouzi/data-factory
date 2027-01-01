"""Laboratoire des incidents data (strictement confinés à une copie des sources d'un run).

Chaque incident :
  1. copie les sources du run dans ``runs/<id>/incidents/<incident_id>/sources`` (liens physiques
     pour les fichiers intacts, copie réelle pour ceux que l'on modifie — l'original n'est jamais touché) ;
  2. injecte UN défaut réaliste dans UNE source à partir d'un jour donné ;
  3. reconstruit une plateforme complète dans ce bac à sable ;
  4. compare au build de référence du run : contrôles qui se déclenchent (détection),
     KPI modifiés (effet), réconciliation (preuve).

Mode « cause cachée » : le type d'incident et le jour sont tirés au hasard ; ``enquete.json``
ne contient que les symptômes, ``corrige.json`` (fichier séparé) la cause et le mécanisme.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import statistics
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from .build import build, warehouse_dir
from .common import load_run, now_iso, read_json, write_json
from .kpis import catalog as kpi_catalog
from .transform import connect, fetch

CATALOG = {
    "donnees_manquantes": {
        "name": "Données manquantes", "system": "hdk",
        "what": "Deux exports quotidiens du Helpdesk ne sont jamais déposés (tâche planifiée en échec côté éditeur).",
        "mechanism": "Les tickets créés et traités pendant ces deux jours n'apparaissent dans aucun export : l'entrepôt ne les voit jamais. "
                     "Ceux qui sont modifiés plus tard réapparaissent, avec leur dernier état seulement.",
        "expected_detection": ["volume.hdk.tickets", "réconciliation response_hours / claim_rate"],
        "kpis": ["response_hours", "claim_rate"]},
    "doublons": {
        "name": "Doublons (double saisie)", "system": "wms",
        "what": "Après une reprise manuelle, le WMS ressaisit toutes les sorties de stock d'une journée avec de NOUVEAUX identifiants.",
        "mechanism": "Le dédoublonnage technique (sur movement_id) ne voit rien : ce sont des doublons MÉTIER. Le stock calculé baisse "
                     "deux fois pour chaque expédition : le stock calculé perd durablement la valeur expédiée ce jour-là "
                     "(environ un jour de couverture) et des stocks négatifs apparaissent.",
        "expected_detection": ["assert_wms_shipments_match_oms", "assert_stock_non_negative", "réconciliation stock_days"],
        "kpis": ["stock_days", "stockout_skus", "op_margin"]},
    "changement_schema": {
        "name": "Changement de schéma", "system": "erp",
        "what": "Une mise à jour de l'ERP renomme la colonne prix_achat en cout_achat_ht dans l'export des articles.",
        "mechanism": "L'ingestion détecte une colonne disparue : les lots sont mis en quarantaine et la source est bloquée. "
                     "Le référentiel articles se fige à sa dernière version valide (l'historique SCD2 s'arrête).",
        "expected_detection": ["journal d'ingestion : quarantaine", "freshness.erp.items"],
        "kpis": []},
    "retard_alimentation": {
        "name": "Retard d'alimentation", "system": "crm",
        "what": "L'API du CRM répond « 503 Service indisponible » à chaque lot à partir d'un jour donné.",
        "mechanism": "Le filigrane n'avance plus ; les fiches clients ne sont plus mises à jour. Les clients perdus depuis la panne "
                     "restent « actifs » dans l'entrepôt : la base clients est surestimée et l'attrition tombe à zéro.",
        "expected_detection": ["freshness.crm.customers", "assert_crm_churn_matches_events"],
        "kpis": ["active_customers", "churn_rate"]},
    "mauvaise_unite": {
        "name": "Mauvaise unité", "system": "oms",
        "what": "Une nouvelle version de l'OMS enregistre les prix unitaires en florins dans la colonne prévue pour des centimes.",
        "mechanism": "Le staging divise toujours par 100 : les prix des nouvelles lignes sont 100 fois trop petits. Le chiffre "
                     "d'affaires s'effondre, la marge devient absurde ; les quantités, elles, restent justes.",
        "expected_detection": ["assert_unit_price_plausible", "réconciliation revenue / op_margin"],
        "kpis": ["revenue", "op_margin"]},
    "fuseau_horaire": {
        "name": "Fuseau horaire", "system": "oms",
        "what": "Après une migration de serveur, l'OMS horodate ses transactions en UTC au lieu de l'heure d'Ilvane (UTC+1).",
        "mechanism": "Tout recule d'une heure. Les commandes passées entre minuit et 1 h changent de jour ; les heures d'expédition "
                     "de l'OMS ne coïncident plus avec les scans du transporteur.",
        "expected_detection": ["assert_oms_tms_pickup_time", "réconciliation orders"],
        "kpis": ["orders", "avg_basket", "fill_rate"]},
    "arrivee_tardive": {
        "name": "Arrivée tardive", "system": "tms",
        "what": "Le fichier du transporteur d'une journée est déposé avec trois jours de retard.",
        "mechanism": "Le matin suivant, le coût par colis de la journée est calculé sur zéro colis : la direction voit un chiffre "
                     "faux. Trois jours plus tard, le fichier arrive et le chiffre est corrigé : le KPI publié a été RÉVISÉ.",
        "expected_detection": ["freshness.tms.tracking_events (vue du lendemain)", "volume.tms.tracking_events"],
        "kpis": ["cost_per_parcel", "op_margin"]},
    "historisation_incorrecte": {
        "name": "Historisation incorrecte", "system": "crm",
        "what": "Un correctif du CRM cesse de mettre à jour updated_at quand une fiche change.",
        "mechanism": "L'extraction incrémentale (updated_since) ne voit plus aucun changement : aucune nouvelle version SCD2, "
                     "les passages au statut « perdu » sont invisibles. Rien n'échoue, aucune source n'est en retard : c'est l'incident "
                     "le plus insidieux, seule une comparaison entre systèmes le révèle.",
        "expected_detection": ["assert_crm_churn_matches_events", "réconciliation active_customers / churn_rate"],
        "kpis": ["active_customers", "churn_rate"]},
    "definition_incoherente": {
        "name": "Définition incohérente d'un KPI", "system": "sql",
        "what": "Pour « améliorer » la ponctualité affichée, quelqu'un modifie le SQL de l'OTD : une livraison avec un jour de retard compte comme à l'heure.",
        "mechanism": "Les données sont justes, la définition ne l'est plus. Le KPI monte de plusieurs points sans qu'aucune "
                     "opération ne change : c'est la loi de Goodhart appliquée au code.",
        "expected_detection": ["contract.kpi_definitions", "réconciliation otd_rate"],
        "kpis": ["otd_rate"]},
}


# ------------------------------------------------------------------ bac à sable
def _sandbox_sources(base: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    for p in base.rglob("*"):
        q = dst / p.relative_to(base)
        if p.is_dir():
            q.mkdir(parents=True, exist_ok=True)
            continue
        q.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(p, q)          # lien physique : pas de copie tant qu'on ne modifie pas
        except OSError:
            shutil.copy2(p, q)


def _own(p: Path) -> Path:
    """Rompt le lien physique avant modification : l'original du run reste intact."""
    tmp = p.with_name(p.name + ".own")
    shutil.copy2(p, tmp)
    p.unlink()
    tmp.replace(p)
    return p


def _day_files(folder: Path, pattern: str, from_day: datetime) -> list[Path]:
    out = []
    for p in sorted(folder.glob(pattern)):
        digits = "".join(c for c in p.stem if c.isdigit())[-8:]
        if len(digits) == 8 and datetime.strptime(digits, "%Y%m%d") >= from_day:
            out.append(p)
    return out


def _ts(d: datetime) -> str:
    return d.strftime("%Y-%m-%d %H:%M:%S")


def _cfg(src: Path) -> tuple[Path, dict]:
    p = _own(src / "crm" / "_backend" / "config.json")
    return p, json.loads(p.read_text(encoding="utf-8"))


def apply(kind: str, src: Path, ri, day: int, overlay: Path) -> dict:
    d0 = ri.start + timedelta(days=day)
    info = {"kind": kind, "day": day, "date": d0.date().isoformat()}
    if kind == "donnees_manquantes":
        gone = []
        for k in (day, day + 1):
            p = src / "hdk" / f"export_tickets_{(ri.start + timedelta(days=k)):%Y%m%d}.csv"
            if p.exists():
                p.unlink()
                gone.append(p.name)
        info["files_removed"] = gone
    elif kind == "doublons":
        db = _own(src / "wms" / "wms.sqlite")
        con = sqlite3.connect(db)
        rows = con.execute("select site_code, sku, qty, reason_code, ref, moved_at, recorded_at from stock_movements "
                           "where reason_code = 'SHIP' and moved_at >= ? and moved_at < ?",
                           (_ts(d0), _ts(d0 + timedelta(days=1)))).fetchall()
        # La ressaisie a lieu le soir même : elle prend les identifiants suivants de la séquence À CE MOMENT-LÀ.
        # Les mouvements enregistrés ensuite sont donc renumérotés après elle. (Première version : identifiants
        # pris après le maximum du run entier — des identifiants « du futur » qui faisaient sauter le filigrane
        # de l'ingestion et figeaient le stock calculé : un second incident, involontaire, qui expliquait le
        # « rebond » des jours de stock.)
        end = _ts(d0 + timedelta(days=1))
        mx = con.execute("select coalesce(max(movement_id), 0) from stock_movements where recorded_at < ?", (end,)).fetchone()[0]
        n = len(rows)
        con.execute("update stock_movements set movement_id = -(movement_id + ?) where movement_id > ?", (n, mx))
        con.execute("update stock_movements set movement_id = -movement_id where movement_id < 0")
        con.executemany("insert into stock_movements values (?,?,?,?,?,?,?,?)", [(mx + i + 1, *r) for i, r in enumerate(rows)])
        con.commit()
        con.close()
        info["duplicated_movements"] = len(rows)
    elif kind == "changement_schema":
        files = _day_files(src / "erp" / "articles", "articles_*.csv", d0)
        for p in files:
            df = pl.read_csv(p, separator=";", infer_schema=False)
            _own(p)
            df.rename({"prix_achat": "cout_achat_ht"}).write_csv(p, separator=";", include_bom=True)
        info["files_changed"] = len(files)
    elif kind == "retard_alimentation":
        p, cfg = _cfg(src)
        cfg["outages"] = [{"from": (d0 + timedelta(days=1)).isoformat(), "to": (ri.end + timedelta(days=30)).isoformat()}]
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        info["outage_from"] = cfg["outages"][0]["from"]
    elif kind == "historisation_incorrecte":
        p, cfg = _cfg(src)
        cfg["freeze_updated_at_from"] = d0.isoformat()
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    elif kind == "mauvaise_unite":
        con = sqlite3.connect(_own(src / "oms" / "oms.sqlite"))
        n = con.execute("update cdc_order_lines set unit_price_cents = cast(round(unit_price_cents / 100.0) as integer) "
                        "where commit_ts >= ?", (_ts(d0),)).rowcount
        con.commit()
        con.close()
        info["lines_changed"] = n
    elif kind == "fuseau_horaire":
        con = sqlite3.connect(_own(src / "oms" / "oms.sqlite"))
        n = 0
        for t in ("cdc_orders", "cdc_order_lines"):
            n += con.execute(f"update {t} set commit_ts = strftime('%Y-%m-%d %H:%M:%S', datetime(commit_ts, '-1 hour')) "
                             f"where commit_ts >= ?", (_ts(d0),)).rowcount
        con.commit()
        con.close()
        info["rows_shifted"] = n
    elif kind == "arrivee_tardive":
        name = f"RAVEL_{d0:%Y%m%d}.csv"
        (src / "_delays.json").write_text(json.dumps({f"tms/{name}": 72}), encoding="utf-8")
        info.update(file_delayed=name, delay_hours=72)
    elif kind == "definition_incoherente":
        from .common import SQL_DIR
        (overlay / "marts" / "kpi").mkdir(parents=True, exist_ok=True)
        sql = (SQL_DIR / "marts" / "kpi" / "kpi_otd_rate.sql").read_text(encoding="utf-8")
        sql = sql.replace("count(*) filter (where f.is_on_time)", "count(*) filter (where f.is_on_time or f.late_days <= 1)")
        (overlay / "marts" / "kpi" / "kpi_otd_rate.sql").write_text(sql, encoding="utf-8")
        info["model_overridden"] = "kpi_otd_rate"
    else:
        raise KeyError(f"incident inconnu : {kind} (connus : {sorted(CATALOG)})")
    return info


# ------------------------------------------------------------------ comparaison
def _snapshot(wh: Path) -> dict:
    con = connect(wh / "warehouse.duckdb", read_only=True)
    try:
        q = {r["check_id"]: r for r in fetch(con, "select check_id, status, failing_rows, detail, kind, target from ops.quality_results")}
        k = {(r["kpi_id"], str(r["date_day"])): r["value"] for r in fetch(con, "select kpi_id, date_day, value from marts.mart_kpi_daily")}
        
        rec = fetch(con, "select kpi_id, count(*) as n from ops.reconciliation where verdict = 'divergent' group by 1")
    finally:
        con.close()
    return {"quality": q, "kpis": k, "divergent": {r["kpi_id"]: r["n"] for r in rec}}


def _fmt_abs(x: float, unit: str) -> str:
    if unit == "ratio":
        return f"{x * 100:+.2f} pts".replace(".", ",")
    return f"{x:+,.2f} {unit}".replace(",", "\u202f").replace(".", ",")


def _rel_label(rel: float | None) -> str:
    if rel is None:
        return "non significatif (référence proche de zéro)"
    if abs(rel) > REL_CAP:
        return f"{'>' if rel > 0 else '<'} {'+' if rel > 0 else '−'}{REL_CAP * 100:,.0f} %".replace(",", "\u202f")
    return f"{rel * 100:+.1f} %".replace(".", ",")


REL_CAP = 10.0        # au-delà de ±1 000 %, une variation relative ne se lit plus : elle est bornée et signalée
NEAR_ZERO = 0.05      # référence < 5 % de la médiane |valeur| du KPI : la variation relative n'est pas calculée


def _compare(base: dict, inc: dict) -> dict:
    detected = []
    for cid, r in inc["quality"].items():
        b = base["quality"].get(cid)
        if r["status"] != "réussi" and (b is None or b["status"] == "réussi" or r["failing_rows"] > b["failing_rows"]):
            detected.append({"check_id": cid, "kind": r["kind"], "table": r.get("target"), "status": r["status"],
                             "failing_rows": r["failing_rows"],
                             "baseline_failing_rows": b["failing_rows"] if b else None, "detail": r["detail"]})
    units = {k["id"]: k["unit"] for k in kpi_catalog()}
    scale: dict[str, float] = {}
    for (kid, _), v in base["kpis"].items():
        if v is not None:
            scale.setdefault(kid, []).append(abs(v))  # type: ignore[arg-type]
    scale = {k: statistics.median(v) for k, v in scale.items()}  # type: ignore[assignment]
    deltas = []
    for key, v in inc["kpis"].items():
        b = base["kpis"].get(key)
        if v is None and b is None:
            continue
        if b is None or v is None or abs(v - b) > 1e-9 * max(1.0, abs(b)):
            sc = scale.get(key[0]) or 0.0
            rel = (v - b) / abs(b) if (b is not None and v is not None and abs(b) > max(1e-12, NEAR_ZERO * sc)) else None
            deltas.append({"kpi_id": key[0], "date_day": key[1], "baseline": b, "incident": v,
                           "abs_change": (v - b) if (b is not None and v is not None) else None, "rel_change": rel})
    by_kpi: dict[str, dict] = {}
    for d in deltas:
        u = units.get(d["kpi_id"], "")
        e = by_kpi.setdefault(d["kpi_id"], {"days_changed": 0, "first_day": d["date_day"], "unit": u,
                                            "max_abs_change": 0.0, "max_rel_change": None, "missing_days": 0})
        e["days_changed"] += 1
        if d["abs_change"] is None:
            e["missing_days"] += 1          # valeur présente d'un côté seulement (ex. KPI non calculable ce jour)
        e["first_day"] = min(e["first_day"], d["date_day"])
        if d["abs_change"] is not None and abs(d["abs_change"]) > abs(e["max_abs_change"]):
            e["max_abs_change"] = d["abs_change"]
        if d["rel_change"] is not None and (e["max_rel_change"] is None or abs(d["rel_change"]) > abs(e["max_rel_change"])):
            e["max_rel_change"] = d["rel_change"]
    for e in by_kpi.values():
        e["max_abs_change_label"] = (_fmt_abs(e["max_abs_change"], e["unit"]) if e["max_abs_change"] or not e["missing_days"]
                                     else f"valeur absente ou apparue ({e['missing_days']} j)")
        e["max_rel_change_label"] = (_rel_label(e["max_rel_change"]) if e["max_rel_change"] is not None or not e["missing_days"]
                                     or e["max_abs_change"] else "—")
        e["rel_capped"] = e["max_rel_change"] is not None and abs(e["max_rel_change"]) > REL_CAP
        if e["rel_capped"]:
            e["max_rel_change"] = REL_CAP if e["max_rel_change"] > 0 else -REL_CAP
    return {"detected_by": sorted(detected, key=lambda x: (x["status"] != "échec", x["check_id"])),
            "kpi_effects": by_kpi,
            "kpi_deltas_sample": sorted(deltas, key=lambda d: -abs(d["abs_change"] or 0) / max(1e-12, scale.get(d["kpi_id"]) or 1))[:20],
            "reconciliation_divergent": inc["divergent"]}


def neutral_symptoms(sym: dict) -> dict:
    """Symptômes d'analyste, sans rien qui nomme la cause : quel contrôle, quelle table, quelle ampleur.

    Retirés : le texte explicatif des contrôles (« erreur d'unité… »), les messages d'ingestion
    (« colonne disparue… »), la vue du lendemain propre à un seul type d'incident.
    """
    def chk(d):
        base = d.get("baseline_failing_rows")
        ampl = (f"{d['failing_rows']} ligne(s) en anomalie, contre {base} dans la référence" if base is not None
                else f"{d['failing_rows']} ligne(s) en anomalie (contrôle réussi dans la référence)")
        return {"check_id": d["check_id"], "family": d.get("kind"), "table": d.get("table"), "status": d["status"],
                "failing_rows": d["failing_rows"], "baseline_failing_rows": base, "magnitude": ampl}
    ing = {s: {k: v.get(k) for k in ("rows", "duplicates", "late", "quarantined")}
           for s, v in (sym.get("build", {}).get("ingestion") or {}).items()}
    return {"incident_id": sym["incident_id"], "run_id": sym["run_id"], "created_at": sym["created_at"], "hidden": True,
            "question": "Une anomalie s'est produite dans la chaîne de données. Quelle est sa nature, quelle table est "
                        "la première touchée, et à partir de quel jour ?",
            "build": {"build_id": sym["build"]["build_id"], "status": sym["build"]["status"],
                      "quality": sym["build"]["quality"], "ingestion": ing},
            "detected_by": [chk(d) for d in sym["detected_by"]],
            "kpi_effects": sym["kpi_effects"], "kpi_deltas_sample": sym["kpi_deltas_sample"],
            "reconciliation_divergent": sym["reconciliation_divergent"]}


def run_incident(run_dir, kind: str | None = None, day: int | None = None, *, hidden: bool = False,
                 seed: int | None = None, incident_id: str | None = None) -> dict:
    """Injecte un incident, reconstruit la plateforme du bac à sable et mesure détection et effets."""
    ri = load_run(run_dir)
    base_wh = warehouse_dir(ri.run_dir)
    if not (base_wh / "_ops" / "last_build.json").exists():
        build(ri.run_dir)
    rng = np.random.default_rng(seed if seed is not None else int(datetime.now().timestamp()))
    if kind is None:
        kind = sorted(CATALOG)[int(rng.integers(len(CATALOG)))]
    if day is None:
        day = int(rng.integers(max(1, ri.days // 3), max(2, ri.days - 4)))
    iid = incident_id or (f"enquete-{datetime.now():%Y%m%d-%H%M%S}" if hidden else f"{kind}-j{day}")
    root = ri.run_dir / "incidents" / iid
    if root.exists():
        shutil.rmtree(root)
    src = root / "sources"
    _sandbox_sources(ri.run_dir / "sources", src)
    overlay = root / "sql_overlay"
    info = apply(kind, src, ri, day, overlay)
    summary = build(ri.run_dir, sources_dir=src, wh_dir=root / "warehouse", skip_sources=True,
                    sql_overlay=overlay if overlay.exists() else None, label=f"incident {iid}")
    cmp = _compare(_snapshot(base_wh), _snapshot(root / "warehouse"))
    for sysname, ing in (summary.get("ingestion") or {}).items():       # l'ingestion détecte aussi
        if ing.get("quarantined") or ing.get("unavailable"):
            cmp["detected_by"].insert(0, {"check_id": f"ingestion.{sysname}", "kind": "ingestion", "table": f"raw.{sysname}__*",
                                          "status": "échec",
                                          "failing_rows": ing.get("quarantined") or ing.get("unavailable"),
                                          "baseline_failing_rows": 0, "detail": ing.get("status"),
                                          "schema_events": ing.get("schema_events")})
    extra = {}
    if kind == "arrivee_tardive":
        # ce que la direction voyait le lendemain matin, avec et sans incident
        b_m = build(ri.run_dir, wh_dir=root / "vue_du_lendemain_reference", skip_sources=True, until_day=day,
                    label="référence, vue du lendemain")
        i_m = build(ri.run_dir, sources_dir=src, wh_dir=root / "vue_du_lendemain", skip_sources=True, until_day=day,
                    label="incident, vue du lendemain")
        cm = _compare(_snapshot(root / "vue_du_lendemain_reference"), _snapshot(root / "vue_du_lendemain"))
        extra["vue_du_lendemain"] = {"detected_by": cm["detected_by"], "kpi_effects": cm["kpi_effects"],
                                     "kpi_deltas_sample": cm["kpi_deltas_sample"], "builds": [b_m["build_id"], i_m["build_id"]]}
    meta = CATALOG[kind]
    symptoms = {"incident_id": iid, "run_id": ri.run_id, "created_at": now_iso(), "hidden": hidden,
                "build": {"build_id": summary["build_id"], "status": summary["status"], "seconds": summary["seconds"],
                          "ingestion": summary["ingestion"], "quality": summary["quality"]},
                **cmp, **extra}
    answer = {"incident_id": iid, "kind": kind, "name": meta["name"], "system": meta["system"], "day": day,
              "date": info["date"], "what": meta["what"], "mechanism": meta["mechanism"],
              "expected_detection": meta["expected_detection"], "expected_kpis": meta["kpis"], "injection": info}
    if hidden:
        # les symptômes complets restent dans le corrigé ; l'énoncé ne garde que ce qu'un analyste observerait
        write_json(root / "enquete.json", neutral_symptoms(symptoms))
        write_json(root / "corrige.json", {**answer, "full_symptoms": symptoms})
        return {"incident_id": iid, "enquete": read_json(root / "enquete.json"), "corrige_path": str(root / "corrige.json")}
    report = {**symptoms, "answer": answer}
    write_json(root / "incident.json", report)
    return report


def list_incidents(run_dir) -> list[dict]:
    """Incidents joués. Une enquête non close ne montre ni sa nature, ni ses contrôles, ni ses KPI."""
    from .investigations import state
    ri = load_run(run_dir)
    d0 = ri.run_dir / "incidents"
    out = []
    for d in sorted(d0.glob("*")) if d0.exists() else []:
        r = read_json(d / "incident.json")
        if r:
            out.append({"incident_id": d.name, "hidden": False, "created_at": r.get("created_at"),
                        "kind": (r.get("answer") or {}).get("kind"),
                        "detected_by": [x["check_id"] for x in r.get("detected_by", [])], "kpis": list(r.get("kpi_effects", {}))})
            continue
        e = read_json(d / "enquete.json")
        if e:
            st = state(d)
            closed = st["status"] != "en_cours"
            c = (read_json(d / "corrige.json") or {}) if closed else {}
            out.append({"incident_id": d.name, "hidden": True, "created_at": e.get("created_at"), "status": st["status"],
                        "attempts": len(st["attempts"]), "kind": c.get("kind") if closed else None,
                        "symptoms": len(e.get("detected_by", [])) if closed else None})
    return out
