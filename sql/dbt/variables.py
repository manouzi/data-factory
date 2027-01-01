"""Variables dbt d'un run (dates simulées, taux de possession du stock), au format JSON."""
import json
import sys
from datetime import timedelta

from datafactory.platform.common import load_run
from datafactory.sim.engine import HOLDING_RATE_YEAR

r = load_run(f"runs/{sys.argv[1]}")
print(json.dumps({"start_date": r.start.date().isoformat(), "end_date": (r.start + timedelta(days=r.days)).date().isoformat(),
                  "holding_rate": (r.manifest.get("params") or {}).get("holding_rate") or HOLDING_RATE_YEAR}))
