"""Laboratoire en ligne de commande.

  uv run python -m datafactory.lab list
  uv run python -m datafactory.lab run goulot --seed 42 --replications 5 --param demand_uplift=40
  uv run python -m datafactory.lab report <result_id>
  uv run python -m datafactory.lab portal           # pages du portail à partir des résultats réels
  uv run python -m datafactory.lab bench            # temps de calcul du moteur (30/90/365 j)
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import time


def main(argv=None):
    ap = argparse.ArgumentParser(prog="datafactory.lab")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("list")
    r = sp.add_parser("run")
    r.add_argument("experiment")
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--replications", type=int)
    r.add_argument("--profile")
    r.add_argument("--param", action="append", default=[])
    r.add_argument("--prediction")
    r.add_argument("--report", action="store_true", help="écrire aussi le rapport HTML")
    rp = sp.add_parser("report")
    rp.add_argument("result_id")
    sp.add_parser("portal", help="générer web/portal/laboratoire/ à partir des résultats réels")
    ic = sp.add_parser("incident", help="jouer un incident et mesurer sa propagation")
    ic.add_argument("kind")
    ic.add_argument("--target")
    ic.add_argument("--start-day", type=int, default=14)
    ic.add_argument("--hours", type=float)
    ic.add_argument("--magnitude", type=float)
    ic.add_argument("--days", type=int, default=45)
    ic.add_argument("--seed", type=int, default=42)
    ic.add_argument("--profile", default="decouverte")
    b = sp.add_parser("bench")
    b.add_argument("--days", type=int, nargs="*", default=[30, 90])
    b.add_argument("--profile", default="standard")
    a = ap.parse_args(argv)

    if a.cmd == "list":
        from .experiments import list_experiments
        for e in list_experiments():
            print(f"{e['number']}  {e['id']:22s} {e['title']}")
    elif a.cmd == "run":
        from .experiments import get
        params = {}
        for kv in a.param:
            k, _, v = kv.partition("=")
            params[k] = json.loads(v)
        t = time.time()
        res = get(a.experiment).run(params, a.replications, a.seed, a.prediction, profile=a.profile,
                                    progress=lambda k, n: print(f"\r  simulations {k}/{n}", end="", flush=True))
        print(f"\nrésultat {res['result_id']} ({time.time() - t:.1f} s ; {res['timings']})")
        for o in res["observations"]:
            print(" •", o)
        if a.report:
            from .report import write_report
            print("rapport :", write_report(res))
    elif a.cmd == "report":
        from .report import write_report
        from .runner import load_result
        print(write_report(load_result(a.result_id)))
    elif a.cmd == "portal":
        from .portal import build
        for p in build():
            print(p)
    elif a.cmd == "incident":
        from .incidents import run_incident
        spec = {k: v for k, v in {"kind": a.kind, "target": a.target, "start_day": a.start_day, "hours": a.hours,
                                  "magnitude": a.magnitude}.items() if v is not None}
        res = run_incident(spec, days=a.days, seed=a.seed, profile=a.profile)
        print(f"résultat {res['result_id']} ({res['timings']})")
        for o in res["observations"]:
            print(" •", o)
    elif a.cmd == "bench":
        from ..sim.engine import Simulation
        for d in a.days:
            t0, c0 = time.perf_counter(), time.process_time()
            s = Simulation({"profile": a.profile, "seed": 42})
            s.run_days(d)
            print(f"{a.profile} {d} j : {time.perf_counter() - t0:.1f} s écoulées, {time.process_time() - c0:.1f} s CPU, "
                  f"{len(s.orders)} commandes, {len(s.events)} événements, "
                  f"mémoire max {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} Mio")
            del s


if __name__ == "__main__":
    sys.exit(main())
