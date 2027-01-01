# Ostral — fiche d'identité

> Entreprise **entièrement fictive**. Aucun lieu, fournisseur, client ou chiffre réel.
> Les résultats de simulation illustrent des mécanismes ; ils ne sont pas une vérité économique.

**Ostral, comptoir omnicanal des Marches d'Ilvane** — *« Des objets qui durent, livrés sans détour. »*
Fondée en 2011 à Port-Sauge. Vend des équipements durables (cuisine, maison et textile, jardin,
plein air, petit électroménager, cadeaux et papeterie) sur quatre canaux : site web, application,
place de marché Halvo (commission 12 %), comptoir professionnel. Monnaie : le florin d'Ilvane (ƒ).

| En bref | |
|---|---|
| Territoire | 5 zones : Port-Sauge, Brévine, Calmeterre (métropole, 32 % des clients), Les Lisières, Haute-Comté (rural) |
| Entrepôts | Brévine (central, tout l'assortiment), Port-Sauge (portuaire, importations), Calmeterre (dépôt urbain, meilleures ventes, 7 j/7) |
| Fournisseurs | 6, un par catégorie ; délais contractuels de 3 j (local) à 14 j (import maritime) |
| Transport | un messager, Messageries Ravel, un enlèvement par jour et par entrepôt (16 h, 17 h, 18 h) |
| Clients | 100 000 au départ (profil standard), 5 segments dont les professionnels de l'hébergement (4 %) |
| Promesse | 3 jours ouvrés (4 pour le comptoir pro), identique pour toutes les zones |
| Objectifs | +15 %/an ; 92 % de livraisons à l'heure ; 8 % de marge opérationnelle ; ≤ 15 jours de stock |
| Départements | DG, Commerce, Marketing, Approvisionnement, Logistique, Service client, RH, DSI, Data |
| Applications | OMS, WMS, ERP, CRM (SaaS), TMS (fichiers transporteur), Helpdesk (SaaS), entrepôt de données, BI |

**Trente jours simulés** (`uv run datafactory run --days 30 --id ref-30j`, profil standard,
graine 42, moteur 1.3.0) : 41 337 commandes, 11,4 M ƒ de chiffre d'affaires reconnu, marge
opérationnelle 5,5 %, 92,3 % de livraisons à l'heure, 99,1 % des commandes servies sans attente
de stock, 12,1 jours de stock en moyenne, 1 490 réclamations. Chiffres d'un modèle, pas une vérité économique.

**La tension qui fait l'intérêt du modèle** : une promesse de 3 jours face à des
approvisionnements de 3 à 14 jours ; des objectifs de département qui se contredisent
(promesse contre stock, promotions contre capacité, coût par colis contre file de préparation).

Pour aller plus loin :

- `company.yaml` — la description structurelle (format ci-dessous) ;
- `processes.yaml` — processus, étapes, systèmes sources et leurs tables, interactions entre
  départements, une fiche par type d'événement (vue métier, vue SI, leçon) ;
- `web/portal/entreprise/` — collections 01 à 05 du portail (découvrir, organisation,
  processus, naissance des données, vie d'une commande) ;
- `docs/revues/realisme-metier.md` — ce que le modèle fait bien et ce qu'il simplifie.

---

## Format d'entreprise `datafactory.company/1`

Une entreprise est un dossier `companies/<id>/` contenant au minimum `company.yaml`.
Le moteur la charge par `load_company(id, products_per_category)` (`src/datafactory/sim/model.py`)
et la simulation est une fonction déterministe de (version du moteur, `company.yaml`,
paramètres, graine). Modifier `company.yaml` change donc le scénario, et son empreinte.

Conventions : identifiants en majuscules courtes (`W-BRV`, `SUP-FER`, `CUI`) ; parts (`share`)
normalisées par le moteur (leur somme n'a pas besoin de valoir 1, mais c'est recommandé) ;
délais en jours ; heures en heures locales entières ; montants dans la devise de l'entreprise.
Une clé marquée *moteur* est lue par la simulation ; *affichage* signifie qu'elle ne sert qu'aux
interfaces et à la documentation.

### Identité — affichage sauf mention

| Clé | Type | Rôle |
|---|---|---|
| `format` | texte | toujours `datafactory.company/1` |
| `id` | texte | identifiant du dossier ; *moteur* (identité du run) |
| `name`, `tagline`, `founded`, `currency`, `story` | texte / entier | présentation |
| `start_date` | date ISO | *moteur* : premier jour du calendrier virtuel (un lundi conseillé) ; surchargeable par le paramètre `start_date` |
| `strategy.objectives[]` | `{id, label, kpi, target}` | objectifs et cibles affichés ; `kpi` renvoie à un indicateur quotidien |
| `strategy.tensions[]` | texte | contradictions entre objectifs, pour la pédagogie |

### Territoire et réseau — moteur

| Clé | Champs | Usage par le moteur |
|---|---|---|
| `zones[]` | `id`, `name`, `kind`, `share`, `x`, `y` | `share` répartit les clients ; `x`, `y` ∈ [0, 1] placent la zone sur la carte (*affichage*) |
| `warehouses[]` | `id`, `name`, `zone`, `role`, `assortment` (`all` \| `top`), `pickers_per_shift`, `pick_rate` (lignes/personne/heure), `receivers_per_shift`, `receive_rate` (unités de manutention/personne/heure), `storage_capacity` (unités), `carrier_cutoff_hour`, `open_days` (0 = lundi) | capacités horaires = effectif × cadence × échelle du profil ; `top` = articles de classe A et B seulement ; deux équipes fixes de 6 h à 22 h |
| `transit_days` | `{entrepôt: {zone: jours ouvrés}}` | délai de base entrepôt → zone, avant aléa (+1 j dans 11 % des cas, +2 j dans 4 %) ; pas de livraison le dimanche |
| `allocation_preference` | `{zone: [entrepôts par ordre de préférence]}` | ordre d'essai de l'affectation tout-ou-rien ; chaque zone doit lister tous les entrepôts |
| `carriers[]` | `id`, `name`, `daily_capacity` `{entrepôt: colis/jour}`, `cost_per_parcel`, `fail_rate` | **seul le premier transporteur est utilisé** ; coût d'un colis = `cost_per_parcel` + 0,35 × poids (kg) |

### Offre et approvisionnement — moteur

| Clé | Champs | Usage par le moteur |
|---|---|---|
| `categories[]` | `id`, `name`, `supplier`, `price` `[min, max]`, `margin`, `weight` `[min, max]` (kg), `season`, `share` | génère `products_per_category` articles par catégorie (prix log-uniforme, marge ~ N(`margin`, 0,05), popularité en loi de puissance, classes ABC 20/30/50 %) ; `season` ∈ `flat`, `spring`, `summer`, `autumn`, `winter`, `gifts` |
| `suppliers[]` | `id`, `name`, `origin`, `lead_days`, `lead_cv`, `reliability`, `weekly_capacity` (unités), `moq` ; depuis 1.2.0 : `review_days`, `review_offset`, `safety_days` ; depuis 1.3.0 : `po_fixed_cost` (ƒ) | délai réel log-normal (moyenne `lead_days`, coefficient de variation `lead_cv`) ; retard ×1,5 à 2 avec probabilité 1 − `reliability` ; bon glissé d'une semaine si la capacité hebdomadaire est pleine ; quantités arrondies au multiple de `moq`. `review_days` : période de revue en jours (Ostral : 7 pour les importateurs, 2 ou 3 sinon) ; `review_offset` : décalage du jour de revue, pour étaler les commandes dans la semaine ; `safety_days` : couverture de sécurité en jours de prévision, ajoutée au stock de sécurité statistique z·σ·√(délai + revue), qui ne couvre plus que la variabilité de la demande depuis 1.3.0 (Ostral : 2 j pour les locaux, 5 j pour Verdane et Lumio, 10 et 12 j pour Nordhalle et Kestrel) ; `po_fixed_cost` : coût fixe d'un bon de commande, × échelle du profil (Ostral : 30 ƒ en local, 90 et 250 ƒ, 1 200 ƒ pour un import maritime) ; à défaut, `purchasing.po_fixed_cost` |

### Demande — moteur

| Clé | Champs | Usage par le moteur |
|---|---|---|
| `segments[]` | `id`, `name`, `share`, `freq_per_month`, `lines`, `delay_sensitivity`, `promo_sensitivity`, `prefs` `{catégorie: poids}`, `qty_factor` (optionnel, 1 par défaut) | fréquence d'achat (processus de Poisson horaire), lignes par commande (1 + Poisson), quantités (gamma × `qty_factor`), sensibilité aux retards (réclamations, annulations, départs) et aux promotions |
| `channels[]` | `id`, `name`, `promise_days`, `commission`, `segments` `{segment: poids}` | canal attribué à chaque client à sa création ; promesse en jours ouvrés ; commission sur le chiffre d'affaires |
| `fixed_costs` (1.3.0) | `rent_per_storage_unit_day` (ƒ par unité de capacité de stockage et par jour), `it_per_day`, `headquarters_per_day`, `other_per_day` | frais fixes quotidiens = loyer × somme des `storage_capacity` + (informatique + siège + divers) × échelle du profil ; Ostral en profil standard : 26 640 + 9 000 + 38 000 + 8 000 = 81 640 ƒ/jour. La marge résulte de ces postes : ils ne sont pas réglés pour viser une marge |
| `fixed_costs_per_day` | nombre | ancien format (jusqu'à 1.2.0), utilisé seulement si `fixed_costs` est absent : frais fixes quotidiens × échelle du profil |
| `purchasing` (1.2.0) | `po_fixed_cost` | coût par défaut d'un bon de commande, si le fournisseur n'en précise pas (Ostral : 60 ƒ) |
| `marketing` (1.2.0) | `acquisition_cost` | coût de chaque client acquis (Ostral : 60 ƒ), y compris par le bouche-à-oreille : limite signalée dans la revue de réalisme (R5) |
| `customer_service` | `agents`, `tickets_per_agent_hour`, `target_response_hours` | capacité du service client (8 h-19 h, lundi-samedi) ; `target_response_hours` : *affichage* |

### Organisation et SI — affichage et références

| Clé | Champs | Usage |
|---|---|---|
| `departments[]` | `id`, `name`, `head`, `apps[]`, `kpis[]` | les `id` sont ceux portés par chaque événement (`dept`) ; les `kpis` sont les seuls identifiants d'indicateurs autorisés dans `processes.yaml` |
| `applications[]` | `id`, `name`, `owner`, `kind`, `store`, `feeds[]` | les `id` sont ceux portés par chaque événement (`app`) ; `feeds` décrit les flux applicatifs pour le jumeau numérique |

Les identifiants de départements (`DG, COM, MKT, APR, LOG, SAV, RH, DSI, DATA`) et
d'applications (`OMS, WMS, ERP, CRM, TMS, HDK, DWH, BI`) sont aujourd'hui **codés en dur dans
le moteur** : une autre entreprise doit les conserver.

### Fichier compagnon `processes.yaml` (`datafactory.processes/1`)

Facultatif pour le moteur, indispensable pour le portail et le jumeau numérique. Sections :
`source_systems` (par application : propriétaire, tables, particularités), `processes`
(id, dept, apps, steps, inputs, outputs, kpis, risks), `steps` (id → nom, processus, dept, app),
`interactions` (from, to, kind, via, what, modeled), `event_types` (une fiche par type
d'événement : step, step_id, process, dept, app, business, it, data_produced, depends_on, risks,
consequences, lesson ; `dept_varies` si le département dépend du cas ; `since_engine` pour un
type apparu dans une version ultérieure du moteur). Schéma de référence : `docs/CONTRATS.md` §9 ;
contrôles : `tests/test_processes.py`.

### Créer une autre entreprise — état actuel

1. Copier `companies/ostral/` vers `companies/<nouvel_id>/` et modifier `company.yaml`.
2. Lancer `uv run datafactory run --days 10 --profile decouverte --set company=<nouvel_id>`.

Limites connues du moteur 1.3.0, qui empêchent encore une entreprise vraiment différente :

- les noms d'articles sont tirés de listes indexées par les identifiants de catégories d'Ostral
  (`NOUNS` dans `model.py`) : une catégorie d'un autre identifiant fait échouer le chargement ;
- départements et applications codés en dur (voir ci-dessus), un seul transporteur, deux
  équipes de 8 h fixes, horaires du service client fixes, coûts horaires de personnel fixés dans `engine.py`
  (`PICKER_COST_H`, `TEMP_COST_H`, `CS_COST_H` ; seul le coût du préparateur est réglable, par le
  paramètre de simulation `picker_cost_h`).

Pour un export vers un autre projet, le couple `company.yaml` + `processes.yaml` constitue la
description ouverte et versionnée de l'entreprise ; les runs (`datafactory.run/1`) en
constituent l'historique.
