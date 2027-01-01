# Systèmes sources d'Ostral — format `datafactory.sources/1`

Fabriqués par `datafactory.platform.sources.generate_sources(run_dir)` dans `runs/<id>/sources/`,
à partir de `truth/`. Idempotent : régénéré seulement si l'empreinte des événements du run change.
Manifeste : `sources/_manifest.json` (systèmes, volumes, durées, octets, défauts).

**Version** : le manifeste porte `generator` (empreinte du code générateur) ; des sources fabriquées par une autre version sont refaites. Alignées sur le moteur 1.2.0.

**Règle d'or** : aucune source ne révèle un fait postérieur à la fin du run (le moteur contient par
exemple des tickets qu'il a déjà décidé d'ouvrir le lendemain : ils sont exclus).

**Heure** : le simulateur parle en heure d'Ilvane, UTC+1 **fixe** (pas d'heure d'été — choix de
modélisation ; l'heure d'été ambiguë citée par `processes.yaml` est un incident possible futur).

## Noms des jeux de données et correspondance avec `companies/ostral/processes.yaml`

| Jeu de données (plateforme) | Table brute DuckDB | `processes.yaml` (A1) | Remarque |
|---|---|---|---|
| `oms.cdc_orders` | `raw.oms__cdc_orders` | `oms.orders` + `oms.order_status_history` | le journal CDC fournit l'en-tête (INSERT) **et** l'historique des statuts (UPDATE) : c'est la forme sous laquelle la plateforme reçoit les deux tables |
| `oms.cdc_order_lines` | `raw.oms__cdc_order_lines` | `oms.order_lines` | |
| — | — | `oms.payments`, `oms.allocations`, `oms.demand_log` | non produits (livraison 1) ; le refus de paiement est un statut du CDC |
| `wms.sites` | `raw.wms__sites` | — | référentiel des sites WMS |
| `wms.stock_movements` | `raw.wms__stock_movements` | `wms.stock_movements` | |
| `wms.pick_tasks` | `raw.wms__pick_tasks` | `wms.pick_tasks` | |
| — | — | `wms.stock_levels`, `wms.backorders`, `wms.receipts`, `wms.returns` | la photo du stock est **recalculée** par la plateforme (`core.fact_stock_daily`) ; réceptions et retours sont des mouvements (RCPT, RTRN) |
| `erp.items` | `raw.erp__items` | `erp.items` | instantané quotidien complet (SCD2 construite par la plateforme) |
| `erp.suppliers` | `raw.erp__suppliers` | `erp.suppliers` | |
| `erp.channels` | `raw.erp__channels` | — | canaux et taux de commission |
| `erp.purchase_orders` / `erp.po_lines` | `raw.erp__purchase_orders` / `raw.erp__po_lines` | idem | |
| `erp.credit_notes` | `raw.erp__credit_notes` | `erp.credit_notes` | avoirs |
| `erp.gl_entries` | `raw.erp__gl_entries` | — | écritures analytiques de charges : paie, intérim, SAV, marketing (dont coût d'acquisition des clients), structure, frais de passation des commandes fournisseurs (624100), capacité transporteur réservée hors contrat (624200) |
| — | — | `erp.replenishment_proposals`, `erp.hr_temp_contracts` | non produits (livraison 1) |
| `crm.customers` | `raw.crm__customers` | `crm.customers` (+ `crm.customer_status_history` reconstruit par la SCD2) | |
| `crm.satisfaction` | `raw.crm__satisfaction` | champ « score de satisfaction » de `crm.customers` | publié par un point d'accès séparé, une fois |
| — | — | `crm.campaigns` | non produit (livraison 1) |
| `tms.tracking_events` | `raw.tms__tracking_events` | `tms.shipments` + `tms.pickups` + `tms.tracking_events` | un seul fichier de scans par jour : PICKUP (enlèvement, `nb_colis` = ceil(poids / 30 kg), montant facturé 6,4 ƒ × colis + 0,35 ƒ/kg), FAILED, DELIVERED |
| `hdk.tickets` | `raw.hdk__tickets` | `hdk.tickets` | |
| `fin.targets` | `raw.fin__targets` | — | classeur Excel des objectifs |
| `app.events` | `raw.app__events` | — | événements applicatifs (bus d'événements) |

## Les huit systèmes

| Système | Support | Publication | Extraction par la plateforme | Défauts de base (gérés par le staging) |
|---|---|---|---|---|
| OMS | `oms/oms.sqlite` : `orders`, `order_lines` (état final), `cdc_orders`, `cdc_order_lines` (journal) | en continu | **CDC** : `lsn > filigrane AND commit_ts <= heure du lot` | montants en **centimes** ; horodatages texte, heure locale |
| WMS | `wms/wms.sqlite` : `sites`, `stock_movements`, `pick_tasks` | en continu | mouvements : filigrane sur `movement_id` ; tâches : `updated_at` interrogé « à l'heure du lot » | sites codés **BRV01/PSG01/CLM01** (≠ W-BRV…) ; codes INIT/RCPT/SHIP/RTRN |
| ERP | `erp/articles/articles_AAAAMMJJ.csv` (instantané), `erp/achats/ca_*.csv`, `ca_lignes_*.csv`, `erp/avoirs/avoirs_*.csv`, `erp/ecritures/ecritures_*.csv`, `erp/referentiels/*.csv` | chaque soir 23:30 | nouveaux fichiers ; référentiels rechargés si leur empreinte change | **`;` et virgule décimale**, dates **jj/mm/aaaa**, BOM UTF-8 ; commandes d'achat : seulement celles modifiées dans la journée |
| CRM | API simulée `CrmApiSimulator.get("/v2/customers", {updated_since, cursor, limit})`, `/v2/satisfaction` | temps réel | `updated_since` = plus grand `updated_at` reçu ; pagination par curseur (500) | **UTC** (`Z`) ; états intermédiaires entre deux appels perdus ; réponses stockées telles quelles (JSON gz) |
| TMS | `tms/RAVEL_AAAAMMJJ.csv` | 05:30 le lendemain | nouveaux fichiers | référence **`CMD0000123` sans tiret** ; ~1,5 % des scans DELIVERED dans le fichier du **lendemain** |
| HDK | `hdk/export_tickets_AAAAMMJJ.csv` | 23:45 | nouveaux fichiers | en-têtes français (`N° ticket`, `Créé le`…), dates jj/mm/aaaa HH:MM ; exports **qui se recouvrent** (un ticket par jour où il change) |
| FIN | `fin/objectifs_commerciaux.xlsx` | saisi à la main | rechargement complet si l'empreinte change | titre + ligne vide avant l'en-tête, **kƒ**, mois en toutes lettres, ligne « Total », commentaire de cellule |
| APP | `app/events/AAAA-MM-JJ/HH.jsonl.gz` | HH+1:05 | nouveaux fichiers | livraison **au moins une fois** (~0,3 % doublons), ~0,5 % publiés 1 à 6 h **en retard**, `+01:00` |

Les hypothèses fabriquées sont signalées comme telles : budget du classeur (moyenne des 14 premiers
jours × 1,04), dates de création des articles et des clients initiaux (tirées d'une graine), paliers de
valeur du CRM (compteur remis à zéro au démarrage du run), classification ABC revue chaque lundi sur
28 jours glissants, deux corrections de libellé, écritures analytiques reprises des coûts du moteur
(la paie n'est observable dans aucune transaction).

## Ingestion (`datafactory.platform.ingest`)

Lots nocturnes rejoués à **06:30** le lendemain de chaque jour ; le lot 0 est le chargement initial.
Couche brute : `warehouse/raw/<système>/<jeu>/batch=NNNN.parquet` (ou `.json.gz` pour l'API), avec
`_batch_id`, `_ingested_at`, `_source_file`, `_source_row`. État : `warehouse/_state/<système>.json`
(filigranes, fichiers vus, schémas enregistrés). Journal : `warehouse/_state/ingest_log.jsonl`.

- **Doublons** : clé naturelle déjà vue (événements : `event_id` ; TMS : suivi + événement + heure…).
  Comptés à l'ingestion, conservés en brut, retirés au staging.
- **Arrivées tardives** : enregistrement publié dans une partition postérieure à la sienne.
- **Schéma** : colonne ajoutée → acceptée et consignée ; colonne disparue/renommée → lot en
  **quarantaine** (`raw/_quarantine`), source bloquée, filigrane figé.
- **Reprise** : l'état n'est validé qu'après l'écriture atomique du fichier du lot ; un lot interrompu
  est rejoué à l'identique (idempotence).
- **Indisponibilité** : une erreur HTTP de l'API arrête la source pour le lot, sans avancer le filigrane.
- **Retards de publication injectés** : `sources/_delays.json` (`{"tms/RAVEL_….csv": 72}`).
