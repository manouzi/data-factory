"""Paramètres d'un scénario de simulation.

Un scénario = entreprise (company.yaml) + profil + graine + surcharges.
Toute la simulation est une fonction déterministe de (version du moteur,
entreprise, paramètres, graine). C'est ce qui rend les expériences comparables.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

ENGINE_VERSION = "1.3.0"   # historique : src/datafactory/sim/JOURNAL_MOTEUR.md

# Profils d'utilisation : un facteur d'échelle unique appliqué aux clients et
# aux capacités, pour que les ratios (taux d'utilisation, tensions) restent
# comparables d'un profil à l'autre.
PROFILES: dict[str, dict[str, Any]] = {
    "decouverte": {"scale": 0.15, "products_per_category": 12, "label": "Découverte"},
    "standard":   {"scale": 1.0,  "products_per_category": 20, "label": "Standard"},
    "avance":     {"scale": 4.0,  "products_per_category": 45, "label": "Avancé"},
}

# Clientèle de référence pour scale = 1.
BASE_CUSTOMERS = 100000

DEFAULTS: dict[str, Any] = {
    "company": "ostral",
    "profile": "standard",
    "seed": 42,
    "days": 30,
    "start_date": None,                # None = date de company.yaml
    # --- demande -------------------------------------------------------
    "demand_multiplier": 1.0,          # multiplicateur global de la fréquence d'achat
    "acquisition_per_day": None,       # None = calculé pour compenser l'attrition de base
    "base_churn_monthly": 0.02,
    # --- opérations ----------------------------------------------------
    "pick_capacity": {},               # {"W-BRV": 1.2} multiplicateur de capacité de préparation
    "receive_capacity": {},            # idem pour la réception
    "carrier_capacity": {},            # idem pour la capacité transporteur
    "cs_agents": None,                 # None = valeur de company.yaml (mise à l'échelle)
    "promise_days_delta": 0,           # modification de la règle de promesse (jours)
    "pick_error_base": 0.006,
    "damage_rate": 0.012,
    "backorder_cancel_per_day": 0.06,  # probabilité quotidienne d'annulation d'une commande en attente de stock (après la date promise)
    # --- approvisionnement ---------------------------------------------
    "safety_z": 1.0,                   # 1.3.0 : 1,65 → 1,0 (variabilité de la demande seule ; le risque délai est dans safety_days)
    "support_staff_ratio": 0.8,        # ETP d'emballage, de chargement et d'encadrement par préparateur
    "safety_days_factor": 1.0,
    "safety_lead_term": False,         # 1.3.0 (A1-R1) : le risque de délai est couvert par safety_days, pas deux fois         # multiplie la couverture de sécurité (safety_days) de chaque fournisseur                  # facteur de sécurité (≈ 95 % de service théorique en loi normale)
    "forecast_alpha": 0.25,            # lissage exponentiel de la demande
    "review_period_days": None,        # période de revue des stocks (None = celle de chaque fournisseur, company.yaml)
    "adjust_days": 1.0,                # délai d'ajustement du stock (1 = politique « order-up-to »)
    "info_delay_days": 0,              # retard de l'information de demande utilisée par l'approvisionnement
    "supply_line_weight": 1.0,         # poids des commandes en cours dans la position de stock (1 = rationnel)
    "supplier_lead_multiplier": {},    # {"SUP-KES": 1.5}
    "initial_stock_days": None,        # None = position cible ; sinon jours de demande moyenne
    "holding_rate": None,              # coût de possession annuel (None = 20 %)
    "stockout_loss_prob": 0.6,         # vente perdue si article indisponible partout (canaux en ligne ; B2B attend)
    "capacity_plan": {"enabled": True, "target_util": 0.85, "min": 0.85, "max": 1.6, "permanent_max": 1.1},
                                       # plan de charge hebdomadaire de la préparation (fonction normale, ≠ managers)
    "acquisition_cost": None,          # ƒ par client acquis (None = company.yaml marketing.acquisition_cost)
    "warmup_days": 7,                  # jours de chauffe signalés dans daily (colonne warmup), à exclure des KPI
    # --- RH ---------------------------------------------------------------
    "absenteeism_mean": 0.05,
    "picker_cost_h": None,             # coût horaire d'un préparateur/réceptionnaire (None = 28 ƒ ; intérim au prorata)
    "temp_staff": {"enabled": False, "threshold_days": 1.0, "delay_days": 3, "extra": 0.5, "duration_days": 10},
    # --- pilotage (comportements des responsables) -----------------------
    "managers": {},                    # {"LOG": "cost"|"service", "APR": "stock"|"service", "COM": "revenue",
                                       #  "SAV": "speed", "DG": "global"} + cibles facultatives LOG_target (ƒ/colis),
                                       #  APR_target (jours de stock), COM_target (CA hebdo), SAV_target (heures)
    "decision_period_days": 7,
    "decision_delay_days": 0,          # retard entre la mesure et l'action
    "decision_mode": "decentralized",  # "centralized" : la direction arbitre et coordonne les décisions locales
    "central_delay_days": 3,           # délai supplémentaire de consolidation en mode centralisé
    # --- marketing ---------------------------------------------------------
    "campaigns": [],                   # [{"id","name","start_day","days","uplift","discount","segments","categories",
                                       #   "acquisition_boost","cost","pull_forward"}] ; pull_forward ∈ [0,1] : part des
                                       #   ventes additionnelles seulement anticipées (creux après la campagne)
    # --- incidents (strictement simulés) ---------------------------------
    "incidents": [],                   # [{"id","kind","target","start_day","start_hour","hours","magnitude"}]
    # --- scénario ------------------------------------------------------------
    "interventions": [],
    "decision_source": "engine",       # "observed" : les responsables décident sur les KPI déformés par data_incidents
    "data_incidents": [],              # [{"kind": definition_incoherente|mauvaise_unite|arrivee_tardive, "start_day", "days"?}]               # [{"day": 20, "set": {"pick_capacity": {"W-BRV": 1.3}}, "label": "…"}]
                                       #   changements de paramètres à date fixe (dictionnaires remplacés en bloc)
    # --- observation -------------------------------------------------------
    "record_events": True,
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("managers",):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def make_params(overrides: dict | None = None) -> dict:
    p = deep_merge(DEFAULTS, overrides or {})
    unknown = set((overrides or {}).keys()) - set(DEFAULTS.keys())
    if unknown:
        raise ValueError(f"Paramètres inconnus : {sorted(unknown)}")
    if p["profile"] not in PROFILES:
        raise ValueError(f"Profil inconnu : {p['profile']}")
    return p


def params_fingerprint(params: dict) -> str:
    """Empreinte stable des paramètres (hors durée) : identifie un scénario."""
    p = {k: v for k, v in params.items() if k != "days"}
    blob = json.dumps({"engine": ENGINE_VERSION, "params": p}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]
