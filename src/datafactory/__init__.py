"""Data Factory — laboratoire d'ingénierie et de pensée systémique.

Commandes : `uv run datafactory --help`.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

DEFAULT_PORT = 8470


def _parse_set(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def cmd_run(a):
    from .sim.engine import Simulation
    from .sim.export import save_run
    over = {"profile": a.profile, "seed": a.seed, "days": a.days, **_parse_set(a.set)}
    if a.scenario:
        over.update(json.loads(open(a.scenario, encoding="utf-8").read()))
    t = time.time()
    sim = Simulation(over)
    sim.run_days(over["days"], progress=(lambda d: print(f"\r  jour {d}/{over['days']}", end="", flush=True)))
    print()
    d = save_run(sim, a.id, label=a.label or "")
    last = sim.daily[-7:]
    otd = sum(r["on_time"] for r in last) / max(1, sum(r["delivered"] for r in last))
    print(f"run {d.name} : {len(sim.orders)} commandes, {len(sim.events)} événements, "
          f"{time.time() - t:.1f} s — ponctualité 7 derniers jours {otd:.1%}")
    if a.platform:
        from .platform import build
        build.build(d)
        print("plateforme data construite")
    return d


def cmd_runs(a):
    from .sim.export import list_runs
    for m in list_runs():
        print(f"{m['run_id']:40s} {m.get('label', ''):24s} {m['simulated_days']:4d} j  {m['counts']['orders']:8d} cmd  seed={m['seed']}")


def cmd_serve(a):
    import uvicorn
    host = "127.0.0.1"  # jamais exposé hors de la machine
    print(f"Data Factory : http://{host}:{a.port}/  (Ctrl+C pour arrêter proprement)")
    uvicorn.run("datafactory.api.app:app", host=host, port=a.port, log_level="warning")


def main(argv=None):
    p = argparse.ArgumentParser(prog="datafactory", description="Data Factory — entreprise virtuelle Ostral")
    sp = p.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run", help="simuler N jours et enregistrer un run")
    r.add_argument("--days", type=int, default=30)
    r.add_argument("--profile", default="standard", choices=["decouverte", "standard", "avance"])
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--set", action="append", help="surcharge de paramètre, ex. demand_multiplier=1.3")
    r.add_argument("--scenario", help="fichier JSON de paramètres")
    r.add_argument("--id")
    r.add_argument("--label")
    r.add_argument("--platform", action="store_true", help="construire aussi la plateforme data")
    r.set_defaults(fn=cmd_run)
    sp.add_parser("runs", help="lister les runs").set_defaults(fn=cmd_runs)
    s = sp.add_parser("serve", help="lancer le centre de contrôle (127.0.0.1)")
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    s.set_defaults(fn=cmd_serve)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
