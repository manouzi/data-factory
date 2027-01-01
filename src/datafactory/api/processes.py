"""Chargement de `companies/<id>/processes.yaml` (schéma CONTRATS §9), avec repli minimal intégré.

Le fichier de référence est rédigé par l'architecte d'entreprise (A1). En son absence, l'interface
reste utilisable grâce au repli ci-dessous : il est volontairement sobre et le dit (`source: "repli"`).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

from ..sim.model import COMPANIES

FALLBACK_PROCESSES = [
    {"id": "P-O2C", "name": "De la commande à l'encaissement", "dept": "COM",
     "apps": ["OMS", "WMS", "TMS", "ERP"], "steps": ["order.created", "order.validated", "order.allocated",
                                                      "order.picked", "order.shipped", "order.delivered"],
     "inputs": ["commande client"], "outputs": ["colis livré", "chiffre d'affaires"],
     "kpis": ["otd_rate", "fill_rate", "revenue"], "risks": ["rupture", "saturation de la préparation"]},
    {"id": "P-P2P", "name": "De l'achat au stock", "dept": "APR", "apps": ["ERP", "WMS"],
     "steps": ["replenishment.decided", "po.sent", "po.arrived", "stock.received"],
     "inputs": ["prévision de demande", "position de stock"], "outputs": ["stock disponible"],
     "kpis": ["stock_days", "fill_rate"], "risks": ["retard fournisseur", "prévision biaisée"]},
    {"id": "P-SAV", "name": "De la réclamation à la résolution", "dept": "SAV", "apps": ["HDK", "ERP", "CRM"],
     "steps": ["ticket.opened", "ticket.answered", "ticket.resolved", "return.requested", "return.received",
               "refund.issued"],
     "inputs": ["réclamation client"], "outputs": ["geste commercial", "remboursement"],
     "kpis": ["response_hours", "satisfaction"], "risks": ["file de tickets saturée"]},
    {"id": "P-PIL", "name": "Pilotage et décisions", "dept": "DG", "apps": ["BI", "DWH"],
     "steps": ["manager.decision", "hr.temp_requested", "hr.temp_arrived"],
     "inputs": ["indicateurs quotidiens"], "outputs": ["décisions de capacité, de stock, de prix"],
     "kpis": ["op_margin", "otd_rate"], "risks": ["indicateur devenu cible", "retard de décision"]},
]


def _e(step, process, dept, app, business, it, data=None):
    return {"step": step, "process": process, "dept": dept, "app": app, "business": business, "it": it,
            "data_produced": data or []}


FALLBACK_EVENT_TYPES = {
    "order.created": _e("Prise de commande", "P-O2C", "COM", "OMS",
                        "Le client valide son panier sur un canal (site, application, place de marché, comptoir).",
                        "L'OMS crée la commande et ses lignes dans une transaction.",
                        ["oms.orders (INSERT)", "oms.order_lines (INSERT)"]),
    "order.validated": _e("Validation", "P-O2C", "COM", "OMS",
                          "Le paiement et les contrôles sont acceptés : la commande devient un engagement.",
                          "Changement de statut dans l'OMS.", ["oms.orders (UPDATE statut)"]),
    "order.rejected": _e("Refus", "P-O2C", "COM", "OMS", "Le paiement est refusé : la vente n'a pas lieu.",
                         "Changement de statut dans l'OMS.", ["oms.orders (UPDATE statut)"]),
    "order.allocated": _e("Réservation du stock", "P-O2C", "LOG", "WMS",
                          "Un entrepôt qui possède tout le stock nécessaire est choisi ; le stock est réservé.",
                          "Message OMS → WMS ; le WMS réserve les quantités.", ["wms.reservations (INSERT)"]),
    "order.backordered": _e("Attente de stock", "P-O2C", "LOG", "WMS",
                            "Aucun entrepôt ne peut servir la commande : elle attend un réapprovisionnement.",
                            "Le WMS place la commande en reliquat.", ["wms.backorders (INSERT)"]),
    "order.picked": _e("Préparation", "P-O2C", "LOG", "WMS",
                       "Un préparateur prélève les articles et ferme le colis.",
                       "Le WMS confirme le prélèvement ligne à ligne.", ["wms.picks (INSERT)"]),
    "order.shipped": _e("Expédition", "P-O2C", "LOG", "TMS",
                        "Le transporteur enlève le colis à l'heure de coupure ; la vente est comptabilisée.",
                        "Le TMS crée l'expédition ; le stock physique est décrémenté.",
                        ["tms.shipments (INSERT)", "wms.stock_movements (INSERT)"]),
    "delivery.failed": _e("Échec de livraison", "P-O2C", "LOG", "TMS",
                          "Le destinataire est absent : nouvelle tentative le jour ouvré suivant.",
                          "Le fichier transporteur signale l'échec.", ["tms.tracking (INSERT)"]),
    "order.delivered": _e("Livraison", "P-O2C", "LOG", "TMS",
                          "Le client reçoit son colis, à l'heure ou en retard.",
                          "Le fichier transporteur signale la livraison.", ["tms.tracking (INSERT)"]),
    "order.cancelled": _e("Annulation", "P-O2C", "COM", "OMS",
                          "Le client renonce après une attente trop longue.", "Changement de statut dans l'OMS.",
                          ["oms.orders (UPDATE statut)"]),
    "ticket.opened": _e("Réclamation", "P-SAV", "SAV", "HDK", "Le client contacte le service client.",
                        "Le helpdesk crée un ticket.", ["hdk.tickets (INSERT)"]),
    "ticket.answered": _e("Réponse", "P-SAV", "SAV", "HDK", "Un conseiller traite la réclamation.",
                          "Le ticket reçoit une réponse.", ["hdk.tickets (UPDATE)"]),
    "ticket.resolved": _e("Résolution", "P-SAV", "SAV", "HDK", "La réclamation est close.",
                          "Le ticket est fermé.", ["hdk.tickets (UPDATE)"]),
    "return.requested": _e("Demande de retour", "P-SAV", "SAV", "HDK", "Le client renvoie l'article erroné.",
                           "Le helpdesk déclenche un retour.", ["hdk.returns (INSERT)"]),
    "return.received": _e("Retour reçu", "P-SAV", "LOG", "WMS", "L'entrepôt réceptionne l'article renvoyé.",
                          "Le WMS enregistre l'entrée en stock.", ["wms.stock_movements (INSERT)"]),
    "refund.issued": _e("Remboursement", "P-SAV", "SAV", "ERP", "Le client est remboursé ou reçoit un geste.",
                        "L'ERP passe l'écriture d'avoir.", ["erp.credit_notes (INSERT)"]),
    "replenishment.decided": _e("Décision de réapprovisionnement", "P-P2P", "APR", "ERP",
                                "La règle de stock de base calcule une quantité à commander.",
                                "Calcul ERP : cible = prévision × (délai + revue) + z·σ·√(délai + revue).",
                                ["erp.replenishment_proposals (INSERT)"]),
    "po.sent": _e("Bon de commande", "P-P2P", "APR", "ERP", "Le bon de commande part chez le fournisseur.",
                  "L'ERP émet le bon de commande.", ["erp.purchase_orders (INSERT)"]),
    "po.delayed": _e("Retard fournisseur", "P-P2P", "APR", "ERP", "Le fournisseur annonce un délai allongé.",
                     "Mise à jour de la date prévue.", ["erp.purchase_orders (UPDATE)"]),
    "po.arrived": _e("Arrivage", "P-P2P", "LOG", "WMS", "Le camion ou le conteneur arrive à l'entrepôt.",
                     "Le WMS enregistre l'arrivée et crée le travail de réception.", ["wms.receipts (INSERT)"]),
    "stock.received": _e("Réception", "P-P2P", "LOG", "WMS", "Les articles sont contrôlés et rangés : le stock devient disponible.",
                         "Mouvement de stock d'entrée.", ["wms.stock_movements (INSERT)"]),
    "manager.decision": _e("Décision de pilotage", "P-PIL", "DG", "BI", "Un responsable ajuste un levier au vu des indicateurs.",
                           "Lecture des tableaux de bord puis modification d'un paramètre.", []),
    "hr.temp_requested": _e("Demande d'intérim", "P-PIL", "RH", "ERP", "La logistique demande des renforts.",
                            "Demande enregistrée dans l'ERP.", []),
    "hr.temp_arrived": _e("Arrivée des intérimaires", "P-PIL", "RH", "ERP", "Les renforts arrivent après un délai.",
                          "Capacité de préparation augmentée.", []),
    "campaign.started": _e("Campagne", "P-O2C", "MKT", "CRM", "Une campagne marketing stimule la demande.",
                           "Le CRM active la campagne.", ["crm.campaigns (UPDATE)"]),
    "incident.started": _e("Incident", "P-PIL", "DSI", "OMS", "Un incident simulé modifie le fonctionnement.",
                           "Événement d'exploitation.", []),
}


def processes_path(company: str = "ostral") -> Path:
    override = os.environ.get("DATAFACTORY_PROCESSES")
    return Path(override) if override else COMPANIES / company / "processes.yaml"


@lru_cache(maxsize=4)
def _load(path_str: str, mtime: float) -> dict:
    data = yaml.safe_load(Path(path_str).read_text(encoding="utf-8")) or {}
    return data


def load_processes(company: str = "ostral") -> dict:
    """Retourne {source, path, processes, event_types} ; `source` vaut "fichier" ou "repli"."""
    path = processes_path(company)
    if path.exists():
        try:
            data = _load(str(path), path.stat().st_mtime)
            et = dict(FALLBACK_EVENT_TYPES)
            et.update(data.get("event_types") or {})
            return {"source": "fichier", "path": str(path), "processes": data.get("processes") or FALLBACK_PROCESSES,
                    "event_types": et, "steps": data.get("steps") or {}, "interactions": data.get("interactions") or [],
                    "source_systems": data.get("source_systems") or {}, "journeys": data.get("journeys") or {}}
        except Exception as exc:  # fichier en cours d'écriture ou invalide : on le signale
            return {"source": "repli", "path": str(path), "error": f"processes.yaml illisible : {exc}",
                    "processes": FALLBACK_PROCESSES, "event_types": FALLBACK_EVENT_TYPES,
                    "steps": {}, "interactions": [], "source_systems": {}}
    return {"source": "repli", "path": str(path), "processes": FALLBACK_PROCESSES,
            "event_types": FALLBACK_EVENT_TYPES, "steps": {}, "interactions": [], "source_systems": {}}
