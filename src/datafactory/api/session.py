"""Session de simulation vivante, partagée par toutes les requêtes HTTP.

Principes
---------
* Une seule simulation « vivante » par serveur (un laboratoire personnel, pas un service multi-utilisateur).
* Toute lecture ou écriture de la simulation se fait sous un verrou (`RLock`) : les requêtes FastAPI
  synchrones tournent dans un pool de fils d'exécution, et le fil « lecture continue » avance le temps.
* « Lecture » (play) = avancer de N heures virtuelles par seconde réelle, par petits pas (0,2 s réelle).
  Si la machine ne suit pas, la vitesse atteinte est mesurée et affichée : on ne ment pas sur le débit.
* Garde-fous (CONTRATS §7) : ≤ 365 jours en profil standard et découverte, ≤ 90 jours en profil avancé.
  Sans nouvelle du navigateur pendant 90 s, la lecture se met en pause (aucun calcul inutile).
* Le journal d'événements du moteur est la seule source des animations : le front demande
  les événements « depuis le dernier identifiant reçu ».
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import Counter, defaultdict

from ..sim.engine import Simulation
from ..sim.export import RUNS, list_runs, load_snapshot, save_run
from ..sim.params import ENGINE_VERSION, PROFILES

MAX_DAYS = {"decouverte": 365, "standard": 365, "avance": 90}
IDLE_PAUSE_S = 90.0
TICK_S = 0.2
# événements rares : jamais échantillonnés, toujours transmis au navigateur
RARE_PREFIXES = ("incident.", "campaign.", "manager.", "simulation.", "po.delayed", "shipment.missed_pickup",
                 "hr.", "demand.lost")
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
JOURNEY_TYPES = {"order.backordered", "demand.lost", "campaign.started", "campaign.ended", "po.delayed", "po.arrived",
                 "ticket.opened", "manager.decision", "incident.started", "customer.churned"}
INDEXED_ENTITIES = {"order", "ticket", "purchase_order", "incident", "campaign", "warehouse", "department", "stock", "customer"}
ALL_APPS = ["OMS", "WMS", "ERP", "CRM", "TMS", "HDK", "DWH", "BI"]


class SessionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def event_dict(sim: Simulation, e: tuple, weight: int = 1) -> dict:
    eid, ts, etype, entity, entity_id, dept, app, cause, data = e
    d, m = divmod(ts, 1440)
    out = {"id": eid, "ts": ts, "at": f"{sim.date_of(d).isoformat()} {m // 60:02d}:{m % 60:02d}",
           "type": etype, "entity": entity, "entity_id": entity_id, "dept": dept, "app": app,
           "cause": cause, "data": _jsonable(data)}
    if weight != 1:
        out["weight"] = weight
    return out


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else x
    if isinstance(x, (str, int, bool)) or x is None:
        return x
    try:
        return float(x)  # numpy
    except (TypeError, ValueError):
        return str(x)


class LiveSession:
    def __init__(self):
        self.lock = threading.RLock()
        self.sim: Simulation | None = None
        self.origin: dict = {}
        self.playing = False
        self.speed = 6.0
        self.achieved = 0.0
        self.last_seen = time.time()
        self.stop_reason: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._reset_index()

    # ------------------------------------------------------------ index
    def _reset_index(self):
        self._indexed = 0
        self.by_entity: dict[str, list[int]] = defaultdict(list)
        self.tickets_of_order: dict[str, list[str]] = defaultdict(list)
        self.by_type: dict[str, list[int]] = defaultdict(list)    # types utiles aux « vies » (ruptures, campagnes…)
        self.hourly: dict[int, Counter] = {}

    def _index(self):
        """Indexe de façon incrémentale les nouveaux événements (entités, activité horaire)."""
        sim = self.sim
        ev = sim.events
        n = len(ev)
        for i in range(self._indexed, n):
            e = ev[i]
            eid, ts, etype, entity, entity_id, dept, app = e[:7]
            if entity in INDEXED_ENTITIES:
                self.by_entity[entity_id].append(eid)
            if etype in JOURNEY_TYPES:
                self.by_type[etype].append(eid)
            if etype == "ticket.opened":
                self.tickets_of_order[e[8].get("order")].append(entity_id)
            h = ts // 60
            c = self.hourly.get(h)
            if c is None:
                c = self.hourly[h] = Counter()
            c["app:" + app] += 1
            c["dept:" + dept] += 1
            c["type:" + etype] += 1
        self._indexed = n
        if len(self.hourly) > 96:
            horizon = sim.hour - 72
            for h in [h for h in self.hourly if h < horizon]:
                del self.hourly[h]

    def _activity(self, hours: int = 24) -> Counter:
        tot = Counter()
        lo = self.sim.hour - hours
        for h, c in self.hourly.items():
            if lo <= h < self.sim.hour:
                tot.update(c)
        return tot

    def event(self, eid: int) -> tuple | None:
        ev = self.sim.events
        if 1 <= eid <= len(ev) and ev[eid - 1][0] == eid:
            return ev[eid - 1]
        return None

    # ------------------------------------------------------------ cycle de vie
    def _install(self, sim: Simulation, origin: dict):
        self.sim = sim
        self.origin = origin
        self._reset_index()
        self._index()
        self.stop_reason = None

    def require(self) -> Simulation:
        if self.sim is None:
            raise SessionError(409, "Aucune simulation en cours : créez-en une (POST /api/sim/new).")
        return self.sim

    def new(self, overrides: dict | None) -> dict:
        over = {"profile": "decouverte", **(overrides or {})}
        over.pop("days", None)
        try:
            sim = Simulation(over)
        except (ValueError, KeyError) as exc:
            raise SessionError(422, f"Paramètres refusés : {exc}") from exc
        with self.lock:
            self.playing = False
            self._install(sim, {"kind": "new", "overrides": over})
        return self.state()

    @staticmethod
    def _manifest(run_id: str) -> dict:
        if not run_id or "/" in run_id or ".." in run_id or not (RUNS / run_id / "manifest.json").exists():
            raise SessionError(404, f"Run introuvable : {run_id}")
        return json.loads((RUNS / run_id / "manifest.json").read_text(encoding="utf-8"))

    def load(self, run_id: str) -> dict:
        m = self._manifest(run_id)
        if not (RUNS / run_id / "snapshot.pkl").exists():
            raise SessionError(404, f"Run sans instantané : {run_id}")
        # un instantané est l'état interne d'une version précise du moteur : le reprendre avec une autre
        # version produit une session incohérente (puis une erreur au premier pas). On refuse, et on propose
        # de relancer : une simulation = f(version, entreprise, paramètres, graine), donc reproductible.
        if m.get("engine_version") != ENGINE_VERSION:
            raise SessionError(409, f"Run produit par le moteur {m.get('engine_version')} ; le moteur actuel est "
                                    f"{ENGINE_VERSION}. Son instantané ne peut pas être repris sans fausser la "
                                    "simulation. Relancez-le avec les mêmes paramètres et la même graine.")
        sim = load_snapshot(run_id)
        with self.lock:
            self.playing = False
            self._install(sim, {"kind": "load", "run_id": run_id})
        return self.state()

    def replay(self, run_id: str, advance: bool = True) -> dict:
        """Relance un run (souvent d'une ancienne version du moteur) avec ses paramètres et sa graine, avec le
        moteur actuel, jusqu'au même jour. Les paramètres apparus depuis prennent leur valeur par défaut."""
        m = self._manifest(run_id)
        from ..sim.params import DEFAULTS
        old = m.get("params") or {}
        over = {k: v for k, v in old.items() if k in DEFAULTS and k not in ("days", "record_events")}
        dropped = sorted(k for k in old if k not in DEFAULTS)
        try:
            sim = Simulation(over)
        except (ValueError, KeyError) as exc:
            raise SessionError(422, f"Paramètres du run non relançables : {exc}") from exc
        hours = min(int(m.get("simulated_hours") or 0), 365 * 24) if advance else 0
        if hours:
            sim.run_hours(hours)
        with self.lock:
            self.playing = False
            self._install(sim, {"kind": "replay", "run_id": run_id, "engine_from": m.get("engine_version"),
                                "engine_to": ENGINE_VERSION, "dropped_params": dropped,
                                "branched": str(m.get("fingerprint", "")).endswith("-br")})
        return self.state()

    def branch(self, changes: dict) -> dict:
        _check_incidents((changes or {}).get("incidents"))
        with self.lock:
            sim = self.require()
            try:
                child = sim.branch(changes or {})
            except ValueError as exc:
                raise SessionError(422, str(exc)) from exc
            parent = {"fingerprint": sim.fingerprint, "hour": sim.hour, "origin": self.origin}
            was_playing = self.playing
            self.playing = False
            self._install(child, {"kind": "branch", "changes": changes, "parent": parent})
            self.playing = was_playing
        return self.state()

    def limit_hours(self, sim: Simulation) -> int:
        return MAX_DAYS.get(sim.params["profile"], 365) * 24

    def advance(self, hours: int) -> dict:
        hours = int(hours)
        if hours < 1 or hours > 366 * 24:
            raise SessionError(422, "Avance demandée hors bornes (1 h à 366 jours).")
        with self.lock:
            sim = self.require()
            room = self.limit_hours(sim) - sim.hour
            if room <= 0:
                raise SessionError(409, f"Limite du profil atteinte ({MAX_DAYS[sim.params['profile']]} jours).")
            sim.run_hours(min(hours, room))
            self._index()
        return self.state()

    def play(self, speed: float | None) -> dict:
        with self.lock:
            self.require()
            if speed is not None:
                if not (0.25 <= float(speed) <= 24 * 30):
                    raise SessionError(422, "Vitesse hors bornes (0,25 à 720 h virtuelles par seconde).")
                self.speed = float(speed)
            self.playing = True
            self.stop_reason = None
            self.last_seen = time.time()
        self._ensure_thread()
        return self.state()

    def set_speed(self, speed: float) -> dict:
        if not (0.25 <= float(speed) <= 24 * 30):
            raise SessionError(422, "Vitesse hors bornes (0,25 à 720 h virtuelles par seconde).")
        with self.lock:
            self.speed = float(speed)
        return self.state()

    def pause(self, reason: str | None = None) -> dict:
        with self.lock:
            self.playing = False
            self.stop_reason = reason
        return self.state()

    def _ensure_thread(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="df-lecture", daemon=True)
        self._thread.start()

    def _loop(self):
        debt = 0.0
        window: list[tuple[float, int]] = []
        while not self._stop.is_set():
            t0 = time.time()
            with self.lock:
                sim = self.sim
                if self.playing and sim is not None:
                    if t0 - self.last_seen > IDLE_PAUSE_S:
                        self.playing = False
                        self.stop_reason = "pause automatique : aucun navigateur ne suit la simulation"
                    else:
                        debt += self.speed * TICK_S
                        n = int(debt)
                        room = self.limit_hours(sim) - sim.hour
                        if room <= 0:
                            self.playing = False
                            self.stop_reason = "limite du profil atteinte"
                        elif n:
                            n = min(n, room)
                            debt -= n
                            sim.run_hours(n)
                            self._index()
                            window.append((time.time(), n))
                else:
                    debt = 0.0
                now = time.time()
                window = [(t, n) for t, n in window if now - t <= 2.0]
                self.achieved = sum(n for _, n in window) / 2.0 if self.playing else 0.0
            dt = time.time() - t0
            self._stop.wait(max(0.01, TICK_S - dt))

    def close(self):
        self._stop.set()
        with self.lock:
            self.playing = False
        if self._thread:
            self._thread.join(timeout=2)

    # ------------------------------------------------------------ lectures
    def touch(self):
        self.last_seen = time.time()

    def state(self) -> dict:
        self.touch()
        with self.lock:
            sim = self.sim
            if sim is None:
                return {"session": {"exists": False, "playing": False}, "profiles": _profiles()}
            self._index()
            p = sim.params
            day, hod = divmod(sim.hour, 24)
            summ = sim.state_summary()
            act = self._activity(24)
            last = sim.daily[-1] if sim.daily else None
            slow = {inc.get("target", "OMS") for inc in sim.incidents_active.values() if inc["kind"] == "app_slow"}
            apps = []
            for a in ALL_APPS:
                up = sim.app_up.get(a, True)
                apps.append({"id": a, "up": up, "simulated_state": a in sim.app_up,
                             "degraded": a in slow, "events_24h": act.get("app:" + a, 0)})
            whs = []
            for wid, W in sim.W.items():
                s = summ["warehouses"][wid]
                backlog_lines = sum(len(sim.orders[x].lines) - sim.orders[x].picked_lines for x in W["pick_queue"])
                cap_h = W["pick_cap"] * p["pick_capacity"].get(wid, 1.0) * sim.levers["pick"][wid]
                whs.append({"id": wid, "name": sim.whs[wid]["name"], "zone": sim.whs[wid]["zone"], **s,
                            "backlog_lines": backlog_lines, "pick_capacity_h": round(cap_h, 1),
                            "backlog_hours": round(backlog_lines / cap_h, 1) if cap_h else None,
                            "storage_util": round(s["stock_units"] / s["storage"], 4) if s["storage"] else None,
                            "pick_util_last_day": last.get("pick_util_" + wid) if last else None,
                            "carrier_capacity_d": round(W["carrier_cap"] * p["carrier_capacity"].get(wid, 1.0)),
                            "absent": round(W["absent"], 3)})
            sups = {}
            for po in sim.pos_.values():
                if po["status"] == "received":
                    continue
                s = sups.setdefault(po["supplier"], {"id": po["supplier"], "open_pos": 0, "units": 0, "delayed": 0})
                s["open_pos"] += 1
                s["units"] += po["units"]
                s["delayed"] += 1 if po.get("delay_reason") else 0
            for sid, sp in sim.suppliers.items():
                sups.setdefault(sid, {"id": sid, "open_pos": 0, "units": 0, "delayed": 0})["name"] = sp["name"]
            incidents = []
            for iid, inc in sim.incidents_active.items():
                incidents.append({**_jsonable(inc), "event_id": sim._incident_eids.get(iid),
                                  "ends_in_hours": inc["start_day"] * 24 + inc.get("start_hour", 0)
                                  + inc.get("hours", 24) - sim.hour})
            scheduled = [_jsonable(i) for i in p["incidents"]
                         if i["start_day"] * 24 + i.get("start_hour", 0) > sim.hour]
            return {
                "session": {"exists": True, "playing": self.playing, "speed": self.speed,
                            "achieved_speed": round(self.achieved, 2), "stop_reason": self.stop_reason,
                            "origin": _jsonable(self.origin), "profile": p["profile"],
                            "profile_label": PROFILES[p["profile"]]["label"], "seed": p["seed"],
                            "fingerprint": sim.fingerprint, "engine_version": ENGINE_VERSION,
                            "limit_days": MAX_DAYS.get(p["profile"], 365), "scale": sim.scale},
                "clock": {"hour": sim.hour, "day": day, "hod": hod, "now": sim.now_label(),
                          "date": sim.date_of(day).isoformat(), "weekday": WEEKDAYS[sim.weekday(day)],
                          "start_date": sim.start.isoformat()},
                "counts": {"events": summ["events"], "orders": summ["orders"],
                           "customers_active": summ["customers_active"], "tickets_queue": summ["tickets_queue"],
                           "days_closed": len(sim.daily)},
                "today": _jsonable(dict(sim.cnt)),
                "last_day": _jsonable(_compact_day(last)) if last else None,
                "week": _jsonable(_week(sim.daily[-7:])) if sim.daily else None,
                "apps": apps, "warehouses": whs, "suppliers": list(sups.values()),
                "incidents": incidents, "incidents_scheduled": scheduled,
                "campaigns": _jsonable(list(sim.campaigns_active.values())),
                "departments": [{"id": d["id"], "events_24h": act.get("dept:" + d["id"], 0)}
                                for d in sim.company.raw["departments"]],
                "activity_24h": {k[5:]: v for k, v in act.items() if k.startswith("type:")},
                "levers": {"z": sim.levers["z"], "pick": dict(sim.levers["pick"])},
                "params": _jsonable({k: p[k] for k in ("demand_multiplier", "pick_capacity", "carrier_capacity",
                                                      "cs_agents", "promise_days_delta", "safety_z",
                                                      "supplier_lead_multiplier", "managers")}),
                "profiles": _profiles(),
            }

    def poll(self, since: int, limit: int = 1500) -> dict:
        """État + événements nouveaux (échantillonnés au-delà de `limit`, événements rares toujours inclus)."""
        st = self.state()
        with self.lock:
            sim = self.sim
            if sim is None:
                return {"state": st, "events": [], "last_id": 0, "total_new": 0, "sampled_every": 1}
            ev = sim.events
            since = max(0, min(int(since), len(ev)))
            new = ev[since:]
            n = len(new)
            k = max(1, math.ceil(n / limit)) if limit else 1
            out = []
            for i, e in enumerate(new):
                if k == 1 or e[2].startswith(RARE_PREFIXES):
                    out.append(event_dict(sim, e))
                elif i % k == 0:
                    out.append(event_dict(sim, e, weight=k))
            counts = Counter(e[2] for e in new) if k > 1 else None
            return {"state": st, "events": out, "last_id": ev[-1][0] if ev else 0, "total_new": n,
                    "sampled_every": k, "counts": dict(counts) if counts else None}

    def events(self, since: int = 0, limit: int = 500, etype: str | None = None,
               entity_id: str | None = None, before: int | None = None) -> dict:
        self.touch()
        limit = max(1, min(int(limit), 5000))
        with self.lock:
            sim = self.require()
            self._index()
            if entity_id:
                ids = [i for i in self.by_entity.get(entity_id, []) if i > since]
                src = [self.event(i) for i in ids]
            else:
                src = sim.events[max(0, int(since)):]
            if before is not None:
                src = [e for e in src if e[0] < before]
            if etype:
                pref = etype.rstrip("*")
                src = [e for e in src if (e[2].startswith(pref) if etype.endswith("*") or etype.endswith(".")
                                          else e[2] == etype)]
            more = len(src) > limit
            tail = before is not None
            sel = src[-limit:] if tail else src[:limit]
            return {"events": [event_dict(sim, e) for e in sel], "more": more,
                    "last_id": sim.events[-1][0] if sim.events else 0}

    def daily(self, fields: list[str] | None = None) -> list[dict]:
        self.touch()
        with self.lock:
            sim = self.require()
            rows = sim.daily
            if fields:
                keep = set(fields) | {"day", "date"}
                return [_jsonable({k: v for k, v in r.items() if k in keep}) for r in rows]
            return [_jsonable(r) for r in rows]

    def save(self, label: str = "") -> dict:
        with self.lock:
            sim = self.require()
            parent = self.origin.get("run_id")
            d = save_run(sim, label=label or "", parent=parent)
            self.origin = {**self.origin, "saved_as": d.name}
            manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        return {"run_id": d.name, "manifest": manifest}


INCIDENT_KINDS = {"app_down", "app_slow", "supplier_delay", "demand_spike", "warehouse_capacity",
                  "carrier_capacity", "rule_change", "forecast_bias"}


def _check_incidents(incs):
    """Valide les incidents injectés avant de les confier au moteur (une cible invalide l'arrêterait)."""
    if incs is None:
        return
    if not isinstance(incs, list):
        raise SessionError(422, "incidents doit être une liste.")
    ids = set()
    for inc in incs:
        if not isinstance(inc, dict) or inc.get("kind") not in INCIDENT_KINDS:
            raise SessionError(422, f"Incident invalide : {inc!r}")
        if inc.get("id") in ids or not inc.get("id"):
            raise SessionError(422, "Chaque incident doit avoir un identifiant unique.")
        ids.add(inc["id"])
        if inc["kind"] in ("app_down", "app_slow") and inc.get("target", "OMS") not in ("OMS", "WMS", "ERP", "CRM", "TMS", "HDK"):
            raise SessionError(422, "Cible d'incident applicatif : OMS, WMS, ERP, CRM, TMS ou HDK.")
        if inc["kind"] in ("warehouse_capacity", "carrier_capacity") and inc.get("target") not in (None, "*", "W-BRV", "W-PSG", "W-CLM"):
            raise SessionError(422, "Cible d'incident d'entrepôt : W-BRV, W-PSG ou W-CLM.")
        for k in ("start_day", "hours"):
            if not isinstance(inc.get(k, 0), int):
                raise SessionError(422, f"{k} doit être un entier.")


def _week(rows: list[dict]) -> dict:
    """Indicateurs des 7 derniers jours clôturés, recalculés sur les sommes (et non en moyenne de ratios)."""
    S = lambda k: sum((r.get(k) or 0) for r in rows)  # noqa: E731
    n = len(rows)
    rev = S("revenue")
    return {"days": n, "from": rows[0]["date"], "to": rows[-1]["date"],
            "otd_rate": round(S("on_time") / S("delivered"), 4) if S("delivered") else None,
            # définition A2 (moteur 1.3.0) : réservées dès la 1re tentative ÷ 1res tentatives (≤ 1)
            "fill_rate": round(S("allocated_first") / S("alloc_first_attempts"), 4) if S("alloc_first_attempts") else None,
            "orders_per_day": round(S("orders") / n, 1), "revenue_per_day": round(rev / n, 2),
            "op_margin": round(S("op_profit") / rev, 4) if rev else None,
            "response_hours": round(S("response_h_sum") / S("tickets_answered"), 2) if S("tickets_answered") else None,
            "backorders_end": rows[-1].get("backorders"), "active_customers_end": rows[-1].get("active_customers"),
            "cost_per_parcel": round(S("logistics_cost") / S("shipped"), 2) if S("shipped") else None}


def _compact_day(row: dict) -> dict:
    return {k: v for k, v in row.items()}


def _profiles():
    return [{"id": k, "label": v["label"], "scale": v["scale"], "max_days": MAX_DAYS.get(k)} for k, v in PROFILES.items()]


def runs_listing() -> list[dict]:
    out = []
    for m in list_runs():
        d = RUNS / m["run_id"]
        out.append({k: m.get(k) for k in ("run_id", "label", "parent", "engine_version", "fingerprint", "seed",
                                           "start_date", "simulated_days", "now", "counts", "created_at")}
                   | {"profile": (m.get("params") or {}).get("profile"),
                      "has_snapshot": (d / "snapshot.pkl").exists(),
                      "compatible": m.get("engine_version") == ENGINE_VERSION,
                      "has_platform": (d / "warehouse" / "_ops" / "last_build.json").exists()})
    out.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return out


def resources() -> dict:
    """Ressources de la machine et du processus (lecture de /proc, sans dépendance)."""
    out = {"cpu_count": os.cpu_count()}
    try:
        out["load_avg"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        pass
    try:
        for line in open("/proc/self/status", encoding="utf-8"):
            if line.startswith("VmRSS:"):
                out["process_rss_mb"] = round(int(line.split()[1]) / 1024, 1)
        mem = {}
        for line in open("/proc/meminfo", encoding="utf-8"):
            k, v = line.split(":", 1)
            mem[k] = int(v.split()[0])
        out["mem_total_gb"] = round(mem["MemTotal"] / 1048576, 1)
        out["mem_available_gb"] = round(mem["MemAvailable"] / 1048576, 1)
    except OSError:
        pass
    try:
        st = os.statvfs(RUNS if RUNS.exists() else RUNS.parent)
        out["disk_free_gb"] = round(st.f_bavail * st.f_frsize / 1e9, 1)
        size = 0
        if RUNS.exists():
            for f in RUNS.rglob("*"):
                if f.is_file():
                    size += f.stat().st_size
        out["runs_size_mb"] = round(size / 1e6, 1)
    except OSError:
        pass
    return out
