// Vocabulaire commun de l'interface : libellés des événements, familles de flux, départements,
// applications, indicateurs. Une seule source pour que la carte, la chronologie et le centre de
// contrôle parlent la même langue.

export const DEPTS = {
  DG: { nom: "Direction générale", ico: "dg" }, COM: { nom: "Commerce", ico: "com" },
  MKT: { nom: "Marketing", ico: "mkt" }, APR: { nom: "Approvisionnement", ico: "apr" },
  LOG: { nom: "Logistique", ico: "log" }, SAV: { nom: "Service client", ico: "sav" },
  RH: { nom: "Ressources humaines", ico: "rh" }, DSI: { nom: "Informatique", ico: "dsi" },
  DATA: { nom: "Data", ico: "data" },
};

export const APPS = {
  OMS: { nom: "Commandes", ico: "oms" }, WMS: { nom: "Entrepôt", ico: "wms" }, ERP: { nom: "Gestion (ERP)", ico: "erp" },
  CRM: { nom: "Relation client", ico: "crm" }, TMS: { nom: "Transport", ico: "tms" }, HDK: { nom: "Service client", ico: "hdk" },
  DWH: { nom: "Entrepôt de données", ico: "dwh" }, BI: { nom: "Tableaux de bord", ico: "bi" },
};

/** Familles de flux (couches de la carte). */
export const FLUX = {
  physique: { nom: "Flux physiques", desc: "marchandises : arrivages, expéditions, retours", trait: "plein" },
  metier: { nom: "Flux métier", desc: "commandes, bons de commande, décisions", trait: "plein" },
  donnees: { nom: "Flux de données", desc: "messages entre applications (cause → effet)", trait: "pointille" },
  infra: { nom: "Infrastructure", desc: "état des applications et des services simulés", trait: "points" },
  incidents: { nom: "Incidents", desc: "incidents simulés et leur zone d'effet", trait: "plein" },
  indicateurs: { nom: "Indicateurs", desc: "files, saturation, ponctualité", trait: "plein" },
  causal: { nom: "Relations causales", desc: "dépendances entre départements (processes.yaml) et événements qui en provoquent d'autres ailleurs", trait: "pointille" },
};

export const EVT = {
  "order.created": ["Commande créée", "metier"], "order.validated": ["Commande validée", "metier"],
  "order.rejected": ["Commande refusée", "metier"], "order.allocated": ["Stock réservé", "metier"],
  "order.backordered": ["Attente de stock", "metier"], "order.picked": ["Commande préparée", "physique"],
  "order.shipped": ["Colis expédié", "physique"], "order.delivered": ["Colis livré", "physique"],
  "order.cancelled": ["Commande annulée", "metier"], "delivery.failed": ["Échec de livraison", "physique"],
  "shipment.missed_pickup": ["Enlèvement manqué", "physique"], "ticket.opened": ["Réclamation ouverte", "metier"],
  "ticket.answered": ["Réclamation traitée", "metier"], "ticket.resolved": ["Réclamation close", "metier"],
  "return.requested": ["Retour demandé", "metier"], "return.received": ["Retour reçu", "physique"],
  "refund.issued": ["Remboursement", "metier"], "replenishment.decided": ["Décision de réappro.", "metier"],
  "po.sent": ["Bon de commande envoyé", "metier"], "po.delayed": ["Fournisseur en retard", "metier"],
  "po.arrived": ["Arrivage fournisseur", "physique"], "stock.received": ["Stock réceptionné", "physique"],
  "customer.acquired": ["Nouveau client", "metier"], "customer.churned": ["Client perdu", "metier"],
  "campaign.started": ["Campagne lancée", "metier"], "campaign.ended": ["Campagne terminée", "metier"],
  "incident.started": ["Incident", "incidents"], "incident.ended": ["Fin d'incident", "incidents"],
  "demand.lost": ["Vente perdue", "metier"], "manager.decision": ["Décision de pilotage", "metier"],
  "hr.temp_requested": ["Intérim demandé", "metier"], "hr.temp_arrived": ["Intérimaires arrivés", "metier"],
  "hr.temp_ended": ["Fin d'intérim", "metier"], "simulation.started": ["Simulation démarrée", "infra"],
  "simulation.branched": ["Branche créée", "infra"],
};
export const evtLabel = (t) => (EVT[t] ? EVT[t][0] : t);
export const evtFamille = (t) => (EVT[t] ? EVT[t][1] : "metier");

/** Événements signalés dans le fil (les autres sont trop nombreux pour être lus un par un). */
export const NOTABLE = new Set(["incident.started", "incident.ended", "campaign.started", "campaign.ended",
  "manager.decision", "po.delayed", "shipment.missed_pickup", "order.backordered", "order.cancelled",
  "hr.temp_requested", "hr.temp_arrived", "demand.lost", "simulation.branched", "simulation.started", "delivery.failed"]);

export const INCIDENTS = {
  app_down: "Application indisponible", app_slow: "Application ralentie", supplier_delay: "Retard fournisseur",
  demand_spike: "Pic de demande", warehouse_capacity: "Capacité d'entrepôt réduite",
  carrier_capacity: "Capacité transporteur réduite", rule_change: "Règle de promesse modifiée",
  forecast_bias: "Prévision biaisée",
};

/**
 * Indicateurs calculables à partir des lignes quotidiennes du moteur (sim.daily).
 * `calc` documente la formule exacte ; `sens` : +1 si « plus haut = mieux », −1 sinon.
 */
export const KPI = {
  orders: { nom: "Commandes", unite: "", dept: "COM", sens: 1, calc: "nombre de commandes créées dans la journée", f: (r) => r.orders },
  revenue: { nom: "Chiffre d'affaires", unite: "ƒ", dept: "COM", sens: 1, calc: "Σ prix × quantité des commandes expédiées ce jour", f: (r) => r.revenue },
  otd_rate: { nom: "Ponctualité", unite: "ratio", dept: "LOG", sens: 1, calc: "livrées à la date promise ÷ livrées ce jour", f: (r) => r.otd_rate },
  fill_rate: { nom: "Taux de service", unite: "ratio", dept: "APR", sens: 1, calc: "commandes réservées dès la 1re tentative ÷ 1res tentatives de réservation (≤ 100 %)", f: (r) => r.fill_rate },
  stock_days: { nom: "Jours de stock", unite: "j", dept: "APR", sens: -1, calc: "valeur du stock ÷ coût des ventes moyen sur 7 jours", f: (r) => r.stock_days },
  backorders: { nom: "Commandes en attente de stock", unite: "", dept: "APR", sens: -1, calc: "commandes en reliquat en fin de journée", f: (r) => r.backorders },
  backlog_orders: { nom: "Commandes en file d'entrepôt", unite: "", dept: "LOG", sens: -1, calc: "à préparer + prêtes non enlevées, fin de journée", f: (r) => r.backlog_orders },
  cost_per_parcel: { nom: "Coût logistique par colis", unite: "ƒ", dept: "LOG", sens: -1, calc: "(transport + préparation + intérim) ÷ colis expédiés", f: (r) => (r.shipped ? r.logistics_cost / r.shipped : null) },
  tickets_open: { nom: "Réclamations en attente", unite: "", dept: "SAV", sens: -1, calc: "tickets ouverts non traités en fin de journée", f: (r) => r.tickets_open },
  response_hours: { nom: "Délai de réponse SAV", unite: "h", dept: "SAV", sens: -1, calc: "moyenne des délais de réponse des tickets traités ce jour", f: (r) => r.response_hours },
  satisfaction: { nom: "Satisfaction (modèle)", unite: "0–1", dept: "SAV", sens: 1, calc: "moyenne de la satisfaction d'un échantillon de clients actifs", f: (r) => r.satisfaction },
  active_customers: { nom: "Clients actifs", unite: "", dept: "MKT", sens: 1, calc: "clients non perdus en fin de journée", f: (r) => r.active_customers },
  op_profit: { nom: "Résultat opérationnel", unite: "ƒ", dept: "DG", sens: 1, calc: "marge brute − logistique − SAV − marketing − remboursements − commissions − portage du stock − frais fixes", f: (r) => r.op_profit },
  op_margin: { nom: "Marge opérationnelle", unite: "ratio", dept: "DG", sens: 1, calc: "résultat opérationnel ÷ chiffre d'affaires du jour", f: (r) => (r.revenue ? r.op_profit / r.revenue : null) },
};

export const NIVEAUX = [
  { no: 1, nom: "Entreprise", q: "Où vont les marchandises et les commandes ? Où sont les files ?" },
  { no: 2, nom: "Départements", q: "Qui agit, et qui subit les décisions des autres ?" },
  { no: 3, nom: "Processus", q: "Par quelles étapes passe le travail, et où se bloque-t-il ?" },
  { no: 4, nom: "Applications", q: "Quels systèmes se parlent, et lequel est indispensable ?" },
  { no: 5, nom: "Données et événements", q: "Que produit réellement le journal, seconde après seconde ?" },
];
