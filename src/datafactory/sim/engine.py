"""Moteur de simulation d'Ostral.

Approche : simulation à pas horaire combinée à un échéancier d'événements
discrets (heapq). À chaque heure virtuelle :

  1. incidents (début / fin)            — modifient capacités et règles
  2. demande → commandes                — processus de Poisson par groupe de clients
  3. échéancier : arrivées fournisseurs, livraisons, retours, décisions différées
  4. réception en entrepôt              — capacité limitée, file FIFO
  5. préparation                        — capacité limitée, file FIFO
  6. enlèvement transporteur (heure de coupure)
  7. service client                     — file de tickets, capacité limitée
  8. approvisionnement (7 h)            — politique de stock de base avec prévision lissée

Chaque changement d'état significatif produit un événement qui porte sa cause
(l'identifiant de l'événement qui l'a provoqué). Le journal d'événements est la
source de vérité : les systèmes « sources » et les indicateurs en sont dérivés.

Reproductibilité : les tirages aléatoires proviennent de flux indépendants
(demande, opérations, approvisionnement, service, clients) issus d'une même
graine. Modifier un paramètre logistique ne change donc pas la demande tirée :
deux scénarios se comparent « toutes choses égales par ailleurs »
(technique des nombres aléatoires communs).
"""
from __future__ import annotations

import bisect
import copy
import heapq
import math
import pickle
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import numpy as np

from .model import HOURLY, WEEKDAY, Company, load_company, season_factor
from .params import BASE_CUSTOMERS, ENGINE_VERSION, PROFILES, make_params, params_fingerprint

OPEN_H, CLOSE_H = 6, 22          # amplitude des équipes d'entrepôt (2 × 8 h)
CS_OPEN, CS_CLOSE = 8, 19        # service client
PICKER_COST_H, TEMP_COST_H, CS_COST_H = 28.0, 39.0, 30.0
TEMP_PRODUCTIVITY = 0.75
HOLDING_RATE_YEAR = 0.25         # 1.3.0 : capital 10 % + stockage et manutention 8 % + démarque et obsolescence 7 %
_HOLDING_1_2 = 0.20         # coût de possession annuel par défaut (paramètre holding_rate ; 1.1.0 : 0,10)
PARCEL_MAX_KG = 30.0             # au-delà, une commande part en plusieurs colis (A1, D4)
CARRIER_SLOT_COST = 1.5          # ƒ par créneau-colis réservé au-delà du contrat nominal, par jour d'enlèvement
B2B_LATE_PENALTY = 0.03          # pénalité contractuelle par jour de retard (part de la commande), plafond 15 %
SCORE_CONFORME = 0.82
SAT_REF = 0.80
DEFAULT_PULL_FORWARD = 0.3       # part des ventes additionnelles d'une campagne seulement anticipées (A5, P1-3)                   # satisfaction à laquelle un client achète à sa fréquence nominale            # note d'expérience d'une livraison à l'heure et sans défaut
APPS = ["OMS", "WMS", "ERP", "CRM", "TMS", "HDK"]


@dataclass(slots=True)
class Customer:
    id: str
    segment: str
    zone: str
    sat: float = 0.75
    active: bool = True
    n_orders: int = 0
    acquired_day: int = -1
    churned_day: int = -1
    channel: str = "WEB"


@dataclass(slots=True)
class Order:
    id: str
    customer: str
    segment: str
    zone: str
    channel: str
    created: int                      # minutes depuis l'origine
    promised_day: int
    lines: list                       # [[sku, qty, unit_price, unit_cost], ...]
    value: float
    discount: float = 0.0
    campaign: str | None = None
    warehouse: str | None = None
    status: str = "created"
    t: dict = field(default_factory=dict)      # horodatages des étapes
    picked_lines: int = 0
    flags: list = field(default_factory=list)  # late, error, damage, claim, return, refunded...
    cause: int | None = None
    ev_created: int | None = None
    delivery_attempts: int = 0
    backorder_since: int | None = None


class Simulation:
    # ------------------------------------------------------------------ init
    def __init__(self, overrides: dict | None = None):
        self.params = make_params(overrides)
        p = self.params
        # paramètres d'entrée, intacts : `params` évolue (interventions, branches), pas eux
        self.initial_params = copy.deepcopy(p)
        prof = PROFILES[p["profile"]]
        self.scale = prof["scale"]
        # coût fixe de manutention d'une ligne de réception, rapporté au profil : le nombre de lignes
        # reçues par jour suit le nombre de références (≈ une ligne par référence et par jour), pas
        # l'échelle de la clientèle. Sans ce facteur, la réception du profil découverte (capacité × 0,15,
        # mais 60 % des références) était saturée en permanence. Vaut 1 en profil standard.
        self.line_overhead = self.scale * PROFILES["standard"]["products_per_category"] / prof["products_per_category"]
        self.company: Company = load_company(p["company"], prof["products_per_category"])
        C = self.company.raw
        self.start = date.fromisoformat(p["start_date"] or C["start_date"])
        self.start_weekday = self.start.weekday()
        self.fingerprint = params_fingerprint(p)
        ss = np.random.SeedSequence(p["seed"])
        streams = ss.spawn(6)
        self.rng_demand, self.rng_ops, self.rng_supply, self.rng_service, self.rng_cust, self.rng_mgmt = (
            np.random.default_rng(s) for s in streams)

        self.products = {pr.sku: pr for pr in self.company.products}
        self.cats = self.company.by_id("categories")
        self.segments = self.company.by_id("segments")
        self.zones = self.company.by_id("zones")
        self.channels = self.company.by_id("channels")
        self.suppliers = self.company.by_id("suppliers")
        # minimum de commande mis à l'échelle du profil : sans cela, en profil « découverte »
        # (échelle 0,15), les MOQ pèseraient 6 à 7 fois plus lourd par rapport à la demande
        for sup in self.suppliers.values():
            sup["moq_base"] = sup["moq"]
            sup["moq"] = max(1, int(round(sup["moq"] * self.scale)))
        self.whs = self.company.by_id("warehouses")
        self.carrier = C["carriers"][0]

        self.hour = 0
        self.events: list[tuple] = []
        self._eid = 0
        self._ev_ts: list[int] = [0]   # horodatage par identifiant d'événement (index = eid)
        self.last_ts = 0
        self.sched: list = []
        self._seq = 0
        self.orders: dict[str, Order] = {}
        self._oid = 0
        self.customers: dict[str, Customer] = {}
        self._cid = 0
        self.active: dict[tuple, list] = {}
        self._pos: dict[str, int] = {}
        self.tickets: dict[str, dict] = {}
        self._tid = 0
        self.ticket_queue: deque = deque()
        self.pos_: dict[str, dict] = {}   # bons de commande fournisseurs
        self._poid = 0
        self.shipments: dict[str, dict] = {}
        self._shid = 0
        self.movements: list[tuple] = []  # (ts, wh, sku, qty, reason, ref)
        self.decisions: list[dict] = []
        self.daily: list[dict] = []
        self.incidents_active: dict[str, dict] = {}
        self.campaigns_active: dict[str, dict] = {}
        self.app_up = {a: True for a in APPS}
        self.levers = {"pick": {w: 1.0 for w in self.whs}, "z": p["safety_z"], "cs_rush": 0.0,
                       "plan": {w: 1.0 for w in self.whs}}
        self.auto_campaigns: list[dict] = []   # promotions décidées par le pilotage (les paramètres restent intacts)
        self.post_promo: dict[str, dict] = {}  # creux post-promotionnel en cours {campagne: {...}}
        self.cs_carry = 0.0
        self.supplier_week_load: dict[tuple, float] = {}
        self._incident_eids: dict[str, int] = {}
        self._campaign_eids: dict[str, int] = {}
        self._build_warehouses()
        self._build_customers()
        self._build_stock()
        self._new_day_counters()
        self.emit("simulation.started", 0, "simulation", self.fingerprint, "DATA", "DWH", None,
                  engine=ENGINE_VERSION, seed=p["seed"], profile=p["profile"])

    # ---------------------------------------------------------- utilitaires
    def emit(self, etype, ts_min, entity, entity_id, dept, app, cause=None, **data) -> int:
        """Enregistre un événement. Garantit qu'un effet n'est jamais horodaté avant sa cause."""
        self._eid += 1
        if cause is not None and cause < len(self._ev_ts):
            ts_min = max(ts_min, self._ev_ts[cause] + 1)
        self._ev_ts.append(int(ts_min))
        self.last_ts = int(ts_min)
        if self.params["record_events"]:
            self.events.append((self._eid, int(ts_min), etype, entity, entity_id, dept, app, cause, data))
        return self._eid

    def schedule(self, hour: int, kind: str, payload: Any):
        self._seq += 1
        heapq.heappush(self.sched, (hour, self._seq, kind, payload))

    def day_of(self, hour: int) -> int:
        return hour // 24

    def weekday(self, day: int) -> int:
        return (self.start_weekday + day) % 7

    def date_of(self, day: int) -> date:
        return self.start + timedelta(days=day)

    def add_business_days(self, day: int, n: int, sunday_off: bool = True) -> int:
        d = day
        while n > 0:
            d += 1
            if not (sunday_off and self.weekday(d) == 6):
                n -= 1
        return d

    def _count(self, key: str, ts: int, n: int = 1):
        """Compte un événement dans le tableau quotidien du jour de son horodatage."""
        if ts // 1440 > self.hour // 24:
            nxt = self.__dict__.setdefault("cnt_next", {})
            nxt[key] = nxt.get(key, 0) + n
        else:
            self.cnt[key] += n

    def _minute(self, hour: int, rng=None, lo=0, hi=60) -> int:
        r = rng or self.rng_ops
        return hour * 60 + int(r.integers(lo, hi))

    # ---------------------------------------------------------- construction
    def _build_warehouses(self):
        s = self.scale
        self.W: dict[str, dict] = {}
        top = [p.sku for p in self.company.products if p.abc in ("A", "B")]
        for wid, w in self.whs.items():
            # dict ordonné (et non set) : l'ordre d'itération doit survivre à la sérialisation
            assort = dict.fromkeys(self.products) if w["assortment"] == "all" else dict.fromkeys(top)
            self.W[wid] = {
                "assort": assort, "on_hand": {k: 0 for k in assort}, "reserved": {k: 0 for k in assort},
                "on_order": {k: 0 for k in assort}, "backorder_qty": {k: 0 for k in assort},
                "pick_queue": deque(), "ready": [], "receive_queue": deque(), "backorders": deque(),
                "pick_cap": w["pickers_per_shift"] * w["pick_rate"] * s,
                "recv_cap": w["receivers_per_shift"] * w["receive_rate"] * s,
                "carrier_cap": self.carrier["daily_capacity"][wid] * s,
                "storage": w["storage_capacity"] * s,
                "absent": 0.0, "temp": 0.0, "temp_until": -1, "temp_requested": False,
                "fcst": {}, "sigma": {}, "demand_hist": {k: [] for k in assort},
                "carry": 0.0, "recv_carry": 0.0, "queue_lines": 0, "last_rcpt": {},
            }

    def _build_customers(self):
        n = int(BASE_CUSTOMERS * self.scale)
        segs = list(self.segments.values())
        zones = list(self.zones.values())
        sp = np.array([x["share"] for x in segs]); sp /= sp.sum()
        zp = np.array([x["share"] for x in zones]); zp /= zp.sum()
        for seg in segs:
            for z in zones:
                self.active[(seg["id"], z["id"])] = []
        si = self.rng_cust.choice(len(segs), size=n, p=sp)
        zi = self.rng_cust.choice(len(zones), size=n, p=zp)
        for a, b in zip(si, zi):
            self._new_customer(segs[a]["id"], zones[b]["id"], day=-1, emit=False)
        self.initial_customers = n
        base = self.params["acquisition_per_day"]
        self.acq_per_day = base if base is not None else n * self.params["base_churn_monthly"] / 30.0

    def _new_customer(self, seg, zone, day, emit=True, cause=None, ts=None):
        self._cid += 1
        cid = f"CLI-{self._cid:07d}"
        cache = self.__dict__.setdefault("_chan_cache", {})
        if seg not in cache:
            ch_w = {c: self.channels[c]["segments"].get(seg, 0) for c in self.channels}
            chs = [c for c in ch_w if ch_w[c] > 0]
            cache[seg] = (chs, _cdf([ch_w[c] for c in chs]))
        chs, ccdf = cache[seg]
        ch = chs[bisect.bisect_right(ccdf, self.rng_cust.random())]
        sat = float(np.clip(self.rng_cust.normal(0.80, 0.05), 0.3, 1.0))
        c = Customer(cid, seg, zone, sat=sat, acquired_day=day, channel=ch)
        self.customers[cid] = c
        lst = self.active[(seg, zone)]
        self._pos[cid] = len(lst)
        lst.append(cid)
        if emit:
            self.emit("customer.acquired", ts if ts is not None else self._minute(self.hour, self.rng_cust),
                      "customer", cid, "MKT", "CRM",
                      cause, segment=seg, zone=zone, channel=ch)
        return c

    def _churn(self, cid, day, cause=None, reason="attrition"):
        c = self.customers[cid]
        if not c.active:
            return
        c.active = False
        c.churned_day = day
        lst = self.active[(c.segment, c.zone)]
        i = self._pos.pop(cid)
        last = lst.pop()
        if last != cid:
            lst[i] = last
            self._pos[last] = i
        self.cnt["churned"] += 1
        self.emit("customer.churned", self._minute(self.hour, self.rng_cust), "customer", cid, "MKT", "CRM",
                  cause, reason=reason, satisfaction=round(c.sat, 3))

    # --- demande attendue (analytique) pour le stock initial et les prévisions
    def _expected_daily_units(self) -> dict[str, dict[str, float]]:
        exp = {w: {k: 0.0 for k in self.W[w]["assort"]} for w in self.W}
        C = self.company.raw
        for seg in self.segments.values():
            for z in self.zones.values():
                n = len(self.active[(seg["id"], z["id"])])
                orders = n * seg["freq_per_month"] / 30.0 * self.params["demand_multiplier"]
                lines = orders * seg["lines"]
                qf = seg.get("qty_factor", 1.0)
                w_cat = {c: seg["prefs"][c] * self.cats[c]["share"] for c in self.cats}
                tot = sum(w_cat.values())
                pref = C["allocation_preference"][z["id"]]
                for cat, wc in w_cat.items():
                    prods = [p for p in self.company.products if p.category == cat]
                    ps = sum(p.popularity for p in prods)
                    for p in prods:
                        u = lines * wc / tot * p.popularity / ps * (1.3 * qf)
                        wh = next((w for w in pref if p.sku in self.W[w]["assort"]), pref[0])
                        # approximation : le dépôt urbain ne reçoit que les commandes entièrement couvertes
                        if wh == "W-CLM":
                            exp["W-CLM"][p.sku] += u * 0.45
                            exp["W-BRV"][p.sku] += u * 0.55
                        else:
                            exp[wh][p.sku] += u
        return exp

    def _build_stock(self):
        exp = self._expected_daily_units()
        init_days = self.params["initial_stock_days"]
        for wid, W in self.W.items():
            for sku in W["assort"]:
                d = exp[wid].get(sku, 0.0)
                sup = self.suppliers[self.products[sku].supplier]
                W["fcst"][sku] = d
                W["sigma"][sku] = max(0.5, math.sqrt(d) * 1.0)
                if init_days is None:
                    # régime établi : stock de sécurité + couverture de sécurité + demi-période de revue
                    R = self._review_days(sup)
                    q = self._safety(W, sku, sup, d, sup["lead_days"], R) + d * R / 2 + sup["moq"] / 2
                else:
                    q = d * init_days
                q = int(round(q))
                W["on_hand"][sku] = q
                self.movements.append((0, wid, sku, q, "stock_initial", "INIT"))
        # le stock initial ne peut pas dépasser la capacité physique : réduction proportionnelle
        for wid, W in self.W.items():
            tot = sum(W["on_hand"].values())
            if tot > W["storage"]:
                k = W["storage"] / tot
                for sku, q in W["on_hand"].items():
                    nq = int(q * k)
                    self.movements.append((0, wid, sku, nq - q, "stock_initial_plafonne", "INIT"))
                    W["on_hand"][sku] = nq
        if init_days is None:
            self._initial_pipeline(exp)

    def _initial_pipeline(self, exp):
        """Commandes fournisseurs déjà en route au démarrage : une par jour de délai.
        Sans elles, l'entreprise démarrerait avec un « trou » d'approvisionnement
        artificiel (effet de démarrage à froid)."""
        for wid, W in self.W.items():
            by_sup: dict[str, list] = {}
            for sku in W["assort"]:
                by_sup.setdefault(self.products[sku].supplier, []).append(sku)
            for sid, skus in by_sup.items():
                L = self.suppliers[sid]["lead_days"]
                for k in range(1, int(math.ceil(L)) + 1):
                    lines = [(s, int(round(exp[wid].get(s, 0.0)))) for s in skus]
                    lines = [(s, q) for s, q in lines if q > 0]
                    if not lines:
                        continue
                    self._poid += 1
                    poid = f"BC-{self._poid:06d}"
                    units = sum(q for _, q in lines)
                    e = self.emit("po.sent", 0, "purchase_order", poid, "APR", "ERP", None, supplier=sid,
                                  warehouse=wid, units=units, initial=True)
                    arr = (k - 1) * 24 + 8 + int(self.rng_supply.integers(0, 6))
                    self.pos_[poid] = {"id": poid, "supplier": sid, "warehouse": wid, "ts": 0,
                                       "lines": [{"sku": s, "qty": q} for s, q in lines], "units": units,
                                       "expected_h": arr, "confirmed_h": arr // 24 * 24 + 12, "status": "sent",
                                       "received_lines": 0,
                                       "delay_reason": None, "lead_days": float(k), "ev": e, "initial": True}
                    for s, q in lines:
                        W["on_order"][s] += q
                    self.schedule(arr, "po_arrival", poid)

    def _new_day_counters(self):
        self.cnt = {k: 0 for k in (
            "orders", "lines", "units", "rejected", "lost", "backordered", "allocated_first", "cancelled",
            "shipped", "delivered", "on_time", "late", "delivery_failed", "tickets", "tickets_answered",
            "response_h_sum", "errors", "damages", "returns", "churned", "acquired", "po_units", "po_lines",
            "received_units", "demand_units", "stockout_events", "tickets_unresolved", "tickets_resolved", "late_days_sum", "cs_capacity", "lines_lost", "po_count",
            "alloc_first_attempts", "late1",
            "parcels", "receipts_refused",
            "resolution_h_sum")}
        # compteurs d'événements horodatés après minuit (commande de 23 h 59 validée à 0 h 02) :
        # ils appartiennent au jour suivant, comme leur événement
        for k, v in self.__dict__.pop("cnt_next", {}).items():
            self.cnt[k] += v
        self.po_units_sup = {s: 0 for s in self.suppliers}
        self.carrier_day = {w: [0, 0, 0] for w in self.W}   # [expédiés, capacité, laissés faute de capacité]
        self.money = {k: 0.0 for k in (
            "revenue", "cogs", "shipping", "staff", "temp", "cs", "marketing", "refunds", "commission",
            "holding", "order_value", "purchasing", "penalties", "lost_value")}
        self.util = {w: [0.0, 0.0] for w in self.W}     # [utilisé, capacité]
        self.recv_util = {w: [0.0, 0.0] for w in self.W}
        self.demand_today = {w: {} for w in self.W}
        self.lines_demand = {w: 0 for w in self.W}

    # ================================================================ boucle
    def run_days(self, n: int, progress=None):
        self.run_hours(int(n * 24), progress)

    def run_hours(self, n: int, progress=None):
        end = self.hour + n
        while self.hour < end:
            self._step()
            if progress and self.hour % 24 == 0:
                progress(self.hour // 24)

    def _step(self):
        h = self.hour
        day, hod = divmod(h, 24)
        if hod == 0:
            self._day_start(day)
        self._update_incidents(h)
        self._acquire(h, day, hod)
        self._demand(h, day, hod)
        while self.sched and self.sched[0][0] <= h:
            _, _, kind, payload = heapq.heappop(self.sched)
            getattr(self, "_on_" + kind)(h, payload)
        wd = self.weekday(day)
        for wid, W in self.W.items():
            open_ = wd in self.whs[wid]["open_days"] and OPEN_H <= hod < CLOSE_H
            if open_:
                self._receive(h, wid, W)
                self._pick(h, wid, W)
            if hod == self.whs[wid]["carrier_cutoff_hour"] and wd in self.whs[wid]["open_days"]:
                self._carrier_pickup(h, day, wid, W)
        if wd != 6 and CS_OPEN <= hod < CS_CLOSE:
            self._customer_service(h)
        if hod == 7:
            self._replenish(h, day)
        self.hour += 1
        if self.hour % 24 == 0:
            self._day_end(day)

    # ----------------------------------------------------------- journée
    def _reseed(self, day):
        """Chaque flux aléatoire repart, chaque jour, d'une graine dérivée de (graine, flux, jour).
        Une désynchronisation entre deux scénarios (un tirage de plus ici, un de moins là) ne se
        propage donc pas au-delà de la journée : les nombres aléatoires communs restent communs."""
        seed = self.params["seed"]
        (self.rng_demand, self.rng_ops, self.rng_supply, self.rng_service, self.rng_cust,
         self.rng_mgmt) = (np.random.default_rng(np.random.SeedSequence([seed, k, day])) for k in range(6))

    def _day_start(self, day):
        self._reseed(day)
        p = self.params
        # absentéisme du jour (RH)
        for wid, W in self.W.items():
            W["absent"] = float(np.clip(self.rng_ops.normal(p["absenteeism_mean"], 0.025), 0, 0.3))
            if W["temp"] and day >= W["temp_until"]:
                self.emit("hr.temp_ended", day * 1440 + 360, "warehouse", wid, "RH", "ERP", None, extra=W["temp"])
                W["temp"] = 0.0
                W["temp_requested"] = False
        # interventions programmées du scénario (laboratoire) : changements de paramètres à date fixe
        for iv in p.get("interventions") or []:
            if iv.get("day") == day:
                self._apply_changes(iv.get("set", {}))
                self.emit("scenario.intervention", day * 1440, "simulation", self.fingerprint, iv.get("dept", "DG"),
                          "BI", None, label=iv.get("label", ""), changes=iv.get("set", {}))
        # campagnes (paramétrées + décidées par le pilotage)
        for c in list(p["campaigns"]) + self.__dict__.get("auto_campaigns", []):
            cid = c["id"]
            if c["start_day"] == day:
                self.campaigns_active[cid] = c
                self._campaign_eids[cid] = self.emit(
                    "campaign.started", day * 1440, "campaign", cid, "MKT", "CRM", c.get("cause"),
                    name=c.get("name", cid), uplift=c.get("uplift", 1.0), discount=c.get("discount", 0.0),
                    segments=c.get("segments"), categories=c.get("categories"), auto=bool(c.get("auto")))
                self.money["marketing"] += c.get("cost", 0.0)
            if c["start_day"] + c.get("days", 7) == day and cid in self.campaigns_active:
                del self.campaigns_active[cid]
                self.emit("campaign.ended", day * 1440, "campaign", cid, "MKT", "CRM", self._campaign_eids.get(cid))
                if c.get("pull_forward", DEFAULT_PULL_FORWARD) > 0:
                    # creux post-promotionnel : une part des achats « gagnés » était seulement anticipée
                    self.__dict__.setdefault("post_promo", {})[cid] = {
                        "until": day + c.get("days", 7), "camp": c, "cause": self._campaign_eids.get(cid)}
        for cid in [k for k, v in self.__dict__.get("post_promo", {}).items() if v["until"] <= day]:
            del self.post_promo[cid]
        # acquisition et attrition de base
        self._acquisition_churn(day)
        # annulations des commandes en attente de stock
        self._backorder_cancellations(day)
        # pilotage
        if day > 0 and day % p["decision_period_days"] == 0 and p["managers"]:
            self._managers(day)
        # plan de charge hebdomadaire (A1, D6) : fonction normale de l'entreprise, distincte du pilotage
        cp = p.get("capacity_plan") or {}
        if cp.get("enabled") and day > 0 and self.weekday(day) == 0:
            self._plan_capacity(day, cp)
        # intérim
        if p["temp_staff"]["enabled"]:
            self._temp_policy(day)

    def _acquisition_churn(self, day):
        base_daily = self.params["base_churn_monthly"] / 30.0
        boost = 1.0
        for c in self.campaigns_active.values():
            boost *= c.get("acquisition_boost", 1.0)
        for (seg, zone), lst in self.active.items():
            # attrition de base
            k = int(self.rng_cust.binomial(len(lst), base_daily)) if lst else 0
            for _ in range(k):
                cid = lst[int(self.rng_cust.integers(len(lst)))]
                self._churn(cid, day)
            # acquisition : bouche-à-oreille selon la satisfaction moyenne du segment
        # acquisition : bouche-à-oreille selon la satisfaction moyenne du segment ; intensité fixée
        # pour la journée, arrivées réparties heure par heure selon le profil de la demande (A1, D16)
        self.acq_lam = {}
        seg_sat = self.__dict__.get("seg_sat") or self._segment_satisfaction()
        for seg in self.segments.values():
            m = seg_sat.get(seg["id"])
            rep = (m / SAT_REF) ** 2 if m else 1.0
            self.acq_lam[seg["id"]] = self.acq_per_day * seg["share"] * rep * boost

    def _segment_satisfaction(self) -> dict:
        cu = self.customers
        out, self._seg_n = {}, {}
        for sid in self.segments:
            tot, n = 0.0, 0
            for z in self.zones:
                lst = self.active[(sid, z)]
                n += len(lst)
                tot += sum([cu[c].sat for c in lst])
            self._seg_n[sid] = n
            if n:
                out[sid] = tot / n
        return out

    def _acquire(self, h, day, hod):
        lamd = self.__dict__.get("acq_lam")
        if not lamd:
            return
        zs = list(self.zones.values())
        zcdf = self.__dict__.get("_zcdf") or self.__dict__.setdefault("_zcdf", _cdf([z["share"] for z in zs]))
        cost = self.params.get("acquisition_cost")
        if cost is None:
            cost = self.company.raw.get("marketing", {}).get("acquisition_cost", 0.0)
        for sid, lam in lamd.items():
            n = int(self.rng_cust.poisson(lam * HOURLY[hod] / 24.0))
            for _ in range(n):
                z = zs[bisect.bisect_right(zcdf, self.rng_cust.random())]["id"]
                self._new_customer(sid, z, day, ts=self._minute(h, self.rng_cust))
                self.cnt["acquired"] += 1
                # coût d'acquisition (A1, D7) : l'arrivée d'un client n'est pas gratuite
                self.money["marketing"] += cost

    def _backorder_cancellations(self, day):
        rate = self.params["backorder_cancel_per_day"]
        for wid, W in self.W.items():
            keep = deque()
            for oid in W["backorders"]:
                o = self.orders[oid]
                if o.status != "backordered":
                    continue
                sens = self.segments[o.segment]["delay_sensitivity"]
                if day > o.promised_day and self.rng_service.random() < rate * sens:
                    self._cancel(o, wid, day * 1440 + 480 + int(self.rng_service.integers(0, 600)))
                else:
                    keep.append(oid)
            W["backorders"] = keep

    def _cancel(self, o: Order, wid, ts):
        W = self.W[wid]
        for sku, qty, *_ in o.lines:
            W["backorder_qty"][sku] -= qty
        o.status = "cancelled"
        e = self.emit("order.cancelled", ts, "order", o.id, "COM", "OMS", o.t.get("ev_backordered"),
                      reason="attente de stock", warehouse=wid)
        o.t["cancelled"] = self.last_ts
        self._count("cancelled", self.last_ts)
        self._experience(o, ts, 0.15, e, "annulation")

    # ----------------------------------------------------------- demande
    def _demand(self, h, day, hod):
        p = self.params
        doy = self.date_of(day).timetuple().tm_yday
        base = WEEKDAY[self.weekday(day)] * HOURLY[hod] / 24.0 * p["demand_multiplier"]
        spike = 1.0
        spike_eid = None
        for inc in self.incidents_active.values():
            if inc["kind"] == "demand_spike":
                spike *= inc.get("magnitude", 1.5)
                spike_eid = self._incident_eids.get(inc["id"])
        oms_up = self.app_up["OMS"]
        slow = 1.0
        for inc in self.incidents_active.values():
            if inc["kind"] == "app_slow" and inc.get("target", "OMS") == "OMS":
                slow *= inc.get("magnitude", 0.8)
        cat_season = {c: season_factor(self.cats[c]["season"], doy) for c in self.cats}
        for seg_id, seg in self.segments.items():
            camp_u, camp = 1.0, None
            for c in self.campaigns_active.values():
                if not c.get("segments") or seg_id in c["segments"]:
                    u = 1 + (c.get("uplift", 1.0) - 1) * seg["promo_sensitivity"]
                    camp_u *= u
                    camp = c
            dip = 1.0
            for pp in self.__dict__.get("post_promo", {}).values():
                c = pp["camp"]
                if not c.get("segments") or seg_id in c["segments"]:
                    u = 1 + (c.get("uplift", 1.0) - 1) * seg["promo_sensitivity"]
                    dip *= max(0.3, 1 - c.get("pull_forward", DEFAULT_PULL_FORWARD) * (u - 1))
            w_cat = {c: seg["prefs"][c] * self.cats[c]["share"] * cat_season[c] for c in self.cats}
            if camp and camp.get("categories"):
                for c in camp["categories"]:
                    w_cat[c] *= 1.6
            seas = sum(w_cat.values()) / sum(seg["prefs"][c] * self.cats[c]["share"] for c in self.cats)
            cats = list(w_cat)
            cat_cdf = (cats, _cdf(np.array([w_cat[c] for c in cats])))
            for z in self.zones:
                lst = self.active[(seg_id, z)]
                if not lst:
                    continue
                # fréquence individuelle modulée par la satisfaction moyenne (échantillon)
                lam = len(lst) * seg["freq_per_month"] / 30.0 * base * seas * camp_u * spike * slow * dip
                n = int(self.rng_demand.poisson(lam))
                for _ in range(n):
                    # index tiré par un seul réel uniforme : consommation fixe même si la taille de la liste
                    # diffère d'un scénario à l'autre (integers(n) consomme un nombre variable de tirages)
                    cid = lst[min(len(lst) - 1, int(self.rng_demand.random() * len(lst)))]
                    cust = self.customers[cid]
                    # Tous les tirages d'une commande potentielle sont faits, qu'elle soit passée ou non :
                    # le flux de demande consomme alors le même nombre de nombres aléatoires dans deux
                    # scénarios, et les nombres aléatoires communs restent synchronisés (critique A5, P1-6).
                    u_accept, u_cause = self.rng_demand.random(), self.rng_demand.random()
                    cause = None
                    if camp and u_cause < (camp_u - 1) / camp_u:
                        cause = self._campaign_eids.get(camp["id"])
                    elif spike > 1 and u_cause < (spike - 1) / spike:
                        cause = spike_eid
                    # un client insatisfait commande moins : probabilité d'achat proportionnelle à sa
                    # satisfaction, plafonnée à 1 au niveau « conforme » (1.0.0 : aucun effet au-dessus de 0,75)
                    accept = u_accept < min(1.0, cust.sat / SAT_REF)
                    if not oms_up:
                        if not accept:
                            continue
                        self.cnt["lost"] += 1
                        inc_e = next((self._incident_eids[i] for i, v in self.incidents_active.items()
                                      if v["kind"] == "app_down" and v.get("target") == "OMS"), None)
                        self.emit("demand.lost", self._minute(h, self.rng_demand), "customer", cid, "COM", "OMS",
                                  inc_e, reason="OMS indisponible")
                        continue
                    # la remise s'applique à toute commande éligible, pas seulement aux achats
                    # « provoqués » par la campagne (cannibalisation de la marge)
                    self._create_order(h, day, cust, seg, cat_cdf, camp, cause, accept)

    def _create_order(self, h, day, cust: Customer, seg, cat_cdf, camp, cause, accept=True):
        rd = self.rng_demand
        n_lines = max(1, int(rd.poisson(seg["lines"] - 1)) + 1)
        cats, ccdf = cat_cdf
        qf = seg.get("qty_factor", 1.0)
        chosen = {}
        br = bisect.bisect_right
        for _ in range(n_lines):
            cat = cats[br(ccdf, rd.random())]
            skus, scdf = self._cat_products(cat)
            sku = skus[br(scdf, rd.random())]
            q = max(1, int(round(rd.gamma(1.6, 0.8 * qf))))
            chosen[sku] = chosen.get(sku, 0) + q
        ts = self._minute(h, rd)
        tv = ts + 1 + int(rd.integers(0, 4))
        u_pay = rd.random()
        u_lost = [rd.random() for _ in chosen]
        if not accept:
            return
        # vente perdue en rupture (A1, D9) : sur les canaux en ligne, un article affiché indisponible
        # partout fait renoncer le client avec la probabilité stockout_loss_prob ; le comptoir B2B attend
        ch = cust.channel
        p_loss = self.params.get("stockout_loss_prob", 0.0)
        if p_loss > 0 and ch != "B2B":
            lost = [sku for (sku, q), u in zip(chosen.items(), u_lost) if u < p_loss and not self._available(sku, q)]
            if lost:
                lost_val = sum(self.products[k].price * chosen[k] for k in lost)
                self.cnt["lines_lost"] += len(lost)
                self.money["lost_value"] += lost_val
                whole = len(lost) == len(chosen)
                if whole:
                    self.cnt["lost"] += 1
                self.emit("demand.lost", ts, "customer", cust.id, "COM", "OMS", cause, reason="article indisponible",
                          skus=lost, whole_order=whole, value=round(lost_val, 2), channel=ch)
                if whole:
                    return
                for k in lost:
                    del chosen[k]
        disc = camp.get("discount", 0.0) if camp else 0.0
        dcats = camp.get("categories") if camp else None
        lines = []
        value = 0.0
        applied = False
        for sku, q in chosen.items():
            pr = self.products[sku]
            d = disc if (disc and (not dcats or pr.category in dcats)) else 0.0
            applied = applied or d > 0
            up = round(pr.price * (1 - d), 2)
            lines.append([sku, q, up, pr.cost])
            value += up * q
        if not applied:
            disc = 0.0
            if camp and cause != self._campaign_eids.get(camp["id"]):
                camp = None
        self._oid += 1
        oid = f"CMD-{self._oid:07d}"
        promise = max(1, self.channels[ch]["promise_days"] + self.params["promise_days_delta"]
                      + sum(int(i.get("magnitude", 0)) for i in self.incidents_active.values() if i["kind"] == "rule_change"))
        o = Order(oid, cust.id, cust.segment, cust.zone, ch, ts, self.add_business_days(day, promise), lines,
                  round(value, 2), disc, camp["id"] if camp else None, cause=cause)
        self.orders[oid] = o
        cust.n_orders += 1
        self.cnt["orders"] += 1
        self.cnt["lines"] += len(lines)
        self.cnt["units"] += sum(l[1] for l in lines)
        self.money["order_value"] += o.value
        o.ev_created = self.emit("order.created", ts, "order", oid, "COM", "OMS", cause,
                                 customer=cust.id, segment=cust.segment, zone=cust.zone, channel=ch,
                                 lines=len(lines), value=o.value, promised_day=o.promised_day,
                                 campaign=o.campaign)
        o.t["created"] = self.last_ts
        # validation (paiement / contrôle)
        if u_pay < 0.012:
            o.status = "rejected"
            self.emit("order.rejected", tv, "order", oid, "COM", "OMS", o.ev_created, reason="paiement refusé")
            o.t["rejected"] = self.last_ts
            self._count("rejected", self.last_ts)
            return
        ev = self.emit("order.validated", tv, "order", oid, "COM", "OMS", o.ev_created)
        o.t["validated"] = self.last_ts
        self._allocate(o, self.last_ts + 1, ev, first=True)

    def _available(self, sku, q) -> bool:
        for W in self.W.values():
            if sku in W["assort"] and W["on_hand"][sku] - W["reserved"][sku] >= q:
                return True
        return False

    def _cat_products(self, cat):
        # Cache propre à l'instance (en 1.0.0 il était partagé par la classe : une simulation
        # « standard » créée après une « découverte » dans le même processus héritait du
        # catalogue réduit de la première).
        cache = self.__dict__.setdefault("_cat_cache", {})
        c = cache.get(cat)
        if c is None:
            prods = [p for p in self.company.products if p.category == cat]
            w = np.array([p.popularity for p in prods]); w /= w.sum()
            c = ([p.sku for p in prods], _cdf(w))
            cache[cat] = c
        return c

    # -------------------------------------------------------- affectation
    def _allocate(self, o: Order, ts, cause, first=False):
        pref = self.company.raw["allocation_preference"][o.zone]
        for wid in pref:
            W = self.W[wid]
            if all(sku in W["assort"] and W["on_hand"][sku] - W["reserved"][sku] >= q for sku, q, *_ in o.lines):
                for sku, q, *_ in o.lines:
                    W["reserved"][sku] += q
                    self.demand_today[wid][sku] = self.demand_today[wid].get(sku, 0) + q
                o.warehouse = wid
                o.status = "allocated"
                self.lines_demand[wid] += len(o.lines)
                e = self.emit("order.allocated", ts, "order", o.id, "LOG", "WMS", cause, warehouse=wid,
                              lines=len(o.lines))
                o.t["allocated"] = self.last_ts        # horodatage = celui de l'événement (A1, D2)
                o.t["ev_allocated"] = e
                W["pick_queue"].append(o.id)
                W["queue_lines"] += len(o.lines)
                if first:
                    # numérateur et dénominateur du taux de service comptés au même instant : le taux
                    # quotidien reste ≤ 1 (en 1.2.0, une commande validée à 23 h 59 et affectée à 0 h 01
                    # comptait au dénominateur d'un jour et au numérateur du suivant : 100,3 %)
                    self._count("allocated_first", self.last_ts)
                    self._count("alloc_first_attempts", self.last_ts)
                return True
        # aucune couverture : mise en attente dans le premier entrepôt qui référence tout
        wid = next((w for w in pref if all(l[0] in self.W[w]["assort"] for l in o.lines)), pref[0])
        W = self.W[wid]
        for sku, q, *_ in o.lines:
            W["backorder_qty"][sku] += q
            self.demand_today[wid][sku] = self.demand_today[wid].get(sku, 0) + q
        missing = [sku for sku, q, *_ in o.lines if W["on_hand"][sku] - W["reserved"][sku] < q]
        self.lines_demand[wid] += len(o.lines)
        o.warehouse = wid
        o.status = "backordered"
        o.backorder_since = ts
        e = self.emit("order.backordered", ts, "order", o.id, "LOG", "WMS", cause, warehouse=wid, missing=missing)
        o.t["ev_backordered"] = e
        o.t["backordered"] = self.last_ts
        o.t["missing"] = missing
        self._count("backordered", self.last_ts)
        if first:
            self._count("alloc_first_attempts", self.last_ts)
        self._count("stockout_events", self.last_ts, len(missing))
        W["backorders"].append(o.id)
        return False

    def _retry_backorders(self, h, wid):
        W = self.W[wid]
        last = W["last_rcpt"]
        keep = deque()
        for oid in W["backorders"]:
            o = self.orders[oid]
            if o.status != "backordered":
                continue
            if all(W["on_hand"][sku] - W["reserved"][sku] >= q for sku, q, *_ in o.lines):
                for sku, q, *_ in o.lines:
                    W["backorder_qty"][sku] -= q
                    W["reserved"][sku] += q
                o.status = "allocated"
                ts = max(self._minute(h), o.t["backordered"] + 1)
                # cause = la dernière réception d'un article qui MANQUAIT à la commande (A1, D1 ; en 1.1.0 :
                # la dernière réception de l'heure, quel que soit l'article — faux dans 87 % des cas)
                miss = o.t.get("missing") or [l[0] for l in o.lines]
                cands = [last[k] for k in miss if k in last] or [last[l[0]] for l in o.lines if l[0] in last]
                cause = max(cands) if cands else o.t.get("ev_backordered")
                o.t["ev_allocated"] = self.emit("order.allocated", ts, "order", oid, "LOG", "WMS",
                                                cause, warehouse=wid, lines=len(o.lines), after_backorder=True)
                o.t["allocated"] = self.last_ts
                W["pick_queue"].append(oid)
                W["queue_lines"] += len(o.lines)
            else:
                keep.append(oid)
        W["backorders"] = keep

    # ------------------------------------------------------------ incidents
    def _update_incidents(self, h):
        for inc in self.params["incidents"]:
            start = inc["start_day"] * 24 + inc.get("start_hour", 0)
            end = start + inc.get("hours", 24)
            iid = inc["id"]
            if h == start:
                self.incidents_active[iid] = inc
                dept, app = _incident_owner(inc)
                self._incident_eids[iid] = self.emit("incident.started", h * 60, "incident", iid, dept, app, None,
                                                     kind=inc["kind"], target=inc.get("target"),
                                                     magnitude=inc.get("magnitude"), hours=inc.get("hours", 24))
                if inc["kind"] == "app_down":
                    self.app_up[inc["target"]] = False
                elif inc["kind"] == "stock_block":
                    self._block_stock(inc, h)
                elif inc["kind"] == "unplanned_campaign":
                    c = {"id": iid, "name": "Campagne non annoncée", "start_day": h // 24,
                         "days": max(1, inc.get("hours", 72) // 24), "uplift": inc.get("magnitude", 1.8),
                         "discount": inc.get("discount", 0.10)}
                    self.campaigns_active[iid] = c
                    self._campaign_eids[iid] = self.emit(
                        "campaign.started", h * 60, "campaign", iid, "MKT", "CRM", self._incident_eids[iid],
                        name=c["name"], uplift=c["uplift"], discount=c["discount"], segments=None, categories=None,
                        auto=False, announced=False)
            elif h == end and iid in self.incidents_active:
                del self.incidents_active[iid]
                dept, app = _incident_owner(inc)
                self.emit("incident.ended", h * 60, "incident", iid, dept, app, self._incident_eids[iid],
                          kind=inc["kind"])
                if inc["kind"] == "app_down":
                    self.app_up[inc["target"]] = True
                elif inc["kind"] == "stock_block":
                    self._unblock_stock(inc, h)
                elif inc["kind"] == "unplanned_campaign" and iid in self.campaigns_active:
                    del self.campaigns_active[iid]
                    self.emit("campaign.ended", h * 60, "campaign", iid, "MKT", "CRM", self._campaign_eids.get(iid))

    def _block_stock(self, inc, h):
        """Rupture provoquée : blocage qualité d'une part du stock libre d'une catégorie (tous entrepôts)."""
        frac = min(1.0, max(0.0, inc.get("magnitude", 0.9)))
        blocked = self.__dict__.setdefault("blocked", {})
        rec = []
        for wid, W in self.W.items():
            for sku in W["assort"]:
                if self.products[sku].category != inc.get("target"):
                    continue
                q = int((W["on_hand"][sku] - W["reserved"][sku]) * frac)
                if q > 0:
                    W["on_hand"][sku] -= q
                    rec.append((wid, sku, q))
                    self.movements.append((h * 60, wid, sku, -q, "blocage_qualite", inc["id"]))
        blocked[inc["id"]] = rec

    def _unblock_stock(self, inc, h):
        for wid, sku, q in self.__dict__.get("blocked", {}).pop(inc["id"], []):
            self.W[wid]["on_hand"][sku] += q
            self.movements.append((h * 60, wid, sku, q, "deblocage_qualite", inc["id"]))

    def _incident_factor(self, kind, target):
        f, eid = 1.0, None
        for inc in self.incidents_active.values():
            if inc["kind"] == kind and inc.get("target") in (target, None, "*"):
                f *= inc.get("magnitude", 0.5)
                eid = self._incident_eids.get(inc["id"])
        return f, eid

    # ------------------------------------------------------------ entrepôt
    def _pick(self, h, wid, W):
        # les équipes présentes sont payées, que le WMS fonctionne ou non
        plan_raw = self.levers.get("plan", {}).get(wid, 1.0)
        # (1.3.0, A1-R2) au-delà de permanent_max, le renfort du plan de charge est de l'intérim :
        # payé au taux intérimaire, productif à 75 %. En deçà, effectif permanent au taux normal.
        pmax = self.params["capacity_plan"].get("permanent_max", 1.1)
        perm, extra = min(plan_raw, pmax), max(0.0, plan_raw - pmax)
        plan = perm + TEMP_PRODUCTIVITY * extra
        rate = self.params.get("picker_cost_h") or PICKER_COST_H
        people = (W["pick_cap"] / self.whs[wid]["pick_rate"]) * self.params["pick_capacity"].get(wid, 1.0) * self.levers["pick"][wid]
        self.money["staff"] += people * perm * rate * (1 + self.params.get("support_staff_ratio", 0.8))
        self.money["temp"] += people * extra * rate * TEMP_COST_H / PICKER_COST_H * (1 + self.params.get("support_staff_ratio", 0.8))
        # (1.3.0) chaque préparateur s'accompagne d'emballeurs, de caristes et d'encadrement
        # (0,8 ETP par défaut) : une capacité de réserve coûte donc réellement, même inoccupée
        self.money["temp"] += W["temp"] * self.scale * TEMP_COST_H * (self.params.get("picker_cost_h") or PICKER_COST_H) / PICKER_COST_H
        if not self.app_up["WMS"]:
            return
        capf, _ = self._incident_factor("warehouse_capacity", wid)
        slow, _ = self._incident_factor("app_slow", "WMS")      # latence du WMS : chaque scan attend
        capf *= slow
        stock_units = sum(W["on_hand"].values())
        # congestion continue : au-delà de 85 % d'occupation, la préparation ralentit jusqu'à −30 % à 100 %
        occ = stock_units / W["storage"]
        congestion = 1.0 - 0.3 * min(1.0, max(0.0, (occ - 0.85) / 0.15))
        base = W["pick_cap"] * self.params["pick_capacity"].get(wid, 1.0) * self.levers["pick"][wid] * plan
        cap = (base * (1 - W["absent"]) + W["temp"] * self.whs[wid]["pick_rate"] * self.scale * 0.75) * capf * congestion
        cap_h = cap  # lignes par heure : une équipe présente à la fois (2 équipes × 8 h)
        self.util[wid][1] += cap_h
        budget = cap_h + W["carry"]
        used = 0.0
        if self.levers.get("pick_triage") and W["pick_queue"]:
            self._triage(h, wid, W)
        q = W["pick_queue"]
        # taux d'erreur : croît avec la pression (file d'attente longue) et l'intérim
        # pression = lignes en file / capacité d'une équipe (compteur exact ; 1.1.0 tronquait à 400 commandes)
        pressure = W["queue_lines"] / max(cap_h * 8, 1)
        err = self.params["pick_error_base"] * (1 + 1.5 * max(0.0, pressure - 1)) * (1 + (W["temp"] > 0) * 0.5)
        while q and budget >= 1:
            o = self.orders[q[0]]
            if o.status == "cancelled":
                q.popleft(); continue
            if o.t["allocated"] >= h * 60:   # affectée dans l'heure : préparable à partir de l'heure suivante
                break
            if "pick_start" not in o.t:
                o.t["pick_start"] = self._minute(h)
            need = len(o.lines) - o.picked_lines
            take = min(need, int(budget))
            o.picked_lines += take
            W["queue_lines"] -= take
            budget -= take
            used += take
            if o.picked_lines >= len(o.lines):
                q.popleft()
                ts = self._minute(h, lo=5)
                o.t["picked"] = ts
                o.status = "picked"
                error = self.rng_ops.random() < 1 - (1 - min(err, 1.0)) ** len(o.lines)
                if error:
                    o.flags.append("error")
                    self.cnt["errors"] += 1
                o.t["ev_picked"] = self.emit("order.picked", ts, "order", o.id, "LOG", "WMS", o.t.get("ev_allocated"),
                                             warehouse=wid, pick_error=error)
                o.t["picked"] = self.last_ts
                W["ready"].append(o.id)
        W["carry"] = min(budget, 1.0)
        self.util[wid][0] += used

    def _triage(self, h, wid, W):
        """Tri de la file quand la logistique est jugée sur la ponctualité : d'abord les commandes encore
        livrables à temps, ensuite celles déjà perdues pour l'indicateur (leur retard ne « coûte » plus rien
        au taux de ponctualité, quel que soit le nombre de jours)."""
        day = h // 24
        tbl = self.company.raw["transit_days"][wid]
        salv, late, fresh = [], [], []
        for oid in W["pick_queue"]:
            o = self.orders[oid]
            if o.t["allocated"] >= h * 60:
                fresh.append(oid)
            elif self.add_business_days(day, tbl[o.zone]) <= o.promised_day:
                salv.append(oid)
            else:
                late.append(oid)
        W["pick_queue"] = deque(salv + late + fresh)

    def _receive(self, h, wid, W):
        rmul = self.params["receive_capacity"].get(wid, 1.0)
        self.money["staff"] += (W["recv_cap"] / self.whs[wid]["receive_rate"]) * rmul * (self.params.get("picker_cost_h") or PICKER_COST_H)
        if not self.app_up["WMS"]:
            return
        cap = W["recv_cap"] * rmul * (1 - W["absent"])
        self.recv_util[wid][1] += cap
        budget = cap + W["recv_carry"]
        used = 0.0
        q = W["receive_queue"]
        received_any = None
        stock_units = sum(W["on_hand"].values())
        while q and budget > 0:
            item = q[0]
            if item["kind"] == "po" and stock_units + item["qty"] > W["storage"]:
                # entrepôt plein : le camion attend (A5, P0-4 ; en 1.1.0 l'occupation montait jusqu'à 550 %)
                self.cnt["receipts_refused"] += 1
                if W.get("refused_day") != h // 24:
                    W["refused_day"] = h // 24
                    # pas de nouveau type d'événement : c'est un retard de réception du bon, motif explicite
                    self.emit("po.delayed", self._minute(h), "purchase_order", item["ref"], "APR", "ERP", item["cause"],
                              reason="réception différée : entrepôt plein", storage_full=True,
                              warehouse=wid, queue=len(q), stock_units=stock_units, storage=W["storage"])
                break
            take = min(item["work"], budget)
            item["work"] -= take
            budget -= take
            used += take
            if item["work"] <= 1e-9:
                q.popleft()
                ts = self._minute(h)
                sku, qty = item["sku"], item["qty"]
                if item["kind"] == "po":
                    W["on_order"][sku] -= qty
                    W["on_hand"][sku] += qty
                    stock_units += qty
                    self.movements.append((ts, wid, sku, qty, "reception_fournisseur", item["ref"]))
                    self.cnt["received_units"] += qty
                    received_any = self.emit("stock.received", ts, "stock", f"{wid}/{sku}", "LOG", "WMS", item["cause"],
                                             warehouse=wid, sku=sku, qty=qty, po=item["ref"])
                    W["last_rcpt"][sku] = received_any
                    po = self.pos_[item["ref"]]
                    po["received_lines"] += 1
                    if po["received_lines"] == len(po["lines"]):
                        po["status"] = "received"
                        po["received_ts"] = ts
                else:  # retour client
                    if sku in W["on_hand"] and item.get("restock", True):
                        W["on_hand"][sku] += qty
                        self.movements.append((ts, wid, sku, qty, "retour_client_remis_en_stock", item["ref"]))
                    received_any = self.emit("return.received", ts, "order", item["ref"], "LOG", "WMS", item["cause"],
                                             warehouse=wid, sku=sku, qty=qty, restocked=item.get("restock", True))
                    if sku in W["on_hand"] and item.get("restock", True):
                        W["last_rcpt"][sku] = received_any
                    o = self.orders[item["ref"]]
                    self._refund(o, ts + 30, received_any, item["amount"], "retour reçu")
        W["recv_carry"] = 0.0
        self.recv_util[wid][0] += used
        if received_any:
            self._retry_backorders(h, wid)

    def _carrier_pickup(self, h, day, wid, W):
        if not self.app_up["TMS"]:
            inc = next((self._incident_eids[i] for i, v in self.incidents_active.items()
                        if v["kind"] == "app_down" and v.get("target") == "TMS"), None)
            if W["ready"]:
                self.emit("shipment.missed_pickup", h * 60, "warehouse", wid, "LOG", "TMS", inc,
                          parcels_waiting=len(W["ready"]), reason="étiquettes indisponibles")
            return
        capf, _ = self._incident_factor("carrier_capacity", wid)
        cmul = self.params["carrier_capacity"].get(wid, 1.0)
        cap = int(W["carrier_cap"] * cmul * capf)
        if cmul > 1:
            # capacité réservée au-delà du contrat : payée qu'elle serve ou non (A5, P0-2)
            self.money["shipping"] += (cmul - 1) * W["carrier_cap"] * CARRIER_SLOT_COST
        cutoff_min = h * 60
        ready, rest = [], []
        left = 0
        used_parcels = 0
        for oid in W["ready"]:
            o = self.orders[oid]
            if o.t["picked"] < cutoff_min:
                np_ = self._parcels(o)
                if used_parcels + np_ <= cap or (not ready and np_ > cap):
                    ready.append(oid)
                    used_parcels += np_
                    continue
                left += 1
            rest.append(oid)
        W["ready"] = rest
        cd = self.carrier_day[wid]
        cd[0] += used_parcels; cd[1] += cap; cd[2] += left
        tbl = self.company.raw["transit_days"][wid]
        for oid in ready:
            o = self.orders[oid]
            ts = cutoff_min + int(self.rng_ops.integers(5, 40))
            for sku, q, *_ in o.lines:
                W["on_hand"][sku] -= q
                W["reserved"][sku] -= q
                self.movements.append((ts, wid, sku, -q, "expedition", oid))
            self._shid += 1
            shid = f"EXP-{self._shid:07d}"
            o.status = "shipped"
            o.t["shipped"] = ts
            weight = sum(self.products[s].weight * q for s, q, *_ in o.lines)
            self.shipments[shid] = {"id": shid, "order": oid, "warehouse": wid, "zone": o.zone, "ts": ts,
                                    "weight": round(weight, 2), "carrier": self.carrier["id"]}
            o.t["shipment"] = shid
            e = self.emit("order.shipped", ts, "order", oid, "LOG", "TMS", o.t.get("ev_picked"), warehouse=wid,
                          shipment=shid, weight=round(weight, 2))
            o.t["shipped"] = self.last_ts
            o.t["ev_shipped"] = e
            self.cnt["shipped"] += 1
            rev = sum(up * q for _, q, up, _ in o.lines)
            self.money["revenue"] += rev
            self.money["cogs"] += sum(c * q for _, q, _, c in o.lines)
            parcels = self._parcels(o)
            self.cnt["parcels"] += parcels
            self.shipments[shid]["parcels"] = parcels
            self.money["shipping"] += self.carrier["cost_per_parcel"] * parcels + 0.35 * weight
            self.money["commission"] += rev * self.channels[o.channel]["commission"]
            # transit : délai de base + aléa (jours ouvrés, pas de livraison le dimanche)
            r = self.rng_ops.random()
            t = tbl[o.zone] + (0 if r < 0.85 else 1 if r < 0.96 else 2)
            dday = self.add_business_days(day, t)
            dh = dday * 24 + int(self.rng_ops.integers(9, 19))
            self.schedule(dh, "delivery", oid)

    def _parcels(self, o) -> int:
        w = o.t.get("weight")
        if w is None:
            w = o.t["weight"] = sum(self.products[s].weight * q for s, q, *_ in o.lines)
        return max(1, math.ceil(w / PARCEL_MAX_KG))

    def _on_delivery(self, h, oid):
        o = self.orders[oid]
        ts = self._minute(h)
        day = h // 24
        if self.rng_ops.random() < self.carrier["fail_rate"] and o.delivery_attempts < 2:
            o.delivery_attempts += 1
            self.cnt["delivery_failed"] += 1
            e = self.emit("delivery.failed", ts, "order", oid, "LOG", "TMS", o.t.get("ev_shipped"),
                          reason="destinataire absent", attempt=o.delivery_attempts)
            o.t["ev_shipped"] = e
            nd = self.add_business_days(day, 1)
            self.schedule(nd * 24 + int(self.rng_ops.integers(9, 19)), "delivery", oid)
            return
        o.status = "delivered"
        o.t["delivered"] = ts
        late = max(0, day - o.promised_day)
        self.cnt["delivered"] += 1
        if late:
            o.flags.append("late")
            self.cnt["late"] += 1
            self.cnt["late_days_sum"] += late
            if late == 1:
                self.cnt["late1"] += 1
        else:
            self.cnt["on_time"] += 1
        damaged = self.rng_ops.random() < self.params["damage_rate"]
        if damaged:
            o.flags.append("damage")
            self.cnt["damages"] += 1
        e = self.emit("order.delivered", ts, "order", oid, "LOG", "TMS", o.t.get("ev_shipped"),
                      late_days=late, damaged=damaged, on_time=late == 0)
        o.t["delivered"] = self.last_ts
        o.t["ev_delivered"] = e
        self._post_delivery(o, ts, late, damaged, e)

    # ---------------------------------------------------- service client
    def _post_delivery(self, o: Order, ts, late, damaged, cause):
        seg = self.segments[o.segment]
        if late and o.channel == "B2B":
            # pénalité contractuelle des clients professionnels (A1, D14) : la saturation a un coût immédiat
            pen = round(o.value * min(0.15, B2B_LATE_PENALTY * late), 2)
            self.money["penalties"] += pen
            self.emit("refund.issued", ts + 60, "order", o.id, "SAV", "ERP", cause, amount=pen,
                      reason="pénalité de retard contractuelle", penalty=True)
        sens = seg["delay_sensitivity"]
        rs = self.rng_service
        # 0,82 : une livraison conforme satisfait sans enthousiasmer. En 1.0.0, le score de 1,0
        # faisait dériver la satisfaction moyenne vers le haut (0,75 → 0,82 en 4 mois) sans cause métier.
        score = SCORE_CONFORME - min(0.6, 0.13 * late * sens)
        reason = None
        if "error" in o.flags:
            score -= 0.4
            if rs.random() < 0.85:
                reason = "erreur de préparation"
        if damaged:
            score -= 0.3
            if rs.random() < 0.8:
                reason = reason or "colis endommagé"
        if late and reason is None and rs.random() < min(0.6, (0.06 + 0.1 * late) * sens):
            reason = "retard de livraison"
        if reason:
            self._open_ticket(o, ts + int(rs.integers(60, 60 * 30)), reason, cause)
        else:
            self._experience(o, ts, score, cause, "livraison")

    def _first_response(self, tk, ts, template=False) -> int:
        """Première réponse au client : c'est elle que mesure l'indicateur « délai de réponse »."""
        tk["answered"] = ts
        resp_h = (ts - tk["created"]) / 60
        self.cnt["tickets_answered"] += 1
        self.cnt["response_h_sum"] += resp_h
        extra = {"template": True} if template else {}
        tk["ev_answered"] = self.emit("ticket.answered", ts, "ticket", tk["id"], "SAV", "HDK", tk["ev"],
                                      response_hours=round(resp_h, 1), **extra)
        return tk["ev_answered"]

    def _open_ticket(self, o: Order, ts, reason, cause, reopens=0, origin_created=None):
        self._tid += 1
        tid = f"TKT-{self._tid:06d}"
        tk = {"id": tid, "order": o.id, "customer": o.customer, "reason": reason, "created": ts,
              "answered": None, "resolved": None, "outcome": None, "work": 1.0, "reopens": reopens,
              "origin_created": origin_created if origin_created is not None else ts}
        tk["cause"] = cause
        self.tickets[tid] = tk
        o.flags.append("claim")
        # l'ouverture est souvent dans une heure future : l'événement ticket.opened n'est émis qu'à l'heure
        # réelle d'ouverture, via l'échéancier (A4, demande 3 : aucun événement daté après l'horloge)
        self.schedule(ts // 60, "ticket_queue", tid)

    def _on_ticket_queue(self, h, tid):
        tk = self.tickets[tid]
        tk["ev"] = self.emit("ticket.opened", tk["created"], "ticket", tid, "SAV", "HDK", tk.pop("cause", None),
                             order=tk["order"], reason=tk["reason"], reopened=tk["reopens"] > 0)
        # compté le jour où le ticket existe réellement (horodatage de l'événement ticket.opened)
        self.cnt["tickets"] += 1
        self.ticket_queue.append(tid)

    def _customer_service(self, h):
        C = self.company.raw["customer_service"]
        agents = self.params["cs_agents"] if self.params["cs_agents"] is not None else C["agents"] * self.scale
        self.money["cs"] += agents * CS_COST_H
        if not self.app_up["HDK"]:
            return
        rush = self.levers.get("cs_rush", 0.0)
        # capacité fractionnaire reportée d'heure en heure (en 1.0.0, 0,9 conseiller × 3,2 tickets/h
        # ne traitait que 2 tickets/h au lieu de 2,88 : le profil découverte saturait artificiellement)
        self.cnt["cs_capacity"] += agents * C["tickets_per_agent_hour"]
        budget = agents * C["tickets_per_agent_hour"] + self.__dict__.get("cs_carry", 0.0)
        rs = self.rng_service
        if rush > 0:
            # objectif de délai de première réponse : un accusé de réception personnalisé (coût 0,15 ticket)
            # part vers chaque nouveau ticket, dans la limite de 30 % × rush de la capacité de l'heure.
            # L'indicateur mesuré (première réponse) s'effondre ; le traitement réel, lui, attend.
            ack_budget = budget * 0.3 * rush
            for tid in self.ticket_queue:
                if ack_budget < 0.15:
                    break
                tk = self.tickets[tid]
                if tk["answered"] is None:
                    ack_budget -= 0.15
                    budget -= 0.15
                    ts = max(self._minute(h, rs), tk["created"] + 5)
                    self._first_response(tk, ts, template=True)
        while self.ticket_queue and budget >= 1:
            tid = self.ticket_queue.popleft()
            tk = self.tickets[tid]
            budget -= 1
            ts = max(self._minute(h, rs), tk["created"] + 5, (tk["answered"] or 0) + 5)
            if tk["answered"] is None:
                e = self._first_response(tk, ts)
            else:
                e = tk["ev_answered"]
            o = self.orders[tk["order"]]
            reason = tk["reason"]
            resp_h = (ts - tk["created"]) / 60     # délai réel de prise en charge
            penalty = min(0.35, 0.012 * resp_h)   # une prise en charge lente dégrade la satisfaction
            if rush > 0 and rs.random() < 0.35 * rush:
                # traitement expédié pour tenir la cadence : le problème n'est pas résolu, le client relancera
                tk["outcome"] = "clôturé sans résolution"
                tk["resolved"] = ts + 2
                self.cnt["tickets_unresolved"] += 1
                er = self.emit("ticket.resolved", ts + 2, "ticket", tid, "SAV", "HDK", e, outcome=tk["outcome"],
                               hasty=True)
                self._experience(o, ts + 2, 0.35, er, "réclamation non résolue")
                if tk.get("reopens", 0) < 2:
                    self._open_ticket(o, ts + int(rs.integers(24 * 60, 72 * 60)), reason, er,
                                      reopens=tk.get("reopens", 0) + 1,
                                      origin_created=tk.get("origin_created", tk["created"]))
                continue
            if reason == "retard de livraison":
                tk["outcome"] = "geste commercial"
                amt = round(0.1 * o.value, 2)
                self._refund(o, ts + 2, e, amt, "geste commercial retard")
                score = 0.55 - penalty
            elif reason == "colis endommagé":
                tk["outcome"] = "remboursement"
                self._refund(o, ts + 2, e, o.value, "colis endommagé")
                score = 0.5 - penalty
            else:  # erreur de préparation : retour du mauvais article + réexpédition non modélisée → remboursement partiel
                tk["outcome"] = "retour"
                sku, qty, up, _ = o.lines[0]
                o.flags.append("return")
                self.cnt["returns"] += 1
                er = self.emit("return.requested", ts + 3, "order", o.id, "SAV", "HDK", e, sku=sku, qty=qty)
                arr = (ts // 60) + 24 * int(rs.integers(2, 6))
                self.schedule(arr, "return_arrival", {"order": o.id, "sku": sku, "qty": qty, "cause": er,
                                                     "amount": round(up * qty, 2), "restock": True})
                score = 0.45 - penalty
            tk["resolved"] = ts + 5
            self.cnt["tickets_resolved"] += 1
            self.cnt["resolution_h_sum"] += (ts + 5 - tk.get("origin_created", tk["created"])) / 60
            self.emit("ticket.resolved", ts + 5, "ticket", tid, "SAV", "HDK", e, outcome=tk["outcome"])
            self._experience(o, ts + 5, max(0.0, score), e, "réclamation")
        self.cs_carry = min(budget, 1.0) if self.ticket_queue else 0.0

    def _on_return_arrival(self, h, item):
        o = self.orders[item["order"]]
        W = self.W[o.warehouse]
        W["receive_queue"].append({"kind": "return", "ref": o.id, "sku": item["sku"], "qty": item["qty"],
                                   "work": 1.5, "cause": item["cause"], "amount": item["amount"],
                                   "restock": item["restock"]})

    def _refund(self, o: Order, ts, cause, amount, reason):
        self.money["refunds"] += amount
        o.flags.append("refunded")
        self.emit("refund.issued", ts, "order", o.id, "SAV", "ERP", cause, amount=round(amount, 2), reason=reason)

    def _experience(self, o: Order, ts, score, cause, source):
        c = self.customers[o.customer]
        sens = self.segments[o.segment]["delay_sensitivity"]
        # mémoire asymétrique : une mauvaise expérience pèse plus qu'une bonne (A5, P1-1)
        w = 0.45 if score < c.sat else 0.2
        c.sat = (1 - w) * c.sat + w * score
        p_churn = max(0.0, 0.6 - score) * 0.45 * sens
        if c.active and self.rng_cust.random() < p_churn:
            self._churn(c.id, ts // 1440, cause, reason=f"expérience dégradée ({source})")

    # ------------------------------------------------------ approvisionnement
    def _review_days(self, sup) -> int:
        """Période de revue : paramètre global s'il est fixé, sinon celle du fournisseur (A1, D5)."""
        r = self.params.get("review_period_days")
        return int(r) if r else int(sup.get("review_days", 1))

    def _safety(self, W, sku, sup, f, L, R) -> float:
        """Stock de sécurité = z·√((L+R)·σ_d² + (f·σ_L)²) + couverture de sécurité du fournisseur.
        Le second terme (variabilité du délai) domine pour les importations : c'est lui qui fait
        détenir 2 à 4 semaines de stock à un importateur maritime (1.1.0 l'ignorait : 4 jours de stock)."""
        sig = W["sigma"][sku]
        sl = sup.get("lead_cv", 0.0) * L
        lead_term = (f * sl) ** 2 if self.params.get("safety_lead_term", False) else 0.0
        return self.levers["z"] * math.sqrt((L + R) * sig * sig + lead_term) \
            + f * sup.get("safety_days", 0.0) * self.params.get("safety_days_factor", 1.0)

    def _replenish(self, h, day):
        p = self.params
        if not self.app_up["ERP"]:
            return
        bias, _ = self._incident_factor("forecast_bias", None)
        beta = p.get("supply_line_weight", 1.0)
        orders_by_sup: dict[tuple, list] = {}
        for wid, W in self.W.items():
            for sku in W["assort"]:
                pr = self.products[sku]
                sup = self.suppliers[pr.supplier]
                R = self._review_days(sup)
                if (day + sup.get("review_offset", 0)) % R != 0:
                    continue
                L = sup["lead_days"] * p["supplier_lead_multiplier"].get(pr.supplier, 1.0)
                f = W["fcst"][sku] * (bias if bias != 1.0 else 1.0)
                target = f * (L + R) + self._safety(W, sku, sup, f, L, R)
                # beta = poids accordé aux commandes déjà en route (1 = toutes prises en compte ;
                # Sterman, 1989 : les joueurs du « beer game » n'en comptent souvent qu'un tiers)
                position = W["on_hand"][sku] - W["reserved"][sku] + beta * W["on_order"][sku] - W["backorder_qty"][sku]
                gap = target - position
                if gap <= 0:
                    continue
                qty = gap / max(p["adjust_days"], 1e-6)
                if qty < 0.5 * sup["moq"] and position > f * L:
                    continue
                qty = int(math.ceil(max(qty, 1) / sup["moq"]) * sup["moq"])
                orders_by_sup.setdefault((pr.supplier, wid), []).append((sku, qty, round(position, 1), round(target, 1)))
        for (sid, wid), lines in orders_by_sup.items():
            self._send_po(h, day, sid, wid, lines)

    def _send_po(self, h, day, sid, wid, lines):
        sup = self.suppliers[sid]
        p = self.params
        self._poid += 1
        poid = f"BC-{self._poid:06d}"
        ts = h * 60 + int(self.rng_supply.integers(0, 30))
        units = sum(q for _, q, *_ in lines)
        dec = self.emit("replenishment.decided", ts, "purchase_order", poid, "APR", "ERP", None, supplier=sid,
                        warehouse=wid, lines=len(lines), units=units,
                        rule=f"stock de base : cible = prévision × (délai + revue) + z·σ·√(délai+revue), z={self.levers['z']:.2f}",
                        detail=[{"sku": s, "qty": q, "position": pos, "target": tg} for s, q, pos, tg in lines[:12]])
        e = self.emit("po.sent", ts + 2, "purchase_order", poid, "APR", "ERP", dec, supplier=sid, warehouse=wid, units=units)
        # délai fournisseur : log-normal autour du délai moyen, fiabilité, capacité hebdomadaire
        L = sup["lead_days"] * p["supplier_lead_multiplier"].get(sid, 1.0)
        cv = sup["lead_cv"]
        s2 = math.log(1 + cv * cv)
        lead = float(self.rng_supply.lognormal(math.log(L) - s2 / 2, math.sqrt(s2)))
        delayed_reason = None
        if self.rng_supply.random() > sup["reliability"]:
            lead *= 1.5 + self.rng_supply.random() * 0.5
            delayed_reason = "aléa fournisseur"
        f, inc_e = self._incident_factor("supplier_delay", sid)
        if inc_e:
            lead *= (1 / f if f < 1 else f)
            delayed_reason = "incident fournisseur"
        week = (day + int(lead)) // 7
        cap = sup["weekly_capacity"] * self.scale
        load = self.supplier_week_load.get((sid, week), 0.0)
        pushed = 0
        while load + units > cap and load > 0:
            week += 1
            lead += 7
            pushed += 7
            delayed_reason = "capacité fournisseur saturée"
            load = self.supplier_week_load.get((sid, week), 0.0)
        # date confirmée par le fournisseur (A1, D3) : délai nominal + report de capacité connu à la
        # commande, SANS les aléas ; c'est la référence du taux de ponctualité fournisseur
        confirmed_h = (h + int((L + pushed) * 24)) // 24 * 24 + 12
        self.supplier_week_load[(sid, week)] = load + units
        arrival_h = h + int(lead * 24)
        arrival_h = (arrival_h // 24) * 24 + 8 + int(self.rng_supply.integers(0, 6))
        self.pos_[poid] = {"id": poid, "supplier": sid, "warehouse": wid, "ts": ts + 2,
                           "lines": [{"sku": s, "qty": q} for s, q, *_ in lines], "units": units,
                           "expected_h": arrival_h, "confirmed_h": confirmed_h, "status": "sent", "received_lines": 0,
                           "delay_reason": delayed_reason, "lead_days": round(lead, 2), "ev": e}
        W = self.W[wid]
        for s, q, *_ in lines:
            W["on_order"][s] += q
        self.cnt["po_units"] += units
        self.cnt["po_lines"] += len(lines)
        self.cnt["po_count"] += 1
        # coût fixe d'un bon (administration, transport amont) : incite à regrouper (A1, D5)
        self.money["purchasing"] += self.suppliers[sid].get(
            "po_fixed_cost", self.company.raw.get("purchasing", {}).get("po_fixed_cost", 0.0)) * self.scale
        self.po_units_sup[sid] += units
        if delayed_reason:
            self.emit("po.delayed", ts + 5, "purchase_order", poid, "APR", "ERP", inc_e or e, reason=delayed_reason,
                      lead_days=round(lead, 1))
        self.schedule(arrival_h, "po_arrival", poid)

    def _on_po_arrival(self, h, poid):
        po = self.pos_[poid]
        # grève portuaire ou retard en cours : l'arrivée est repoussée
        f, inc_e = self._incident_factor("supplier_delay", po["supplier"])
        if inc_e and not po.get("postponed"):
            po["postponed"] = True
            inc = next(v for v in self.incidents_active.values() if v["kind"] == "supplier_delay"
                       and v.get("target") in (po["supplier"], None, "*"))
            end = inc["start_day"] * 24 + inc.get("start_hour", 0) + inc.get("hours", 24)
            self.emit("po.delayed", h * 60, "purchase_order", poid, "APR", "ERP", inc_e, reason="livraison bloquée par l'incident")
            self.schedule(end + int(self.rng_supply.integers(0, 24)), "po_arrival", poid)
            return
        ts = self._minute(h, self.rng_supply)
        po["status"] = "arrived"
        po["arrived_ts"] = ts
        e = self.emit("po.arrived", ts, "purchase_order", poid, "LOG", "WMS", po["ev"], warehouse=po["warehouse"],
                      units=po["units"], late=(h // 24 > po.get("confirmed_h", po["expected_h"]) // 24),
                      late_days=max(0, h // 24 - po.get("confirmed_h", po["expected_h"]) // 24))
        W = self.W[po["warehouse"]]
        for ln in po["lines"]:
            W["receive_queue"].append({"kind": "po", "ref": poid, "sku": ln["sku"], "qty": ln["qty"],
                                       "work": self.__dict__.get("line_overhead", 1.0) + ln["qty"] / 40, "cause": e})

    # ------------------------------------------------------------ pilotage
    def _window(self, day, key, n=7):
        rows = self.daily[max(0, day - n):day]
        return rows

    def _managers(self, day):
        p = self.params
        delay = p["decision_delay_days"]
        if p.get("decision_mode") == "centralized":
            # consolidation, remontée et arbitrage : l'information met plus longtemps à produire une décision
            delay += p.get("central_delay_days", 0)
        rows = self._window(day, None)
        if not rows:
            return
        tk_in = sum(r["tickets"] for r in rows)
        obs = {
            "otd": _ratio(sum(r["on_time"] for r in rows), sum(r["delivered"] for r in rows)),
            "fill": _ratio(sum(r["allocated_first"] for r in rows), sum(r["alloc_first_attempts"] for r in rows)),
            "stock_days": rows[-1]["stock_days"],
            "cost_per_parcel": _ratio(sum(r["logistics_cost"] for r in rows), sum(r["shipped"] for r in rows)),
            "util": {w: _ratio(sum(r["pick_used_" + w] for r in rows), sum(r["pick_cap_" + w] for r in rows)) for w in self.W},
            # file en jours de capacité moyenne des jours ouvrés (en 1.0.0 : capacité du dernier jour, un
            # dimanche fermé → division par 1 → file « en lignes » comparée à 0,6 jour : renfort systématique)
            "backlog_days": {w: rows[-1]["backlog_lines_" + w] / _open_cap(rows, w) for w in self.W},
            "revenue": sum(r["revenue"] for r in rows),
            "margin": _ratio(sum(r["op_profit"] for r in rows), sum(r["revenue"] for r in rows)),
            "response_hours": _ratio(sum(r["response_h_sum"] for r in rows), sum(r["tickets_answered"] for r in rows)),
            "reopen_rate": _ratio(sum(r["tickets_unresolved"] for r in rows), tk_in),
        }
        for k in ("otd", "fill", "cost_per_parcel", "margin"):
            if obs[k] is None:
                obs[k] = {"otd": 1.0, "fill": 1.0, "cost_per_parcel": 0.0, "margin": 0.0}[k]
        for w in self.W:
            if obs["util"][w] is None:
                obs["util"][w] = 0.0
        cause = None
        if p.get("decision_source", "engine") == "observed" and p.get("data_incidents"):
            obs, cause = self._observe(obs, rows, day)
        self.schedule((day + delay) * 24 + 7, "decision", {"measured_day": day, "obs": obs, "cause": cause})

    def _observe(self, obs, rows, day):
        """(1.3.0, proposition A3) Ce que la plateforme data aurait publié : les responsables décident sur un
        chiffre déformé par les incidents de données actifs. Formules de docs/demandes/a2-simulation.md (A3)."""
        obs = dict(obs)
        cause = None
        for di in self.params.get("data_incidents") or []:
            j0, kind = di["start_day"], di["kind"]
            end = j0 + di.get("days", 10 ** 6)
            if not j0 <= day < end + 1:
                continue
            touched = {}
            if kind == "definition_incoherente":
                # le SQL de la ponctualité compte J+1 comme à l'heure (tout l'historique est recalculé)
                touched["otd"] = _ratio(sum(r["on_time"] + r.get("late1", 0) for r in rows), sum(r["delivered"] for r in rows))
            elif kind == "mauvaise_unite":
                # prix saisis en florins dans la colonne des centimes à partir de J0 (approximation : CA des jours ≥ J0+1)
                rev = sum(r["revenue"] for r in rows)
                rev_obs = sum(r["revenue"] / 100 if r["day"] >= j0 + 1 else r["revenue"] for r in rows)
                touched["revenue"] = rev_obs
                touched["margin"] = _ratio(sum(r["op_profit"] for r in rows) - (rev - rev_obs), rev_obs)
            elif kind == "arrivee_tardive" and j0 + 1 <= day <= j0 + 3:
                # fichier transporteur de J0 reçu à J0+3 : J0 absent du coût par colis, marge de J0 sans transport
                keep = [r for r in rows if r["day"] != j0]
                touched["cost_per_parcel"] = _ratio(sum(r["logistics_cost"] for r in keep), sum(r["shipped"] for r in keep))
                ship0 = sum(r["shipping"] for r in rows if r["day"] == j0)
                touched["margin"] = _ratio(sum(r["op_profit"] for r in rows) + ship0, sum(r["revenue"] for r in rows))
            for k, v in touched.items():
                if v is None:
                    continue
                cause = self.emit("data.distorted", day * 1440 + 360, "kpi", k, "DSI", "BI", cause,
                                  kpi=k, true=obs[k], observed=round(v, 4) if isinstance(v, float) else v,
                                  data_incident=kind)
                obs[k] = v
        return obs, cause

    def _propose(self, obs, day):
        """Décisions que chaque responsable prendrait seul, au vu de SON indicateur.
        Chaque proposition : (département, cible, levier, opération, valeur, action, raison, nature)."""
        m = self.params["managers"]
        props = []
        # référence d'un objectif relatif : la semaine observée lors de la PREMIÈRE décision du responsable
        # (« −5 % par rapport à aujourd'hui » au moment où on lui fixe l'objectif)
        mref = self.__dict__.setdefault("mgr_ref", {})
        for k in ("cost_per_parcel", "stock_days", "revenue"):
            if k not in mref and obs.get(k):
                mref[k] = obs[k]
        if m.get("LOG") == "cost":
            # cible absolue (LOG_target) ou, par défaut, −5 % sur le coût par colis de référence
            target = m.get("LOG_target") or round(m.get("LOG_target_rel", 0.95) * mref.get("cost_per_parcel", 0), 2)
            for w in self.W:
                if obs["cost_per_parcel"] > target * 1.03:
                    props.append(("LOG", w, "pick", "mul", 0.92, "réduction des effectifs de préparation −8 %",
                                  f"coût par colis {obs['cost_per_parcel']:.2f} au-dessus de la cible {target}", "cut"))
                elif obs["cost_per_parcel"] < target * 0.95:
                    props.append(("LOG", w, "pick", "mul", 1.03, "effectifs de préparation +3 %",
                                  "coût par colis sous la cible : marge de manœuvre", "add"))
        elif m.get("LOG") == "otd":
            target = m.get("LOG_otd_target", 0.92)
            if obs["otd"] < target and not self.levers.get("pick_triage"):
                props.append(("LOG", "*", "triage", "set", True,
                              "priorité aux commandes encore livrables à temps (les retards attendront)",
                              f"ponctualité {obs['otd']:.0%} sous l'objectif {target:.0%}", "game"))
        elif m.get("LOG") == "service":
            for w in self.W:
                if obs["backlog_days"][w] > 0.6:
                    props.append(("LOG", w, "pick", "mul", 1.12, "renfort de préparation +12 %",
                                  "file de préparation > 0,6 jour", "add"))
                elif obs["util"][w] < 0.7:
                    props.append(("LOG", w, "pick", "mul", 0.95, "allègement des équipes −5 %", "utilisation < 70 %", "cut"))
        if m.get("APR") == "stock":
            # cible absolue (APR_target) ou, par défaut, −15 % sur les jours de stock de référence
            target = m.get("APR_target") or round(m.get("APR_target_rel", 0.85) * mref.get("stock_days", 0), 1)
            if obs["stock_days"] is not None and obs["stock_days"] > target:
                props.append(("APR", "*", "z", "add", -0.3, "stock de sécurité abaissé (z −0,3)",
                              f"jours de stock {obs['stock_days']} au-dessus de la cible {target}", "cut"))
        elif m.get("APR") == "service":
            if obs["fill"] < 0.95:
                props.append(("APR", "*", "z", "add", 0.3, "stock de sécurité relevé (z +0,3)", "taux de service < 95 %", "add"))
        if m.get("COM") == "revenue":
            target = m.get("COM_target", None)
            if target is None:
                # référence : chiffre d'affaires de la semaine de référence × COM_target_rel (défaut 1,0)
                # (en 1.0.0 : le chiffre du 7e jour × 7, un dimanche presque sans expédition)
                target = mref.get("revenue", 0) * m.get("COM_target_rel", 1.0)
            running = any(c.get("auto") for c in self.campaigns_active.values()) or any(
                c["start_day"] > day for c in self.__dict__.get("auto_campaigns", []))
            if obs["revenue"] < target * 1.05 and not running:
                props.append(("COM", "*", "promo", "set", 1.35, "promotion réactive −12 % pendant 5 jours",
                              f"chiffre d'affaires hebdomadaire {obs['revenue']:,.0f} sous l'objectif {target * 1.05:,.0f}".replace(",", " "),
                              "revenue"))
        if m.get("SAV") == "speed":
            target = m.get("SAV_target", 6.0)
            rt = obs["response_hours"]
            if rt is not None and rt > target:
                props.append(("SAV", "*", "cs_rush", "add", 0.25, "consigne : répondre plus vite, quitte à clore sans résoudre",
                              f"délai de réponse {rt:.1f} h au-dessus de l'objectif {target} h", "game"))
        if m.get("DG") == "global":
            if obs["otd"] < 0.9:
                for w in self.W:
                    if obs["util"][w] > 0.85:
                        props.append(("DG", w, "pick", "mul", 1.1, "arbitrage pour la promesse client : préparation +10 %",
                                      "ponctualité < 90 %", "add"))
                if obs["fill"] < 0.95:
                    props.append(("DG", "*", "z", "add", 0.2, "arbitrage pour la promesse client : z +0,2",
                                  "ponctualité < 90 % et service < 95 %", "add"))
            elif obs["margin"] < 0.06 and obs["otd"] > 0.94:
                for w in self.W:
                    if obs["util"][w] < 0.8:
                        props.append(("DG", w, "pick", "mul", 0.95, "arbitrage pour la marge : préparation −5 %",
                                      "marge < 6 % et ponctualité confortable", "cut"))
                props.append(("DG", "*", "z", "add", -0.1, "arbitrage pour la marge : z −0,1",
                              "marge < 6 % et ponctualité confortable", "cut"))
        return props

    def _arbitrate(self, props, obs):
        """Mode centralisé : la direction voit l'ensemble des indicateurs et refuse les décisions
        locales qui dégradent un objectif global ; elle coordonne aussi les départements
        (une promotion acceptée s'accompagne d'un renfort de préparation)."""
        kept, refused, extra = [], [], []
        max_util = max(obs["util"].values()) if obs["util"] else 0.0
        for pr in props:
            dept, target, lever, op, val, action, why, nature = pr
            veto = None
            if lever == "pick" and nature == "cut" and (obs["otd"] < 0.92 or obs["backlog_days"].get(target, 0) > 0.5):
                veto = f"ponctualité {obs['otd']:.0%} ou file de préparation trop élevée"
            elif lever == "z" and nature == "cut" and obs["fill"] < 0.95:
                veto = f"taux de service {obs['fill']:.0%} < 95 %"
            elif lever == "promo" and (obs["otd"] < 0.90 or max_util > 0.9):
                veto = f"entrepôts saturés (utilisation max {max_util:.0%}) ou ponctualité {obs['otd']:.0%} < 90 %"
            elif lever == "cs_rush" and obs.get("reopen_rate") and obs["reopen_rate"] > 0.05:
                veto = f"taux de relance {obs['reopen_rate']:.0%} : la vitesse se paie en réclamations répétées"
            if veto:
                refused.append((pr, veto))
            else:
                kept.append(pr)
                if lever == "promo":
                    for w in self.W:
                        extra.append(("DG", w, "pick", "mul", 1.1, "coordination : préparation +10 % pour la promotion",
                                      "promotion acceptée", "add"))
        return kept + extra, refused

    def _on_decision(self, h, payload):
        p = self.params
        obs = payload["obs"]
        day = h // 24
        props = self._propose(obs, day)
        refused = []
        if p.get("decision_mode") == "centralized":
            props, refused = self._arbitrate(props, obs)
        acts = []
        for dept, target, lever, op, val, action, why, nature in props:
            if lever == "pick":
                cur = self.levers["pick"][target]
                self.levers["pick"][target] = min(2.0, max(0.5, cur * val))
            elif lever == "z":
                lo = 0.5 if dept == "DG" else 0.0
                self.levers["z"] = min(3.5, max(lo, self.levers["z"] + val))
                action = f"{action} → z={self.levers['z']:.2f}"
            elif lever == "cs_rush":
                self.levers["cs_rush"] = min(1.0, max(0.0, self.levers.get("cs_rush", 0.0) + val))
            elif lever == "triage":
                self.levers["pick_triage"] = bool(val)
            elif lever == "promo":
                cid = f"PROMO-AUTO-{day}"
                self.__dict__.setdefault("auto_campaigns", []).append(
                    {"id": cid, "name": "Promotion réactive", "start_day": day + 1, "days": 5, "uplift": val,
                     "discount": 0.12, "auto": True, "cost": 800 * self.scale})
            acts.append((dept, target, action, why))
        for dept, target, action, why in acts:
            e = self.emit("manager.decision", h * 60 + 5, "department", dept, dept, "BI", payload.get("cause"), target=target,
                          action=action, reason=why, measured_day=payload["measured_day"],
                          delay_days=day - payload["measured_day"])
            self.decisions.append({"day": day, "measured_day": payload["measured_day"], "dept": dept,
                                   "target": target, "action": action, "reason": why, "event": e})
            if action.startswith("promotion"):
                self.auto_campaigns[-1]["cause"] = e
        for (dept, target, lever, op, val, action, why, nature), veto in refused:
            e = self.emit("manager.decision", h * 60 + 6, "department", "DG", "DG", "BI", None, target=target,
                          action=f"refusé : {action} (proposé par {dept})", reason=veto, vetoed=True,
                          measured_day=payload["measured_day"], delay_days=day - payload["measured_day"])
            self.decisions.append({"day": day, "measured_day": payload["measured_day"], "dept": "DG",
                                   "target": target, "action": f"refusé : {action} (proposé par {dept})",
                                   "reason": veto, "event": e})

    def _season_index(self, day) -> float:
        doy = self.date_of(day).timetuple().tm_yday
        return sum(c["share"] * season_factor(c["season"], doy) for c in self.cats.values())

    def _fixed_costs(self) -> float:
        fc = self.company.raw.get("fixed_costs")
        if not fc:
            return self.company.raw.get("fixed_costs_per_day", 0) * self.scale
        rent = fc.get("rent_per_storage_unit_day", 0.0) * sum(W["storage"] for W in self.W.values())
        return rent + (fc.get("it_per_day", 0) + fc.get("headquarters_per_day", 0) + fc.get("other_per_day", 0)) * self.scale

    def _plan_capacity(self, day, cp):
        """Effectif de préparation de la semaine = lignes prévues / capacité nominale / utilisation visée.
        Prévision : lignes demandées à l'entrepôt la semaine écoulée × évolution saisonnière attendue.
        Par paliers de 5 %, borné [min, max]. Délai : la semaine écoulée (information en retard d'une semaine)."""
        rows = self.daily[max(0, day - 7):day]
        if len(rows) < 7:
            return
        s_last = sum(self._season_index(d) for d in range(day - 7, day)) / 7
        s_next = sum(self._season_index(d) for d in range(day, day + 7)) / 7
        for wid, W in self.W.items():
            lines = sum(r.get("lines_demand_" + wid, 0) for r in rows) * s_next / s_last
            open_h = 16 * len(self.whs[wid]["open_days"])
            nominal = W["pick_cap"] * self.params["pick_capacity"].get(wid, 1.0) * (1 - self.params["absenteeism_mean"])
            need = lines / open_h / cp.get("target_util", 0.85) / max(nominal, 1e-9)
            new = min(cp.get("max", 1.6), max(cp.get("min", 0.85), round(need * 20) / 20))
            old = self.levers["plan"][wid]
            if new < old and new < 1.0:
                # (A1-R2) sous l'effectif permanent, la baisse est lente (préavis, contrats) : −5 % par semaine
                new = max(new, round((old - 0.05) * 20) / 20)
            if abs(new - old) > 1e-9:
                self.levers["plan"][wid] = new
                e = self.emit("manager.decision", day * 1440 + 300, "department", "LOG", "LOG", "BI", None, target=wid,
                              action=f"plan de charge : effectif de préparation ×{new:.2f} (au lieu de ×{old:.2f})",
                              reason=f"{lines:.0f} lignes prévues la semaine prochaine", planned=True,
                              measured_day=day - 1, delay_days=1)
                self.decisions.append({"day": day, "measured_day": day - 1, "dept": "LOG", "target": wid,
                                       "action": f"plan de charge ×{new:.2f}", "reason": f"{lines:.0f} lignes prévues",
                                       "event": e})

    def _temp_policy(self, day):
        tp = self.params["temp_staff"]
        for wid, W in self.W.items():
            backlog = W["queue_lines"]
            daily_cap = W["pick_cap"] * 16
            if not W["temp_requested"] and backlog > tp["threshold_days"] * daily_cap:
                W["temp_requested"] = True
                e = self.emit("hr.temp_requested", day * 1440 + 400, "warehouse", wid, "RH", "ERP", None,
                              backlog_lines=backlog, extra=tp["extra"])
                self.schedule((day + tp["delay_days"]) * 24 + 6, "temp_arrival", {"wid": wid, "cause": e})

    def _on_temp_arrival(self, h, pl):
        W = self.W[pl["wid"]]
        W["temp"] = self.params["temp_staff"]["extra"] * self.whs[pl["wid"]]["pickers_per_shift"]
        W["temp_until"] = h // 24 + self.params["temp_staff"]["duration_days"]
        self.emit("hr.temp_arrived", h * 60, "warehouse", pl["wid"], "RH", "ERP", pl["cause"], extra=W["temp"])

    # ------------------------------------------------------------ métriques
    def _day_end(self, day):
        c, m = self.cnt, self.money
        # mise à jour des prévisions (avec retard d'information éventuel)
        alpha = self.params["forecast_alpha"]
        lag = self.params["info_delay_days"]
        for wid, W in self.W.items():
            dt = self.demand_today[wid]
            for sku in W["assort"]:
                W["demand_hist"][sku].append(dt.get(sku, 0))
                hist = W["demand_hist"][sku]
                if len(hist) > lag:
                    x = hist[-1 - lag]
                    err = x - W["fcst"][sku]
                    W["fcst"][sku] += alpha * err
                    W["sigma"][sku] = max(0.5, (1 - alpha) * W["sigma"][sku] + alpha * abs(err) * 1.25)
                if len(hist) > 60:
                    del hist[:-60]
        stock_units = 0
        stock_value = 0.0
        stockout_skus = 0
        for wid, W in self.W.items():
            for sku, q in W["on_hand"].items():
                stock_units += q
                stock_value += q * self.products[sku].cost
                if W["on_hand"][sku] - W["reserved"][sku] <= 0 and W["backorder_qty"][sku] > 0:
                    stockout_skus += 1
        m["holding"] = stock_value * (self.params.get("holding_rate") or HOLDING_RATE_YEAR) / 365
        avg_cogs = float(np.mean([r["cogs"] for r in self.daily[-7:]] + [m["cogs"]]))
        row = {"day": day, "date": self.date_of(day).isoformat(), "weekday": self.weekday(day)}
        row.update(c)
        row.update({k: round(v, 2) for k, v in m.items()})
        gross = m["revenue"] - m["cogs"]
        logistics = m["shipping"] + m["staff"] + m["temp"]
        row["gross_margin"] = round(gross, 2)
        row["logistics_cost"] = round(logistics, 2)
        m["fixed"] = self._fixed_costs()
        row["fixed"] = round(m["fixed"], 2)
        row["op_profit"] = round(gross - logistics - m["cs"] - m["marketing"] - m["refunds"] - m["commission"]
                                 - m["holding"] - m["fixed"] - m["purchasing"] - m["penalties"], 2)
        row["warmup"] = day < self.params.get("warmup_days", 0)
        row["stock_units"] = stock_units
        row["stock_value"] = round(stock_value, 2)
        row["stock_days"] = round(stock_value / avg_cogs, 1) if avg_cogs else None
        row["stockout_skus"] = stockout_skus
        row["otd_rate"] = _ratio(c["on_time"], c["delivered"])
        row["fill_rate"] = _ratio(c["allocated_first"], c["alloc_first_attempts"])
        row["response_hours"] = _ratio(c["response_h_sum"], c["tickets_answered"])
        row["resolution_hours"] = _ratio(c["resolution_h_sum"], c["tickets_resolved"])
        row["tickets_open"] = len(self.ticket_queue) + sum(1 for _, _, k, _ in self.sched if k == "ticket_queue")
        row["active_customers"] = sum(len(x) for x in self.active.values())
        # population entière (A5, P1-8) ; moyennes par segment réutilisées par l'acquisition du lendemain
        self.seg_sat = self._segment_satisfaction()
        n_act = sum(len(x) for x in self.active.values())
        row["satisfaction"] = round(sum(self.seg_sat[k] * self._seg_n[k] for k in self.seg_sat) / n_act, 4) if n_act else None
        row["backlog_orders"] = sum(len(W["pick_queue"]) + len(W["ready"]) for W in self.W.values())
        row["backorders"] = sum(len(W["backorders"]) for W in self.W.values())
        row["in_transit"] = sum(1 for _, _, k, _ in self.sched if k == "delivery")
        for wid, W in self.W.items():
            u, cap = self.util[wid]
            row["pick_used_" + wid] = round(u, 1)
            row["pick_cap_" + wid] = round(cap, 1)
            row["pick_util_" + wid] = _ratio(u, cap)
            ru, rc = self.recv_util[wid]
            row["recv_util_" + wid] = _ratio(ru, rc)
            row["backlog_lines_" + wid] = W["queue_lines"]
            row["ready_" + wid] = len(W["ready"])
            row["lines_demand_" + wid] = self.lines_demand[wid]
            row["lever_plan_" + wid] = round(self.levers.get("plan", {}).get(wid, 1.0), 3)
            row["recv_queue_" + wid] = len(W["receive_queue"])
            row["stock_units_" + wid] = sum(W["on_hand"].values())
            row["storage_util_" + wid] = round(sum(W["on_hand"].values()) / W["storage"], 4)
            row["lever_pick_" + wid] = round(self.levers["pick"][wid], 3)
            cd = self.carrier_day[wid]
            row["carrier_used_" + wid] = cd[0]
            row["carrier_cap_" + wid] = cd[1]
            row["carrier_left_" + wid] = cd[2]
        row["lever_z"] = round(self.levers["z"], 3)
        row["lever_cs_rush"] = round(self.levers.get("cs_rush", 0.0), 3)
        row["lever_triage"] = bool(self.levers.get("pick_triage", False))
        row["late_days_sum"] = c["late_days_sum"]
        # effet coup de fouet : commandes passées à chaque fournisseur vs demande de ses articles
        dsup = {s: 0 for s in self.suppliers}
        for d in self.demand_today.values():
            for sku, q in d.items():
                dsup[self.products[sku].supplier] += q
        for sid in self.suppliers:
            row["po_units_" + sid] = self.po_units_sup[sid]
            row["demand_units_" + sid] = dsup[sid]
        row["demand_units"] = sum(sum(d.values()) for d in self.demand_today.values())
        row["apps_down"] = [a for a, up in self.app_up.items() if not up]
        row["incidents_active"] = list(self.incidents_active)
        row["campaigns_active"] = list(self.campaigns_active)
        # marge glissante sur 7 jours (A4, demande 2) : les frais fixes restent imputés par jour calendaire,
        # donc la marge d'un dimanche à faible chiffre d'affaires est très négative ; la série glissante se lit mieux
        last = self.daily[-6:] + [row]
        rv = sum(r["revenue"] for r in last)
        row["op_margin_7d"] = round(sum(r["op_profit"] for r in last) / rv, 4) if rv else None
        self.daily.append(row)
        self._new_day_counters()

    # ------------------------------------------------------------ état / I/O
    def snapshot(self) -> bytes:
        return pickle.dumps(self, protocol=pickle.HIGHEST_PROTOCOL)

    @staticmethod
    def restore(blob: bytes) -> "Simulation":
        return pickle.loads(blob)

    _FROZEN = ("company", "profile", "seed", "start_date", "days", "interventions")

    def _apply_changes(self, changes: dict):
        """Modifie des paramètres en cours de simulation (branche, intervention programmée).
        Les dictionnaires (pick_capacity…) sont remplacés en bloc, pas fusionnés."""
        for k, v in changes.items():
            if k not in self.params:
                raise ValueError(f"Paramètre inconnu : {k}")
            if k in self._FROZEN:
                raise ValueError(f"Paramètre non modifiable en cours de simulation : {k}")
            self.params[k] = copy.deepcopy(v)
            if k == "safety_z":
                self.levers["z"] = v

    def branch(self, changes: dict) -> "Simulation":
        """Crée une branche : copie exacte de l'état courant, paramètres modifiés pour la suite."""
        s = Simulation.restore(self.snapshot())
        s._apply_changes(changes)
        s.fingerprint = params_fingerprint(s.params) + "-br"
        s.emit("simulation.branched", s.hour * 60, "simulation", s.fingerprint, "DATA", "DWH", None, changes=changes)
        return s

    def now_label(self) -> str:
        d, h = divmod(self.hour, 24)
        return f"{self.date_of(d).isoformat()} {h:02d}:00"

    def state_summary(self) -> dict:
        return {
            "hour": self.hour, "day": self.hour // 24, "now": self.now_label(),
            "orders": len(self.orders), "events": self._eid, "customers_active": sum(len(x) for x in self.active.values()),
            "warehouses": {w: {"pick_queue": len(W["pick_queue"]), "ready": len(W["ready"]),
                               "backorders": len(W["backorders"]), "receive_queue": len(W["receive_queue"]),
                               "stock_units": sum(W["on_hand"].values()), "storage": W["storage"],
                               "lever_pick": self.levers["pick"][w], "temp": W["temp"]} for w, W in self.W.items()},
            "tickets_queue": len(self.ticket_queue), "apps": self.app_up,
            "incidents_active": list(self.incidents_active), "campaigns_active": list(self.campaigns_active),
            "z": self.levers["z"],
        }


def _cdf(w) -> list:
    """Fonction de répartition normalisée, calculée exactement comme numpy.random.Generator.choice(p=…).

    bisect.bisect_right(cdf, rng.random()) donne alors le même tirage que rng.choice(len(w), p=w),
    en consommant le même nombre de nombres aléatoires, mais environ dix fois plus vite."""
    p = np.asarray(w, dtype=float)
    p = p / p.sum()
    c = p.cumsum()
    c /= c[-1]
    return c.tolist()


def _open_cap(rows, w) -> float:
    caps = [r["pick_cap_" + w] for r in rows if r["pick_cap_" + w]]
    return max(1e-9, sum(caps) / len(caps)) if caps else 1e9


def _ratio(a, b):
    return round(a / b, 4) if b else None


def _incident_owner(inc):
    k = inc["kind"]
    return {
        "app_down": ("DSI", inc.get("target", "OMS")), "app_slow": ("DSI", inc.get("target", "OMS")),
        "supplier_delay": ("APR", "ERP"), "demand_spike": ("COM", "OMS"),
        "warehouse_capacity": ("LOG", "WMS"), "carrier_capacity": ("LOG", "TMS"),
        "rule_change": ("DG", "OMS"), "forecast_bias": ("APR", "ERP"),
        "stock_block": ("APR", "WMS"), "unplanned_campaign": ("MKT", "CRM"),
    }.get(k, ("DSI", "OMS"))
