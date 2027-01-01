# Journal du moteur de simulation

Chaque version du moteur change (ou non) les résultats. Une simulation n'est reproductible
qu'à version égale : `ENGINE_VERSION` figure dans l'empreinte des paramètres et dans chaque run.

## 1.3.0 — une référence où l'approvisionnement se voit (A2, 2027-01-01, cycle 2)

Constats : Lead (1.2.0 : zéro rupture, taux de service ≈ 100 %, jusqu'à 100,3 % un jour donné, stock 18-24 j,
marges de capacité gratuites) ; A1, relecture 1.2.0 (R1 double comptage de la sécurité, R2 plan de charge =
main-d'œuvre parfaite, R3 frais fixes réglés sur une marge cible, R4 coût de bon unique).

| Changement | Avant (1.2.0) | Après (1.3.0) | Pourquoi |
|---|---|---|---|
| Stock de sécurité statistique | z·√((L+R)σ² + (f·cv·L)²), z = 1,65 | z·σ·√(L+R), z = 1,0 (`safety_lead_term` = faux) | A1-R1 : le risque de délai n'est plus compté deux fois |
| Couverture `safety_days` | FER/VER/LUM/BRU 9, NOR 14, KES 14 | FER 2, BRU 2, VER 5, LUM 5, NOR 10, KES 12 | graduée selon le risque fournisseur (A1-R1) |
| Plan de charge au-delà de ×1,1 | effectif permanent, productivité pleine | régime intérimaire : 39 ƒ/h, productivité 75 % (`permanent_max`) | A1-R2 |
| Plan de charge sous ×1,0 | baisse immédiate | −5 % par semaine au plus (préavis) | A1-R2 : asymétrie haut/bas |
| Personnel de soutien (`support_staff_ratio`) | 0 | 0,8 ETP par préparateur | emballage, chargement, encadrement : une capacité de réserve coûte, même inoccupée |
| Possession (`holding_rate`) | 20 %/an | 25 %/an | capital 10 % + stockage/manutention 8 % + démarque/obsolescence 7 % |
| Frais fixes | 88 000 ƒ/j, un poste réglé pour une marge ≈ 6 % | `fixed_costs` : loyer 0,12 ƒ/unité de stockage/j (26 640), informatique 9 000, siège 38 000, divers 8 000 = 81 640 ƒ/j | A1-R3 : la marge résulte des postes |
| Coût d'un bon d'achat | 60 ƒ partout | par fournisseur : locaux 30, VER 90, LUM 250, importateurs 1 200 | A1-R4 (fret, transitaire, dédouanement) |
| Taux de service quotidien | `allocated_first / (orders − rejected)` (pouvait dépasser 1) | `allocated_first / alloc_first_attempts`, datés par l'issue de la 1re tentative | toujours ≤ 1 ; demande à A3 |
| Nouveaux incidents | — | `stock_block`, `unplanned_campaign`, `app_slow` sur WMS | laboratoire des incidents |
| Décider sur une donnée fausse | responsables sur les compteurs exacts | `decision_source: observed` + `data_incidents` (définition incohérente, mauvaise unité, arrivée tardive) ; événement `data.distorted`, cause de la décision ; compteur `late1` | proposition A3 (P1), expérience 10 |

Essais (découverte, graine 42, jours 7 et suivants) : avec la sécurité 1.2.0 et des couvertures × 0,4 → service
98,9 %, ponctualité 91,1 % ; couvertures nulles → 97,1 % et 86,5 % ; revues locales allongées à 4-5 j → spirale de
ruptures chez Kestrel (ponctualité hebdomadaire 61 %), abandonné ; couvertures graduées de A1 avec z = 1,65 →
service 99,3-100 %, trop peu de ruptures ; retenu : z = 1,0.
**Constat de modèle** : sous 98 % de service, la ponctualité passe sous 90 % — une commande en attente attend le délai
de l'importateur (ni livraison partielle, ni transfert entre entrepôts : A1-D13, en attente). La fourchette demandée
(95-98 % de service et 90-94 % de ponctualité) n'est pas atteignable simultanément dans ce modèle ; j'ai privilégié la
ponctualité, avec des ruptures réelles mais rares.

### Avant / après (90 jours, moyenne des jours 7 à 89)

| Indicateur | 1.2.0 std g42 | 1.3.0 std g42 | 1.3.0 std g7 | 1.3.0 déc. g42 | 1.3.0 déc. g7 |
|---|---|---|---|---|---|
| Ponctualité | 93,7 % | 91,5 % | 93,1 % | 91,8 % | 92,6 % |
| Taux de service (1re affectation) | 100,0 % | 99,1 % | 99,9 % | 99,1 % | 99,4 % |
| Commandes mises en attente de stock, par jour | ≈ 0 | 12,3 | 1,9 | 1,9 | 1,1 |
| Lignes perdues par rupture, par jour | ≈ 0 | 5,5 | 0,4 | 0,9 | 0,3 |
| Jours de stock | 15-24 | 9,8 | 10,0 | 12,2 | 12,5 |
| Marge opérationnelle | 6-7 % | 7,0 % | 7,3 % | 9,7 % | 9,8 % |

Ruptures (standard, graine 42) : semaines 12-13, ponctualité 85 et 89 %, service 97-98 % ; lignes manquantes surtout
Kestrel, Verdane, Nordhalle : la montée saisonnière du printemps (plein air, jardin) dépasse une prévision lissée.
Stock : 10 à 12,5 jours, un peu sous la cible 12-20 j du Lead. La marge (7 % en standard, près de 10 % en
découverte) résulte désormais des postes ; l'écart entre profils vient des frais fixes, qui ne suivent pas
exactement l'échelle (le loyer suit la capacité de stockage du profil). Ponctualité et ruptures sont comparables
entre profils (écart de 1,5 point au plus).

## 1.2.0 — exactitude causale, réalisme métier, critique indépendante (A2, 2027-01-01)

Sources : demandes de A1 (`docs/demandes/a2-simulation.md`, revue `docs/revues/realisme-metier.md`)
et critique de A5 (`docs/revues/critique-modele.md`). Priorités fixées par le Lead.

### Exactitude (priorité absolue)

| Réf. | Défaut | Correction | Test |
|---|---|---|---|
| A1-D1 | La cause d'une affectation après rupture était la dernière réception de l'heure, quel que soit l'article (faux dans 87 % des cas). | Cause = dernière réception d'un article **manquant** de la commande (`W["last_rcpt"]`, `o.t["missing"]`). | `test_deblocage_cause_par_un_article_manquant` |
| A1-D2 | `o.t["allocated"]` fixé avant `emit`, qui peut repousser l'événement après sa cause : la table des commandes disait « servie avant l'arrivée du stock ». | Tous les horodatages de commande = horodatage de l'événement (`self.last_ts`). | `test_horodatages_des_commandes_egaux_aux_evenements` |
| A1-D3 | `expected_at` des bons incluait déjà les aléas : 98 % des bons « en retard » de quelques minutes. | `confirmed_h` = délai nominal + report de capacité connu à la commande ; `po.arrived.late` et `late_days` relatifs à cette date ; export `expected_at` = date confirmée, `planned_arrival_at` = arrivée simulée. | `test_date_confirmee_fournisseur` |
| A5-P0-4 | Le stock pouvait dépasser la capacité de stockage (jusqu'à 550 %). | Réception d'un bon différée quand l'entrepôt est plein (événement `po.delayed`, motif « réception différée : entrepôt plein », `storage_full`) ; stock initial plafonné ; congestion continue (−30 % de productivité entre 85 et 100 % d'occupation, au lieu d'un seuil). | `test_stock_jamais_au_dela_de_la_capacite` |
| A5-P0-5 | Pression d'erreur de préparation calculée sur les 400 premières commandes (plafonnée à 0,97 au lieu de 6,28). | Compteur exact `queue_lines` en O(1) ; probabilité d'erreur d'une commande `1 − (1 − e)^lignes`. | `test_compteur_de_lignes_en_file_exact` |
| A5-P0-3, P1-6 | Nombres aléatoires communs : test sur des numéros séquentiels ; flux désynchronisés dès le jour 3. | (1) chaque flux repart chaque jour d'une graine (graine, flux, jour) : un écart ne se propage pas au-delà de la journée ; (2) tous les tirages d'une commande potentielle sont faits même si le client renonce ; (3) index client tiré par un réel (consommation fixe). La divergence restante est la rétroaction légitime satisfaction → achats (clients perdus, satisfaction). | `test_nombres_aleatoires_communs_sur_le_contenu_des_commandes` : jours 0-1 identiques ; 84 % de commandes identiques (horodatage, lignes, valeur) sur 12 jours avec une capacité de Brévine réduite de 25 %. |
| A5-P0-1, P0-2, P1-5, P3 | Cache partagé, réception sans coût, cibles incohérentes, actions non journalisées. | Déjà corrigés en 1.1.0. Ajout : capacité transporteur au-delà du contrat payée 1,5 ƒ par créneau-colis et par jour d'enlèvement. | — |
| A5-P1-8 | Satisfaction moyenne calculée sur un échantillon biaisé (premiers éléments des listes). | Population entière (indicateur et bouche-à-oreille). | — |

### Réalisme (calibration de la référence)

| Réf. | Changement | Où |
|---|---|---|
| A1-D4 | Segment PRO : `qty_factor` 4 → 1,8 (58 % → ≈ 25 % du CA) ; une commande part en `ceil(poids/30 kg)` colis, payés et comptés dans la capacité transporteur. | company.yaml, `_parcels` |
| A1-D5 | Revue par fournisseur (`review_days` : 7 j pour les importateurs, 2-3 j sinon, décalées), couverture de sécurité `safety_days` (14 j importateurs, 9 j sinon), stock de sécurité incluant la variabilité du délai (`z·√((L+R)σ² + (f·cv·L)²)`), coût fixe de 60 ƒ par bon, possession 20 %/an (`holding_rate`), stockage redimensionné (60 000 → 222 000 unités). | company.yaml, `_safety`, `_replenish` |
| A1-D6 | Plan de charge hebdomadaire de la préparation (`capacity_plan`, activé par défaut : lignes de la semaine écoulée × évolution saisonnière / utilisation visée 85 %, paliers de 5 %, bornes 0,85-1,6), journalisé en `manager.decision` (`planned`). Jours de chauffe signalés (`warmup_days` = 7, colonne `warmup`). | `_plan_capacity` |
| A1-D7 | Coût d'acquisition de 60 ƒ par client acquis (poste marketing). | company.yaml |
| A1-D9 | Vente perdue : sur WEB/APP/MKP, article indisponible partout → renoncement avec probabilité `stockout_loss_prob` = 0,6 (ligne ou commande, `demand.lost` motif « article indisponible ») ; B2B attend. | `_create_order` |
| A1-D14 | Pénalité contractuelle B2B : 3 % de la commande par jour de retard, plafond 15 % (`refund.issued`, `penalty`). | `_post_delivery` |
| A1-D16 | Acquisitions réparties heure par heure selon le profil de la demande (les départs de base restent un traitement de début de journée). | `_acquire` |
| A5-P1-1 | Satisfaction : mémoire asymétrique (poids 0,45 pour une expérience pire que l'état, 0,2 sinon) ; probabilité d'achat = min(1, sat / 0,80) — la satisfaction agit désormais sur la demande en régime normal. Satisfaction initiale N(0,80 ; 0,05). | `_experience`, `_demand` |
| A5-P1-3 | Report post-promotionnel par défaut (`pull_forward` = 0,3). | `_day_start` |
| — | Frais fixes 155 000 → 88 000 ƒ/jour : après la correction du segment PRO (CA −30 %), pour une marge opérationnelle ≈ 6 %, proche de l'objectif de 8 %. | company.yaml |

### Avant / après (90 jours, graine 42, moyennes des jours 7 à 89)

| Indicateur | standard 1.1.0 | standard 1.2.0 | découverte 1.1.0 | découverte 1.2.0 |
|---|---|---|---|---|
| Ponctualité | 87,8 % | **93,7 %** | 86,9 % | **93,2 %** |
| Taux de service (1re affectation) | 93,1 % | 100,0 % | 95,1 % | 99,98 % |
| Chiffre d'affaires (ƒ) | 48 887 076 | 34 286 775 | 8 181 059 | 5 790 385 |
| Résultat opérationnel (ƒ) | 2 794 947 | 2 455 648 | 659 248 | 569 520 |
| Réclamations | 6 104 | 4 505 | 1 009 | 668 |
| Satisfaction (fin) | 0,759 | 0,792 | 0,758 | 0,791 |

Ponctualité hebdomadaire en standard (graine 42), semaines 2 à 13 : 94,2 · 94,7 · 93,9 · 93,8 ·
94,1 · 93,8 · 94,1 · 93,7 · 93,9 · 92,1 · 93,7 · 93,6 % ; graine 7 : 92,9 à 94,5 %. Stock : 15 à 24
jours ; occupation maximale des entrepôts 55 à 77 %. La semaine 1 (97,7 %) reste favorable
(files vides au départ) : c'est la chauffe signalée par `warmup`.

Limites connues de la calibration : en régime nominal le stock ne rompt presque jamais (taux de
service ≈ 100 %) — les ruptures n'apparaissent qu'en cas de choc ; le profil découverte a une
marge plus élevée (8-11 % contre 6-7 %) et des entrepôts plus remplis (jusqu'à 96 %) parce que le
bruit relatif de la demande par référence y est plus grand ; le parc clients décroît de 0,7 % en
90 jours (l'acquisition ne compense que l'attrition de base, pas les départs liés à l'expérience).

### Demandes de A4 (interface)

- `ticket.opened` émis à l'heure réelle d'ouverture via l'échéancier (plus aucun événement daté après
  l'horloge ; l'export `tickets` n'inclut pas les ouvertures encore à venir). Résultats inchangés.
- `daily.op_margin_7d` : marge glissante sur 7 jours. Les frais fixes restent imputés par jour calendaire.
- `step_id` dans les événements : non fait (correspondance dans processes.yaml, A1).

### Performance mesurée (1.2.0, standard, graine 42, machine partagée chargée : charge ≈ 37 sur 12 cœurs)

| Durée | Temps écoulé | Commandes | Événements | Mémoire max |
|---|---|---|---|---|
| 30 j | 12,8 s (dont init 1,0 s) | 41 434 | 257 032 | 267 Mo |
| 90 j | 37,5 s | 127 554 | 803 434 | 655 Mo |
| 365 j | 97 s | 523 080 | 3 299 383 | 2,4 Go |
| 365 j sans journal | 159 s (machine plus chargée) | — | — | 1,3 Go |

Profil (cProfile, 30 j) : `_create_order` 30 %, `_day_end` 20 % (satisfaction de toute la population, réduite
par une agrégation par segment réutilisée le lendemain), `_acquisition_churn` 14 %, `_carrier_pickup` 14 %.

### Reporté (backlog)

A1-D8 (promesse selon la zone), D10 (contacts « où est ma commande ? »), D11 (retours de
rétractation), D12 (réexpédition après erreur), D13 (transferts entre entrepôts), D15 (test de
ratio découverte/standard), D17 (format d'entreprise générique) ; A5-P2 (trésorerie, élasticité
prix, décisions lues sur les KPI de la plateforme data — la plus structurante).

## 1.1.0 — revue critique du premier jet (A2, 2027-01-01)

### Corrections de modélisation et de comptabilité (changent les résultats)

| # | Défaut en 1.0.0 | Correction |
|---|---|---|
| 1 | Cache du catalogue par catégorie **partagé par la classe** : une simulation « standard » créée après une « découverte » dans le même processus ne vendait que 12 références par catégorie au lieu de 20. Touchait le serveur et tout usage multi-simulations (laboratoire). | Cache propre à l'instance. Test `test_catalogue_propre_a_chaque_simulation`. |
| 2 | Service client : capacité fractionnaire perdue chaque heure (`budget >= 1`). En découverte, 0,9 conseiller × 3,2 tickets/h traitait 2 tickets/h au lieu de 2,88 : file de tickets en croissance sans fin (519 tickets en attente à 90 jours). | Report du reliquat d'heure en heure. Test `test_capacite_fractionnaire_du_service_client`. |
| 3 | Réception : coût fixe d'une ligne (1 unité de travail) non rapporté au profil. En découverte, la réception (capacité × 0,15 mais 60 % des références) était saturée en permanence → ruptures artificielles les 20 premiers jours. | Coût de ligne × `scale × 20 / références_par_catégorie` (= 1 en standard). |
| 4 | MOQ fournisseurs non mis à l'échelle du profil (pesaient 6,7 fois plus en découverte). | `moq × scale` (≥ 1). Sans effet en standard. |
| 5 | Satisfaction : une livraison conforme valait 1,0, la satisfaction moyenne dérivait de 0,75 à 0,82 en 4 mois sans cause métier (et dopait l'acquisition par bouche-à-oreille). | Score d'une livraison conforme = 0,82 (`SCORE_CONFORME`) : la satisfaction reste stationnaire en régime normal. |
| 6 | Remise de campagne appliquée seulement aux commandes « attribuées » à la campagne : la cannibalisation de marge sur les achats qui auraient eu lieu de toute façon était ignorée. | Remise sur toute commande éligible (segments ciblés, lignes des catégories ciblées). `campaign_id` d'une commande = campagne dont elle a bénéficié ou qui l'a provoquée. |
| 7 | Salaires de préparation, réception et service client non comptés pendant une panne applicative ; multiplicateur de capacité de réception ignoré dans le coût. | Les équipes présentes sont payées ; le coût suit le multiplicateur. Test `test_personnel_paye_pendant_une_panne`. |
| 8 | Compteurs quotidiens datés du jour de traitement et non du jour de l'événement (ticket ouvert le lendemain compté la veille, commande de 23 h 59 mise en attente à 0 h 02…) : la réconciliation plateforme ↔ moteur ne pouvait pas être exacte. | `_count(clé, ts)` ; tickets comptés à leur entrée en file. Test `test_compteurs_quotidiens_reconcilies_avec_evenements`. |
| 9 | Pilotage commercial : objectif = chiffre du 7e jour × 7 (un dimanche, presque sans expédition) → le responsable commercial ne réagissait jamais. Cibles logistique (9,5 ƒ/colis) et stock (25 jours) hors d'échelle (réels ≈ 14 ƒ et 4–8 jours) : réduction systématique ou inaction. | Objectif commercial = moyenne de la 1re semaine × 7. Cibles LOG/APR relatives à la 1re semaine par défaut (−5 % et −15 %), absolues si fournies. |
| 10 | Promotions décidées par le pilotage ajoutées à `params["campaigns"]` : les paramètres d'un run ne décrivaient plus son entrée. | Liste `auto_campaigns` distincte ; `initial_params` conservés intacts. |
| 11 | Report d'arrivée fournisseur sur incident : n'importe quel incident `supplier_delay` était pris, même visant un autre fournisseur. | Incident du fournisseur concerné. |

### Ajouts (additifs)

- Paramètres : `interventions` (changements programmés à date fixe), `decision_mode` (`decentralized` | `centralized`) et `central_delay_days`, `managers.SAV = "speed"` (objectif de délai de réponse), cibles `*_target_rel`, `campaigns[].pull_forward` (creux post-promotionnel).
- Événement : `scenario.intervention` ; champs `vetoed`, `hasty`, `reopened`, `auto` dans certains `data`.
- Colonnes quotidiennes : `po_units_<fournisseur>`, `demand_units_<fournisseur>` (effet coup de fouet), `carrier_used_/carrier_cap_/carrier_left_<entrepôt>`, `tickets_unresolved`, `lever_cs_rush`.

### Performance (mesurée, sans changement de résultat)

Les tirages `rng.choice(p=…)` (≈ 15 µs) sont remplacés par une recherche dichotomique sur la
fonction de répartition calculée à l'identique : même tirage, même consommation du flux aléatoire
(empreinte d'événements identique vérifiée avant/après). Standard 30 jours : 6,2 s → 4,3 s ;
initialisation 1,5 s → 0,6 s.

### Effet mesuré des corrections (90 jours, graine 42, jours 7–89)

| Indicateur | découverte 1.0.0 | découverte 1.1.0 | standard 1.0.0 | standard 1.1.0 |
|---|---|---|---|---|
| Ponctualité | 73,0 % | 86,9 % | 86,6 % | 87,8 % |
| Taux de service (1re affectation) | 92,8 % | 95,1 % | 92,3 % | 93,1 % |
| Tickets en attente (fin) | 519 | 25 | 121 | 72 |
| Satisfaction (fin) | 0,789 | 0,758 | 0,815 | 0,759 |
| Résultat opérationnel (ƒ) | 546 596 | 659 248 | 3 011 143 | 2 794 947 |

Lecture : les deux profils donnent désormais des ordres de grandeur comparables ; en 1.0.0 la
découverte était un autre régime (saturations artificielles). En standard, sans campagne, la
correction 6 est sans effet : la baisse du résultat (−7 %) vient de la satisfaction stationnaire
(correction 5) — moins d'acquisition par bouche-à-oreille, 99 008 clients actifs au lieu de 99 794.

Mesure : moteur 1.0.0 extrait par `git archive 5561fff src/datafactory/sim`, même script
(moyennes des jours 7 à 89, `record_events=False`).
