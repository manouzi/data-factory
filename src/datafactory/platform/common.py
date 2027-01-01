"""Constantes et utilitaires partagés par la plateforme data."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from ..sim.model import ROOT

SQL_DIR = ROOT / "sql"
PLATFORM_DIR = Path(__file__).resolve().parent

# Heure d'Ilvane : UTC+1, sans heure d'été (choix de modélisation documenté dans docs/formats/sources.md).
# Le simulateur produit des horodatages « naïfs » en heure locale ; certaines sources parlent en UTC.
LOCAL_UTC_OFFSET = timedelta(hours=1)
DUCKDB_LOCAL_TZ = "Etc/GMT-1"          # convention POSIX inversée : Etc/GMT-1 = UTC+1

# Lot nocturne : chaque nuit à 06:30, la plateforme extrait tout ce qui est disponible.
BATCH_TIME = timedelta(hours=6, minutes=30)

# Codification des sites dans le WMS (différente de celle du reste du SI : c'est voulu).
SITE_CODES = {"W-BRV": "BRV01", "W-PSG": "PSG01", "W-CLM": "CLM01"}

FORMAT_EXPORT = "datafactory.export/1"
PLATFORM_VERSION = "1.0.0"


@dataclass
class RunInfo:
    run_dir: Path
    manifest: dict

    @property
    def run_id(self) -> str:
        return self.manifest["run_id"]

    @property
    def start(self) -> datetime:
        return datetime.combine(date.fromisoformat(self.manifest["start_date"]), datetime.min.time())

    @property
    def end(self) -> datetime:
        return self.start + timedelta(hours=int(self.manifest["simulated_hours"]))

    @property
    def days(self) -> int:
        return int(self.manifest["simulated_hours"]) // 24

    @property
    def seed(self) -> int:
        return int(self.manifest.get("seed", 42))

    def day_date(self, d: int) -> date:
        return (self.start + timedelta(days=d)).date()

    def cutoff(self, batch: int) -> datetime:
        """Heure d'extraction du lot n° `batch` (0 = nuit qui suit le jour 0)."""
        return self.start + timedelta(days=batch + 1) + BATCH_TIME

    def truth(self, name: str) -> pl.DataFrame:
        return pl.read_parquet(self.run_dir / "truth" / f"{name}.parquet")


def load_run(run_dir: Path | str) -> RunInfo:
    run_dir = Path(run_dir)
    if not run_dir.is_absolute() and not run_dir.exists():
        run_dir = ROOT / "runs" / run_dir
    m = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    return RunInfo(run_dir, m)


def sha(text: str, n: int = 16) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:n]


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file()) if Path(path).exists() else 0


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


_JSONL_LOCK = threading.Lock()


def append_jsonl(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _JSONL_LOCK, open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


@contextmanager
def timer():
    t = {"start": time.perf_counter()}
    yield t
    t["seconds"] = time.perf_counter() - t["start"]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
