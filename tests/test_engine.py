"""Invariants du moteur : ce qui, s'il était faux, rendrait le produit mensonger."""
from collections import defaultdict

import pytest

from datafactory.sim.engine import Simulation
from datafactory.sim.export import events_digest

P = {"profile": "decouverte", "seed": 11}


@pytest.fixture(scope="module")
def sim():
    s = Simulation({**P, "incidents": [{"id": "INC-T", "kind": "app_down", "target": "WMS", "start_day": 5, "start_hour": 9, "hours": 6}],
                    "campaigns": [{"id": "CMP-T", "start_day": 8, "days": 5, "uplift": 1.4, "discount": 0.1}]})
    s.run_days(25)
    return s


def test_reproductible():
    a = Simulation(P); a.run_days(6)
    b = Simulation(P); b.run_days(6)
    c = Simulation({**P, "seed": 12}); c.run_days(6)
    assert events_digest(a) == events_digest(b)
    assert events_digest(a) != events_digest(c)


def test_reprise_equivalente_a_execution_continue():
    a = Simulation(P); a.run_days(9)
    b = Simulation(P); b.run_days(5)
    b = Simulation.restore(b.snapshot()); b.run_days(4)
    assert events_digest(a) == events_digest(b)


def test_chronologie_des_commandes(sim):
    order = ["created", "validated", "allocated", "picked", "shipped", "delivered"]
    n = 0
    for o in sim.orders.values():
        ts = [o.t[k] for k in order if k in o.t]
        assert ts == sorted(ts), (o.id, o.t)
        if "delivered" in o.t:
            assert o.t["picked"] < o.t["shipped"] < o.t["delivered"]
            n += 1
    assert n > 500


def test_conservation_du_stock(sim):
    bal = defaultdict(int)
    for _, w, sku, q, _, _ in sim.movements:
        bal[(w, sku)] += q
    for w, W in sim.W.items():
        for sku in W["assort"]:
            assert bal[(w, sku)] == W["on_hand"][sku]
            assert W["on_hand"][sku] >= 0 and W["reserved"][sku] >= 0
            assert W["reserved"][sku] <= W["on_hand"][sku]


def test_reserve_egale_commandes_non_expediees(sim):
    res = defaultdict(int)
    for o in sim.orders.values():
        if o.status in ("allocated", "picked"):
            for sku, q, *_ in o.lines:
                res[(o.warehouse, sku)] += q
    for w, W in sim.W.items():
        for sku in W["assort"]:
            assert W["reserved"][sku] == res[(w, sku)]


def test_causalite(sim):
    ts = {e[0]: e[1] for e in sim.events}
    for e in sim.events:
        if e[7] is not None:
            assert e[7] in ts and ts[e[7]] <= e[1], e


def test_indicateurs_reconcilies_avec_evenements(sim):
    by_day = defaultdict(lambda: [0, 0])
    for e in sim.events:
        if e[2] == "order.delivered":
            d = e[1] // 1440
            by_day[d][0] += 1
            by_day[d][1] += e[8]["on_time"]
    for r in sim.daily:
        assert r["delivered"] == by_day[r["day"]][0]
        assert r["on_time"] == by_day[r["day"]][1]


def test_incident_wms_arrete_la_preparation(sim):
    picked_during = [e for e in sim.events if e[2] == "order.picked" and 5 * 1440 + 9 * 60 <= e[1] < 5 * 1440 + 15 * 60]
    assert picked_during == []


def test_nombres_aleatoires_communs():
    a = Simulation(P); a.run_days(1)
    b = Simulation({**P, "pick_capacity": {"W-BRV": 1.5}}); b.run_days(1)
    ca = [e[4] for e in a.events if e[2] == "order.created"]
    cb = [e[4] for e in b.events if e[2] == "order.created"]
    assert ca == cb


def test_branche():
    a = Simulation(P); a.run_days(4)
    b = a.branch({"demand_multiplier": 1.3})
    a.run_days(5); b.run_days(5)
    assert b.params["demand_multiplier"] == 1.3
    assert sum(r["orders"] for r in b.daily[4:]) > sum(r["orders"] for r in a.daily[4:])


# ---------------------------------------------------------------------------
# Invariants ajoutés en 1.1.0 (revue critique du moteur)
# ---------------------------------------------------------------------------

def test_quantites_en_attente_egales_commandes_en_attente(sim):
    """backorder_qty alimente la position de stock : une fuite fausserait tout l'approvisionnement."""
    bo = defaultdict(int)
    for o in sim.orders.values():
        if o.status == "backordered":
            for sku, q, *_ in o.lines:
                bo[(o.warehouse, sku)] += q
    for w, W in sim.W.items():
        for sku in W["assort"]:
            assert W["backorder_qty"][sku] == bo[(w, sku)], (w, sku)


def test_en_commande_egale_bons_non_receptionnes(sim):
    """on_order = lignes de bons de commande envoyées − quantités réceptionnées."""
    due = defaultdict(int)
    for po in sim.pos_.values():
        for ln in po["lines"]:
            due[(po["warehouse"], ln["sku"])] += ln["qty"]
    for _, w, sku, q, reason, _ in sim.movements:
        if reason == "reception_fournisseur":
            due[(w, sku)] -= q
    for w, W in sim.W.items():
        for sku in W["assort"]:
            assert W["on_order"][sku] == due[(w, sku)], (w, sku)


def test_compteurs_quotidiens_reconcilies_avec_evenements(sim):
    """Chaque compteur du tableau quotidien = nombre d'événements datés de ce jour.
    C'est ce qui permet à la plateforme data de réconcilier ses KPI avec la vérité du simulateur."""
    mapping = {"orders": "order.created", "shipped": "order.shipped", "cancelled": "order.cancelled",
               "backordered": "order.backordered", "tickets": "ticket.opened", "churned": "customer.churned",
               "acquired": "customer.acquired", "rejected": "order.rejected", "delivery_failed": "delivery.failed"}
    by = defaultdict(int)
    for e in sim.events:
        by[(e[2], e[1] // 1440)] += 1
    for r in sim.daily:
        for k, et in mapping.items():
            assert r[k] == by[(et, r["day"])], (k, r["day"], r[k], by[(et, r["day"])])


def test_chiffre_affaires_egal_valeur_expediee(sim):
    ship_day = {}
    for e in sim.events:
        if e[2] == "order.shipped":
            ship_day[e[4]] = e[1] // 1440
    rev = defaultdict(float)
    for oid, d in ship_day.items():
        rev[d] += sum(up * q for _, q, up, _ in sim.orders[oid].lines)
    for r in sim.daily:
        assert abs(r["revenue"] - rev[r["day"]]) < 0.05, r["day"]


def test_tickets_conserves(sim):
    """Un ticket ouvert est soit traité, soit en file, soit programmé : aucun ne disparaît."""
    queued = set(sim.ticket_queue) | {p for _, _, k, p in sim.sched if k == "ticket_queue"}
    for tid, tk in sim.tickets.items():
        assert (tk["resolved"] is not None) != (tid in queued), tid


def test_personnel_paye_pendant_une_panne():
    """Une panne du WMS arrête la préparation, pas la paie des équipes présentes."""
    a = Simulation(P); a.run_days(3)
    b = Simulation({**P, "incidents": [{"id": "I", "kind": "app_down", "target": "WMS", "start_day": 1, "hours": 24}]})
    b.run_days(3)
    assert a.daily[1]["staff"] == b.daily[1]["staff"] > 0
    assert b.daily[1]["shipped"] < a.daily[1]["shipped"]


def test_catalogue_propre_a_chaque_simulation():
    """Régression 1.0.0 : le cache des catégories était partagé par la classe."""
    a = Simulation({"profile": "decouverte", "seed": 1}); a.run_days(1)
    b = Simulation({"profile": "standard", "seed": 1, "record_events": False}); b.run_hours(6)
    assert len(b._cat_products("CUI")[0]) == 20
    assert len(a._cat_products("CUI")[0]) == 12


def test_capacite_fractionnaire_du_service_client():
    """0,9 conseiller × 3,2 tickets/h doit traiter ≈ 2,9 tickets/h quand la file est pleine (et non 2)."""
    s = Simulation({**P, "damage_rate": 0.6, "cs_agents": 0.9, "record_events": False})
    s.run_days(8)
    rows = [r for r in s.daily[4:] if r["weekday"] != 6 and r["tickets_open"] > 60]
    assert rows
    for r in rows:
        assert abs(r["tickets_answered"] - 0.9 * 3.2 * 11) <= 1.5, r["tickets_answered"]


def test_remise_appliquee_a_toute_commande_eligible():
    s = Simulation({**P, "campaigns": [{"id": "C", "start_day": 1, "days": 2, "uplift": 1.2, "discount": 0.1,
                                          "segments": ["URB"], "categories": ["CUI"]}]})
    s.run_days(4)
    n = 0
    for o in s.orders.values():
        d = o.created // 1440
        for sku, q, up, _ in o.lines:
            pr = s.products[sku]
            eligible = d in (1, 2) and o.segment == "URB" and pr.category == "CUI"
            assert (abs(up - round(pr.price * 0.9, 2)) < 1e-9) if eligible else up == pr.price
            n += eligible
    assert n > 20


def test_intervention_programmee():
    """Une intervention au jour 3 ne change rien avant (nombres aléatoires communs), tout après."""
    a = Simulation(P); a.run_days(6)
    b = Simulation({**P, "interventions": [{"day": 3, "set": {"demand_multiplier": 1.4}, "label": "choc"}]})
    b.run_days(6)
    assert [r["orders"] for r in a.daily[:3]] == [r["orders"] for r in b.daily[:3]]
    assert sum(r["orders"] for r in b.daily[3:]) > 1.2 * sum(r["orders"] for r in a.daily[3:])
    assert b.initial_params["demand_multiplier"] == 1.0 and b.params["demand_multiplier"] == 1.4
    assert any(e[2] == "scenario.intervention" and e[1] == 3 * 1440 for e in b.events)


def test_pilotage_centralise_arbitre():
    """En mode centralisé, les propositions locales passent par la direction : certaines sont refusées,
    et les décisions arrivent plus tard (délai de consolidation)."""
    m = {"LOG": "cost", "APR": "stock", "COM": "revenue"}
    d = Simulation({**P, "managers": m, "record_events": False}); d.run_days(36)
    c = Simulation({**P, "managers": m, "decision_mode": "centralized", "central_delay_days": 3,
                    "record_events": False}); c.run_days(36)
    # le plan de charge hebdomadaire est une fonction normale, hors pilotage : on l'exclut
    dd = [x for x in d.decisions if not x["action"].startswith("plan de charge")]
    cc = [x for x in c.decisions if not x["action"].startswith("plan de charge")]
    assert dd and all(x["day"] - x["measured_day"] == 0 for x in dd)
    assert cc and all(x["day"] - x["measured_day"] == 3 for x in cc)
    assert not any(x["action"].startswith("refusé") for x in dd)
    assert c.params["campaigns"] == [] and d.params["campaigns"] == []   # les promotions auto ne modifient pas les paramètres


# ---------------------------------------------------------------------------
# Invariants ajoutés en 1.2.0 (demandes A1 D1-D9, critique A5 P0)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tendu():
    """Scénario à ruptures : stock de sécurité nul, grève chez deux importateurs, pic de demande."""
    s = Simulation({**P, "safety_z": 0.0, "stockout_loss_prob": 0.6,
                    "incidents": [{"id": "G1", "kind": "supplier_delay", "target": "SUP-NOR", "start_day": 2, "hours": 240, "magnitude": 2},
                                  {"id": "G2", "kind": "supplier_delay", "target": "SUP-KES", "start_day": 2, "hours": 240, "magnitude": 2},
                                  {"id": "PIC", "kind": "demand_spike", "start_day": 6, "hours": 96, "magnitude": 1.6}]})
    s.run_days(22)
    return s


def test_deblocage_cause_par_un_article_manquant(tendu):
    """D1 : une affectation après rupture est causée par la réception d'un article qui manquait."""
    ev = {e[0]: e for e in tendu.events}
    n = 0
    for e in tendu.events:
        if e[2] == "order.allocated" and e[8].get("after_backorder"):
            o = tendu.orders[e[4]]
            cause = ev[e[7]]
            assert cause[2] in ("stock.received", "return.received"), cause
            sku = cause[8]["sku"]
            assert sku in o.t["missing"], (o.id, sku, o.t["missing"])
            n += 1
    assert n > 20


def test_horodatages_des_commandes_egaux_aux_evenements(tendu):
    """D2 : chaque horodatage de la table des commandes est celui de son événement."""
    key = {"order.created": "created", "order.validated": "validated", "order.backordered": "backordered",
           "order.picked": "picked", "order.shipped": "shipped", "order.delivered": "delivered",
           "order.cancelled": "cancelled", "order.rejected": "rejected"}
    last = {}
    for e in tendu.events:
        if e[2] in key:
            last[(e[4], key[e[2]])] = e[1]
        elif e[2] == "order.allocated":
            last[(e[4], "allocated")] = e[1]
    for (oid, k), ts in last.items():
        assert tendu.orders[oid].t[k] == ts, (oid, k)


def test_date_confirmee_fournisseur(tendu):
    """D3 : la date confirmée exclut les aléas ; « en retard » se juge par rapport à elle."""
    late = ontime = 0
    for e in tendu.events:
        if e[2] == "po.arrived":
            po = tendu.pos_[e[4]]
            assert e[8]["late"] == (e[1] // 1440 > po["confirmed_h"] // 24)
            late += e[8]["late"]; ontime += not e[8]["late"]
    assert late > 0 and ontime > 0


def test_stock_jamais_au_dela_de_la_capacite():
    """P0-4 : la capacité de stockage est une contrainte physique (réception différée)."""
    # stock initial trop grand (plafonné) puis sur-commande (commandes en cours ignorées)
    s = Simulation({**P, "initial_stock_days": 40, "supply_line_weight": 0.1, "safety_z": 3.5, "safety_days_factor": 4, "record_events": False})
    s.run_days(25)
    for r in s.daily:
        for w in s.W:
            assert r["storage_util_" + w] <= 1.0 + 1e-9
    assert sum(r["receipts_refused"] for r in s.daily) > 0


def test_compteur_de_lignes_en_file_exact(tendu):
    """P0-5 : la pression de préparation utilise un compteur exact (et non les 400 premières commandes)."""
    for W in tendu.W.values():
        assert W["queue_lines"] == sum(len(tendu.orders[x].lines) - tendu.orders[x].picked_lines for x in W["pick_queue"])


def test_ventes_perdues_en_rupture(tendu):
    """D9 : en rupture, une part des clients en ligne renonce ; le comptoir B2B attend."""
    lost = [e for e in tendu.events if e[2] == "demand.lost" and e[8].get("reason") == "article indisponible"]
    assert lost and all(e[8]["channel"] != "B2B" for e in lost)
    assert sum(r["lines_lost"] for r in tendu.daily) >= len(lost)


def test_colis_multiples_au_dela_de_30_kg(sim):
    """D4 : une commande de plus de 30 kg part en plusieurs colis (coût et capacité transporteur)."""
    heavy = [x for x in sim.shipments.values() if x["weight"] > 30]
    assert heavy and all(x["parcels"] == -(-x["weight"] // 30) for x in heavy)


def test_nombres_aleatoires_communs_sur_le_contenu_des_commandes():
    """P0-3 : comparer le contenu (horodatage, lignes, valeur), pas les numéros séquentiels.
    Les deux premiers jours sont identiques ; ensuite, la resynchronisation quotidienne des flux
    garde l'essentiel de la demande commune malgré la rétroaction satisfaction → achats."""
    def orders(s):
        return [(o.created, tuple(tuple(l[:2]) for l in o.lines), o.value) for o in s.orders.values()]
    a = Simulation({**P, "record_events": False}); a.run_days(12)
    b = Simulation({**P, "record_events": False, "pick_capacity": {"W-BRV": 0.75}}); b.run_days(12)
    oa, ob = orders(a), orders(b)
    early_a = [x for x in oa if x[0] < 2 * 1440]
    early_b = [x for x in ob if x[0] < 2 * 1440]
    assert early_a == early_b
    common = len(set(oa) & set(ob)) / max(len(oa), len(ob))
    assert common > 0.8, common   # mesuré : 0,84 avec une capacité de Brévine réduite de 25 %


def test_decision_sur_donnee_fausse():
    """(1.3.0) En mode observed, la direction décide sur la ponctualité déformée et la décision en garde la trace."""
    ov = {**P, "days": 21, "demand_multiplier": 1.15, "capacity_plan": {"enabled": False},
          "managers": {"DG": "global"}, "decision_source": "observed",
          "data_incidents": [{"kind": "definition_incoherente", "start_day": 8}]}
    s = Simulation(ov)
    s.run_days(21)
    dist = [e for e in s.events if e[2] == "data.distorted"]
    assert dist and all(e[8]["observed"] >= e[8]["true"] for e in dist)
    ids = {e[0] for e in dist}
    assert all(e[7] in ids for e in s.events if e[2] == "manager.decision" and e[1] >= 9 * 1440 and e[5] == "DG")
    assert all(r["late1"] <= r["late"] for r in s.daily)
    # sans incident ni mode observed : aucune déformation
    s2 = Simulation({**ov, "decision_source": "engine"})
    s2.run_days(21)
    assert not any(e[2] == "data.distorted" for e in s2.events)
