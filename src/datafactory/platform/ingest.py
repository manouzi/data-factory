"""Ingestion : des systèmes sources vers la couche brute (``warehouse/raw``).

Principe : la plateforme rejoue les **lots nocturnes** qu'elle aurait exécutés
pendant la vie du run. Le lot n° k s'exécute à 06:30 le lendemain du jour k et
n'extrait que ce qui était *disponible* à cette heure-là (``common.RunInfo.cutoff``).
Le lot 0 est le **chargement initial** (aucun filigrane) ; les suivants sont
**incrémentaux**.

Pour chaque source, un *connecteur* sait :
  - ce qui est nouveau depuis le dernier lot (filigrane, LSN, liste de fichiers) ;
  - écrire un fichier brut **immuable** par lot (``batch=NNNN.parquet``) avec des
    métadonnées d'ingestion (_batch_id, _ingested_at, _source_file, _source_row) ;
  - détecter les doublons (clé naturelle déjà vue), les arrivées tardives
    (horodatage métier antérieur au lot précédent) et les changements de schéma.

Politique de schéma : une colonne **ajoutée** est acceptée (évolution additive,
consignée) ; une colonne **disparue ou renommée** met le lot en **quarantaine**
(``raw/_quarantine``) et bloque la source sans avancer son filigrane : mieux vaut
une donnée en retard qu'une donnée fausse.

Reprise : l'état de chaque source (``_state/<source>.json``) n'est validé qu'après
l'écriture atomique du fichier du lot. Un lot interrompu est simplement rejoué :
le nom du fichier étant déterministe, la reprise est **idempotente**.
"""
from __future__ import annotations

import gzip
import json
import os
import sqlite3
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from .common import RunInfo, append_jsonl, file_sha, read_json, timer, write_json
from .sources import CrmApiSimulator, file_available_at

SYSTEM_ORDER = ["oms", "wms", "erp", "crm", "tms", "hdk", "fin", "app"]

# clé naturelle (détection des doublons) et horodatage métier (détection des retards) par jeu de données
DATASETS = {
    "oms/cdc_orders": {"key": ["lsn"], "time": "commit_ts"},
    "oms/cdc_order_lines": {"key": ["lsn"], "time": "commit_ts"},
    "wms/sites": {"key": None, "time": None},
    "wms/stock_movements": {"key": ["movement_id"], "time": "moved_at"},
    "wms/pick_tasks": {"key": ["task_id", "updated_at"], "time": "updated_at"},
    "erp/items": {"key": None, "time": None},
    "erp/suppliers": {"key": None, "time": None},
    "erp/channels": {"key": None, "time": None},
    "erp/purchase_orders": {"key": None, "time": None},
    "erp/po_lines": {"key": ["num_commande", "ligne"], "time": None},
    "erp/credit_notes": {"key": ["num_avoir"], "time": None},
    "erp/gl_entries": {"key": ["date_piece", "compte", "centre_cout"], "time": None},
    "crm/customers": {"key": ["id", "updated_at"], "time": None},
    "crm/satisfaction": {"key": ["customer_id", "computed_at"], "time": None},
    "tms/tracking_events": {"key": ["tracking_no", "event", "event_time"], "time": "event_time"},
    "hdk/tickets": {"key": None, "time": None},
    "fin/targets": {"key": None, "time": None},
    "app/events": {"key": ["event_id"], "time": "occurred_at"},
}

ERP_PREFIX = {"articles": "items", "ca_lignes": "po_lines", "ca": "purchase_orders", "avoirs": "credit_notes",
              "ecritures": "gl_entries", "fournisseurs": "suppliers", "canaux": "channels"}


class SourceInterrupted(RuntimeError):
    """Interruption simulée d'un lot (démonstration de la reprise)."""


@dataclass
class Extract:
    dataset: str
    df: pl.DataFrame | None = None
    pages: list | None = None            # réponses JSON brutes (CRM)
    files: list = field(default_factory=list)
    note: str = ""


# ------------------------------------------------------------------ connecteurs
def _sqlite_query(db: Path, sql: str, params=()) -> pl.DataFrame:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        cur = con.execute(sql, params)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    finally:
        con.close()
    if not rows:
        return pl.DataFrame({c: [] for c in cols}, schema={c: pl.Utf8 for c in cols})
    return pl.DataFrame(rows, schema=cols, orient="row", infer_schema_length=None)


def _ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def extract_oms(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    out = []
    for tbl in ("cdc_orders", "cdc_order_lines"):
        wm = st["wm"].get(tbl, 0)
        df = _sqlite_query(src / "oms" / "oms.sqlite", f"SELECT * FROM {tbl} WHERE lsn > ? AND commit_ts <= ? ORDER BY lsn",
                           (wm, _ts(cutoff)))
        e = Extract(tbl, df, files=["oms.sqlite"])
        if df.height:
            e.note = f"LSN {df['lsn'].min()}→{df['lsn'].max()}"
            st["wm"][tbl] = int(df["lsn"].max())
        out.append(e)
    return out


def extract_wms(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    db = src / "wms" / "wms.sqlite"
    out = []
    sites = _sqlite_query(db, "SELECT * FROM sites ORDER BY site_code")
    h = str(hash(tuple(sites.iter_rows())))
    if st["wm"].get("sites_hash") != h:
        out.append(Extract("sites", sites, files=["wms.sqlite"], note="instantané complet"))
        st["wm"]["sites_hash"] = h
    wm = st["wm"].get("stock_movements", 0)
    mv = _sqlite_query(db, "SELECT * FROM stock_movements WHERE movement_id > ? AND recorded_at <= ? ORDER BY movement_id",
                       (wm, _ts(cutoff)))
    if mv.height:
        st["wm"]["stock_movements"] = int(mv["movement_id"].max())
    out.append(Extract("stock_movements", mv, files=["wms.sqlite"]))
    # tâches de préparation : la base WMS est interrogée « à l'heure du lot » (état à cet instant)
    wmu = st["wm"].get("pick_tasks", "")
    c = _ts(cutoff)
    tasks = _sqlite_query(db, """
        SELECT * FROM (
          SELECT task_id, order_ref, site_code, n_lines, units, created_at,
                 CASE WHEN completed_at <= :c THEN completed_at END AS completed_at,
                 CASE WHEN completed_at <= :c THEN 'TERMINEE' ELSE 'A_PREPARER' END AS status,
                 CASE WHEN completed_at <= :c THEN completed_at ELSE created_at END AS updated_at
          FROM pick_tasks WHERE created_at <= :c)
        WHERE updated_at > :wm ORDER BY updated_at, task_id""", {"c": c, "wm": wmu})
    if tasks.height:
        st["wm"]["pick_tasks"] = tasks["updated_at"].max()
    out.append(Extract("pick_tasks", tasks, files=["wms.sqlite"], note=f"updated_at > '{wmu}'"))
    return out


_DELAYS: dict[str, dict] = {}


def _delays(root: Path) -> dict:
    """Retards de publication injectés par un incident (sources/_delays.json : chemin → heures)."""
    base = Path(str(root).split("/sources/", 1)[0] + "/sources") if "/sources/" in str(root) else root
    key = str(base)
    if key not in _DELAYS:
        p = base / "_delays.json"
        _DELAYS[key] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return _DELAYS[key]


def _new_files(system: str, root: Path, pattern: str, st: dict, cutoff: datetime, ri: RunInfo, reload_on_change=False):
    seen = st.setdefault("files", {})
    res = []
    delays = _delays(root)
    for p in sorted(root.glob(pattern)):
        rel = str(p).split("/sources/", 1)[-1]
        if file_available_at(system, p, ri) + timedelta(hours=delays.get(rel, 0)) > cutoff:
            continue
        sig = file_sha(p) if reload_on_change else "1"
        if rel in seen and seen[rel] == sig:
            continue
        res.append((rel, p, sig))
    return res


def _read_csv(p: Path, sep: str) -> pl.DataFrame:
    df = pl.read_csv(p, separator=sep, infer_schema=False, encoding="utf8")
    return df.rename({c: c.lstrip("\ufeff") for c in df.columns})


def _files_extract(dataset: str, files, reader) -> Extract:
    frames = []
    for rel, p, _ in files:
        df = reader(p)
        frames.append(df.with_columns(pl.lit(rel).alias("_source_file"),
                                      pl.int_range(1, df.height + 1, dtype=pl.Int64).alias("_source_row")))
    df = pl.concat(frames, how="diagonal_relaxed") if frames else None
    return Extract(dataset, df, files=[f[0] for f in files])


def extract_erp(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    root = src / "erp"
    groups: dict[str, list] = {}
    for sub, pat, reload_ in (("articles", "*.csv", False), ("achats", "*.csv", False), ("avoirs", "*.csv", False),
                              ("ecritures", "*.csv", False), ("referentiels", "*.csv", True)):
        for f in _new_files("erp", root / sub, pat, st, cutoff, ri, reload_on_change=reload_):
            stem = f[1].stem
            prefix = "ca_lignes" if stem.startswith("ca_lignes") else stem.rsplit("_", 1)[0] if "_" in stem else stem
            groups.setdefault(ERP_PREFIX[prefix], []).append(f)
    out = []
    for ds, files in groups.items():
        e = _files_extract(ds, files, lambda p: _read_csv(p, ";"))
        e._commit = [(f[0], f[2]) for f in files]  # type: ignore[attr-defined]
        out.append(e)
    return out


def extract_tms(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    files = _new_files("tms", src / "tms", "RAVEL_*.csv", st, cutoff, ri)
    e = _files_extract("tracking_events", files, lambda p: _read_csv(p, ","))
    e._commit = [(f[0], f[2]) for f in files]  # type: ignore[attr-defined]
    return [e]


def extract_hdk(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    files = _new_files("hdk", src / "hdk", "export_tickets_*.csv", st, cutoff, ri)
    e = _files_extract("tickets", files, lambda p: _read_csv(p, ";"))
    e._commit = [(f[0], f[2]) for f in files]  # type: ignore[attr-defined]
    return [e]


def _read_xlsx(p: Path) -> pl.DataFrame:
    from openpyxl import load_workbook
    wb = load_workbook(p, read_only=True, data_only=True)
    rows = []
    for ws in wb.worksheets:
        for i, r in enumerate(ws.iter_rows(values_only=True), start=1):
            vals = ["" if v is None else str(v) for v in r]
            if not any(vals):
                continue
            vals = (vals + [""] * 8)[:8]
            rows.append({"sheet": ws.title, "excel_row": i, **{chr(65 + k): (v or None) for k, v in enumerate(vals)}})
    wb.close()
    return pl.DataFrame(rows, infer_schema_length=None).with_columns(pl.col("excel_row").cast(pl.Int64))


def extract_fin(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    files = _new_files("fin", src / "fin", "*.xlsx", st, cutoff, ri, reload_on_change=True)
    e = _files_extract("targets", files, _read_xlsx)
    e.note = "rechargement complet (empreinte du fichier modifiée)" if files else ""
    e._commit = [(f[0], f[2]) for f in files]  # type: ignore[attr-defined]
    return [e]


_EVENT_SCHEMA = {"event_id": pl.Int64, "occurred_at": pl.Utf8, "type": pl.Utf8, "entity": pl.Utf8,
                 "entity_id": pl.Utf8, "dept": pl.Utf8, "app": pl.Utf8, "cause_id": pl.Int64}


def _read_events(p: Path) -> pl.DataFrame:
    """Fichier JSONL horaire → une ligne par événement ; `payload` (schéma variable) est conservé en texte JSON.

    Lecture vectorisée : les champs d'enveloppe sont décodés par Polars, le document `payload` est extrait
    tel quel (le dernier membre de l'objet, par convention du bus d'événements) puis validé par DuckDB au staging.
    """
    with gzip.open(p, "rt", encoding="utf-8") as f:
        lines = pl.Series("line", [x for x in f.read().split("\n") if x.strip()], dtype=pl.Utf8)
    if not len(lines):
        return pl.DataFrame()
    df = pl.DataFrame(lines)
    env = df.select(pl.col("line").str.json_decode(pl.Struct(_EVENT_SCHEMA)).alias("e")).unnest("e")
    payload = df.select(pl.col("line").str.extract(r'"payload"\s*:\s*(.*)\}\s*$', 1).alias("payload"))
    return pl.concat([env, payload], how="horizontal")


def extract_app(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    files = _new_files("app", src / "app" / "events", "*/*.jsonl.gz", st, cutoff, ri)
    e = _files_extract("events", files, _read_events)
    e._commit = [(f[0], f[2]) for f in files]  # type: ignore[attr-defined]
    return [e]


def extract_crm(src: Path, st: dict, cutoff: datetime, ri: RunInfo) -> list[Extract]:
    api = CrmApiSimulator(src / "crm")
    out = []
    for ds, path, wm_key in (("customers", "/v2/customers", "customers"), ("satisfaction", "/v2/satisfaction", None)):
        params = {"limit": 500}
        if wm_key and st["wm"].get(wm_key):
            params["updated_since"] = st["wm"][wm_key]
        pages, cursor, n = [], 0, 0
        while cursor is not None:
            params["cursor"] = cursor
            status, body = api.get(path, params, now=cutoff)
            pages.append({"request": {"path": path, "params": dict(params)}, "status": status, "response": body})
            if status != 200:
                raise ConnectionError(f"CRM {path} : HTTP {status} ({body.get('error')})")
            n += len(body["data"])
            cursor = body["paging"]["next_cursor"]
        if ds == "satisfaction" and st["wm"].get("satisfaction_total") == n:
            continue                                            # instantané déjà chargé
        if ds == "satisfaction":
            st["wm"]["satisfaction_total"] = n
            if n == 0 and st.get("schemas", {}).get("crm/satisfaction"):
                continue
        recs = [r for pg in pages for r in pg["response"]["data"]]
        if wm_key and recs:
            st["wm"][wm_key] = max(r.get("updated_at") or "" for r in recs)
        e = Extract(ds, pages=pages, note=f"{len(pages)} page(s), {n} fiche(s)" + (f", depuis {params.get('updated_since')}" if params.get("updated_since") else ""))
        e.df = pl.DataFrame(recs, infer_schema_length=None) if recs else pl.DataFrame()
        out.append(e)
    return out


_PROC_SLOTS = threading.BoundedSemaphore(int(os.environ.get("DATAFACTORY_INGEST_PROCESSES", "4")) or 1)


def ingest_in_process(run_dir: str, wh: str, src: str, system: str, fail_at: int | None, until_batch: int | None) -> dict:
    """Ingère une source dans un processus Python distinct (4 à la fois au plus).

    Aucun état partagé en mémoire (états et journaux dans des fichiers distincts par source) : les
    processus contournent le verrou global de Python. Lancement par `python -m` plutôt que par
    multiprocessing : aucun risque de réexécuter le script appelant dans les processus fils.
    """
    args = json.dumps({"run_dir": run_dir, "wh": wh, "src": src, "system": system, "fail_at": fail_at, "until": until_batch})
    with _PROC_SLOTS:
        p = subprocess.run([sys.executable, "-m", "datafactory.platform.ingest", args], capture_output=True, text=True)
    if p.returncode == 3:
        raise SourceInterrupted(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "interruption simulée")
    if p.returncode != 0:
        raise RuntimeError(f"ingestion {system} : processus en échec ({p.returncode}) : {p.stderr.strip()[-1500:]}")
    return json.loads(p.stdout.strip().splitlines()[-1])


def _main(argv: list[str]) -> int:
    from .common import load_run
    a = json.loads(argv[0])
    try:
        r = Ingestor(load_run(a["run_dir"]), Path(a["wh"]), Path(a["src"])).ingest_system(
            a["system"], fail_at=a["fail_at"], until_batch=a["until"])
    except SourceInterrupted as exc:
        print(str(exc), file=sys.stderr)
        return 3
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0


CONNECTORS = {"oms": extract_oms, "wms": extract_wms, "erp": extract_erp, "crm": extract_crm, "tms": extract_tms,
              "hdk": extract_hdk, "fin": extract_fin, "app": extract_app}


def _late_count(ds: str, df: pl.DataFrame, tcol: str, prev_cutoff: datetime | None) -> int:
    """Arrivées tardives : enregistrements publiés après la partition à laquelle ils appartiennent."""
    t = pl.col(tcol).str.slice(0, 16).str.replace("T", " ")
    if ds == "app/events":      # fichier horaire : l'événement devrait être dans le fichier de son heure
        part = pl.col("_source_file").str.extract(r"(\d{4}-\d{2}-\d{2})/(\d{2})", 1) + " " + \
            pl.col("_source_file").str.extract(r"/(\d{2})\.jsonl", 1)
        return int(df.select((t.str.slice(0, 13) < part).sum()).item())
    if ds == "tms/tracking_events":  # fichier quotidien : le scan devrait être dans le fichier de son jour
        part = pl.col("_source_file").str.extract(r"RAVEL_(\d{8})", 1)
        return int(df.select((t.str.slice(0, 10).str.replace_all("-", "") < part).sum()).item())
    if prev_cutoff is None:
        return 0
    return int(df.select((t < prev_cutoff.strftime("%Y-%m-%d %H:%M")).sum()).item())


# ------------------------------------------------------------------ moteur d'ingestion
class Ingestor:
    def __init__(self, ri: RunInfo, wh: Path, sources_dir: Path | None = None):
        self.ri = ri
        self.wh = Path(wh)
        self.src = Path(sources_dir or ri.run_dir / "sources")
        self.raw = self.wh / "raw"
        self.state_dir = self.wh / "_state"
        self.log_path = self.state_dir / "ingest_log.jsonl"
        self._seen: dict[str, set] = {}

    # -- état
    def state(self, system: str) -> dict:
        return read_json(self.state_dir / f"{system}.json", None) or {
            "system": system, "last_batch": -1, "wm": {}, "files": {}, "schemas": {}, "status": "jamais chargé"}

    def save_state(self, system: str, st: dict) -> None:
        write_json(self.state_dir / f"{system}.json", st)

    def _seen_keys(self, ds: str, last_batch: int) -> set:
        if ds not in self._seen:
            key = DATASETS[ds]["key"]
            s = set()
            d = self.raw / ds
            if key and d.exists():
                files = [f for f in sorted(d.glob("batch=*.parquet")) if int(f.stem.split("=")[1]) <= last_batch]
                if files:
                    df = pl.concat([pl.read_parquet(f, columns=key) for f in files], how="vertical_relaxed")
                    s = set(df.select(pl.concat_str([pl.col(k).cast(pl.Utf8) for k in key], separator="|")).to_series().to_list())
            self._seen[ds] = s
        return self._seen[ds]

    # -- un lot pour une source
    def run_batch(self, system: str, b: int, st: dict, fail: bool = False) -> list[dict]:
        cutoff = self.ri.cutoff(b)
        ingested_at = cutoff
        prev_cutoff = self.ri.cutoff(b - 1) if b > 0 else None
        logs = []
        with timer() as t:
            try:
                extracts = CONNECTORS[system](self.src, st, cutoff, self.ri)
            except ConnectionError as exc:
                rec = {"system": system, "batch": b, "cutoff": cutoff.isoformat(), "dataset": "*", "status": "source_indisponible",
                       "error": str(exc), "rows": 0}
                append_jsonl(self.log_path, rec)
                st["status"] = "source indisponible"
                return [rec]
        for e in extracts:
            ds = f"{system}/{e.dataset}"
            df = e.df if e.df is not None else pl.DataFrame()
            rec = {"system": system, "batch": b, "cutoff": cutoff.isoformat(), "dataset": ds, "rows": df.height,
                   "files": len(e.files), "note": e.note, "status": "ok", "duplicates": 0, "late": 0, "schema": "stable"}
            cols = [c for c in df.columns if not c.startswith("_")]
            known = st["schemas"].get(ds)
            if df.height == 0 and e.pages is None:
                logs.append(rec)
                continue
            if df.height == 0 and known:
                logs.append(rec)
                continue
            if known is None:
                if df.height:
                    st["schemas"][ds] = cols
                    rec["schema"] = "enregistré"
            else:
                added = [c for c in cols if c not in known]
                removed = [c for c in known if c not in cols]
                if removed:
                    rec.update(status="quarantaine", schema=f"colonnes disparues : {removed}" + (f" ; nouvelles : {added}" if added else ""))
                    self._write(self.raw / "_quarantine" / ds, b, df, e, ingested_at)
                    st["status"] = f"bloquée : changement de schéma sur {ds}"
                    st["blocked"] = True
                    logs.append(rec)
                    append_jsonl(self.log_path, rec)
                    continue
                if added:
                    rec["schema"] = f"évolution additive acceptée : {added}"
                    st["schemas"][ds] = known + added
            # doublons et retards
            info = DATASETS.get(ds, {})
            if info.get("key") and df.height:
                keys = df.select(pl.concat_str([pl.col(k).cast(pl.Utf8) for k in info["key"]], separator="|")).to_series().to_list()
                seen = self._seen_keys(ds, st["last_batch"])
                dup = 0
                for k in keys:
                    if k in seen:
                        dup += 1
                    else:
                        seen.add(k)
                rec["duplicates"] = dup
            if info.get("time") and df.height:
                rec["late"] = _late_count(ds, df, info["time"], prev_cutoff)
            self._write(self.raw / ds, b, df, e, ingested_at)
            if fail:
                raise SourceInterrupted(f"interruption simulée après l'écriture de {ds}, lot {b}")
            for rel, sig in getattr(e, "_commit", []):
                st["files"][rel] = sig
            logs.append(rec)
        st["last_batch"] = b
        st["last_cutoff"] = cutoff.isoformat()
        if not st.get("blocked"):
            st["status"] = "à jour"
        for r in logs:
            r["seconds"] = round(t["seconds"] / max(1, len(logs)), 4)
            append_jsonl(self.log_path, r)
        return logs

    def _write(self, d: Path, b: int, df: pl.DataFrame, e: Extract, ingested_at: datetime) -> None:
        d.mkdir(parents=True, exist_ok=True)
        if e.pages is not None:
            # réponse d'API conservée telle quelle (couche brute = ce qui a été reçu)
            p = d / f"batch={b:04d}.json.gz"
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as f:
                for i, pg in enumerate(e.pages):
                    f.write(json.dumps({"_batch_id": b, "_ingested_at": ingested_at.isoformat(sep=" "), "_page": i + 1, **pg},
                                       ensure_ascii=False) + "\n")
            tmp.replace(p)
            return
        if "_source_file" not in df.columns:
            df = df.with_columns(pl.lit(e.files[0] if e.files else None, dtype=pl.Utf8).alias("_source_file"),
                                 pl.int_range(1, df.height + 1, dtype=pl.Int64).alias("_source_row"))
        df = df.with_columns([pl.col(c).cast(pl.Utf8) for c, t in df.schema.items() if t == pl.Null])
        df = df.with_columns(pl.lit(b, dtype=pl.Int32).alias("_batch_id"), pl.lit(ingested_at).alias("_ingested_at"))
        p = d / f"batch={b:04d}.parquet"
        tmp = d / f".batch={b:04d}.parquet.tmp"
        df.write_parquet(tmp)
        tmp.replace(p)

    # -- toutes les nuits d'une source
    def ingest_system(self, system: str, fail_at: int | None = None, until_batch: int | None = None) -> dict:
        st = self.state(system)
        n_batches = self.ri.days if until_batch is None else min(self.ri.days, until_batch + 1)
        start_b = st["last_batch"] + 1
        resumed = start_b > 0 and start_b < n_batches
        tot = {"system": system, "batches": 0, "rows": 0, "duplicates": 0, "late": 0, "resumed_from": start_b if resumed else None,
               "quarantined": 0, "unavailable": 0, "schema_events": []}
        for b in range(start_b, n_batches):
            logs = self.run_batch(system, b, st, fail=(fail_at == b))
            self.save_state(system, st)
            tot["batches"] += 1
            for r in logs:
                tot["rows"] += r.get("rows", 0)
                tot["duplicates"] += r.get("duplicates", 0)
                tot["late"] += r.get("late", 0)
                if r["status"] == "quarantaine":
                    tot["quarantined"] += r.get("rows", 0)
                if r["status"] == "source_indisponible":
                    tot["unavailable"] += 1
                if r.get("schema") not in ("stable", "enregistré", None):
                    tot["schema_events"].append({"batch": b, "dataset": r["dataset"], "detail": r["schema"]})
        tot["status"] = st["status"]
        tot["last_cutoff"] = st.get("last_cutoff")
        return tot


def raw_size(wh: Path) -> int:
    return sum(p.stat().st_size for p in (Path(wh) / "raw").rglob("*") if p.is_file())


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
