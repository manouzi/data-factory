"""Tests du laboratoire : reproductibilité, intervalles de confiance, expériences, rapport, routeur."""
import json
import math
import random

import pytest

from datafactory.lab import experiments as X
from datafactory.lab.runner import KPIS, mean_ci, run_comparison, significant, t95
from datafactory.lab.report import render

SMALL = dict(days=14, replications=2, warmup=3, profile="decouverte", save=False)


@pytest.fixture(scope="module")
def pair():
    """Base et variante identique : avec des nombres aléatoires communs, l'écart doit être exactement nul."""
    return run_comparison(base={"name": "a"}, variants=[{"name": "b", "overrides": {}},
                                                       {"name": "c", "overrides": {"demand_multiplier": 1.3}}],
                          seed=11, **SMALL)


def test_reproductible(pair):
    again = run_comparison(base={"name": "a"}, variants=[{"name": "b", "overrides": {}},
                                                         {"name": "c", "overrides": {"demand_multiplier": 1.3}}],
                           seed=11, **SMALL)
    assert again["result_id"] == pair["result_id"]
    for s1, s2 in zip(pair["scenarios"], again["scenarios"]):
        for k in KPIS:
            assert s1["summary"][k]["values"] == s2["summary"][k]["values"], k


def test_nombres_communs_ecart_nul_entre_scenarios_identiques(pair):
    b = next(s for s in pair["scenarios"] if s["name"] == "b")
    for k in KPIS:
        d = b["summary"][k].get("delta")
        if d and d["mean"] is not None:
            assert d["mean"] == 0 and d["ci95"] == 0, k
            assert not significant(d)


def test_la_variante_diverge(pair):
    c = next(s for s in pair["scenarios"] if s["name"] == "c")
    assert c["summary"]["orders"]["delta"]["mean"] > 0


def test_intervalle_de_confiance():
    assert mean_ci([]) == {"mean": None, "ci95": None, "n": 0}
    assert mean_ci([3.0])["ci95"] is None
    r = mean_ci([1.0, 2.0, 3.0, None, float("nan")])
    assert r["n"] == 3 and r["mean"] == 2.0
    assert math.isclose(r["ci95"], t95(2) * 1.0 / math.sqrt(3))
    # couverture empirique de l'IC95 sur un tirage normal connu (≈ 95 %)
    rnd = random.Random(1)
    hits = 0
    for _ in range(2000):
        v = [rnd.gauss(10, 2) for _ in range(5)]
        c = mean_ci(v)
        hits += abs(c["mean"] - 10) <= c["ci95"]
    assert 0.93 < hits / 2000 < 0.97
    assert significant({"mean": 2, "ci95": 1}) and not significant({"mean": 1, "ci95": 2})


def test_schemas_des_experiences():
    assert len(X.EXPERIMENTS) == 11
    assert sorted(e.number for e in X.EXPERIMENTS.values()) == list(range(11))
    for e in X.EXPERIMENTS.values():
        d = e.describe()
        assert d["prediction"]["question"] and len(d["prediction"]["choices"]) >= 2
        assert d["limits"] and d["mechanisms"] and d["reflection"] and d["transfer"]
        for p in e.params:
            assert p.min <= p.default <= p.max and p.step > 0, (e.id, p.name)
        assert all(k in KPIS for k in e.kpis), e.id
        spec = e.build(e.defaults())
        names = [spec["base"]["name"], *[v["name"] for v in spec["variants"]]]
        assert len(set(names)) == len(names)
        with pytest.raises(ValueError):
            e.clean_params({"inconnu": 1})


@pytest.mark.parametrize("exp_id", sorted(X.EXPERIMENTS))
def test_chaque_experience_tourne_en_decouverte(exp_id):
    e = X.get(exp_id)
    prm = {p.name: p.min for p in e.params if p.name == "days"}
    res = e.run(prm, replications=2, seed=5, save=False, profile="decouverte")
    assert res["profile"] == "decouverte" and res["replications"] == 2
    obs = res["observations"]
    assert obs and all(isinstance(o, str) and o for o in obs)
    assert not any(o.startswith("(observation spécifique indisponible") for o in obs), obs[0]
    page = render(res, e)
    assert "Simulation fictive" in page and "<svg" in page
    assert "<script" not in page and "http://" not in page and "https://" not in page


def test_routeur():
    from datafactory.lab import api
    lst = api.experiments_list()["experiments"]
    assert {x["id"] for x in lst} == set(X.EXPERIMENTS)
    d = api.experiment_detail("goulot")
    assert d["params"] and d["estimated_seconds"] > 0
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as err:
        api.experiment_run("goulot", api.RunBody(params={"demand_uplift": 999}))
    assert err.value.status_code == 422
    with pytest.raises(HTTPException):
        api.experiment_detail("nexiste-pas")
    assert api.estimate_seconds(365, 40, "standard") > api.SYNC_LIMIT_S   # part en tâche de fond
    assert api.estimate_seconds(14, 4, "decouverte") < api.SYNC_LIMIT_S


# --------------------------------------------------------------- incidents et enquêtes
from datafactory.lab import incidents as INC


def test_catalogue_incidents():
    kinds = {c["kind"] for c in INC.catalogue()}
    assert {"stock_block", "supplier_delay", "demand_spike", "warehouse_capacity", "carrier_capacity",
            "unplanned_campaign", "forecast_bias", "rule_change", "app_down", "app_slow"} <= kinds
    for c in INC.catalogue():
        inc = INC.normalize({"kind": c["kind"]})
        assert inc["kind"] == c["kind"]
    with pytest.raises(ValueError):
        INC.normalize({"kind": "supplier_delay", "target": "SUP-XXX"})
    with pytest.raises(ValueError):
        INC.normalize({"kind": "demand_spike", "magnitude": 99})


@pytest.mark.parametrize("spec", [{"kind": "warehouse_capacity", "target": "W-BRV", "magnitude": 0.3, "hours": 72},
                                  {"kind": "stock_block", "target": "CUI", "hours": 120},
                                  {"kind": "unplanned_campaign", "hours": 96}])
def test_incident_propagation(spec):
    res = INC.run_incident({**spec, "start_day": 8}, days=20, seed=3, save=False)
    # avant l'incident, les deux runs sont identiques (nombres aléatoires communs)
    for k in res["kpis"]:
        assert all(d in (0, 0.0, None) for d in k["delta"][:8]), k["id"]
    assert res["propagation"]["departments"], res["observations"]
    assert any(k["first_off_day"] is not None and k["first_off_day"] >= 8 for k in res["kpis"])
    assert res["propagation"]["chain_example"][0]["type"] == "incident.started"
    assert res["observations"] and res["format"] == "datafactory.lab.incident/1"


def test_enquete_sans_fuite_et_verification():
    pub = INC.create_investigation(seed=11, difficulty="facile")
    iid = pub["investigation_id"]
    assert "solution" not in pub and "incident" not in json.dumps(pub)
    for kind in ("kpis", "queues", "events", "logs"):
        assert INC.clue(iid, kind, limit=2000)
    assert "INC-LAB" not in json.dumps(INC.clue(iid, "events", limit=100000))
    sol = json.loads((INC.INV_DIR / f"{iid}.solution.json").read_text(encoding="utf-8"))["incident"]
    wrong = INC.answer(iid, "rule_change" if sol["kind"] != "rule_change" else "demand_spike", None, 0)
    assert not wrong["correct"] and not wrong["checks"]["kind"]
    ok = INC.answer(iid, sol["kind"], sol.get("target"), sol["start_day"] + 2)
    assert ok["correct"] and ok["attempts"] == 2
    assert INC.get_investigation(iid)["status"] == "answered"


def test_verdict_selon_l_intervalle():
    e = X.get("demande-capacite")
    fake = {"scenarios": [
        {"name": "base", "summary": {"op_profit": {"mean": 100.0, "values": [100.0, 100.0, 100.0]}}},
        {"name": "demande", "summary": {"op_profit": {"mean": 110.0, "values": [108.0, 110.0, 112.0]}}}]}
    v = X.verdict(fake, e.prediction_spec(), "plus")
    by = {c["id"]: c["verdict"] for c in v["choices"]}
    assert by["plus"] == "compatible" and by["moins"] == "incompatible" and v["answer"] == "plus"
    assert v["prediction_verdict"] == "compatible"
    fake["scenarios"][1]["summary"]["op_profit"]["values"] = [95.0, 110.0, 125.0]   # IC large : indéterminé
    v = X.verdict(fake, e.prediction_spec(), "plus30")
    assert v["prediction_verdict"] == "indéterminé" and v["answer"] is None


def test_questions_suivent_les_parametres():
    e = X.get("goulot")
    assert "45 %" in e.question() and "60 %" in e.question({"pick_uplift": 60})
    for x in X.EXPERIMENTS.values():
        x.question()                      # aucun paramètre manquant dans les questions
        assert x.prediction["kpi"] in KPIS and len(x.prediction["compare"]) == 2
