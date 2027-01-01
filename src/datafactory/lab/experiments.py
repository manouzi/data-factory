"""Les expériences du laboratoire de pensée systémique.

Chaque expérience décrit : la situation, le modèle utilisé et ses limites, une question de
prédiction posée AVANT la simulation, des paramètres manipulables, les scénarios comparés,
les indicateurs observés, les mécanismes, des questions de réflexion et des enseignements
transférables. Les observations sont CALCULÉES à partir du résultat (`observe`) : elles disent
ce qui s'est produit dans la simulation, y compris quand le phénomène attendu n'apparaît pas.

Aucune phrase d'observation n'est écrite à l'avance : chaque texte est conditionné par un signe,
un seuil ou un intervalle de confiance calculé sur les réplications.
"""
from __future__ import annotations

import json
import math
import statistics
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from .runner import KPIS, fmt, fmt_delta, mean_ci, run_comparison, significant

ALL_WH = ("W-BRV", "W-PSG", "W-CLM")


@dataclass
class Param:
    name: str
    label: str
    min: float
    max: float
    step: float
    default: float
    unit: str = ""
    help: str = ""


@dataclass
class Experiment:
    id: str
    number: int
    title: str
    theme: str
    situation: str
    model: str
    limits: list[str]
    prediction: dict                      # {"question", "choices": [{"id", "label"}]}
    params: list[Param]
    kpis: list[str]
    mechanisms: str
    reflection: list[str]
    transfer: list[dict]                  # [{"secteur", "texte"}]
    build: Callable[[dict], dict] = field(repr=False)          # params → spec de run_comparison
    observe: Callable[[dict, dict], list[str]] = field(repr=False)
    replications: int = 5
    profile: str = "decouverte"

    def question(self, params: dict | None = None) -> str:
        """Question générée à partir des paramètres effectifs (A5, critique cycle 2, P2)."""
        return self.prediction["question"].format(**{**self.defaults(), **(params or {})})

    def prediction_spec(self, params: dict | None = None) -> dict:
        return {**self.prediction, "question": self.question(params),
                "kpi_label": KPIS[self.prediction["kpi"]][0], "kpi_unit": KPIS[self.prediction["kpi"]][1]}

    def describe(self, full: bool = True) -> dict:
        d = {"id": self.id, "number": self.number, "title": self.title, "theme": self.theme,
             "situation": self.situation, "question": self.question(), "replications": self.replications, "profile": self.profile,
             "kpis": [{"id": k, "label": KPIS[k][0], "unit": KPIS[k][1], "dept": KPIS[k][2]} for k in self.kpis]}
        if full:
            d.update({"model": self.model, "limits": self.limits, "prediction": self.prediction_spec(),
                      "params": [asdict(p) for p in self.params], "mechanisms": self.mechanisms,
                      "reflection": self.reflection, "transfer": self.transfer,
                      "scenarios": [{"name": s["name"], "label": s.get("label", s["name"])}
                                    for s in [self.build(self.defaults())["base"], *self.build(self.defaults())["variants"]]]})
        return d

    def defaults(self) -> dict:
        return {p.name: p.default for p in self.params}

    def clean_params(self, params: dict | None) -> dict:
        out = self.defaults()
        known = {p.name: p for p in self.params}
        for k, v in (params or {}).items():
            if k not in known:
                raise ValueError(f"paramètre inconnu pour {self.id} : {k}")
            p = known[k]
            v = float(v)
            if not p.min <= v <= p.max:
                raise ValueError(f"{k} doit être compris entre {p.min} et {p.max}")
            out[k] = int(v) if float(p.step).is_integer() and float(p.default).is_integer() else v
        return out

    def run(self, params: dict | None = None, replications: int | None = None, seed: int = 42,
            prediction: str | None = None, save: bool = True, progress=None, profile: str | None = None) -> dict:
        prm = self.clean_params(params)
        spec = self.build(prm)
        res = run_comparison(experiment=self.id, params=prm, replications=replications or self.replications,
                             seed=seed, profile=profile or self.profile, save=False, progress=progress, **spec)
        res["experiment_title"] = self.title
        res["experiment_kpis"] = list(self.kpis)
        res["question"] = self.question(prm)
        res["prediction_choices"] = self.prediction["choices"]
        res["verdict"] = verdict(res, self.prediction_spec(prm), prediction)
        if prediction:
            res["prediction"] = prediction
        try:
            res["observations"] = self.observe(res, prm) + res["observations"]
        except Exception as e:  # une observation défaillante ne doit pas masquer le résultat
            res["observations"].insert(0, f"(observation spécifique indisponible : {type(e).__name__} : {e})")
        if save:
            from .runner import save_result
            save_result(res)
            if prediction:
                log_prediction(res)
        return res


def verdict(res: dict, spec: dict, prediction: str | None = None) -> dict:
    """Confronte chaque réponse possible à l'écart mesuré et à son IC95.

    Écart apparié (graine par graine) de `kpi` entre compare[0] et compare[1], absolu (`abs`) ou rapporté au
    niveau de compare[0] (`rel`). Pour chaque réponse [borne_min, borne_max] (None = non borné) :
      compatible   — l'IC95 entier est dans l'intervalle de la réponse ;
      incompatible — l'IC95 n'a aucun point commun avec l'intervalle ;
      indéterminé  — l'IC95 chevauche une borne : les réplications ne permettent pas de trancher.
    """
    k, (a, b) = spec["kpi"], spec["compare"]
    win = spec.get("window")
    d = delta(res, a, b, k, win)
    ref = mean(res, a, k, win)
    m, ci = d["mean"], d["ci95"] or 0.0
    if m is None:
        return {"kpi": k, "available": False}
    if spec.get("measure") == "rel":
        if not ref:
            return {"kpi": k, "available": False}
        m, ci = m / abs(ref), ci / abs(ref)
    lo, hi = m - ci, m + ci
    out = []
    for c in spec["choices"]:
        cmin = -math.inf if c["borne_min"] is None else c["borne_min"]
        cmax = math.inf if c["borne_max"] is None else c["borne_max"]
        if cmin <= lo and hi <= cmax:
            v = "compatible"
        elif hi < cmin or lo > cmax:
            v = "incompatible"
        else:
            v = "indéterminé"
        out.append({"id": c["id"], "label": c["label"], "verdict": v})
    answer = next((c["id"] for c in out if c["verdict"] == "compatible"), None)
    pv = next((c["verdict"] for c in out if c["id"] == prediction), None) if prediction else None
    unit = "%" if spec.get("measure") == "rel" else KPIS[k][1]
    return {"kpi": k, "kpi_label": KPIS[k][0], "measure": spec.get("measure", "abs"), "compare": [a, b],
            "window": win, "value": round(m, 4), "ci95": round(ci, 4), "interval": [round(lo, 4), round(hi, 4)],
            "unit": unit, "choices": out, "answer": answer, "prediction": prediction, "prediction_verdict": pv,
            "available": True}


def log_prediction(res: dict):
    from .runner import LAB_DIR
    LAB_DIR.mkdir(parents=True, exist_ok=True)
    v = res.get("verdict") or {}
    rec = {"created_at": res.get("created_at"), "experiment": res["experiment"], "result_id": res["result_id"],
           "params": res.get("params"), "seed": res["seed"], "replications": res["replications"],
           "prediction": res.get("prediction"), "verdict": v.get("prediction_verdict"), "answer": v.get("answer"),
           "value": v.get("value"), "ci95": v.get("ci95")}
    with open(LAB_DIR / "predictions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def list_predictions() -> list[dict]:
    from .runner import LAB_DIR
    p = LAB_DIR / "predictions.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


# ---------------------------------------------------------------------------
# Outils d'observation
# ---------------------------------------------------------------------------

def _scen(res, name):
    return next(s for s in res["scenarios"] if s["name"] == name)


def _sum(res, name, k, window=None):
    s = _scen(res, name)
    return (s["summary_by_window"][window] if window else s["summary"])[k]


def mean(res, name, k, window=None):
    return _sum(res, name, k, window)["mean"]


def delta(res, a, b, k, window=None) -> dict:
    """Écart apparié b − a (graine par graine) avec IC95, pour deux scénarios quelconques."""
    va, vb = _sum(res, a, k, window)["values"], _sum(res, b, k, window)["values"]
    d = [(y - x) if x is not None and y is not None else None for x, y in zip(va, vb)]
    return mean_ci(d)


def interaction(res, a1, b1, a2, b2, k) -> dict:
    """(b2 − a2) − (b1 − a1) graine par graine : l'effet d'une décision change-t-il selon le contexte ?"""
    vals = []
    for x1, y1, x2, y2 in zip(*(_sum(res, n, k)["values"] for n in (a1, b1, a2, b2))):
        if None in (x1, y1, x2, y2):
            continue
        vals.append((y2 - x2) - (y1 - x1))
    return mean_ci(vals)


def D(d: dict, k: str) -> str:
    return fmt_delta(d, KPIS[k][1])


def V(v, k: str) -> str:
    return fmt(v, KPIS[k][1])


def sgn(d: dict) -> int:
    """+1 / −1 si l'écart est distinguable du bruit, 0 sinon."""
    if not significant(d):
        return 0
    return 1 if d["mean"] > 0 else -1


def better(d: dict, k: str) -> int:
    """+1 si l'écart est significatif ET favorable, −1 si significatif et défavorable, 0 sinon."""
    return sgn(d) * (KPIS[k][3] or 1)


NOISE = "l'écart n'est pas distinguable du bruit de simulation (IC95 contenant 0)"


def _hz(res) -> str:
    return (f"Horizon : jours {res['warmup']} à {res['days'] - 1}, {res['replications']} réplications "
            f"(graines {res['seeds'][0]} à {res['seeds'][-1]}), profil {res['profile']}.")


# ---------------------------------------------------------------------------
# Scénarios communs
# ---------------------------------------------------------------------------

def _all_wh(m: float) -> dict:
    return {w: round(m, 4) for w in ALL_WH}


# ===========================================================================
# 0. Référence : demande +30 %, puis capacité modifiée
# ===========================================================================

def _b0(p):
    d = p["shock_day"]
    dem = {"day": d, "set": {"demand_multiplier": 1 + p["demand_uplift"] / 100}, "label": "hausse de la demande"}
    cap = {"day": d, "set": {"demand_multiplier": 1 + p["demand_uplift"] / 100,
                             "pick_capacity": _all_wh(1 + p["capacity_uplift"] / 100),
                             "capacity_plan": {"enabled": False}},
           "label": "hausse de la demande et capacité de préparation fixée"}
    # le plan de charge est suspendu dans les trois scénarios à partir du choc : on veut voir la capacité
    # décidée par l'utilisateur, pas celle qu'ajusterait le planificateur
    base_iv = {"day": d, "set": {"capacity_plan": {"enabled": False}}, "label": "plan de charge figé"}
    dem["set"]["capacity_plan"] = {"enabled": False}
    return {"base": {"name": "base", "label": "Référence", "overrides": {"interventions": [base_iv]}},
            "variants": [{"name": "demande", "label": f"Demande +{p['demand_uplift']:g} %",
                          "overrides": {"interventions": [dem]}},
                         {"name": "demande_capacite",
                          "label": f"Demande +{p['demand_uplift']:g} %, préparation +{p['capacity_uplift']:g} %",
                          "overrides": {"interventions": [cap]}}],
            "days": int(p["days"]), "warmup": int(p["shock_day"])}


def _o0(res, p):
    o = [_hz(res)]
    d_otd = delta(res, "base", "demande", "otd_rate")
    d_pr = delta(res, "base", "demande", "op_profit")
    d_rev = delta(res, "base", "demande", "revenue")
    d_ord = delta(res, "base", "demande", "orders")
    d_ec = delta(res, "base", "demande", "economic_result")
    d_cv = delta(res, "base", "demande", "customer_value_lost")
    o.append(f"À lire en premier — résultat comptable {D(d_pr, 'op_profit')} ; valeur des clients perdus en plus "
             f"{D(d_cv, 'customer_value_lost')} ; résultat économique (les deux ensemble) {D(d_ec, 'economic_result')}."
             + (" Le gain comptable est une illusion : il consomme le parc clients." if sgn(d_pr) >= 0 and sgn(d_ec) < 0 else
                " Même en comptant les clients perdus, la surcharge reste rentable sur cette fenêtre." if sgn(d_ec) > 0 else ""))
    o.append(f"Demande +{p['demand_uplift']:g} % : commandes {D(d_ord, 'orders')}, chiffre d'affaires expédié "
             f"{D(d_rev, 'revenue')}, ponctualité {D(d_otd, 'otd_rate')}, résultat {D(d_pr, 'op_profit')}.")
    if d_ord["mean"] and d_rev["mean"] is not None and mean(res, "base", "revenue"):
        r_ord = d_ord["mean"] / mean(res, "base", "orders")
        r_rev = d_rev["mean"] / mean(res, "base", "revenue")
        if r_rev < 0.7 * r_ord:
            o.append(f"Le chiffre d'affaires expédié progresse bien moins que les commandes ({r_rev:+.0%} contre "
                     f"{r_ord:+.0%}) : une partie de la demande attend dans les files — la capacité plafonne les ventes.")
    c_otd = delta(res, "base", "demande_capacite", "otd_rate")
    rec = None
    if d_otd["mean"] and d_otd["mean"] < 0:
        rec = 1 - (c_otd["mean"] / d_otd["mean"])
        o.append(f"Avec la préparation +{p['capacity_uplift']:g} %, la perte de ponctualité passe de "
                 f"{D(d_otd, 'otd_rate')} à {D(c_otd, 'otd_rate')} : {rec:.0%} de la dégradation est résorbée.")
    # où est passé le goulot ?
    for k, lab in (("carrier_left", "colis laissés faute de transporteur"), ("recv_util_max", "utilisation de la réception"),
                   ("tickets_open", "tickets en attente")):
        dd = delta(res, "demande", "demande_capacite", k)
        if sgn(dd) > 0:
            o.append(f"En ajoutant de la préparation, {lab} augmente ({D(dd, k)}) : la contrainte s'est déplacée "
                     f"en aval (expérience 2).")
    d_cp = delta(res, "demande", "demande_capacite", "op_profit")
    o.append(f"Résultat de la capacité supplémentaire (par rapport à la demande seule) : {D(d_cp, 'op_profit')}"
             + ("" if sgn(d_cp) else f" — {NOISE}") + ".")
    d_ch = delta(res, "base", "demande", "churned")
    if sgn(d_ch) > 0:
        o.append(f"Coût différé : clients perdus en plus {D(d_ch, 'churned')} sans capacité supplémentaire. "
                 "Leur chiffre d'affaires futur n'apparaît pas dans le résultat de la fenêtre observée.")
    return o


E0 = Experiment(
    id="demande-capacite", number=0, title="Demande +30 %, puis capacité modifiée",
    theme="Expérience de référence du parcours",
    situation=("Ostral tourne en régime nominal (ponctualité ≈ 93 %). Au jour du choc, la demande augmente "
               "brutalement et durablement. On compare trois futurs : ne rien faire, ou renforcer la préparation "
               "dans les trois entrepôts. Le plan de charge automatique est figé au jour du choc pour que la "
               "capacité soit celle que vous choisissez."),
    model=("Moteur Ostral : demande Poisson par segment, affectation tout-ou-rien aux entrepôts, préparation à "
           "capacité horaire finie (files FIFO), enlèvement transporteur à heure de coupure avec capacité en colis, "
           "livraison à délai aléatoire, réclamations, satisfaction et attrition."),
    limits=["La capacité ajoutée est disponible immédiatement, sans recrutement ni formation.",
            "Les coûts de personnel sont horaires et proportionnels : pas d'heures supplémentaires majorées.",
            "L'attrition réagit en quelques semaines ; la valeur des clients perdus au-delà de l'horizon n'est pas comptée.",
            "Profil découverte : 15 % de la taille d'Ostral, files plus courtes donc plus sensibles au hasard."],
    prediction={'question': "La demande augmente de {demand_uplift:g} %. Sans rien changer d'autre, que devient le résultat opérationnel (comptable) sur la période ?", 'kpi': 'op_profit', 'compare': ['base', 'demande'], 'measure': 'rel', 'choices': [{'id': 'plus30', 'label': "Il augmente d'environ 30 % (au moins +20 %)", 'borne_min': 0.2, 'borne_max': None}, {'id': 'plus', 'label': 'Il augmente, mais bien moins que 30 % (de +3 à +20 %)', 'borne_min': 0.03, 'borne_max': 0.2}, {'id': 'stable', 'label': 'Il ne change presque pas (±3 %)', 'borne_min': -0.03, 'borne_max': 0.03}, {'id': 'moins', 'label': 'Il baisse', 'borne_min': None, 'borne_max': -0.03}]},
    params=[Param("demand_uplift", "Hausse de la demande", 0, 80, 5, 30, "%"),
            Param("capacity_uplift", "Renfort de préparation (3e scénario)", 0, 80, 5, 30, "%"),
            Param("shock_day", "Jour du choc", 7, 40, 1, 14, "j"),
            Param("days", "Durée simulée", 30, 150, 10, 90, "j")],
    kpis=["op_profit", "economic_result", "customer_value_lost", "revenue", "orders", "otd_rate", "backlog_lines", "pick_util_max", "carrier_left",
          "tickets", "churned", "staff_cost"],
    mechanisms=("Tant que l'utilisation de la préparation reste sous 85-90 %, une hausse de demande se transforme en "
                "ventes. Au-delà, la file d'attente croît plus vite que la charge (une file dont le taux d'arrivée "
                "dépasse le taux de service ne se stabilise pas) : les commandes attendent, les délais promis sont "
                "dépassés, les réclamations arrivent quelques jours plus tard, puis les départs de clients. Le "
                "chiffre d'affaires reconnu à l'expédition est plafonné par le débit du goulot. Renforcer la "
                "préparation lève ce plafond… jusqu'à la ressource suivante (transport, réception)."),
    reflection=["Pourquoi le résultat ne suit-il pas les commandes ?",
                "Quel indicateur vous aurait alerté en premier : la file, la ponctualité, les réclamations ?",
                "À quel moment le coût des clients perdus apparaît-il dans le compte de résultat ?"],
    transfer=[{"secteur": "Hôpital", "texte": "Un afflux aux urgences sature d'abord l'accueil, puis l'imagerie, puis les lits : renforcer une étape déplace l'attente."},
              {"secteur": "Logiciel", "texte": "Un service web à 90 % de charge voit sa latence exploser : la relation non linéaire file/charge est la même."}],
    build=_b0, observe=_o0)


# ===========================================================================
# 1. Optimisation locale
# ===========================================================================

def _b1(p):
    d = 14
    m_log = {"LOG": "cost", "LOG_target_rel": 1 - p["log_reduction"] / 100}
    m_apr = {"APR": "stock", "APR_target_rel": 1 - p["apr_reduction"] / 100}
    return {"base": {"name": "base", "label": "Sans objectif local", "overrides": {}},
            "variants": [{"name": "log_cout", "label": f"Logistique : coût par colis −{p['log_reduction']:g} %",
                          "overrides": {"interventions": [{"day": d, "set": {"managers": m_log}, "label": "objectif logistique"}]}},
                         {"name": "apr_stock", "label": f"Approvisionnement : jours de stock −{p['apr_reduction']:g} %",
                          "overrides": {"interventions": [{"day": d, "set": {"managers": m_apr}, "label": "objectif appro"}]}}],
            "days": int(p["days"]), "warmup": d}


def _local_verdict(res, name, k_local, who, goal=-1):
    """goal : sens recherché par le responsable sur son indicateur (−1 = le baisser)."""
    o = []
    dl = delta(res, "base", name, k_local)
    dg = delta(res, "base", name, "op_profit")
    ds = delta(res, "base", name, "otd_rate")
    bl, bg = sgn(dl) * goal, better(dg, "op_profit")
    o.append(f"{who} — indicateur local ({KPIS[k_local][0].lower()}) : {D(dl, k_local)} ; résultat de l'entreprise : "
             f"{D(dg, 'op_profit')} ; ponctualité : {D(ds, 'otd_rate')}.")
    if bl > 0 and bg < 0:
        o.append(f"{who} : phénomène observé — l'indicateur local s'améliore pendant que le résultat global se dégrade.")
    elif bl <= 0 and bg < 0:
        o.append(f"{who} : l'objectif local n'est même pas atteint ({'écart non significatif' if bl == 0 else 'il se dégrade'}), "
                 "et l'entreprise y perd : la décision locale a modifié le système qui produisait l'indicateur.")
    elif bl > 0 and bg >= 0:
        o.append(f"{who} : l'indicateur local s'améliore sans dégradation nette du résultat ({'gain' if bg > 0 else NOISE}) — "
                 "le phénomène attendu n'apparaît pas ici. Piste : la contrainte touchée n'était pas le goulot, "
                 "ou l'horizon est trop court pour voir l'effet sur les clients.")
    else:
        o.append(f"{who} : ni l'indicateur local ni le résultat ne bougent nettement ({NOISE}).")
    return o


def _o1(res, p):
    o = [_hz(res)]
    o += _local_verdict(res, "log_cout", "cost_per_parcel", "Logistique")
    ds = delta(res, "base", "log_cout", "staff_cost")
    if sgn(ds) < 0:
        o.append(f"Économie de personnel réalisée par la logistique : {D(ds, 'staff_cost')}, à comparer à l'écart de résultat.")
    o += _local_verdict(res, "apr_stock", "stock_days", "Approvisionnement")
    df = delta(res, "base", "apr_stock", "fill_rate")
    if sgn(df) < 0:
        o.append(f"La baisse du stock se paie en taux de service ({D(df, 'fill_rate')}) et en ventes perdues en rupture.")
    return o


E1 = Experiment(
    id="optimisation-locale", number=1, title="L'optimisation locale",
    theme="Quand chaque département optimise son indicateur",
    situation=("Au jour 14, la direction fixe un objectif chiffré à un seul responsable, qui l'applique chaque "
               "semaine avec sa règle habituelle : la logistique doit baisser son coût par colis (elle réduit les "
               "effectifs de préparation de 8 % tant que le coût dépasse la cible) ; dans un autre futur, "
               "l'approvisionnement doit baisser ses jours de stock (il abaisse le stock de sécurité)."),
    model=("Pilotage hebdomadaire par règles (`managers` du moteur) : chaque responsable observe SON indicateur sur "
           "les 7 derniers jours et ajuste SON levier. Le plan de charge automatique continue de fonctionner : la "
           "réduction logistique s'applique en plus."),
    limits=["Les responsables suivent une règle fixe : ils n'apprennent pas, ne négocient pas, ne voient pas les autres indicateurs.",
            "Le coût par colis est dominé par le transport (≈ 70 %) : la marge de manœuvre de la préparation est faible.",
            "Aucune prime ni sanction ne modifie les comportements."],
    prediction={'question': "La logistique doit baisser son coût par colis de {log_reduction:g} %. Sur la période, le résultat de l'entreprise :", 'kpi': 'op_profit', 'compare': ['base', 'log_cout'], 'measure': 'rel', 'choices': [{'id': 'hausse', 'label': 'Augmente (plus de +2 %)', 'borne_min': 0.02, 'borne_max': None}, {'id': 'stable', 'label': 'Ne change pas (±2 %)', 'borne_min': -0.02, 'borne_max': 0.02}, {'id': 'baisse', 'label': 'Baisse (plus de −2 %)', 'borne_min': None, 'borne_max': -0.02}]},
    params=[Param("log_reduction", "Baisse visée du coût par colis", 1, 20, 1, 5, "%"),
            Param("apr_reduction", "Baisse visée des jours de stock", 5, 50, 5, 20, "%"),
            Param("days", "Durée simulée", 45, 120, 15, 90, "j")],
    kpis=["cost_per_parcel", "stock_days", "op_profit", "otd_rate", "fill_rate", "staff_cost", "churned", "revenue"],
    mechanisms=("Le coût par colis est un ratio : coût logistique ÷ colis expédiés. Réduire les effectifs baisse le "
                "numérateur, mais si la préparation devient le goulot, le dénominateur baisse aussi : moins de colis "
                "partent, le coût unitaire ne baisse pas, et la règle coupe encore. Les retards s'accumulent, les "
                "réclamations et les départs de clients suivent. Côté stock, baisser le stock de sécurité améliore "
                "bien les jours de stock, mais la variabilité des délais d'importation n'a pas changé : les ruptures "
                "réapparaissent, et avec elles les ventes perdues. Dans les deux cas, le responsable voit son "
                "indicateur ; les conséquences arrivent chez les autres."),
    reflection=["Quel indicateur la logistique aurait-elle dû regarder en même temps que le coût par colis ?",
                "Un ratio peut-il s'améliorer quand l'activité se dégrade ? Donnez un exemple dans votre propre travail.",
                "Qui, dans l'organisation, voit à la fois le coût logistique et les départs de clients ?"],
    transfer=[{"secteur": "Hôpital", "texte": "Réduire la durée moyenne de séjour peut augmenter les réadmissions : le service s'améliore, le parcours du patient se dégrade."},
              {"secteur": "Industrie", "texte": "Un atelier jugé sur son taux d'utilisation fabrique des stocks d'en-cours qui bloquent l'usine."},
              {"secteur": "Informatique", "texte": "Une équipe jugée sur sa vitesse de livraison reporte la dette technique sur l'équipe d'exploitation."}],
    build=_b1, observe=_o1)


# ===========================================================================
# 2. Le goulot qui se déplace
# ===========================================================================

STAGES = [("pick_util_max", "préparation"), ("carrier_util_max", "transport"), ("recv_util_max", "réception"),
          ("cs_util", "service client")]


def _b2(p):
    dm = 1 + p["demand_uplift"] / 100
    d = 14
    base_set = {"demand_multiplier": dm, "capacity_plan": {"enabled": False}}
    pick = _all_wh(1 + p["pick_uplift"] / 100)
    carr = _all_wh(1 + p["carrier_uplift"] / 100)
    return {"base": {"name": "demande", "label": f"Demande +{p['demand_uplift']:g} %",
                     "overrides": {"interventions": [{"day": d, "set": base_set}]}},
            "variants": [{"name": "preparation", "label": f"+ préparation +{p['pick_uplift']:g} %",
                          "overrides": {"interventions": [{"day": d, "set": {**base_set, "pick_capacity": pick}}]}},
                         {"name": "transport", "label": f"+ préparation et transport +{p['carrier_uplift']:g} %",
                          "overrides": {"interventions": [{"day": d, "set": {**base_set, "pick_capacity": pick,
                                                                               "carrier_capacity": carr}}]}}],
            "days": int(p["days"]), "warmup": d}


def _bottleneck(res, name):
    vals = [(mean(res, name, k) or 0.0, lab) for k, lab in STAGES]
    vals.sort(reverse=True)
    return vals


def _o2(res, p):
    o = [_hz(res)]
    prev = None
    for s in res["scenarios"]:
        b = _bottleneck(res, s["name"])
        top = b[0]
        desc = ", ".join(f"{lab} {v:.0%}" for v, lab in b)
        left = mean(res, s["name"], "carrier_left")
        o.append(f"« {s['label']} » : ressource la plus chargée = {top[1]} ({top[0]:.0%}) ; utilisations : {desc} ; "
                 f"colis laissés faute de transporteur : {V(left, 'carrier_left')}.")
        if prev and prev != top[1]:
            o.append(f"Le goulot s'est déplacé : {prev} → {top[1]}.")
        elif prev and prev == top[1] and top[0] < 0.95:
            o.append(f"Plus aucune ressource n'est saturée (la plus chargée, {top[1]}, est à {top[0]:.0%}) : le système a retrouvé une marge.")
        elif prev and prev == top[1]:
            o.append(f"Le goulot reste {top[1]} : le renfort n'a pas suffi à le lever.")
        prev = top[1]
    d1 = delta(res, "demande", "preparation", "otd_rate")
    d2 = delta(res, "preparation", "transport", "otd_rate")
    o.append(f"Ponctualité : renfort de préparation {D(d1, 'otd_rate')} ; renfort de transport en plus {D(d2, 'otd_rate')}.")
    if sgn(d1) > 0 and sgn(d2) > 0:
        o.append("Chaque renfort n'a produit son effet qu'une fois la contrainte précédente levée : l'effet d'une capacité dépend de celle qui la suit.")
    elif sgn(d2) == 0:
        o.append(f"Le renfort de transport n'a pas d'effet net sur la ponctualité ({NOISE}) : le transport n'était pas (ou plus) la contrainte.")
    return o


E2 = Experiment(
    id="goulot", number=2, title="Le goulot qui se déplace",
    theme="Lever une contrainte en révèle une autre",
    situation=("La demande augmente durablement. On renforce d'abord la préparation, puis la préparation ET le "
               "transport. Pour chaque futur, on regarde quelle ressource est la plus chargée."),
    model=("Chaîne de ressources en série : réception (unités de manutention/h), préparation (lignes/h), "
           "enlèvement transporteur (colis/jour, heure de coupure), service client (tickets/h). Plan de charge figé."),
    limits=["Utilisation moyenne sur la période : un goulot intermittent (pics du lundi) peut être sous-estimé.",
            "La capacité du transporteur est un contrat fixe par entrepôt, sans transporteur de secours.",
            "Le stockage et la réception sont rarement contraints en régime nominal (stock de 15 à 25 jours)."],
    prediction={'question': 'La demande a augmenté de {demand_uplift:g} % et la préparation est saturée. On renforce la préparation de {pick_uplift:g} %. De combien la ponctualité remonte-t-elle ?', 'kpi': 'otd_rate', 'compare': ['demande', 'preparation'], 'measure': 'abs', 'choices': [{'id': 'beaucoup', 'label': 'De plus de 20 points', 'borne_min': 0.2, 'borne_max': None}, {'id': 'moyen', 'label': 'De 5 à 20 points', 'borne_min': 0.05, 'borne_max': 0.2}, {'id': 'peu', 'label': 'De moins de 5 points (ou pas du tout)', 'borne_min': None, 'borne_max': 0.05}]},
    params=[Param("demand_uplift", "Hausse de la demande", 10, 80, 5, 35, "%"),
            Param("pick_uplift", "Renfort de préparation", 0, 100, 5, 45, "%"),
            Param("carrier_uplift", "Renfort du transport (3e scénario)", 0, 100, 5, 40, "%"),
            Param("days", "Durée simulée", 30, 120, 10, 60, "j")],
    kpis=["pick_util_max", "carrier_util_max", "recv_util_max", "cs_util", "carrier_left", "otd_rate", "backlog_lines", "op_profit"],
    mechanisms=("Le débit d'une chaîne est celui de sa ressource la plus lente (théorie des contraintes). Tant que la "
                "préparation est le goulot, le transporteur attend des colis ; dès qu'elle est renforcée, c'est le "
                "transporteur qui refuse des colis à l'heure de coupure, et les commandes prêtes attendent le lendemain. "
                "L'effet d'un investissement ne se lit donc pas sur la ressource investie mais sur le débit de "
                "l'ensemble."),
    reflection=["Comment repérer le prochain goulot AVANT d'investir dans le premier ?",
                "Pourquoi une utilisation de 100 % sur une ressource non goulot n'est-elle pas un problème ?",
                "Quelles données de la plateforme permettraient de voir le goulot en temps réel ?"],
    transfer=[{"secteur": "Développement logiciel", "texte": "Accélérer le développement sans renforcer la revue de code ni les tests allonge la file avant la mise en production."},
              {"secteur": "Restauration", "texte": "Ajouter des cuisiniers quand la plonge est saturée ne sert aucun client de plus."}],
    build=_b2, observe=_o2)


# ===========================================================================
# 3. L'effet coup de fouet
# ===========================================================================

def _b3(p):
    return {"base": {"name": "base", "label": "Politique nominale", "overrides": {}},
            "variants": [{"name": "nerveuse", "label": f"Prévision nerveuse (α = {p['alpha']:g})",
                          "overrides": {"forecast_alpha": p["alpha"]}},
                         {"name": "oubli", "label": f"Commandes en cours sous-estimées (poids {p['beta']:g})",
                          "overrides": {"supply_line_weight": p["beta"]}},
                         {"name": "lissage", "label": f"Écart de stock corrigé en {p['adjust']:g} jours",
                          "overrides": {"adjust_days": p["adjust"]}}],
            "days": int(p["days"]), "warmup": 14}


def _o3(res, p):
    o = [_hz(res)]
    b = mean(res, "base", "bullwhip")
    bw = mean(res, "base", "bullwhip_week")
    if b is not None:
        o.append(f"Politique nominale : variance des commandes fournisseurs = {b:.1f} × celle de la demande (jour), "
                 f"{bw:.1f} × (semaine)." + (" L'amplification existe déjà sans aucune erreur de comportement : "
                                              "c'est une propriété de la règle de réapprovisionnement." if b > 1.2 else
                                              " Pas d'amplification notable dans la politique nominale."))
    for name, what in (("nerveuse", "une prévision qui réagit davantage aux dernières ventes"),
                       ("oubli", "l'oubli partiel des commandes déjà en route"),
                       ("lissage", "la correction progressive de l'écart de stock")):
        dd = delta(res, "base", name, "bullwhip")
        dw = delta(res, "base", name, "bullwhip_week")
        dsd = delta(res, "base", name, "stock_days")
        dfr = delta(res, "base", name, "fill_rate")
        txt = f"{what.capitalize()} : coup de fouet (jour) {D(dd, 'bullwhip')}, (semaine) {D(dw, 'bullwhip_week')}, stock {D(dsd, 'stock_days')}, service {D(dfr, 'fill_rate')}."
        if sgn(dd) > 0 or sgn(dw) > 0:
            txt += " L'amplification augmente."
        elif sgn(dd) < 0 or sgn(dw) < 0:
            txt += " L'amplification diminue."
        else:
            txt += f" Pas d'effet net sur l'amplification ({NOISE})."
        if name == "lissage" and sgn(dd) < 0 and better(dfr, "fill_rate") < 0:
            txt += " Le calme amont se paie en service aval : c'est un compromis, pas une solution gratuite."
        o.append(txt)
    return o


E3 = Experiment(
    id="coup-de-fouet", number=3, title="L'effet coup de fouet",
    theme="Comment une demande calme devient une tempête chez le fournisseur",
    situation=("Ostral réapprovisionne chacun de ses six fournisseurs à période fixe (7 jours pour les "
               "importateurs, 2 à 3 jours pour les autres). On compare la politique nominale à trois variantes "
               "de comportement de l'acheteur."),
    model=("Politique de stock de base : cible = prévision × (délai + période) + stock de sécurité ; commande = "
           "(cible − position) ÷ délai d'ajustement, arrondie au minimum de commande. Prévision par lissage "
           "exponentiel (α). Position = stock − réservé + poids × en-cours − en attente. Mesure : variance des "
           "unités commandées à chaque fournisseur ÷ variance des unités demandées de ses articles."),
    limits=["Un seul échelon amont : on mesure l'amplification Ostral → fournisseurs, pas au-delà.",
            "Les fournisseurs ne réagissent pas à la variabilité des commandes (pas de rationnement).",
            "Le rapport « jour » est gonflé par le regroupement des commandes ; le rapport « semaine » le neutralise en partie."],
    prediction={'question': "La demande des clients ne change pas. L'acheteur rend seulement sa prévision plus réactive (α = {alpha:g}). La variabilité hebdomadaire des commandes aux fournisseurs :", 'kpi': 'bullwhip_week', 'compare': ['base', 'nerveuse'], 'measure': 'rel', 'choices': [{'id': 'baisse', 'label': 'Diminue', 'borne_min': None, 'borne_max': -0.1}, {'id': 'stable', 'label': 'Ne change pas (±10 %)', 'borne_min': -0.1, 'borne_max': 0.1}, {'id': 'un_peu', 'label': 'Augmente de 10 à 50 %', 'borne_min': 0.1, 'borne_max': 0.5}, {'id': 'beaucoup', 'label': 'Augmente de plus de 50 %', 'borne_min': 0.5, 'borne_max': None}]},
    params=[Param("alpha", "Réactivité de la prévision (α)", 0.05, 0.9, 0.05, 0.6),
            Param("beta", "Poids des commandes en cours", 0.0, 1.0, 0.1, 0.3),
            Param("adjust", "Délai de correction de l'écart", 1, 10, 1, 4, "j"),
            Param("days", "Durée simulée", 60, 180, 30, 120, "j")],
    kpis=["bullwhip", "bullwhip_week", "stock_days", "fill_rate", "cancelled", "op_profit"],
    mechanisms=("Une hausse de demande d'une unité fait monter la prévision de α ; la cible de stock monte de α × "
                "(délai + période) ; la commande du jour vaut donc la demande PLUS ce rattrapage. Pour un importateur "
                "à 14 jours de délai, α = 0,25 multiplie déjà les variations par plusieurs unités. Oublier les "
                "commandes déjà en route (poids < 1) fait commander deux fois le même manque : le stock gonfle, puis "
                "l'acheteur cesse de commander — l'oscillation du « jeu de la bière » (Sterman, 1989). Corriger "
                "l'écart en plusieurs jours amortit l'amplification, au prix d'une réaction plus lente aux ruptures."),
    reflection=["Pourquoi la même règle, appliquée par des gens raisonnables à chaque échelon, amplifie-t-elle la variabilité ?",
                "Quelle information partagée avec le fournisseur réduirait l'effet ?",
                "L'oubli des commandes en cours a-t-il un équivalent dans la gestion d'un projet ou d'un budget ?"],
    transfer=[{"secteur": "Énergie", "texte": "Les gestionnaires de réseau qui sur-réagissent aux écarts de consommation créent des oscillations de production."},
              {"secteur": "Recrutement", "texte": "Recruter au vu des départs du mois, sans compter les recrues en cours d'arrivée, crée des vagues de sureffectif."}],
    build=_b3, observe=_o3)


# ===========================================================================
# 4. Les délais de réaction
# ===========================================================================

def _b4(p):
    step = {"day": 28, "set": {"demand_multiplier": 1 + p["demand_step"] / 100}, "label": "hausse durable de la demande"}
    def sc(name, label, delay):
        return {"name": name, "label": label,
                "overrides": {"capacity_plan": {"enabled": False}, "managers": {"LOG": "service"},
                              "decision_delay_days": int(delay), "interventions": [step]}}
    return {"base": sc("court", f"Décision après {p['delay_short']:g} j", p["delay_short"]),
            "variants": [sc("moyen", f"Décision après {p['delay_mid']:g} j", p["delay_mid"]),
                         sc("long", f"Décision après {p['delay_long']:g} j", p["delay_long"])],
            "days": int(p["days"]), "warmup": 14}


def _o4(res, p):
    o = [_hz(res), "Le plan de charge automatique est désactivé : seul le responsable logistique ajuste les effectifs, "
                   "chaque semaine, au vu de la file d'attente et de l'utilisation de la semaine mesurée."]
    peaks = [mean(res, s["name"], "pick_lever_peak") for s in res["scenarios"]]
    if all(x is not None and x >= 1.99 for x in peaks):
        o.append("Dans les trois futurs, le levier atteint son plafond (×2) : le pic d'effectif ne peut pas distinguer "
                 "les scénarios ; on regarde donc l'amplitude (écart entre le plus haut et le plus bas niveau d'effectif).")
    for name in ("moyen", "long"):
        lab = _scen(res, name)["label"]
        da = delta(res, "court", name, "pick_lever_range")
        db = delta(res, "court", name, "backlog_peak")
        dr = delta(res, "court", name, "pick_lever_reversals")
        dc = delta(res, "court", name, "staff_cost")
        do = delta(res, "court", name, "otd_rate")
        o.append(f"« {lab} » par rapport à la décision rapide : amplitude des effectifs {D(da, 'pick_lever_range')}, pic de file "
                 f"{D(db, 'backlog_peak')}, revirements {D(dr, 'pick_lever_reversals')}, coût du personnel {D(dc, 'staff_cost')}, "
                 f"ponctualité {D(do, 'otd_rate')}.")
        if sgn(da) > 0 and sgn(db) > 0:
            o.append(f"« {lab} » : phénomène observé — la file monte plus haut (on réagit tard) ET les effectifs font de plus "
                     "grandes embardées (on continue d'ajouter, puis de retirer, après que la situation a changé) : "
                     "c'est le dépassement typique d'une boucle de régulation retardée."
                     + (" Les revirements sont moins nombreux mais plus amples : le système oscille plus lentement et plus fort."
                        if sgn(dr) < 0 else ""))
        elif sgn(db) > 0:
            o.append(f"« {lab} » : la file monte plus haut mais l'amplitude des effectifs ne change pas nettement : le retard coûte en service, sans oscillation nette.")
        elif sgn(da) == 0 and sgn(db) == 0:
            o.append(f"« {lab} » : pas de différence nette ({NOISE}). Pistes : règle à pas fixe (+12 %/−5 % par semaine) déjà lente, "
                     "horizon trop court pour une oscillation complète.")
    return o


E4 = Experiment(
    id="delais", number=4, title="Les délais de réaction",
    theme="Piloter en regardant dans le rétroviseur",
    situation=("Au jour 28, la demande augmente durablement. Le responsable logistique ajuste chaque semaine les "
               "effectifs de préparation : +12 % si la file dépasse 0,6 jour de capacité, −5 % si l'utilisation est "
               "sous 70 %. La seule différence entre les futurs : le temps entre la mesure et l'action."),
    model=("Boucle de régulation : mesure hebdomadaire (file, utilisation) → décision appliquée après un délai "
           "(`decision_delay_days`) → capacité → file. Levier borné entre ×0,5 et ×2."),
    limits=["Règle à pas fixe (et non proportionnelle à l'écart) : elle amortit naturellement certaines oscillations.",
            "Le délai est le même pour les hausses et les baisses.",
            "Le levier plafonne à ×2 : au-delà, le dépassement est tronqué."],
    prediction={'question': "Le responsable logistique décide avec {delay_long:g} jours de retard au lieu de {delay_short:g}. L'amplitude de ses ajustements d'effectif (écart entre le plus haut et le plus bas) :", 'kpi': 'pick_lever_range', 'compare': ['court', 'long'], 'measure': 'abs', 'choices': [{'id': 'plus_petite', 'label': 'Plus petite', 'borne_min': None, 'borne_max': -0.05}, {'id': 'pareille', 'label': 'À peu près la même (±0,05)', 'borne_min': -0.05, 'borne_max': 0.05}, {'id': 'plus_grande', 'label': 'Plus grande', 'borne_min': 0.05, 'borne_max': None}]},
    params=[Param("delay_short", "Délai court", 0, 7, 1, 0, "j"),
            Param("delay_mid", "Délai moyen", 0, 21, 1, 7, "j"),
            Param("delay_long", "Délai long", 0, 28, 1, 14, "j"),
            Param("demand_step", "Hausse de la demande au jour 28", 0, 60, 5, 30, "%"),
            Param("days", "Durée simulée", 60, 180, 10, 120, "j")],
    kpis=["pick_lever_range", "backlog_peak", "pick_lever_reversals", "pick_lever_peak", "staff_cost", "otd_rate", "op_profit"],
    mechanisms=("Une boucle de régulation compare un état mesuré à une cible et agit sur un levier. Si l'action arrive "
                "longtemps après la mesure, on corrige un problème qui a déjà changé : on ajoute des effectifs alors "
                "que la file se résorbe, puis on en retire alors qu'elle remonte. Plus le délai est long par rapport "
                "au temps de réponse du système, plus le dépassement est grand (Forrester, Sterman)."),
    reflection=["Quels délais existent entre un événement dans l'entrepôt et la décision de la direction ?",
                "Pourquoi accélérer la décision vaut-il parfois plus que l'améliorer ?",
                "Quel rôle jouent la fraîcheur des données et la fréquence des revues ?"],
    transfer=[{"secteur": "Politique monétaire", "texte": "Les taux d'intérêt agissent avec 12 à 18 mois de retard : une banque centrale qui réagit aux chiffres du jour sur-corrige."},
              {"secteur": "Douche", "texte": "L'eau chaude arrive avec retard : on tourne trop le robinet, on se brûle, on refroidit trop."}],
    build=_b4, observe=_o4)


# ===========================================================================
# 5. Les indicateurs devenus cibles
# ===========================================================================

def _b5(p):
    d = 14
    # tension commune aux trois futurs : sans file d'attente, il n'y a rien à trier (réglage documenté)
    t = {"demand_multiplier": 1 + p["demand_uplift"] / 100}
    return {"base": {"name": "base", "label": "Sans objectif chiffré", "overrides": {"interventions": [{"day": d, "set": t}]}},
            "variants": [{"name": "log_otd", "label": f"Logistique jugée sur la ponctualité (cible {p['otd_target']:g} %)",
                          "overrides": {"interventions": [{"day": d, "set": {**t, "managers": {"LOG": "otd", "LOG_otd_target": p["otd_target"] / 100}}}]}},
                         {"name": "sav_delai", "label": f"Service client jugé sur le délai de réponse (cible {p['sav_target']:g} h)",
                          "overrides": {"interventions": [{"day": d, "set": {**t, "managers": {"SAV": "speed", "SAV_target": p["sav_target"]}}}]}}],
            "days": int(p["days"]), "warmup": d}


def _o5(res, p):
    o = [_hz(res)]
    d_otd = delta(res, "base", "log_otd", "otd_rate")
    d_ll = delta(res, "base", "log_otd", "late_days_per_late")
    d_lo = delta(res, "base", "log_otd", "late_days_per_order")
    o.append(f"Logistique jugée sur la ponctualité : indicateur ciblé {D(d_otd, 'otd_rate')} ; retard moyen des "
             f"commandes en retard {D(d_ll, 'late_days_per_late')} ; jours de retard par commande livrée {D(d_lo, 'late_days_per_order')}.")
    if better(d_otd, "otd_rate") > 0 and better(d_lo, "late_days_per_order") <= 0:
        o.append("Phénomène observé : l'indicateur s'améliore sans baisse nette du retard total subi par les clients — "
                 "l'essentiel de l'amélioration est une redistribution (les commandes déjà « perdues » pour l'indicateur attendent davantage)."
                 + (" Les commandes en retard le sont nettement plus longtemps." if sgn(d_ll) > 0 else ""))
        dch = delta(res, "base", "log_otd", "churned")
        if better(dch, "churned") > 0:
            o.append(f"Nuance honnête : les départs de clients baissent ({D(dch, 'churned')}). Dans ce modèle, un client "
                     "tolère mieux un retard rare et long que des retards fréquents et courts : le tri n'est donc pas "
                     "seulement cosmétique — c'est le retard TOTAL qu'il ne réduit pas.")
    elif better(d_otd, "otd_rate") > 0:
        o.append("L'indicateur s'améliore et le retard total diminue aussi : ici, trier la file par urgence est une vraie amélioration, pas seulement un jeu sur la mesure.")
    else:
        o.append(f"La ponctualité ne s'améliore pas nettement ({NOISE if sgn(d_otd) == 0 else 'elle se dégrade'}) : "
                 "la cible n'a pas déclenché le tri, ou le tri n'a pas d'effet quand la file est courte.")
    d_rt = delta(res, "base", "sav_delai", "response_hours")
    d_res = delta(res, "base", "sav_delai", "resolution_hours")
    d_un = delta(res, "base", "sav_delai", "tickets_unresolved")
    d_tk = delta(res, "base", "sav_delai", "tickets")
    o.append(f"Service client jugé sur le délai de première réponse : indicateur ciblé {D(d_rt, 'response_hours')} ; "
             f"délai de résolution réelle {D(d_res, 'resolution_hours')} ; tickets clos sans résolution {D(d_un, 'tickets_unresolved')} ; "
             f"réclamations {D(d_tk, 'tickets')}.")
    if better(d_rt, "response_hours") > 0 and better(d_res, "resolution_hours") < 0:
        o.append("Phénomène observé : le délai mesuré baisse pendant que le délai vécu par le client augmente.")
    elif better(d_rt, "response_hours") <= 0:
        o.append(f"Le délai de première réponse ne baisse pas nettement ({NOISE if sgn(d_rt) == 0 else 'il augmente'}). "
                 "Explication probable dans ce modèle : le délai est dominé par les tickets ouverts hors des heures "
                 "d'ouverture (8 h-19 h, fermé le dimanche) ; la consigne n'agit que pendant les heures ouvrées, et les "
                 "relances ajoutent de la charge. Tricher sur un indicateur ne marche que si l'indicateur est manipulable."
                 + (" La résolution réelle, elle, se dégrade." if better(d_res, "resolution_hours") < 0 else ""))
    return o


E5 = Experiment(
    id="indicateurs-cibles", number=5, title="Les indicateurs devenus cibles",
    theme="« Quand une mesure devient un objectif, elle cesse d'être une bonne mesure » (Goodhart)",
    situation=("Au jour 14, la demande augmente (dans les trois futurs) et deux responsables reçoivent un objectif chiffré sur un indicateur. La logistique est jugée "
               "sur le taux de livraisons à l'heure : sous la cible, elle trie la file pour servir d'abord les "
               "commandes encore livrables à temps. Le service client est jugé sur le délai de première réponse : "
               "au-dessus de la cible, il envoie des accusés de réception rapides et clôt vite certains tickets."),
    model=("Deux comportements d'adaptation à la mesure (`managers.LOG = \"otd\"`, `managers.SAV = \"speed\"`). "
           "Ponctualité = livrées à temps ÷ livrées ; délai de réponse = première réponse − ouverture ; "
           "résolution réelle = résolution effective − première réclamation (relances comprises)."),
    limits=["Réglage documenté : la tension par défaut est de +30 %. Mesuré (graines 42-46) : à +10 % et +20 %, la "
            "ponctualité ciblée ne bouge pas nettement (−0,6 ± 3,6 pt et +3,8 ± 9,0 pt) ; à +30 %, +3,5 ± 3,4 pt.",
            "Les comportements sont programmés, pas appris : un vrai responsable trouverait d'autres contournements.",
            "Le client ne perçoit pas l'accusé de réception comme une réponse : hypothèse forte.",
            "Le tri par urgence ne coûte rien en productivité dans le modèle."],
    prediction={'question': "La logistique est jugée sur le taux de livraisons à l'heure (cible {otd_target:g} %). Le retard total subi par les clients (jours de retard par commande livrée) :", 'kpi': 'late_days_per_order', 'compare': ['base', 'log_otd'], 'measure': 'rel', 'choices': [{'id': 'baisse', 'label': 'Baisse de plus de 10 %', 'borne_min': None, 'borne_max': -0.1}, {'id': 'stable', 'label': 'Ne change pas vraiment (±10 %)', 'borne_min': -0.1, 'borne_max': 0.1}, {'id': 'hausse', 'label': 'Augmente de plus de 10 %', 'borne_min': 0.1, 'borne_max': None}]},
    params=[Param("otd_target", "Cible de ponctualité", 80, 99, 1, 97, "%"),
            Param("demand_uplift", "Tension : hausse de la demande dans les trois futurs", 0, 50, 5, 30, "%",
                  "Sans file d'attente, la logistique n'a rien à trier : le phénomène n'existe qu'en tension."),
            Param("sav_target", "Cible de délai de réponse", 1, 24, 1, 4, "h"),
            Param("days", "Durée simulée", 45, 120, 15, 90, "j")],
    kpis=["otd_rate", "late_days_per_late", "late_days_per_order", "response_hours", "resolution_hours",
          "tickets_unresolved", "tickets", "churned"],
    mechanisms=("Un indicateur résume une réalité par un comptage. Dès qu'on récompense le comptage, les acteurs "
                "cherchent la manière la moins coûteuse de le faire bouger, qui n'est pas forcément celle qui améliore "
                "la réalité. Une commande déjà en retard ne pèse plus rien dans le taux de ponctualité, qu'elle arrive "
                "avec un ou cinq jours de retard : la trier en dernier améliore le taux sans réduire le retard total. "
                "De même, un accusé de réception réduit le délai de « première réponse » sans rien résoudre."),
    reflection=["Quel second indicateur rendrait le contournement visible (retard moyen des retards, taux de relance) ?",
                "Pourquoi l'indicateur reste-t-il utile pour observer, même s'il devient dangereux comme objectif ?",
                "Un tableau de bord de la direction doit-il montrer des taux, des distributions, ou les deux ?"],
    transfer=[{"secteur": "Éducation", "texte": "Juger une école sur le taux de réussite pousse à orienter les élèves fragiles ailleurs."},
              {"secteur": "Centre d'appels", "texte": "Juger les conseillers sur la durée d'appel fait raccrocher plus vite, et les clients rappellent."},
              {"secteur": "Logiciel", "texte": "Juger une équipe sur la couverture de tests produit des tests sans assertion."}],
    build=_b5, observe=_o5)


# ===========================================================================
# 6. Résilience : optimisé ou avec marges
# ===========================================================================

def _b6(p):
    opt = {"safety_z": 0.8, "capacity_plan": {"enabled": True, "target_util": 0.95, "min": 0.7, "max": 1.6},
           "picker_cost_h": p["picker_cost"]}
    mar = {"safety_z": p["z_margin"], "capacity_plan": {"enabled": True, "target_util": 0.95 / (1 + p["capacity_margin"] / 100),
                                                          "min": 0.7, "max": 1.6},
           "temp_staff": {"enabled": True}, "picker_cost_h": p["picker_cost"]}
    shock = []
    if p["demand_shock"] > 0:
        shock.append({"id": "PIC", "kind": "demand_spike", "start_day": 35, "hours": 240, "magnitude": 1 + p["demand_shock"] / 100})
    if p["supply_shock_days"] > 0:
        for sid in ("SUP-NOR", "SUP-KES"):
            shock.append({"id": f"GREVE-{sid}", "kind": "supplier_delay", "target": sid, "start_day": 35,
                          "hours": int(p["supply_shock_days"] * 24), "magnitude": 2})
    return {"base": {"name": "opt_calme", "label": "Optimisé — période calme", "overrides": opt},
            "variants": [{"name": "marges_calme", "label": "Avec marges — période calme", "overrides": mar},
                         {"name": "opt_choc", "label": "Optimisé — choc", "overrides": {**opt, "incidents": shock}},
                         {"name": "marges_choc", "label": "Avec marges — choc", "overrides": {**mar, "incidents": shock}}],
            "days": int(p["days"]), "warmup": 14}


def _o6(res, p):
    o = [_hz(res), "« Optimisé » : effectifs planifiés pour 95 % d'utilisation, stock de sécurité réduit (z = 0,8), pas "
                   f"d'intérim. « Avec marges » : {p['capacity_margin']:g} % de capacité en plus, z = {p['z_margin']:g}, intérim "
                   "activable. Le choc (jour 35) : pic de demande et/ou grève chez les deux importateurs."]
    calm = delta(res, "opt_calme", "marges_calme", "op_profit")
    shock = delta(res, "opt_choc", "marges_choc", "op_profit")
    inter = interaction(res, "opt_calme", "marges_calme", "opt_choc", "marges_choc", "op_profit")
    o.append(f"Valeur des marges en période calme : {D(calm, 'op_profit')} ; pendant et après le choc : {D(shock, 'op_profit')} ; "
             f"différence (effet du contexte) : {D(inter, 'op_profit')}.")
    sc, ss = sgn(calm), sgn(shock)
    if sc < 0 and ss > 0:
        o.append("Phénomène observé : les marges coûtent en temps calme et rapportent en crise — l'optimisation est un pari sur l'absence de choc.")
    elif sc < 0 and sgn(inter) > 0:
        o.append("Compromis visible : les marges coûtent en temps calme, et leur valeur augmente nettement quand le choc "
                 "survient (effet du contexte ci-dessus) ; sur cet horizon, leur gain pendant la crise ne se distingue "
                 "pas encore du bruit : elles sont une assurance, pas un placement certain.")
    elif sc < 0 and ss <= 0:
        o.append("Les marges coûtent en temps calme et ne rapportent pas assez pendant ce choc sur l'horizon observé. "
                 "Piste : le choc touche une ressource que la marge ne protège pas, ou ses conséquences (clients perdus) "
                 "dépassent l'horizon.")
    elif sc >= 0 and sgn(inter) > 0:
        o.append("Les marges ne coûtent rien de net en temps calme dans ce modèle (leur coût est faible face aux ventes "
                 "qu'elles protègent) et rapportent davantage en crise : le compromis est déséquilibré en leur faveur. "
                 "Essayez un coût horaire plus élevé pour trouver le point de bascule.")
    else:
        o.append(f"Le contexte ne change pas nettement la valeur des marges ({NOISE if sgn(inter) == 0 else 'effet inverse'}).")
    for k in ("otd_rate", "churned", "fill_rate"):
        a = delta(res, "opt_calme", "opt_choc", k)
        b = delta(res, "marges_calme", "marges_choc", k)
        o.append(f"Effet du choc sur {KPIS[k][0].lower()} : optimisé {D(a, k)}, avec marges {D(b, k)}.")
    return o


E6 = Experiment(
    id="resilience", number=6, title="Résilience : optimisé ou avec marges",
    theme="Le prix de l'efficacité se paie pendant les crises",
    situation=("Deux versions d'Ostral : l'une optimisée pour le temps calme (effectifs au plus juste, stock de "
               "sécurité réduit), l'autre avec des marges (capacité, stock, intérim). Chacune vit une période calme "
               "puis, dans un second futur, un choc au jour 35."),
    model=("Plan de charge avec deux cibles d'utilisation ; stock de sécurité z ; intérim déclenché par la file "
           "(délai 3 jours). Choc : `demand_spike` et `supplier_delay` (grève portuaire). Comparaison en 2 × 2 avec "
           "interaction calculée graine par graine."),
    limits=["Pas de trésorerie : le stock immobilise du capital sans coût autre que la possession (20 %/an).",
            "La marge de capacité est payée en heures, pas en recrutement permanent.",
            "La valeur des clients perdus après l'horizon n'est pas comptée : l'avantage des marges est sous-estimé."],
    prediction={'question': "En période calme, la version optimisée gagne-t-elle plus d'argent que la version avec {capacity_margin:g} % de marge de capacité ?", 'kpi': 'op_profit', 'compare': ['opt_calme', 'marges_calme'], 'measure': 'rel', 'choices': [{'id': 'oui_beaucoup', 'label': 'Oui, nettement : les marges coûtent plus de 2 % du résultat', 'borne_min': None, 'borne_max': -0.02}, {'id': 'oui_peu', 'label': 'Oui, un peu (0,5 à 2 %)', 'borne_min': -0.02, 'borne_max': -0.005}, {'id': 'non', 'label': 'Non : les marges ne coûtent rien de net, ou rapportent', 'borne_min': -0.005, 'borne_max': None}]},
    params=[Param("capacity_margin", "Marge de capacité", 0, 40, 5, 20, "%"),
            Param("z_margin", "Stock de sécurité avec marges (z)", 0.8, 3.0, 0.1, 2.0),
            Param("demand_shock", "Pic de demande pendant 10 jours", 0, 100, 10, 50, "%"),
            Param("supply_shock_days", "Grève chez les importateurs", 0, 28, 1, 14, "j"),
            Param("picker_cost", "Coût horaire d'un préparateur", 20, 150, 5, 28, "ƒ"),
            Param("days", "Durée simulée", 60, 150, 10, 90, "j")],
    kpis=["op_profit", "otd_rate", "fill_rate", "churned", "staff_cost", "stock_days", "temp_cost"],
    mechanisms=("Une marge (capacité, stock, fournisseur de secours) est une assurance : on paie une prime certaine "
                "pour réduire une perte incertaine. Optimiser pour le cas moyen revient à résilier l'assurance. Près de "
                "la saturation, les pertes en crise sont non linéaires (une file qui déborde ne se vide qu'après le "
                "choc) : c'est pourquoi la valeur d'une marge dépend de la distribution des chocs, pas de leur moyenne."),
    reflection=["Comment chiffrer la valeur d'une marge qui ne sert que pendant une crise sur cinq ans ?",
                "Quel indicateur du tableau de bord récompense l'optimisation et pénalise les marges ?",
                "Quelles marges votre organisation a-t-elle supprimées sans le savoir ?"],
    transfer=[{"secteur": "Santé publique", "texte": "Les stocks de masques et les lits de réanimation « inutiles » en temps normal."},
              {"secteur": "Informatique", "texte": "Les serveurs de secours et la marge de capacité d'un cluster : coût permanent, valeur en cas de panne."}],
    build=_b6, observe=_o6)


# ===========================================================================
# 7. Centralisation des décisions
# ===========================================================================

def _b7(p):
    shock = {"day": 35, "set": {"demand_multiplier": 1 + p["demand_shock"] / 100}, "label": "hausse de la demande"}
    loc = {"LOG": "cost", "APR": "stock", "COM": "revenue"}
    srv = {"LOG": "service", "APR": "service", "COM": "revenue"}

    def sc(name, label, managers, central):
        s = {"managers": managers}
        if central:
            s.update({"decision_mode": "centralized", "central_delay_days": int(p["central_delay"])})
        return {"name": name, "label": label,
                "overrides": {"capacity_plan": {"enabled": False},
                              "interventions": [{"day": 14, "set": s, "label": "mise en place du pilotage"}, shock]}}
    return {"base": sc("dec_local", "Décentralisé — objectifs locaux", loc, False),
            "variants": [sc("cen_local", f"Centralisé (+{p['central_delay']:g} j) — objectifs locaux", loc, True),
                         sc("dec_service", "Décentralisé — réflexes de service", srv, False),
                         sc("cen_service", f"Centralisé (+{p['central_delay']:g} j) — réflexes de service", srv, True)],
            "days": int(p["days"]), "warmup": 14}


def _vetoes(res, name):
    s = _scen(res, name)
    return sum(1 for d in s["decisions_sample"] if d["action"].startswith("refusé"))


def _o7(res, p):
    o = [_hz(res), f"En mode centralisé, la direction reçoit les propositions des départements avec {p['central_delay']:g} jour(s) "
                   "de délai de consolidation, refuse celles qui dégradent un objectif global et coordonne les autres."]
    for a, b, what in (("dec_local", "cen_local", "avec des objectifs locaux (coût, stock, chiffre d'affaires)"),
                       ("dec_service", "cen_service", "avec des réflexes de service")):
        dp = delta(res, a, b, "op_profit")
        do = delta(res, a, b, "otd_rate")
        dc = delta(res, a, b, "churned")
        o.append(f"Centraliser {what} : résultat {D(dp, 'op_profit')}, ponctualité {D(do, 'otd_rate')}, clients perdus {D(dc, 'churned')} "
                 f"(refus de la direction dans la 1re réplication : {_vetoes(res, b)}).")
        if better(dp, "op_profit") > 0:
            o.append("→ la centralisation l'emporte : la vue d'ensemble corrige des décisions locales nuisibles, et son délai coûte moins que ce qu'elle évite.")
        elif better(dp, "op_profit") < 0:
            o.append("→ la centralisation coûte : son délai et ses refus pèsent plus que la coordination qu'elle apporte.")
        else:
            o.append(f"→ pas de différence nette ({NOISE}).")
    g = delta(res, "dec_local", "dec_service", "op_profit")
    o.append(f"Pour comparaison, changer la RÈGLE des départements (objectifs locaux → réflexes de service) sans centraliser : {D(g, 'op_profit')}.")
    return o


E7 = Experiment(
    id="centralisation", number=7, title="Centraliser ou décentraliser les décisions",
    theme="Vitesse locale contre cohérence globale",
    situation=("Trois départements pilotent leurs leviers chaque semaine (logistique, approvisionnement, commerce). "
               "Au jour 35, la demande augmente. On compare une organisation décentralisée (chacun décide seul, sans "
               "délai) et une organisation centralisée (la direction arbitre avec un délai), pour deux styles de "
               "règles locales."),
    model=("`decision_mode = centralized` : les propositions locales passent par `_arbitrate` qui refuse une baisse "
           "de capacité si la ponctualité est < 92 %, une baisse de stock si le service est < 95 %, une promotion si "
           "un entrepôt dépasse 90 % d'utilisation, et ajoute un renfort de préparation à toute promotion acceptée ; "
           "délai supplémentaire `central_delay_days`."),
    limits=["La direction est parfaitement informée et rationnelle : dans la réalité, elle agrège des données déjà filtrées.",
            "Le délai de centralisation est fixe ; l'engorgement du décideur central n'est pas modélisé.",
            "Les départements ne contournent pas la direction."],
    prediction={'question': "Les départements ont des objectifs locaux (coût, stock, chiffre d'affaires). Centraliser les décisions (délai {central_delay:g} j) change le résultat de :", 'kpi': 'op_profit', 'compare': ['dec_local', 'cen_local'], 'measure': 'rel', 'choices': [{'id': 'hausse', 'label': 'Plus de +2 %', 'borne_min': 0.02, 'borne_max': None}, {'id': 'stable', 'label': "Moins de 2 % dans un sens ou l'autre", 'borne_min': -0.02, 'borne_max': 0.02}, {'id': 'baisse', 'label': 'Plus de −2 %', 'borne_min': None, 'borne_max': -0.02}]},
    params=[Param("central_delay", "Délai de consolidation centrale", 0, 14, 1, 3, "j"),
            Param("demand_shock", "Hausse de la demande au jour 35", 0, 50, 5, 25, "%"),
            Param("days", "Durée simulée", 60, 120, 10, 90, "j")],
    kpis=["op_profit", "otd_rate", "fill_rate", "churned", "staff_cost", "revenue", "marketing_cost"],
    mechanisms=("Décentraliser donne de la vitesse et de l'information locale ; centraliser donne de la cohérence. "
                "Quand les objectifs locaux sont mal alignés (coût, stock, volume), chaque décision locale impose un "
                "coût à un autre département ; un arbitre qui voit l'ensemble évite ces coûts, et son délai compte "
                "peu si les décisions sont hebdomadaires. Quand les règles locales sont déjà orientées vers le service "
                "au client, l'arbitre n'a presque rien à corriger : il n'apporte que son délai."),
    reflection=["Qu'est-ce qui rend une règle locale « alignée » avec l'objectif global ?",
                "Quelles décisions doivent rester locales même dans une organisation centralisée ?",
                "Comment réduire le délai d'un arbitrage central (données, délégation, règles) ?"],
    transfer=[{"secteur": "Armée", "texte": "La « mission command » : l'état-major fixe l'intention, les unités décident localement comment l'atteindre."},
              {"secteur": "Architecture logicielle", "texte": "Orchestration centrale ou chorégraphie entre microservices : cohérence contre couplage et latence."}],
    build=_b7, observe=_o7)


# ===========================================================================
# 8. Effets de second ordre
# ===========================================================================

def _b8(p):
    d0 = 21
    days = int(p["promo_days"])
    promo = {"id": "PROMO-LAB", "name": "Promotion du laboratoire", "start_day": d0, "days": days,
             "uplift": p["uplift"], "discount": p["discount"] / 100, "pull_forward": p["pull_forward"],
             "cost": 1500}
    targeted = {**promo, "id": "PROMO-CIBLE", "segments": ["OCC", "FAM"]}
    end = d0 + days
    return {"base": {"name": "base", "label": "Sans promotion", "overrides": {"start_date": "2026-01-05"}},
            "variants": [{"name": "promo", "label": f"Promotion −{p['discount']:g} % pour tous",
                          "overrides": {"start_date": "2026-01-05", "campaigns": [promo]}},
                         {"name": "promo_cible", "label": f"Promotion −{p['discount']:g} % ciblée (occasionnels, familles)",
                          "overrides": {"start_date": "2026-01-05", "campaigns": [targeted]}}],
            "days": int(p["days"]), "warmup": d0,
            "windows": {"pendant": (d0, end), "apres": (end, min(int(p["days"]), end + 21)), "total": (d0, int(p["days"]))}}


def _o8(res, p):
    o = [_hz(res), "Période creuse de janvier (capacité disponible). Fenêtres : « pendant » la promotion, « après » "
                   "(21 jours suivants), « total »."]
    for name in ("promo", "promo_cible"):
        lab = _scen(res, name)["label"]
        do = delta(res, "base", name, "orders", "pendant")
        dr = delta(res, "base", name, "revenue", "pendant")
        da = delta(res, "base", name, "orders", "apres")
        dt = delta(res, "base", name, "op_profit", "total")
        dm = delta(res, "base", name, "op_margin", "total")
        dl = delta(res, "base", name, "otd_rate", "pendant")
        dk = delta(res, "base", name, "tickets", "total")
        dc = delta(res, "base", name, "churned", "total")
        o.append(f"« {lab} » — pendant : commandes {D(do, 'orders')}, CA expédié {D(dr, 'revenue')}, ponctualité {D(dl, 'otd_rate')} ; "
                 f"après : commandes {D(da, 'orders')} ; total : résultat {D(dt, 'op_profit')}, marge {D(dm, 'op_margin')}, "
                 f"réclamations {D(dk, 'tickets')}, clients perdus {D(dc, 'churned')}.")
        first = sgn(do) > 0
        second = [x for x, k in ((dt, "op_profit"), (dl, "otd_rate"), (dk, "tickets"), (dc, "churned"), (da, "orders"))
                  if better(x, k) < 0]
        if first and second:
            o.append(f"« {lab} » : phénomène observé — l'effet immédiat visible par le commerce (commandes) est positif ; "
                     f"{len(second)} effet(s) de second ordre défavorable(s) apparaissent ailleurs ou plus tard "
                     "(marge, service, réclamations, creux d'après-promotion, clients).")
        elif first:
            o.append(f"« {lab} » : effet immédiat positif sans effet secondaire défavorable net ({NOISE} pour les autres indicateurs).")
        else:
            o.append(f"« {lab} » : pas d'effet immédiat net sur les commandes.")
        if sgn(dr) < 0 and first:
            o.append(f"« {lab} » : le chiffre d'affaires baisse alors que les commandes montent : la remise s'applique aussi "
                     "aux clients qui auraient acheté sans elle (cannibalisation), notamment les professionnels peu sensibles aux promotions.")
    return o


E8 = Experiment(
    id="second-ordre", number=8, title="Les effets de second ordre",
    theme="Le bénéfice immédiat et la facture différée",
    situation=("En janvier, période creuse, le commerce lance une promotion pour relancer les ventes. On compare une "
               "promotion pour tous et une promotion ciblée sur les clients les plus sensibles aux prix, en "
               "regardant pendant, juste après, et sur toute la période."),
    model=("Campagne : hausse de la fréquence d'achat × sensibilité du segment, remise sur toutes les commandes "
           "éligibles, report d'achat (`pull_forward` : part des achats supplémentaires seulement avancés, creux de "
           "même durée après la campagne). Les effets sur l'entrepôt, le service et la satisfaction sont ceux du moteur."),
    limits=["Pas d'élasticité prix en dehors des campagnes, pas de concurrent.",
            "Le report d'achat est un paramètre, pas un comportement appris ; sa valeur réelle varie selon les marchés.",
            "La promotion ne recrute pas de nouveaux clients durables (pas d'effet de notoriété)."],
    prediction={'question': "Une promotion de −{discount:g} % pour tous fait bondir les commandes. Sur l'ensemble de la période, le résultat opérationnel :", 'kpi': 'op_profit', 'compare': ['base', 'promo'], 'measure': 'rel', 'window': 'total', 'choices': [{'id': 'hausse', 'label': 'Augmente (plus de +1 %)', 'borne_min': 0.01, 'borne_max': None}, {'id': 'stable', 'label': 'Ne change pas (±1 %)', 'borne_min': -0.01, 'borne_max': 0.01}, {'id': 'baisse', 'label': 'Baisse (plus de −1 %)', 'borne_min': None, 'borne_max': -0.01}]},
    params=[Param("discount", "Remise", 5, 40, 5, 15, "%"),
            Param("uplift", "Hausse de la fréquence d'achat", 1.1, 2.5, 0.1, 1.5, "×"),
            Param("promo_days", "Durée de la promotion", 3, 21, 1, 7, "j"),
            Param("pull_forward", "Part des achats seulement avancés", 0, 1, 0.1, 0.4),
            Param("days", "Durée simulée", 60, 120, 10, 90, "j")],
    kpis=["orders", "revenue", "op_profit", "economic_result", "op_margin", "otd_rate", "tickets", "churned"],
    mechanisms=("L'effet de premier ordre d'une décision est celui qu'on cherchait et qu'on mesure tout de suite. Les "
                "effets de second ordre passent par d'autres boucles : la remise réduit la marge sur TOUTES les "
                "commandes éligibles ; le pic charge l'entrepôt et dégrade la ponctualité ; les retards ouvrent des "
                "réclamations et font partir des clients ; les achats avancés creusent la demande suivante. Ils "
                "arrivent plus tard et dans d'autres départements, là où personne ne les rattache à la décision."),
    reflection=["Quel département voit l'effet de premier ordre, lesquels voient ceux de second ordre ?",
                "Comment le ciblage change-t-il le bilan ? Pourquoi ?",
                "Quelles décisions de votre quotidien ont un effet immédiat visible et une facture différée ?"],
    transfer=[{"secteur": "Urbanisme", "texte": "Élargir une route attire davantage de voitures : la congestion revient (trafic induit)."},
              {"secteur": "Médecine", "texte": "Les antibiotiques soignent le patient aujourd'hui et sélectionnent des résistances demain."},
              {"secteur": "Logiciel", "texte": "Un correctif rapide livre la fonctionnalité aujourd'hui et ralentit chaque évolution suivante."}],
    build=_b8, observe=_o8)


# ===========================================================================
# 9. La boucle qui se referme
# ===========================================================================

LOOP = [("otd_rate", "ponctualité"), ("satisfaction", "satisfaction"), ("orders", "commandes"), ("pick_util_max", "charge")]


def _b9(p):
    d0, d1 = int(p["start_day"]), int(p["start_day"] + p["weeks"] * 7)
    cap = _all_wh(1 - p["capacity_cut"] / 100)
    down = {"day": d0, "set": {"pick_capacity": cap, "capacity_plan": {"enabled": False}}, "label": "service dégradé"}
    up = {"day": d1, "set": {"pick_capacity": _all_wh(1.0), "capacity_plan": {"enabled": True}}, "label": "service rétabli"}
    days = int(p["days"])
    return {"base": {"name": "base", "label": "Service normal", "overrides": {}},
            "variants": [{"name": "degrade", "label": f"Préparation −{p['capacity_cut']:g} % pendant {p['weeks']:g} semaines",
                          "overrides": {"interventions": [down, up]}}],
            "days": days, "warmup": 7,
            "windows": {"pendant": (d0, d1), "apres": (d1 + 14, min(days, d1 + 44)), "total": (d0, days)}}


def _trough(series):
    vals = [(v, i) for i, v in enumerate(series) if v is not None]
    return min(vals)[1] if vals else None


def _o9(res, p):
    d0, d1 = int(p["start_day"]), int(p["start_day"] + p["weeks"] * 7)
    b, x = _scen(res, "base")["daily"], _scen(res, "degrade")["daily"]
    o = [_hz(res), f"Le service est dégradé du jour {d0} au jour {d1}, puis la capacité et le plan de charge sont rétablis."]
    # début de l'écart : premier jour où l'écart lissé (7 j) dépasse un seuil (ponctualité 3 pt, satisfaction 0,005,
    # commandes 3 % du niveau normal) — le creux, lui, peut n'arriver qu'en fin d'horizon si l'effet persiste
    thr = {"otd_rate": 0.03, "satisfaction": 0.005,
           "orders": 0.03 * statistics.fmean([r["orders"] for r in b[d0:] if r.get("orders") is not None] or [1])}
    onset, trough = {}, {}
    for k, lab in LOOP[:3]:
        diff = [(xi[k] - bi[k]) if xi.get(k) is not None and bi.get(k) is not None else None for xi, bi in zip(x, b)]
        sm = [statistics.fmean([v for v in diff[max(0, i - 6):i + 1] if v is not None] or [0]) for i in range(len(diff))]
        onset[k] = next((i for i in range(d0, len(sm)) if sm[i] < -thr[k]), None)
        trough[k] = (_trough(sm[d0:]) or 0) + d0
    seq = sorted((d, lab) for (k, lab) in LOOP[:3] if (d := onset[k]) is not None)
    o.append("Début de l'écart au futur normal (moyenne glissante 7 j) : "
             + (" → ".join(f"{lab} au jour {d}" for d, lab in seq) if seq else "aucun écart net") + ".")
    if all(onset[k] is not None for k, _ in LOOP[:3]) and onset["otd_rate"] <= onset["satisfaction"] <= onset["orders"]:
        o.append(f"La boucle se lit dans l'ordre attendu : les retards précèdent la baisse de satisfaction "
                 f"({onset['satisfaction'] - onset['otd_rate']} j plus tard), qui précède la baisse des commandes "
                 f"({onset['orders'] - onset['satisfaction']} j plus tard).")
    else:
        o.append("L'ordre attendu (retards → satisfaction → commandes) n'apparaît pas nettement ; le bruit quotidien "
                 "peut masquer le décalage : regardez les courbes.")
    days = len(b)
    still = [lab for k, lab in LOOP[1:3] if trough[k] >= days - 10]
    if still:
        o.append(f"En fin d'horizon, l'écart se creuse encore pour : {', '.join(still)} — la ponctualité est revenue, "
                 "mais les clients perdus ne reviennent pas.")
    dpo = delta(res, "base", "degrade", "orders", "apres")
    dps = delta(res, "base", "degrade", "satisfaction", "apres")
    dpu = delta(res, "base", "degrade", "pick_util_max", "apres")
    o.append(f"Deux semaines après le rétablissement (fenêtre « après ») : commandes {D(dpo, 'orders')}, satisfaction "
             f"{D(dps, 'satisfaction')}, charge maximale de préparation {D(dpu, 'pick_util_max')}.")
    if better(dpo, "orders") < 0:
        o.append("Le problème opérationnel est réglé, mais la demande ne revient pas : la boucle satisfaction → achats a "
                 "une mémoire. Elle est aussi équilibrante : moins de commandes, c'est moins de charge, ce qui aide "
                 "l'entrepôt à récupérer — la boucle se referme sur elle-même.")
    elif sgn(dpo) == 0:
        o.append(f"Après le rétablissement, les commandes ne s'écartent plus nettement du futur normal ({NOISE}) : "
                 "la mémoire de la boucle est courte dans ce réglage. Allongez la dégradation pour la voir persister.")
    de = delta(res, "base", "degrade", "economic_result", "total")
    o.append(f"Coût total de l'épisode, valeur des clients perdus comprise : {D(de, 'economic_result')}.")
    return o


E9 = Experiment(
    id="boucle", number=9, title="La boucle qui se referme",
    theme="Satisfaction → achats → charge → retards → satisfaction",
    situation=("Pendant quelques semaines, la préparation perd une partie de sa capacité (panne, absentéisme) et le "
               "plan de charge est suspendu. Puis tout est rétabli. On suit, jour après jour, quatre variables de la "
               "même boucle : la ponctualité, la satisfaction, les commandes et la charge de l'entrepôt."),
    model=("Satisfaction par client à mémoire asymétrique (une mauvaise expérience pèse 0,45, une bonne 0,20) ; "
           "probabilité d'acheter = min(1, satisfaction / 0,80) ; attrition croissante quand la satisfaction baisse ; "
           "bouche-à-oreille proportionnel au carré de la satisfaction moyenne."),
    limits=["La satisfaction ne dépend que de l'expérience de livraison et du service client, pas du prix ni de la concurrence.",
            "Les clients perdus ne reviennent pas ; l'acquisition reprend au rythme du bouche-à-oreille.",
            "Profil découverte : 15 % de la taille d'Ostral ; les courbes quotidiennes sont bruitées, d'où le lissage sur 7 jours."],
    prediction={"question": "La préparation perd {capacity_cut:g} % de capacité pendant {weeks:g} semaines, puis tout est rétabli. "
                            "Deux à six semaines après le rétablissement, les commandes :",
                "kpi": "orders", "compare": ["base", "degrade"], "measure": "rel", "window": "apres",
                "choices": [{"id": "revenues", "label": "Sont revenues au niveau normal (±2 %)", "borne_min": -0.02, "borne_max": 0.02},
                            {"id": "basses", "label": "Restent plus basses (plus de −2 %)", "borne_min": None, "borne_max": -0.02},
                            {"id": "hautes", "label": "Sont plus hautes (rattrapage)", "borne_min": 0.02, "borne_max": None}]},
    params=[Param("capacity_cut", "Perte de capacité de préparation", 10, 50, 5, 30, "%"),
            Param("weeks", "Durée de la dégradation", 1, 6, 1, 3, "sem."),
            Param("start_day", "Début", 14, 40, 1, 21, "j"),
            Param("days", "Durée simulée", 90, 150, 10, 120, "j")],
    kpis=["otd_rate", "satisfaction", "orders", "pick_util_max", "active_customers", "churned", "economic_result"],
    mechanisms=("Une boucle de rétroaction relie des variables qui se causent en cercle. Ici, moins de capacité → plus "
                "de retards → satisfaction en baisse (avec quelques jours de décalage : il faut être livré en retard "
                "pour être déçu) → moins d'achats et plus de départs → moins de charge → moins de retards. La boucle "
                "est équilibrante : elle ramène la charge vers la capacité, mais au prix des clients. Comme la "
                "satisfaction a une mémoire, la demande reste basse après que la cause a disparu : l'effet survit à "
                "la cause."),
    reflection=["Sur un tableau de bord, quelle variable de la boucle regardez-vous en premier, et avec quel retard réagit-elle ?",
                "Pourquoi une boucle équilibrante peut-elle « résoudre » un problème d'une manière que personne ne souhaite ?",
                "Quelles boucles de votre organisation ont une mémoire longue ?"],
    transfer=[{"secteur": "Transport public", "texte": "Des bus en retard font fuir les usagers vers la voiture ; moins d'usagers, moins de recettes, moins de bus."},
              {"secteur": "Logiciel", "texte": "Un service lent perd des utilisateurs ; la charge baisse et le service redevient rapide, pour ceux qui restent."}],
    build=_b9, observe=_o9, replications=5)


# ===========================================================================
# 10. Décider sur une donnée fausse (proposition A3, critique A5 P1)
# ===========================================================================

def _b10(p):
    d = 14
    common = {"demand_multiplier": 1 + p["demand_uplift"] / 100, "capacity_plan": {"enabled": False},
              "managers": {"DG": "global"}, "decision_source": "observed"}
    di = [{"kind": "definition_incoherente", "start_day": int(p["incident_day"])}]
    return {"base": {"name": "base", "label": "Chiffres justes", "overrides": {"interventions": [{"day": d, "set": common}]}},
            "variants": [{"name": "fausse", "label": "Ponctualité publiée fausse (J+1 compté à l'heure)",
                          "overrides": {"data_incidents": di, "interventions": [{"day": d, "set": common}]}}],
            "days": int(p["days"]), "warmup": int(p["incident_day"])}


def _o10(res, p):
    o = [_hz(res), f"La demande augmente de {p['demand_uplift']:g} % au jour 14 ; la direction générale pilote : sous 90 % "
                   "de ponctualité publiée, elle renforce la préparation de 10 % par semaine dans les entrepôts chargés. "
                   f"Au jour {p['incident_day']:g}, la définition de la ponctualité publiée devient fausse."]
    pub_b = mean(res, "base", "otd_rate")
    pub_f = mean(res, "fausse", "otd_published_j1")
    real_f = mean(res, "fausse", "otd_rate")
    o.append(f"Ponctualité publiée : {V(pub_b, 'otd_rate')} avec des chiffres justes, {V(pub_f, 'otd_rate')} avec la "
             f"définition fausse ; ponctualité réelle dans ce second futur : {V(real_f, 'otd_rate')}.")
    dr = delta(res, "base", "fausse", "otd_rate")
    dl = delta(res, "base", "fausse", "pick_lever_peak")
    ds = delta(res, "base", "fausse", "staff_cost")
    de = delta(res, "base", "fausse", "economic_result")
    dc = delta(res, "base", "fausse", "churned")
    o.append(f"Effet de la donnée fausse : renfort maximal de préparation {D(dl, 'pick_lever_peak')}, coût du personnel "
             f"{D(ds, 'staff_cost')}, ponctualité réelle {D(dr, 'otd_rate')}, clients perdus {D(dc, 'churned')}, "
             f"résultat économique {D(de, 'economic_result')}.")
    if sgn(dl) < 0 and better(dr, "otd_rate") < 0:
        o.append("Phénomène observé : le chiffre flatteur a fait renoncer la direction à des renforts ; l'entreprise "
                 "réelle va plus mal pendant que son tableau de bord va mieux.")
    elif sgn(dl) < 0:
        o.append("La décision a changé : avec le chiffre flatteur, la direction a moins renforcé la préparation "
                 f"(économie de personnel {D(ds, 'staff_cost')}). L'effet sur la ponctualité réelle n'est pas distinguable "
                 "du bruit sur cette fenêtre : l'erreur a modifié le pilotage, ses conséquences restent à mesurer sur "
                 "un horizon plus long ou avec plus de réplications.")
    elif sgn(dl) == 0:
        o.append(f"La direction n'a pas pris de décision différente ({NOISE}) : la donnée fausse n'a franchi aucun seuil "
                 "de décision. Une erreur de données n'a de conséquence que si elle change une décision.")
    return o


E10 = Experiment(
    id="donnee-fausse", number=10, title="Décider sur une donnée fausse",
    theme="Une erreur de données revient dans l'entreprise par une décision",
    situation=("La demande augmente. La direction générale surveille la ponctualité publiée par la plateforme data et "
               "renforce la préparation quand elle passe sous 90 %. Dans un des futurs, une modification du calcul "
               "de la plateforme compte désormais comme « à l'heure » les livraisons d'un jour en retard."),
    model=("`decision_source = observed` : les responsables décident sur le KPI que la plateforme aurait publié, "
           "déformé selon les formules de A3 (`definition_incoherente` : (à l'heure + 1 jour de retard) ÷ livrées). "
           "Chaque déformation émet `data.distorted`, cause de la décision qui suit. Plan de charge automatique désactivé."),
    limits=["Trois incidents de données seulement sont modélisés côté moteur (définition incohérente, mauvaise unité, arrivée tardive).",
            "La direction ne recoupe pas le chiffre avec une autre source (réclamations, remontées terrain).",
            "La formule de déformation est celle de la plateforme ; le test croisé moteur/plateforme proposé par A3 reste à écrire."],
    prediction={"question": "La ponctualité publiée devient meilleure que la réalité à partir du jour {incident_day:g}. "
                            "La ponctualité réelle, elle :",
                "kpi": "otd_rate", "compare": ["base", "fausse"], "measure": "abs",
                "choices": [{"id": "mieux", "label": "S'améliore aussi", "borne_min": 0.01, "borne_max": None},
                            {"id": "pareil", "label": "Ne change pas (±1 point)", "borne_min": -0.01, "borne_max": 0.01},
                            {"id": "pire", "label": "Se dégrade", "borne_min": None, "borne_max": -0.01}]},
    params=[Param("demand_uplift", "Hausse de la demande au jour 14", 0, 50, 1, 12, "%",
                  "Réglage documenté : à +5 %, la ponctualité reste au-dessus de 90 % et aucune décision ne change ; à +25 %, "
                  "elle tombe sous 50 % et la direction renforce dans les deux futurs (mesuré, graines 42-46)."),
            Param("incident_day", "Début de l'incident de données", 15, 40, 1, 21, "j"),
            Param("days", "Durée simulée", 45, 120, 15, 75, "j")],
    kpis=["otd_rate", "otd_published_j1", "pick_lever_peak", "staff_cost", "backlog_lines", "churned", "economic_result"],
    mechanisms=("Un indicateur n'agit sur l'entreprise qu'à travers les décisions qu'il déclenche ou qu'il évite. Une erreur "
                "qui embellit le chiffre est la plus dangereuse : elle ne déclenche aucune alerte, personne ne la conteste, "
                "et la décision qu'elle fait éviter (ici, un renfort) se paie plus tard en retards réels, en réclamations "
                "et en clients perdus."),
    reflection=["Quel second indicateur, indépendant de la plateforme, aurait trahi l'erreur ?",
                "Pourquoi une erreur de données défavorable est-elle détectée plus vite qu'une erreur favorable ?",
                "Qui, dans l'organisation, est responsable de la définition d'un indicateur ?"],
    transfer=[{"secteur": "Santé", "texte": "Un changement de codage des actes fait baisser un taux d'infection publié ; les moyens de prévention sont réduits."},
              {"secteur": "Finance", "texte": "Une erreur de conversion de devise embellit une marge ; le plan d'économies est suspendu."}],
    build=_b10, observe=_o10)


EXPERIMENTS: dict[str, Experiment] = {e.id: e for e in (E0, E1, E2, E3, E4, E5, E6, E7, E8, E9, E10)}


def get(exp_id: str) -> Experiment:
    if exp_id not in EXPERIMENTS:
        raise KeyError(exp_id)
    return EXPERIMENTS[exp_id]


def list_experiments() -> list[dict]:
    return [e.describe(full=False) for e in sorted(EXPERIMENTS.values(), key=lambda x: x.number)]
