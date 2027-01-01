"""Génère web/portal/glossaire.html à partir d'une table de termes (source unique)."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "glossaire.html"  # web/portal/glossaire.html

S = "systemique/"
F = "fondations/"
M = "musee-des-erreurs.html"
REF = "(<code>uv run datafactory run --days 30 --seed 42</code>)"

# (slug, libellé, anglais, domaine, leçon, définition, exemple Ostral, liés)
T = [
# ---------------------------------------------------------------- métier
("otd", "Ponctualité (livraison à la date promise)", "on-time delivery, OTD", "metier", S + "seuils.html",
 "Part des commandes livrées au plus tard le jour promis, calculée sur les commandes <em>livrées</em> pendant la période : <code>on_time / delivered</code>. Les commandes encore en attente n'y figurent pas, ce qui rend l'indicateur optimiste pendant une crise.",
 "Objectif stratégique : 92 % (<code>strategy.objectives.promesse</code>). Mesure de référence sur 30 jours : 91,95 % " + REF + " ; dispersion sur les graines 1 à 5 : 90,2 % à 92,2 %. Calculée par <code>_day_end</code> (<code>otd_rate</code>).",
 ["promesse", "taux-service", "seuil", "kpi"]),
("taux-service", "Taux de service à la commande", "fill rate", "metier", S + "resilience.html",
 "Part des commandes validées qui trouvent tout leur stock dès la première tentative d'affectation : <code>allocated_first / (orders − rejected)</code>. Mesure de disponibilité, distincte de la ponctualité.",
 "94,55 % sur les 30 premiers jours " + REF + ". Avec +50 % de préparation et +40 % de transport sous une demande ×1,3, il tombe à 78,3 % : le goulot est passé à l'approvisionnement (<code>mesures-a5.json</code>, <code>r2_goulot</code>).",
 ["backorder", "stock-securite", "otd", "goulot"]),
("backorder", "Commande en attente de stock", "backorder", "metier", S + "stocks-et-flux.html",
 "Commande validée dont au moins une ligne ne peut être réservée dans aucun entrepôt. Elle attend un réapprovisionnement, puis est réaffectée ; passé la date promise, elle peut être annulée par le client.",
 "Dans <code>_allocate</code>, la commande entière est mise en attente (pas d'expédition partielle) ; <code>_retry_backorders</code> la réaffecte à chaque réception. 2 217 mises en attente sur 30 jours " + REF + ".",
 ["rupture", "affectation", "annulation", "position-stock"]),
("annulation", "Annulation sur attente", "backorder cancellation", "metier", S + "delais.html",
 "Abandon d'une commande en attente par le client, une fois la date promise dépassée. Probabilité quotidienne : <code>backorder_cancel_per_day</code> × sensibilité au délai du segment.",
 "Paramètre par défaut 0,06 par jour. 17 annulations en 30 jours au régime de référence, 125 avec une demande ×1,45 " + REF + ". Codé dans <code>_backorder_cancellations</code>.",
 ["backorder", "segment", "satisfaction"]),
("promesse", "Promesse client", "delivery promise", "metier", S + "goodhart.html",
 "Date de livraison annoncée à la commande : jour de création + <code>promise_days</code> jours ouvrés du canal (dimanches exclus), modifiée par <code>promise_days_delta</code> et par les incidents de type <code>rule_change</code>.",
 "3 jours ouvrés pour le site, l'application et la place de marché, 4 pour le comptoir professionnel. « Livré sans détour » est la promesse de marque d'Ostral.",
 ["otd", "canal", "jours-ouvres"]),
("jours-ouvres", "Jour ouvré", "business day", "metier", "",
 "Jour compté dans un délai contractuel. Dans Ostral, tous les jours sauf le dimanche (<code>add_business_days</code>).",
 "Une commande du samedi à promesse 3 jours est due le mercredi. Le dépôt de Calmeterre est pourtant ouvert 7 jours sur 7 (<code>open_days</code>).",
 ["promesse", "delai-appro"]),
("segment", "Segment de clientèle", "customer segment", "metier", "",
 "Groupe de clients au comportement homogène : fréquence d'achat, nombre de lignes, sensibilité au délai et aux promotions, préférences par catégorie.",
 "Cinq segments : foyers urbains (34 %, sensibilité au délai 1,4), familles périurbaines (30 %), amateurs de plein air (14 %), professionnels de l'hébergement (4 %, 1,6 commande par mois, quantités ×4, sensibilité 1,8), occasionnels (18 %, sensibilité promo 2,2).",
 ["canal", "attrition", "satisfaction"]),
("canal", "Canal de vente", "sales channel", "metier", "",
 "Voie par laquelle la commande arrive ; il fixe la promesse et la commission. Chaque client est rattaché à un canal tiré selon son segment (<code>_new_customer</code>).",
 "Site web, application, place de marché Halvo (commission 12 %), comptoir professionnel (réservé au segment PRO à 90 %).",
 ["segment", "promesse", "marge-op"]),
("satisfaction", "Satisfaction client", "customer satisfaction", "metier", S + "boucles.html",
 "Score individuel entre 0 et 1, mis à jour après chaque expérience par lissage (<code>sat = 0,7·sat + 0,3·score</code>, fonction <code>_experience</code>). Il module la probabilité de commander, l'attrition et le bouche-à-oreille.",
 "Départ autour de 0,75 ; la moyenne échantillonnée monte de 0,7545 (semaine 1) à 0,8148 (jour 90) alors que la ponctualité baisse de 98 % à 85 % " + REF.replace("30", "90") + ". L'indicateur porte sur les 300 premiers clients de chaque liste : 0,8148 échantillonné contre 0,8063 réel.",
 ["boucle-renforcante", "attrition", "seuil", "modele-mental"]),
("attrition", "Attrition", "churn", "metier", S + "second-ordre.html",
 "Départ définitif d'un client. Deux composantes dans le moteur : une attrition de base (2 % par mois) et une attrition provoquée par une expérience dégradée, d'autant plus probable que le score est bas et que le segment est sensible au délai.",
 "2 191 départs pour 2 024 acquisitions sur 30 jours " + REF + ". Sur 365 jours, la clientèle active passe de 99 810 à 92 171 (<code>r2_an</code>).",
 ["acquisition", "satisfaction", "second-ordre"]),
("acquisition", "Acquisition", "customer acquisition", "metier", S + "boucles.html",
 "Arrivée de nouveaux clients. Par défaut calibrée pour compenser l'attrition de base, elle est modulée par le bouche-à-oreille <code>(satisfaction moyenne / 0,80)²</code> (0,75 dans le moteur 1.0.0) et par les campagnes (<code>acquisition_boost</code>).",
 "≈ 67 nouveaux clients par jour pour 100 000 clients (100 000 × 0,02 / 30), voir <code>_acquisition_churn</code>.",
 ["attrition", "satisfaction", "boucle-renforcante"]),
("campagne", "Campagne promotionnelle", "promotional campaign", "metier", S + "second-ordre.html",
 "Période pendant laquelle la demande des segments ciblés est multipliée (<code>uplift</code>, pondéré par la sensibilité promo) et les prix réduits (<code>discount</code>). Le moteur ne modélise ni report d'achat ni creux post-promotion.",
 "Campagne de 7 jours (×1,5, −15 %) à partir du jour 7 : commandes +54 % pendant la campagne, mais chiffre d'affaires +7 % seulement (capacité plafonnée), ponctualité sur 35 jours 91,1 % → 81,5 %, tickets +80 % (<code>r_promo</code>).",
 ["second-ordre", "goulot", "ticket"]),
("ticket", "Ticket de réclamation", "support ticket", "metier", S + "second-ordre.html",
 "Demande ouverte au service client après une livraison problématique : retard, erreur de préparation ou colis endommagé (<code>_post_delivery</code>, <code>_open_ticket</code>). Traité en file FIFO par les conseillers.",
 "Sur 30 jours : 662 tickets pour retard, 473 pour erreur de préparation, 372 pour colis endommagé (<code>r2_little</code>). Avec une demande ×1,3 : 6 048 tickets au lieu de 1 507.",
 ["delai-reponse", "geste-commercial", "fifo"]),
("delai-reponse", "Délai de réponse", "response time", "metier", S + "seuils.html",
 "Temps entre l'ouverture d'un ticket et la première réponse. Chaque heure d'attente pénalise le score de satisfaction (0,012 par heure, plafonné à 0,35).",
 "6,9 h en moyenne au régime de référence, 35,1 h avec une demande ×1,3, 80,7 h à ×1,45 " + REF + " : la file du service client hérite de la saturation de l'entrepôt.",
 ["ticket", "congestion", "non-linearite"]),
("geste-commercial", "Geste commercial", "goodwill refund", "metier", "",
 "Compensation financière accordée sans retour de marchandise pour apaiser un client mécontent.",
 "Un ticket pour retard donne lieu à un remboursement de 10 % de la valeur de la commande (<code>_customer_service</code>) ; un colis endommagé est remboursé en totalité, sans réexpédition modélisée.",
 ["ticket", "marge-op"]),
("chiffre-affaires", "Chiffre d'affaires", "revenue", "metier", "",
 "Ventes facturées. Dans le moteur, reconnu à l'expédition (<code>_carrier_pickup</code>), pas à la commande : une commande bloquée en entrepôt n'en produit pas.",
 "16,5 M ƒ sur 30 jours au régime de référence ; il plafonne autour de 18,5 M ƒ dès une demande ×1,15, car la préparation limite le débit (<code>r2_seuil</code>).",
 ["goulot", "marge-op"]),
("marge-op", "Marge opérationnelle", "operating margin", "metier", S + "local-global.html",
 "Résultat opérationnel rapporté au chiffre d'affaires. Le résultat retranche de la marge brute la logistique, le service client, le marketing, les remboursements, les commissions, la détention de stock et les coûts fixes.",
 "Objectif 8 %. Mesure : 4,06 % sur les 30 premiers jours " + REF + ", 6,28 % les 30 suivants ; −7,91 % au quatrième trimestre de l'année simulée, quand la clientèle perdue ne couvre plus les 155 000 ƒ de coûts fixes quotidiens.",
 ["chiffre-affaires", "cout-colis", "cout-detention", "second-ordre"]),
("incident", "Incident simulé", "simulated incident", "metier", S + "resilience.html",
 "Perturbation déclarée dans les paramètres (<code>incidents</code>) et confinée à la simulation : panne ou lenteur d'application, retard fournisseur, pic de demande, baisse de capacité, changement de règle, biais de prévision.",
 "Une grève portuaire de 6 jours sur Nordhalle et Kestrel fait perdre 3,0 points de marge avec z = 0,8, 1,1 point avec z = 2,5 (moyenne des graines 42 et 7, <code>r2_resilience</code>).",
 ["resilience", "cause-id", "marge-securite"]),
("interim", "Intérim", "temporary staff", "metier", S + "delais.html",
 "Renfort de préparateurs demandé quand la file dépasse un seuil, arrivé après un délai, moins productif (75 %) et plus coûteux (39 ƒ/h contre 28), et source d'erreurs supplémentaires.",
 "Sous une demande ×1,25, ponctualité 83,3 % avec un délai d'arrivée de 1 jour, 81,5 % avec 3 jours, 79,3 % sans intérim (<code>r2_delais</code>). Politique : <code>_temp_policy</code>.",
 ["delai", "absenteisme", "boucle-equilibrante"]),
("absenteisme", "Absentéisme", "absenteeism", "metier", "",
 "Part de l'effectif prévu absente un jour donné ; elle réduit la capacité de préparation et de réception sans réduire la masse salariale payée.",
 "Tirée chaque jour par entrepôt autour de 5 % (écart-type 2,5 points, borné à 30 %) dans <code>_day_start</code>.",
 ["utilisation", "interim"]),
("departement", "Département", "department", "metier", F + "critique-initiale.html",
 "Unité organisationnelle qui porte des décisions, des applications et des indicateurs. Chaque événement du journal est attribué à un département.",
 "Neuf départements : DG, COM, MKT, APR, LOG, SAV, RH, DSI, DATA. La logistique (LOG) suit l'utilisation et le coût par colis, l'approvisionnement (APR) les jours de stock.",
 ["optimisation-locale", "evenement"]),
("responsable-pilote", "Responsable à objectif", "rule-based manager", "metier", S + "goodhart.html",
 "Comportement de pilotage simulé : un département mesure périodiquement un indicateur et ajuste un levier pour l'approcher de sa cible (<code>_managers</code>, <code>_on_decision</code>).",
 "Un responsable logistique au coût vise 9,5 ƒ par colis alors que le coût réel est d'environ 18 ƒ : il réduit les effectifs chaque semaine jusqu'au plancher (levier 0,513), ponctualité 28,4 %, marge −8,7 % (<code>r_goodhart</code>).",
 ["goodhart", "optimisation-locale", "delai"]),

# ---------------------------------------------------------------- supply chain
("position-stock", "Position de stock", "inventory position", "supply-chain", S + "stocks-et-flux.html",
 "Stock physique − réservé + en commande − dû aux commandes en attente. C'est la quantité sur laquelle décide l'approvisionnement, pas le stock en rayon.",
 "Calculée dans <code>_replenish</code>. En fin de référence 30 jours : 40 506 unités en stock et 68 515 en commande, soit un pipeline 1,69 fois plus gros que le stock physique (<code>r2_little</code>).",
 ["order-up-to", "stock-flux", "pipeline"]),
("pipeline", "Stock en transit (pipeline)", "pipeline inventory", "supply-chain", S + "stocks-et-flux.html",
 "Marchandise commandée mais pas encore reçue. Invisible dans l'entrepôt, elle pèse pourtant sur les décisions et le capital.",
 "68 515 unités en commande contre 40 506 en stock physique à la fin de la référence 30 jours (<code>r2_little</code>).",
 ["position-stock", "demarrage-froid"]),
("stock-securite", "Stock de sécurité", "safety stock", "supply-chain", S + "resilience.html",
 "Quantité conservée au-delà de la demande prévue pendant le délai de réapprovisionnement, pour absorber l'incertitude : <code>z · σ · √(L + R)</code>.",
 "Dans Ostral, monter z de 0,8 à 2,5 améliore le taux de service (85,9 % → 94,6 %) sans dégrader la marge en temps calme (5,18 % → 5,67 %) : le coût du stock est sous-estimé par le modèle (<code>r2_resilience</code>).",
 ["facteur-z", "marge-securite", "cout-detention"]),
("facteur-z", "Facteur de sécurité z", "safety factor", "supply-chain", S + "resilience.html",
 "Multiplicateur de l'écart-type de la demande dans le stock de sécurité ; en loi normale, z = 1,65 correspond à environ 95 % de cycles sans rupture.",
 "Paramètre <code>safety_z</code> = 1,0 depuis le moteur 1.3.0 (1,65 auparavant), appliqué à la seule variabilité de la demande ; le risque de délai est couvert par une couverture en jours graduée par fournisseur (<code>safety_days</code> : 2 j pour les locaux, 10 à 12 j pour les importateurs). Levier <code>levers['z']</code> que les responsables APR et DG peuvent modifier (entre 0 et 3,5).",
 ["stock-securite", "responsable-pilote"]),
("periode-revue", "Période de revue", "review period", "supply-chain", "",
 "Intervalle entre deux examens des stocks. Plus il est long, plus la cible doit couvrir de jours.",
 "<code>review_period_days</code> = 1 : revue quotidienne à 7 h (<code>_step</code> → <code>_replenish</code>).",
 ["order-up-to", "delai-appro"]),
("delai-appro", "Délai d'approvisionnement", "lead time", "supply-chain", S + "delais.html",
 "Temps entre l'envoi d'une commande fournisseur et sa réception. Dans le moteur, tiré selon une loi log-normale autour du délai moyen, allongé en cas d'aléa de fiabilité, d'incident ou de capacité saturée.",
 "De 3 jours (Atelier Ferrand, local) à 14 jours (Nordhalle Textiles, import maritime, coefficient de variation 0,30). Voir <code>_send_po</code>.",
 ["lognormale", "fiabilite-fournisseur", "capacite-fournisseur"]),
("fiabilite-fournisseur", "Fiabilité fournisseur", "supplier reliability", "supply-chain", "",
 "Probabilité qu'une commande arrive sans aléa majeur ; sinon le délai est multiplié par 1,5 à 2.",
 "Kestrel Outdoor est le moins fiable (0,82), Atelier Ferrand le plus fiable (0,97).",
 ["delai-appro", "resilience"]),
("capacite-fournisseur", "Capacité fournisseur", "supplier capacity", "supply-chain", M,
 "Volume maximal qu'un fournisseur peut livrer par semaine ; au-delà, la commande glisse à la semaine suivante.",
 "De 15 000 (Lumio) à 22 000 unités par semaine (Nordhalle), multipliées par le facteur d'échelle du profil. L'oubli de cette mise à l'échelle figure au musée des erreurs.",
 ["delai-appro", "profil"]),
("moq", "Minimum de commande", "minimum order quantity, MOQ", "supply-chain", S + "seuils.html",
 "Quantité minimale (ou multiple) imposée par le fournisseur par ligne de commande. Elle rend les commandes irrégulières et contribue à l'effet coup de fouet.",
 "De 10 unités (Ferrand) à 50 (Lumio). Le MOQ n'est pas mis à l'échelle du profil : en « découverte » (échelle 0,15), il pèse relativement 6,7 fois plus.",
 ["coup-de-fouet", "profil", "order-up-to"]),
("order-up-to", "Politique de stock de base", "order-up-to / base-stock policy", "supply-chain", S + "boucles.html",
 "À chaque revue, commander l'écart entre une cible (prévision × (délai + revue) + stock de sécurité) et la position de stock. C'est une boucle équilibrante.",
 "Implémentée dans <code>_replenish</code>, avec un délai d'ajustement <code>adjust_days</code> (1 = l'écart est comblé en une fois) et un arrondi au MOQ.",
 ["boucle-equilibrante", "position-stock", "stock-securite", "coup-de-fouet"]),
("lissage-exponentiel", "Lissage exponentiel", "exponential smoothing", "supply-chain", S + "delais.html",
 "Prévision mise à jour par une fraction α de la dernière erreur : <code>f ← f + α·(x − f)</code>. Un α élevé réagit vite mais amplifie le bruit.",
 "α = 0,25 par défaut (<code>forecast_alpha</code>), mis à jour chaque soir dans <code>_day_end</code>. À α = 0,6, la variance des commandes fournisseurs atteint 22,6 fois celle de la demande (<code>r_bullwhip</code>).",
 ["coup-de-fouet", "delai"]),
("coup-de-fouet", "Effet coup de fouet", "bullwhip effect", "supply-chain", S + "delais.html",
 "Amplification de la variabilité quand on remonte la chaîne : les commandes passées aux fournisseurs varient davantage que la demande finale.",
 "Sur 60 jours, la variance des commandes fournisseurs vaut 9,2 fois celle de la demande ; 2,0 fois avec un ajustement sur 3 jours (mais taux de service 76,9 %), 22,6 fois avec α = 0,6 (<code>r_bullwhip</code>).",
 ["lissage-exponentiel", "moq", "order-up-to", "delai"]),
("bon-commande", "Commande fournisseur", "purchase order, PO", "supply-chain", "",
 "Ordre d'achat envoyé à un fournisseur pour un entrepôt ; identifiant <code>BC-</code>. Événements <code>replenishment.decided</code> → <code>po.sent</code> → (<code>po.delayed</code>) → <code>po.arrived</code> → <code>stock.received</code>.",
 "628 commandes fournisseurs sur la référence 30 jours (<code>r2_little</code>).",
 ["delai-appro", "reception", "cause-id"]),
("rupture", "Rupture de stock", "stockout", "supply-chain", S + "resilience.html",
 "Situation où le stock disponible (physique − réservé) ne couvre pas une demande. Elle se traduit ici par une mise en attente, pas par une vente perdue immédiate.",
 "Le compteur <code>stockout_skus</code> compte les références à disponible nul avec des quantités dues. Le moteur ne modélise ni substitution ni affichage « indisponible » sur le site.",
 ["backorder", "taux-service", "stock-securite"]),
("affectation", "Affectation (allocation)", "order allocation", "supply-chain", "",
 "Choix de l'entrepôt qui servira une commande et réservation de son stock. Dans Ostral, toute la commande va à un seul entrepôt, le premier de la liste de préférence de la zone qui couvre toutes les lignes.",
 "Une commande de Calmeterre essaie le dépôt urbain, puis Brévine, puis Port-Sauge (<code>allocation_preference</code>, <code>_allocate</code>).",
 ["backorder", "preparation"]),
("preparation", "Préparation de commandes", "order picking", "supply-chain", S + "goulots.html",
 "Prélèvement des articles en entrepôt. Capacité horaire = préparateurs × cadence × (1 − absentéisme), réduite par la congestion et les incidents ; file FIFO.",
 "Brévine : 7,4 préparateurs par équipe × 26 lignes/h. Utilisation sur 30 jours : 78,4 % à Brévine, 71,8 % à Port-Sauge, 68,4 % à Calmeterre " + REF + ". Voir <code>_pick</code>.",
 ["goulot", "utilisation", "erreur-preparation", "fifo"]),
("reception", "Réception", "goods receipt", "supply-chain", M,
 "Contrôle et mise en stock des arrivages fournisseurs et des retours clients, en unités de manutention (1 par ligne + 1 par tranche de 40 articles). Le stock ne devient disponible qu'après.",
 "Brévine : 2,4 réceptionnaires × 12 unités/h. Défaut relevé par la revue : tripler <code>receive_capacity</code> ne change pas le coût de personnel (216 653 ƒ dans les deux cas, <code>r_recv</code>).",
 ["preparation", "stock-flux"]),
("heure-coupure", "Heure de coupure", "carrier cut-off", "supply-chain", S + "seuils.html",
 "Heure limite d'enlèvement par le transporteur : un colis préparé une minute après part le lendemain, ce qui produit une discontinuité dans le délai.",
 "17 h à Brévine, 16 h à Port-Sauge, 18 h à Calmeterre (<code>carrier_cutoff_hour</code>, <code>_carrier_pickup</code>).",
 ["seuil", "non-linearite", "preparation"]),
("capacite-transport", "Capacité transporteur", "carrier capacity", "supply-chain", S + "goulots.html",
 "Nombre maximal de colis enlevés par jour et par entrepôt ; le reste attend l'enlèvement suivant.",
 "Messageries Ravel : 1 250 colis par jour à Brévine, 560 à Port-Sauge, 280 à Calmeterre. Sous une demande ×1,3, dès que la préparation est renforcée de 50 %, Port-Sauge atteint 98,6 % d'utilisation du transport (<code>r2_goulot</code>).",
 ["goulot", "heure-coupure"]),
("erreur-preparation", "Erreur de préparation", "picking error", "supply-chain", S + "seuils.html",
 "Mauvais article ou mauvaise quantité. Taux de base 0,6 % par ligne, majoré quand la file dépasse huit heures de capacité et quand des intérimaires travaillent.",
 "612 erreurs sur 30 jours au régime de référence, 909 avec une demande ×1,3 " + REF + ". Chaque erreur coûte un ticket, un retour et un remboursement partiel.",
 ["congestion", "ticket", "interim"]),
("congestion", "Congestion d'entrepôt", "warehouse congestion", "supply-chain", S + "seuils.html",
 "Perte de productivité due à l'encombrement. Dans le moteur, un effet de seuil : au-delà de 92 % de la capacité de stockage, la préparation perd 15 %.",
 "Port-Sauge atteint 121,6 % de sa capacité au deuxième mois (<code>r_base90</code>) : le moteur ne borne pas physiquement le stockage, il ne fait que ralentir.",
 ["seuil", "non-linearite", "preparation"]),
("cout-colis", "Coût par colis", "cost per parcel", "supply-chain", S + "goodhart.html",
 "Coût logistique (transport + préparation + réception + intérim) divisé par le nombre de colis expédiés.",
 "Environ 18,1 ƒ entre les jours 30 et 60, alors que la cible par défaut du responsable logistique « coût » est 9,5 ƒ (<code>r_goodhart</code>) : une cible inatteignable déclenche des coupes sans fin.",
 ["goodhart", "responsable-pilote", "marge-op"]),
("cout-detention", "Coût de détention", "holding cost", "supply-chain", S + "resilience.html",
 "Coût annuel de possession du stock (capital immobilisé, assurance, obsolescence), exprimé en fraction de sa valeur.",
 "10 % par an (<code>HOLDING_RATE_YEAR</code>), bas pour la distribution ; c'est l'une des raisons pour lesquelles un stock de sécurité élevé ne coûte presque rien dans le modèle.",
 ["stock-securite", "jours-stock"]),
("jours-stock", "Jours de stock", "days of inventory", "supply-chain", S + "stocks-et-flux.html",
 "Valeur du stock physique divisée par le coût des ventes quotidien moyen (7 derniers jours).",
 "Objectif « au plus 15 jours ». Mesure : 4,2 jours à la fin de la référence 30 jours " + REF + " ; l'objectif est donc trivialement tenu, et le responsable APR « stock » ne décide jamais rien (0 décision, <code>r_goodhart</code>).",
 ["stock-flux", "cout-detention", "kpi"]),
("abc", "Classe ABC", "ABC classification", "supply-chain", "",
 "Classement des références par popularité : A = les 20 % les plus vendues, B = jusqu'à 50 %, C = le reste.",
 "Le dépôt urbain de Calmeterre ne stocke que les classes A et B (<code>assortment: top</code>, <code>_build_warehouses</code>).",
 ["affectation"]),
("saisonnalite", "Saisonnalité", "seasonality", "supply-chain", S + "second-ordre.html",
 "Variation régulière de la demande selon la période de l'année, propre à chaque catégorie.",
 "Jardin culmine fin avril, plein air mi-juillet, cadeaux en décembre (<code>season_factor</code>). Sur un an, la ponctualité trimestrielle tombe à 62,3 % puis 64,4 % aux deuxième et troisième trimestres (<code>r2_an</code>).",
 ["regime-etabli", "goulot"]),

# ---------------------------------------------------------------- data
("journal-evenements", "Journal d'événements", "event log", "data", F + "vision-et-architecture.html",
 "Suite ordonnée et immuable de tout ce qui s'est passé, chaque entrée portant date, type, entité, département, application, cause et données. Source de vérité dont tout le reste est dérivé.",
 "259 330 événements pour 30 jours standard, 3 472 414 pour 365 jours (<code>r2_an</code>) ; exporté dans <code>truth/events.parquet</code>.",
 ["evenement", "cause-id", "verite"]),
("evenement", "Événement", "event", "data", F + "vision-et-architecture.html",
 "Fait daté et nommé au passé : <code>(event_id, ts_min, type, entity, entity_id, dept, app, cause_id, data)</code> (CONTRATS §3).",
 "<code>order.picked</code> émis par <code>_pick</code> : département LOG, application WMS, cause = l'événement <code>order.allocated</code> de la même commande.",
 ["journal-evenements", "cause-id"]),
("cause-id", "Cause d'un événement", "cause_id", "data", M,
 "Identifiant de l'événement qui a provoqué celui-ci. Il permet de remonter une chaîne causale ; <code>emit</code> garantit qu'un effet n'est jamais horodaté avant sa cause.",
 "Une livraison en retard → un ticket → un remboursement : chaque maillon pointe vers le précédent. Le test <code>test_causalite</code> le vérifie.",
 ["evenement", "invariant", "lignage"]),
("verite", "Vérité du simulateur", "ground truth", "data", F + "vision-et-architecture.html",
 "Ce qui s'est réellement passé dans la simulation (<code>runs/&lt;id&gt;/truth/</code>). La plateforme data ne la lit que pour fabriquer des systèmes sources imparfaits et pour se réconcilier.",
 "Sur 30 jours : 6,4 Mo de Parquet (événements, commandes, lignes, stocks…). C'est ce qui permet de mesurer l'écart entre un KPI calculé et la réalité.",
 ["systeme-source", "reconciliation"]),
("systeme-source", "Système source", "source system", "data", F + "vision-et-architecture.html",
 "Application opérationnelle d'où proviennent les données, avec ses formats, ses retards et ses défauts. Dans Data Factory, fabriquée à partir de la vérité.",
 "OMS (PostgreSQL simulé), WMS, ERP, CRM (API REST simulée), TMS (fichiers transporteur), Helpdesk (export CSV), d'après <code>applications</code> de company.yaml.",
 ["ingestion", "verite", "oms"]),
("ingestion", "Ingestion", "ingestion", "data", "",
 "Chargement des données des sources vers la plateforme : initial, incrémental ou par capture de changements, avec gestion des reprises et des doublons.",
 "Prévue par le mandat pour les six sources d'Ostral ; propriété d'A3 (<code>src/datafactory/platform/</code>).",
 ["cdc", "incremental", "idempotence"]),
("cdc", "Capture des changements", "change data capture, CDC", "data", "",
 "Lecture des modifications (insertion, mise à jour, suppression) d'une base source à partir de son journal, au lieu de recopier les tables.",
 "Une commande passe par <code>created</code>, <code>allocated</code>, <code>shipped</code>… : en CDC, la plateforme reçoit chaque transition de l'OMS plutôt qu'un instantané quotidien.",
 ["ingestion", "incremental", "scd"]),
("incremental", "Chargement incrémental", "incremental load", "data", "",
 "Ne charger que ce qui a changé depuis le dernier passage, à l'aide d'un marqueur (date de modification, identifiant croissant).",
 "Les identifiants d'événements croissent strictement : <code>/api/sim/events?since=&lt;event_id&gt;</code> est un chargement incrémental par marqueur.",
 ["ingestion", "idempotence", "evenement-tardif"]),
("evenement-tardif", "Événement tardif", "late-arriving data", "data", "",
 "Donnée qui arrive dans la plateforme après la période à laquelle elle se rapporte ; un calcul déjà publié devient faux.",
 "Figure dans le laboratoire des incidents data du mandat. Dans la vérité, un ticket est daté jusqu'à 30 h après la livraison (<code>_post_delivery</code>).",
 ["incremental", "fraicheur"]),
("couche-brute", "Couche brute", "raw / bronze layer", "data", F + "vision-et-architecture.html",
 "Copie fidèle des données reçues, défauts compris, jamais corrigée. Elle permet de rejouer les transformations.",
 "Premier étage de la plateforme prévue (CONTRATS §8, <code>/api/platform/build</code>).",
 ["couche-historisee", "lignage"]),
("couche-historisee", "Couche historisée", "historized layer", "data", "",
 "Conservation de toutes les versions successives d'un enregistrement, avec ses dates de validité.",
 "Permet de savoir quelle était l'adresse, le segment ou le statut d'une commande à une date donnée.",
 ["scd", "couche-brute"]),
("couche-standardisee", "Couche standardisée", "standardized / silver layer", "data", "",
 "Données nettoyées et normalisées : types, unités, fuseaux, doublons, référentiels communs.",
 "Les incidents data prévus (unité, fuseau, doublons) doivent être corrigés ici, pas dans les tableaux de bord.",
 ["qualite", "couche-metier"]),
("couche-metier", "Couche métier", "business / gold layer", "data", "",
 "Modèle orienté usage : faits, dimensions, agrégats et KPI avec leurs définitions.",
 "La ponctualité publiée à la direction y est calculée, puis doit être réconciliée avec <code>truth/daily.parquet</code>.",
 ["fait", "dimension", "kpi", "reconciliation"]),
("scd", "Dimension à évolution lente", "slowly changing dimension, SCD", "data", "",
 "Technique de conservation de l'historique d'une dimension ; le type 2 ajoute une ligne par changement avec dates de validité.",
 "Un client qui change de segment ou un produit dont le prix change : sans SCD 2, l'analyse rétroactive réécrit le passé.",
 ["dimension", "couche-historisee"]),
("fait", "Table de faits", "fact table", "data", "",
 "Table de mesures à un grain défini (une ligne par commande, par ligne de commande, par mouvement…) reliée à des dimensions.",
 "Grain « ligne de commande » : <code>order_lines</code> (sku, qty, unit_price, unit_cost), 615 ko de Parquet sur 30 jours.",
 ["dimension", "couche-metier"]),
("dimension", "Dimension", "dimension", "data", "",
 "Table descriptive qui sert d'axe d'analyse : client, produit, entrepôt, date, canal.",
 "<code>products</code> (catégorie, fournisseur, classe ABC), <code>warehouses</code>, <code>customers</code> (segment, zone, canal).",
 ["fait", "scd"]),
("lignage", "Lignage", "data lineage", "data", F + "vision-et-architecture.html",
 "Graphe qui relie chaque donnée à celles dont elle est issue et aux traitements qui l'ont produite.",
 "Objectif du mandat : descendre d'un KPI présenté à la direction jusqu'aux enregistrements sources et aux <code>event_id</code> (<code>/api/platform/{run_id}/kpi/{kpi_id}/trace</code>).",
 ["cause-id", "catalogue", "kpi"]),
("catalogue", "Catalogue de données", "data catalog", "data", "",
 "Inventaire des jeux de données : description, propriétaire, schéma, fraîcheur, qualité, dépendances.",
 "Exposé par <code>/api/platform/{run_id}/catalog</code> (A3).",
 ["dictionnaire", "lignage", "gouvernance"]),
("dictionnaire", "Dictionnaire de données", "data dictionary", "data", "",
 "Définition de chaque champ : signification, type, unité, valeurs possibles, règle de calcul.",
 "Exemple : <code>ts_min</code> = minutes depuis minuit de <code>start_date</code> (2026-03-02).",
 ["catalogue", "kpi"]),
("gouvernance", "Gouvernance des données", "data governance", "data", "",
 "Ensemble des règles et responsabilités qui garantissent qu'une donnée est définie, possédée, contrôlée et digne de confiance.",
 "Dans company.yaml, le DWH et la BI appartiennent au département DATA, les applications transactionnelles à la DSI.",
 ["catalogue", "qualite"]),
("fraicheur", "Fraîcheur", "freshness", "data", "",
 "Écart entre l'instant présent et la date de la donnée la plus récente disponible.",
 "KPI du département DATA (<code>freshness</code>). Une panne de l'export CSV du Helpdesk dégraderait la fraîcheur des indicateurs SAV.",
 ["qualite", "evenement-tardif", "observabilite"]),
("qualite", "Qualité des données", "data quality", "data", "",
 "Mesure de la conformité des données à des règles explicites : complétude, unicité, validité, cohérence, exactitude.",
 "KPI <code>quality_score</code> du département DATA ; les contrôles sont exposés par <code>/api/platform/{run_id}/quality</code>.",
 ["fraicheur", "reconciliation"]),
("reconciliation", "Réconciliation", "reconciliation", "data", "",
 "Comparaison d'un chiffre calculé avec une référence indépendante pour détecter un écart.",
 "<code>test_indicateurs_reconcilies_avec_evenements</code> recompte les livraisons et la ponctualité à partir des événements et les compare au tableau quotidien.",
 ["verite", "kpi", "invariant"]),
("kpi", "Indicateur clé", "key performance indicator, KPI", "data", S + "goodhart.html",
 "Mesure choisie pour piloter ; elle n'a de sens qu'avec une définition, une source, un grain, une période et un propriétaire.",
 "La ponctualité, le taux de service et la satisfaction sont trois KPI qui peuvent diverger : avec le moteur 1.0.0, sur 90 jours, la satisfaction montait pendant que la ponctualité baissait (<code>r_base90</code>), un défaut de calibrage corrigé en 1.2.0 (musée des erreurs, pièce 11).",
 ["otd", "goodhart", "lignage"]),
("echantillonnage", "Biais d'échantillonnage", "sampling bias", "data", S + "modeles-mentaux.html",
 "Écart systématique dû à un échantillon qui ne représente pas la population.",
 "La satisfaction publiée moyenne les 300 premiers clients de chaque liste, surtout des clients anciens : 0,8148 contre 0,8063 sur tous les clients actifs au jour 90 (<code>r_base90</code>).",
 ["satisfaction", "kpi"]),

# ---------------------------------------------------------------- architecture
("parquet", "Parquet", "Apache Parquet", "architecture", F + "vision-et-architecture.html",
 "Format de fichier en colonnes, compressé et typé, lisible par DuckDB, Polars, Spark.",
 "La vérité d'un run de 30 jours tient en 6,4 Mo de Parquet, quand l'instantané Python de la même simulation pèse 52 Mo.",
 ["duckdb", "polars", "instantane"]),
("duckdb", "DuckDB", "DuckDB", "architecture", F + "alternatives.html",
 "Moteur SQL analytique embarqué (une bibliothèque, pas un serveur), en colonnes et vectorisé.",
 "Support de la plateforme data retenue (ADR-001). Une question d'expérience : à partir de quel volume Spark le dépasse-t-il sur cette machine ?",
 ["parquet", "polars"]),
("polars", "Polars", "Polars", "architecture", "",
 "Bibliothèque de tableaux de données en colonnes, écrite en Rust, pour Python.",
 "<code>export.py</code> construit les tables de vérité avec Polars et les écrit en Parquet.",
 ["parquet", "duckdb"]),
("fastapi", "FastAPI", "FastAPI", "architecture", F + "vision-et-architecture.html",
 "Cadre Python de services web typés.",
 "Une seule application, <code>datafactory.api.app:app</code>, sur 127.0.0.1:8470, jamais exposée (CONTRATS §5).",
 ["observabilite"]),
("adr", "Décision d'architecture (ADR)", "architecture decision record", "architecture", F + "alternatives.html",
 "Document court qui fixe une décision : contexte, choix, conséquences, alternatives écartées.",
 "ADR-001 retient le noyau déterministe et une plateforme en couches ; ADR-002 fixe le modèle de simulation (<code>docs/decisions/</code>).",
 ["jumeau", "duckdb"]),
("idempotence", "Idempotence", "idempotency", "architecture", "",
 "Propriété d'une opération qui produit le même résultat qu'on l'exécute une ou plusieurs fois.",
 "Reconstruire la plateforme deux fois sur le même run doit donner les mêmes tables ; recharger un lot d'ingestion ne doit pas dupliquer les commandes.",
 ["ingestion", "reproductibilite"]),
("observabilite", "Observabilité", "observability", "architecture", F + "vision-et-architecture.html",
 "Capacité à comprendre l'état interne d'un système à partir de ce qu'il émet : journaux, métriques, traces.",
 "Le centre de contrôle doit montrer l'horloge, les files, les traitements et les ressources. Mesure : une simulation standard de 30 jours prend 8,4 s et 756 Mo de mémoire sur cette machine.",
 ["fraicheur", "journal-evenements"]),
("jumeau", "Jumeau numérique", "digital twin", "architecture", F + "critique-initiale.html",
 "Représentation vivante d'un système, synchronisée avec lui. Ici, une carte d'Ostral animée uniquement par les événements réels du simulateur.",
 "Cinq niveaux de zoom prévus : entreprise, départements, processus, applications, données et événements (MANDAT).",
 ["journal-evenements", "modele-mental"]),
("format-entreprise", "Format déclaratif d'entreprise", "company format", "architecture", F + "alternatives.html",
 "Description d'une entreprise en données (<code>datafactory.company/1</code>) plutôt qu'en code : zones, entrepôts, fournisseurs, segments, canaux, départements, applications.",
 "<code>companies/ostral/company.yaml</code>, 152 lignes. Un autre secteur s'écrirait sans toucher au moteur, tant qu'il en partage les mécanismes.",
 ["jumeau", "adr"]),
("oms", "OMS (gestion des commandes)", "order management system", "architecture", "",
 "Application qui reçoit, valide et suit les commandes.",
 "Émet <code>order.created</code>, <code>validated</code>, <code>rejected</code>, <code>cancelled</code> ; base PostgreSQL simulée. Son indisponibilité fait perdre la demande (<code>demand.lost</code>), sans report.",
 ["wms", "crm", "systeme-source"]),
("wms", "WMS (gestion d'entrepôt)", "warehouse management system", "architecture", M,
 "Application qui pilote réservations, réceptions et préparations en entrepôt.",
 "En panne, elle arrête réception et préparation (<code>_pick</code>, <code>_receive</code>) ; le test <code>test_incident_wms_arrete_la_preparation</code> le vérifie.",
 ["oms", "tms", "preparation"]),
("erp", "ERP (progiciel de gestion)", "enterprise resource planning", "architecture", "",
 "Progiciel qui porte achats, finance et ressources humaines.",
 "Émet les décisions de réapprovisionnement et les commandes fournisseurs ; en panne, <code>_replenish</code> ne commande plus rien.",
 ["bon-commande", "wms"]),
("crm", "CRM (relation client)", "customer relationship management", "architecture", "",
 "Application qui gère les clients, leurs segments et les campagnes.",
 "SaaS accessible par une API REST simulée ; émet <code>customer.acquired</code>, <code>customer.churned</code>, <code>campaign.*</code>.",
 ["oms", "campagne"]),
("tms", "TMS (transport)", "transport management system", "architecture", "",
 "Application qui organise expéditions, étiquettes et suivi des livraisons.",
 "En panne, l'enlèvement n'a pas lieu et un événement <code>shipment.missed_pickup</code> est émis (<code>_carrier_pickup</code>).",
 ["capacite-transport", "wms"]),
("helpdesk", "Helpdesk (service client)", "helpdesk", "architecture", "",
 "Outil de gestion des tickets de réclamation.",
 "Identifiant HDK, SaaS exporté en CSV ; 6 conseillers de 8 h à 19 h du lundi au samedi, 3,2 tickets par conseiller et par heure.",
 ["ticket", "delai-reponse"]),
("dwh", "Entrepôt de données", "data warehouse", "architecture", "",
 "Base analytique qui intègre les données des sources pour l'analyse.",
 "Application DWH (DuckDB + Parquet), propriété du département DATA, alimentée par l'OMS, le WMS, l'ERP, le CRM, le TMS et le Helpdesk.",
 ["duckdb", "bi", "couche-metier"]),
("bi", "Informatique décisionnelle (BI)", "business intelligence", "architecture", "",
 "Restitution des indicateurs aux décideurs : tableaux de bord, rapports.",
 "Seule application de la direction générale ; les décisions des responsables simulés sont attribuées à l'application BI.",
 ["dwh", "kpi"]),

# ---------------------------------------------------------------- simulation
("instantane", "Instantané", "snapshot", "simulation", "",
 "Copie complète de l'état d'une simulation, qui permet de la reprendre exactement là où elle s'était arrêtée.",
 "<code>snapshot()</code> sérialise l'objet par pickle : 52 Mo pour 30 jours standard. <code>test_reprise_equivalente_a_execution_continue</code> vérifie que reprendre équivaut à ne pas s'arrêter.",
 ["branche", "reproductibilite"]),
("branche", "Branche de scénario", "branch", "simulation", "",
 "Copie de l'état courant dont on modifie les paramètres pour la suite, afin de comparer deux futurs à partir d'un même passé.",
 "<code>branch({'demand_multiplier': 1.3})</code> au jour 4 : la branche produit plus de commandes que l'original sur les jours suivants (<code>test_branche</code>).",
 ["instantane", "nac"]),
("graine", "Graine", "random seed", "simulation", "",
 "Nombre qui initialise le générateur pseudo-aléatoire ; à graine égale, tirages identiques.",
 "Graine 42 par défaut. La ponctualité sur 30 jours varie de 90,2 % à 92,2 % entre les graines 1 à 5 : un écart plus petit entre deux scénarios ne prouve rien.",
 ["reproductibilite", "replication", "flux-aleatoire"]),
("flux-aleatoire", "Flux aléatoire indépendant", "random stream", "simulation", "",
 "Générateur dédié à un domaine, issu de la même graine, pour que les tirages d'un domaine ne décalent pas ceux des autres.",
 "Six flux : demande, opérations, approvisionnement, service, clients, pilotage (<code>SeedSequence(seed).spawn(6)</code>).",
 ["nac", "graine"]),
("nac", "Nombres aléatoires communs", "common random numbers", "simulation", S + "modeles-mentaux.html",
 "Technique de comparaison qui soumet deux scénarios aux mêmes tirages pour que l'écart mesuré vienne du changement, pas du hasard.",
 "Tenue seulement jusqu'à la première rétroaction : avec −20 % de préparation à Brévine, les commandes quotidiennes divergent dès le jour 3 (1 368 contre 1 372, <code>r_crn</code>), car la satisfaction modifie le nombre de tirages consommés.",
 ["flux-aleatoire", "replication", "boucle-renforcante"]),
("empreinte", "Empreinte", "fingerprint / digest", "simulation", "",
 "Hachage qui identifie un scénario (paramètres + version du moteur) ou le contenu exact d'un journal d'événements.",
 "<code>params_fingerprint</code> (12 caractères) nomme le scénario ; <code>events_digest</code> (16 caractères) prouve que deux exécutions ont produit exactement les mêmes événements.",
 ["reproductibilite", "graine"]),
("reproductibilite", "Reproductibilité", "reproducibility", "simulation", M,
 "Propriété d'un calcul qui redonne exactement le même résultat à partir des mêmes entrées.",
 "Une simulation est une fonction déterministe de (version du moteur, company.yaml, paramètres, graine) ; <code>test_reproductible</code> compare les empreintes de deux exécutions.",
 ["empreinte", "graine", "invariant"]),
("invariant", "Invariant", "invariant", "simulation", M,
 "Propriété qui doit rester vraie à tout instant ; si elle est violée, le modèle ment.",
 "Conservation du stock (somme des mouvements = stock physique), réservé = commandes non expédiées, causalité, chronologie des commandes (<code>tests/test_engine.py</code>).",
 ["reproductibilite", "reconciliation", "cause-id"]),
("poisson", "Processus de Poisson", "Poisson process", "simulation", "",
 "Modèle d'arrivées indépendantes à un taux moyen donné ; le nombre d'arrivées par intervalle suit une loi de Poisson.",
 "Chaque heure, pour chaque couple segment × zone, le nombre de commandes est tiré selon un taux qui combine clients actifs, fréquence, jour, heure, saison, campagnes et incidents (<code>_demand</code>).",
 ["pas-horaire", "lognormale"]),
("lognormale", "Loi log-normale", "lognormal distribution", "simulation", "",
 "Loi d'une variable dont le logarithme est normal : toujours positive, asymétrique, avec une queue de retards longs.",
 "Délai fournisseur tiré autour du délai moyen avec le coefficient de variation du fournisseur (0,40 pour Kestrel), dans <code>_send_po</code>.",
 ["delai-appro", "poisson"]),
("pas-horaire", "Pas horaire", "fixed time step", "simulation", "",
 "Avancement du temps par incréments fixes d'une heure, pendant lesquels les capacités sont consommées.",
 "<code>_step</code> traite dans l'ordre : incidents, demande, échéancier, réception, préparation, enlèvement, service client, approvisionnement (7 h).",
 ["echeancier", "preparation"]),
("echeancier", "Échéancier d'événements discrets", "discrete-event scheduler", "simulation", "",
 "File de priorité d'événements futurs datés, dépilés quand leur heure arrive.",
 "<code>heapq</code> : arrivées fournisseurs, livraisons, retours, tickets, décisions différées, arrivée des intérimaires (<code>schedule</code>).",
 ["pas-horaire", "delai"]),
("replication", "Réplication", "replication", "simulation", S + "modeles-mentaux.html",
 "Répétition d'une expérience avec des graines différentes pour estimer la dispersion due au hasard.",
 "Les moyennes de la courbe de saturation utilisent deux graines (42 et 7) ; à demande ×1,25, elles donnent 79,3 % et 61,6 % de ponctualité : une seule graine aurait trompé (<code>r2_seuil</code>).",
 ["intervalle-confiance", "graine", "nac"]),
("intervalle-confiance", "Intervalle de confiance", "confidence interval", "simulation", "",
 "Plage qui contient la vraie moyenne avec une probabilité donnée (95 % en général), estimée à partir des réplications.",
 "Le contrat du laboratoire prévoit des résumés <code>{mean, ci95}</code> (CONTRATS §8).",
 ["replication"]),
("regime-etabli", "Régime établi", "steady state", "simulation", S + "stocks-et-flux.html",
 "État où les grandeurs fluctuent autour de valeurs stables. Ostral n'y est jamais vraiment : la saisonnalité déplace la demande.",
 "La ponctualité hebdomadaire passe de 98,1 % (semaine 1) à 85,0 % (semaine 12) à paramètres constants (<code>r_base90</code>).",
 ["demarrage-froid", "saisonnalite"]),
("demarrage-froid", "Démarrage à froid", "cold start / warm-up bias", "simulation", M,
 "Biais des premières périodes d'une simulation partie d'un état vide ou artificiel.",
 "Sans commandes fournisseurs déjà en route au démarrage (<code>_initial_pipeline</code>), Ostral subissait une rupture artificielle ; la première semaine reste atypique (98,1 % de ponctualité, marge −3,3 %, <code>r_promo</code>).",
 ["regime-etabli", "pipeline"]),
("profil", "Profil d'usage", "usage profile", "simulation", F + "vision-et-architecture.html",
 "Taille de la simulation (échelle de clientèle et des capacités, nombre de références).",
 "Découverte (échelle 0,15) : 30 jours en 1,1 s et 80 Mo, mais ponctualité 78,1 % contre 92 % en standard et réponse SAV 22,5 h contre 6,9 h : l'échelle change la dynamique (MOQ fixes, petits effectifs).",
 ["moq", "capacite-fournisseur", "modele-mental"]),
("vie-commande", "Vie d'une commande", "order lifecycle", "simulation", "",
 "Chronologie complète d'une commande : créée, validée, affectée (ou en attente), préparée, expédiée, livrée, puis éventuellement réclamée, retournée, remboursée.",
 "Délai moyen entre création et livraison : 2,56 jours sur la référence (commandes créées après le jour 10, <code>r2_little</code>).",
 ["evenement", "cause-id", "loi-little"]),

# ---------------------------------------------------------------- systémique
("boucle-renforcante", "Boucle renforçante", "reinforcing loop", "systemique", S + "boucles.html",
 "Chaîne causale fermée qui amplifie un écart : une hausse entraîne une hausse (cercle vertueux ou vicieux).",
 "Satisfaction → bouche-à-oreille <code>(sat/0,75)²</code> → acquisition → plus de clients → plus de charge → retards → satisfaction. Sur un an, la clientèle passe de 99 810 à 92 171.",
 ["boucle-equilibrante", "satisfaction", "acquisition"]),
("boucle-equilibrante", "Boucle équilibrante", "balancing loop", "systemique", S + "boucles.html",
 "Chaîne causale fermée qui ramène un système vers une cible : un écart déclenche une action qui le réduit.",
 "Réapprovisionnement : la position de stock baisse sous la cible, une commande fournisseur la ramène (<code>_replenish</code>). Intérim : la file dépasse le seuil, des renforts arrivent.",
 ["boucle-renforcante", "order-up-to", "delai"]),
("stock-flux", "Stock et flux", "stocks and flows", "systemique", S + "stocks-et-flux.html",
 "Un stock est une accumulation mesurable à un instant ; un flux le modifie par unité de temps. Seuls les flux agissent sur un stock, et il change plus lentement qu'eux.",
 "Stock physique : 21 368 unités au départ + 277 050 reçues − 258 973 expédiées + retours = 40 506 au jour 30 (<code>r2_little</code>).",
 ["position-stock", "loi-little", "jours-stock"]),
("loi-little", "Loi de Little", "Little's law", "systemique", S + "stocks-et-flux.html",
 "En régime stable, en-cours moyen = débit × temps de séjour moyen. Elle relie trois grandeurs qu'on croit souvent indépendantes.",
 "Débit de préparation ≈ 1 330 commandes par jour, attente moyenne entre affectation et préparation 0,344 jour : environ 460 commandes en file en moyenne (<code>r2_little</code>).",
 ["stock-flux", "fifo", "goulot"]),
("fifo", "File premier entré, premier servi", "FIFO queue", "systemique", S + "goulots.html",
 "Discipline de file où l'on sert dans l'ordre d'arrivée, sans priorité.",
 "Préparation, réception et service client sont des files FIFO (<code>deque</code>) : une commande professionnelle urgente attend derrière les autres.",
 ["loi-little", "goulot"]),
("goulot", "Goulot d'étranglement", "bottleneck", "systemique", S + "goulots.html",
 "Ressource dont la capacité limite le débit de tout le système ; améliorer ailleurs ne sert à rien.",
 "Sous une demande ×1,3, la préparation est saturée (utilisation 100 %, ponctualité 58,8 %) ; +50 % de préparation : 82,6 %, et le goulot passe au transport (Port-Sauge 98,6 %) ; +40 % de transport : 86,3 %, et il passe à l'approvisionnement (taux de service 78,3 %) (<code>r2_goulot</code>).",
 ["utilisation", "theorie-contraintes", "capacite-transport"]),
("theorie-contraintes", "Théorie des contraintes", "theory of constraints", "systemique", S + "goulots.html",
 "Méthode de pilotage : identifier la contrainte, l'exploiter pleinement, y subordonner le reste, l'élever, puis recommencer car elle se déplace.",
 "Le chiffre d'affaires plafonne à environ 18,5 M ƒ sur 30 jours dès une demande ×1,15 : la demande supplémentaire ne franchit pas la préparation (<code>r2_seuil</code>).",
 ["goulot", "utilisation"]),
("utilisation", "Taux d'utilisation", "utilization", "systemique", S + "seuils.html",
 "Part de la capacité effectivement consommée. Au-delà d'environ 85 %, les files et les délais croissent de façon explosive.",
 "Brévine à 78,4 % en référence, 92,8 % sous une demande ×1,15, 97,2 % sous ×1,3 ; la ponctualité passe de 92 % à 81 % puis 59 % " + REF + ".",
 ["non-linearite", "goulot", "congestion"]),
("delai", "Délai (retard de rétroaction)", "delay", "systemique", S + "delais.html",
 "Temps entre une action et son effet, ou entre un fait et sa perception. Un délai dans une boucle équilibrante produit des dépassements et des oscillations.",
 "Une direction générale qui arbitre avec 7 jours de retard plutôt qu'aucun : ponctualité 56,9 % contre 70,0 % sous une demande ×1,2, jours 20 à 60 (<code>r2_delais</code>).",
 ["boucle-equilibrante", "coup-de-fouet", "interim"]),
("non-linearite", "Non-linéarité", "non-linearity", "systemique", S + "seuils.html",
 "Relation où l'effet n'est pas proportionnel à la cause : doubler l'entrée ne double pas la sortie.",
 "Ponctualité moyenne (graines 42 et 7) : 91,7 % à demande ×1,0 ; 89,1 % à ×1,1 ; 78,4 % à ×1,15 ; 56,8 % à ×1,3. Les 5 derniers points de demande coûtent 11 points de ponctualité (<code>r2_seuil</code>).",
 ["seuil", "utilisation"]),
("seuil", "Seuil (effet de)", "threshold", "systemique", S + "seuils.html",
 "Valeur au-delà de laquelle le comportement change de nature.",
 "Congestion à 92 % de la capacité de stockage (−15 % de préparation), pression de file au-delà de huit heures de capacité (erreurs en hausse), heure de coupure transporteur, satisfaction 0,80 au-dessus de laquelle la probabilité de commander ne bouge plus (0,75 avant le moteur 1.2.0).",
 ["non-linearite", "congestion", "heure-coupure", "satisfaction"]),
("second-ordre", "Effet de second ordre", "second-order effect", "systemique", S + "second-ordre.html",
 "Conséquence indirecte d'une décision, qui passe par un autre mécanisme, souvent avec retard et ailleurs.",
 "Sur un an, la crise de service des deuxième et troisième trimestres (ponctualité 62-64 %) devient une crise de marge au quatrième (−7,9 %) alors que la ponctualité est revenue à 88,5 % : la clientèle perdue ne revient pas (<code>r2_an</code>).",
 ["attrition", "delai", "campagne"]),
("optimisation-locale", "Optimisation locale", "local optimization", "systemique", S + "local-global.html",
 "Amélioration de l'indicateur d'une partie au détriment du tout.",
 "Responsable logistique au coût : le levier de préparation descend à 0,513, la ponctualité à 28,4 %, la marge globale à −8,7 %, et même le coût par colis monte (18,31 ƒ contre 18,09) (<code>r_goodhart</code>).",
 ["goodhart", "responsable-pilote", "marge-op"]),
("goodhart", "Loi de Goodhart", "Goodhart's law", "systemique", S + "goodhart.html",
 "« Quand une mesure devient une cible, elle cesse d'être une bonne mesure » : les acteurs optimisent l'indicateur, plus ce qu'il était censé refléter.",
 "La ponctualité ne compte que les commandes livrées : une politique qui retient les commandes en attente l'améliore sans servir mieux. La cible de coût par colis (9,5 ƒ) est inatteignable dans le modèle (≈ 18 ƒ) : l'expérience doit l'afficher.",
 ["kpi", "optimisation-locale", "otd"]),
("resilience", "Résilience", "resilience", "systemique", S + "resilience.html",
 "Capacité à absorber un choc et à retrouver un fonctionnement acceptable ; elle se paie en marges inutilisées la plupart du temps.",
 "Grève portuaire de 6 jours : marge −3,0 points avec z = 0,8, −1,1 point avec z = 2,5. Limite : dans le modèle, la marge de sécurité ne coûte presque rien en temps calme, l'arbitrage efficacité/résilience y est donc sous-représenté (<code>r2_resilience</code>).",
 ["marge-securite", "stock-securite", "incident"]),
("marge-securite", "Marge de sécurité", "buffer / slack", "systemique", S + "resilience.html",
 "Capacité ou stock gardés en réserve : stock de sécurité, effectifs non saturés, délai promis supérieur au délai réel.",
 "L'utilisation de 68 % à 78 % des entrepôts en régime de référence est une marge : consommée par 15 % de demande en plus, elle fait passer la ponctualité sous 80 %.",
 ["resilience", "utilisation", "stock-securite"]),
("modele-mental", "Modèle mental", "mental model", "systemique", S + "modeles-mentaux.html",
 "Représentation simplifiée, souvent implicite, qu'une personne se fait d'un système et qui guide ses décisions.",
 "« Une promotion rapporte » : dans Ostral, une campagne ajoute 54 % de commandes pendant une semaine mais seulement 7 % de chiffre d'affaires sur cette semaine et 80 % de tickets en plus sur 35 jours. Le moteur lui-même ignore le creux d'après promotion : c'est un modèle aussi.",
 ["modele", "jumeau", "campagne"]),
("modele", "Modèle (et ses limites)", "model", "systemique", S + "modeles-mentaux.html",
 "Représentation délibérément incomplète d'un système, utile pour une question donnée. Sa validité se juge à cette question, pas à sa ressemblance avec le réel.",
 "Le moteur n'a ni prix dynamiques, ni concurrence, ni trésorerie, ni limite physique de stockage : il n'enseigne rien sur ces mécanismes, et le dit (revue critique du modèle).",
 ["modele-mental", "nac", "profil"]),
]


def esc_attr(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def strip_tags(s):
    import re
    return re.sub(r"<[^>]+>", "", s)


DOM = {
    "metier": "Métier",
    "supply-chain": "Supply chain",
    "data": "Données",
    "architecture": "Architecture",
    "simulation": "Simulation",
    "systemique": "Systémique",
}

labels = {t[0]: t[1] for t in T}
assert len(labels) == len(T), "slugs en double"

arts = []
for slug, lab, en, dom, lec, d, o, rel in sorted(T, key=lambda t: __import__("unicodedata").normalize("NFD", t[1]).lower()):
    enh = f' <span lang="en">({en})</span>' if en and en.lower() != lab.lower() else ""
    voir = []
    if lec:
        name = lec.split("/")[-1].replace(".html", "")
        voir.append(f'Leçon : <a href="{lec}">{name}</a>')
    if rel:
        voir.append("Voir aussi : " + ", ".join(f'<a href="#t-{r}">{labels[r]}</a>' for r in rel))
    arts.append(f'''<article class="terme" id="t-{slug}" data-terme="{esc_attr(lab)}" data-domaine="{dom}" data-lecon="{lec}">
  <h3>{lab}{enh}</h3>
  <p class="gl-dom">{DOM[dom]}</p>
  <p class="def">{d}</p>
  <p class="ostral"><strong>Dans Ostral.</strong> {o}</p>
  <p class="voir">{" · ".join(voir)}</p>
</article>''')

counts = {}
for t in T:
    counts[t[3]] = counts.get(t[3], 0) + 1

schema = {
    "format": "datafactory.glossaire/1",
    "selecteur": "article.terme",
    "attributs": {
        "id": "identifiant stable « t-<slug> », ne change jamais (ancre et clé de réutilisation)",
        "data-terme": "libellé français",
        "data-domaine": list(DOM),
        "data-lecon": "chemin relatif (depuis web/portal/) de la leçon principale, ou vide",
    },
    "enfants": {
        "h3": "libellé, et équivalent anglais dans span[lang=en]",
        "p.def": "définition",
        "p.ostral": "exemple dans Ostral (valeurs de company.yaml ou mesures citées)",
        "p.voir": "liens vers la leçon et les termes liés (#t-…)",
    },
    "mesures": "web/portal/fondations/donnees/mesures-a5.json (clés r_*, r2_*)",
    "controle": "uv run python web/portal/fondations/donnees/verifier_glossaire.py",
    "nombre_de_termes": len(T),
}

filters = "".join(
    f'<button type="button" class="gl-filtre" data-domaine="{k}" aria-pressed="false">{v} <span class="gl-n">{counts[k]}</span></button>'
    for k, v in DOM.items())

html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Glossaire — Data Factory</title>
<link rel="stylesheet" href="../assets/df.css">
<script defer src="../assets/portal.js"></script>
<script type="application/json" id="glossaire-schema">
{json.dumps(schema, ensure_ascii=False, indent=1)}
</script>
<style>
.gl-outils {{ position: sticky; top: 0; z-index: 2; padding: .75rem 0; background: var(--df-fond, Canvas); border-bottom: 1px solid color-mix(in srgb, currentColor 18%, transparent); }}
.gl-recherche {{ width: 100%; max-width: 36rem; font: inherit; padding: .5rem .75rem; border: 1px solid color-mix(in srgb, currentColor 35%, transparent); border-radius: 4px; background: transparent; color: inherit; }}
.gl-filtres {{ display: flex; flex-wrap: wrap; gap: .4rem; margin: .6rem 0 .3rem; padding: 0; }}
.gl-filtre {{ font: inherit; font-size: .85rem; padding: .25rem .6rem; border: 1px solid color-mix(in srgb, currentColor 35%, transparent); border-radius: 999px; background: transparent; color: inherit; cursor: pointer; }}
.gl-filtre[aria-pressed="true"] {{ background: color-mix(in srgb, currentColor 16%, transparent); font-weight: 600; }}
.gl-n {{ opacity: .6; font-variant-numeric: tabular-nums; }}
.gl-compteur {{ font-size: .85rem; opacity: .75; margin: .2rem 0 0; }}
.gl-alpha {{ display: flex; flex-wrap: wrap; gap: .15rem .5rem; margin: .4rem 0 0; font-size: .85rem; }}
.gl-alpha a {{ text-decoration: none; }}
.gl-alpha a[aria-disabled="true"] {{ opacity: .3; pointer-events: none; }}
.gl-liste {{ display: grid; gap: 1rem; margin-top: 1rem; }}
.gl-liste .terme {{ padding: .8rem 1rem; border-left: 3px solid color-mix(in srgb, currentColor 20%, transparent); scroll-margin-top: 11rem; }}
.gl-liste .terme h3 {{ margin: 0 0 .1rem; }}
.gl-liste .terme [lang="en"] {{ font-weight: normal; font-style: italic; opacity: .7; font-size: .9em; }}
.gl-dom {{ margin: 0 0 .4rem; font-size: .75rem; text-transform: uppercase; letter-spacing: .06em; opacity: .65; }}
.gl-liste .terme .voir {{ font-size: .9rem; }}
.gl-liste .terme:target, .gl-liste .terme.gl-vise {{ border-left-color: #b5542c; background: color-mix(in srgb, #b5542c 8%, transparent); }}
.gl-liste .terme[hidden] {{ display: none; }}
.gl-vide {{ font-style: italic; }}
</style>
</head>
<body class="df-doc">
<header class="doc-header">
  <p class="doc-collection">Collection 24 — Glossaire</p>
  <h1>Glossaire de Data Factory</h1>
  <p class="doc-chapo">{len(T)} termes réellement employés dans le projet, du métier d'Ostral au moteur de simulation. Chaque définition est illustrée dans Ostral et renvoie à la leçon qui l'approfondit.</p>
  <ul class="doc-meta"><li>Consultation</li><li>Sources : company.yaml, mesures A5 avec le moteur 1.0.0 (moteur actuel : 1.3.0)</li><li>Mise à jour : 2027-01-01</li></ul>
</header>
<main class="doc-body">
  <section class="gl-avertissement">
    <p>Les chiffres cités proviennent d'exécutions réelles du moteur 1.0.0, graine 42 en profil standard sauf mention ; les clés entre parenthèses (<code>r_base90</code>, <code>r2_goulot</code>…) renvoient au fichier <a href="fondations/donnees/mesures-a5.json">mesures-a5.json</a> et aux scripts qui les produisent. Ce sont les résultats d'une simulation fictive : ils illustrent des mécanismes, pas une vérité économique. Le moteur a depuis été recalibré (1.1.0 à 1.3.0 : stock de sécurité, capacités, coûts, satisfaction ; voir <code>src/datafactory/sim/JOURNAL_MOTEUR.md</code>) : les valeurs d'exemple sont celles du moteur 1.0.0 ; les définitions, le stock de sécurité et la satisfaction ont été mis à jour pour 1.3.0.</p>
  </section>
  <div class="gl-outils" role="search">
    <label for="gl-q">Rechercher un terme</label><br>
    <input id="gl-q" class="gl-recherche" type="search" placeholder="ex. goulot, ponctualite, lignage…" autocomplete="off">
    <div class="gl-filtres" role="group" aria-label="Filtrer par domaine">
      <button type="button" class="gl-filtre" data-domaine="" aria-pressed="true">Tous <span class="gl-n">{len(T)}</span></button>{filters}
    </div>
    <p class="gl-compteur" id="gl-compteur" aria-live="polite">{len(T)} termes</p>
    <nav class="gl-alpha" id="gl-alpha" aria-label="Index alphabétique"></nav>
  </div>
  <div class="gl-liste" id="gl-liste">
{chr(10).join(arts)}
  </div>
  <p class="gl-vide" id="gl-vide" hidden>Aucun terme ne correspond. Essayez un mot plus court ou retirez le filtre.</p>
</main>
<footer class="doc-footer"><a href="index.html">Portail</a> · <a href="systemique/index.html">Pensée systémique</a> · <a href="musee-des-erreurs.html">Musée des erreurs</a></footer>
<script>
(function () {{
  var norm = function (s) {{ return s.normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase(); }};
  var items = Array.prototype.slice.call(document.querySelectorAll("#gl-liste .terme"));
  var index = items.map(function (el) {{ return {{ el: el, txt: norm(el.textContent), lab: norm(el.dataset.terme), dom: el.dataset.domaine }}; }});
  var q = document.getElementById("gl-q"), cpt = document.getElementById("gl-compteur"),
      vide = document.getElementById("gl-vide"), alpha = document.getElementById("gl-alpha");
  var boutons = Array.prototype.slice.call(document.querySelectorAll(".gl-filtre"));
  var domaine = "";
  function initiale(s) {{ var c = norm(s).charAt(0).toUpperCase(); return /[A-Z]/.test(c) ? c : "#"; }}
  var premiers = {{}};
  items.forEach(function (el) {{ var l = initiale(el.dataset.terme); if (!premiers[l]) premiers[l] = el.id; }});
  function appliquer() {{
    var mots = norm(q.value.trim()).split(/\\s+/).filter(Boolean), n = 0, vus = {{}};
    index.forEach(function (it) {{
      var ok = (!domaine || it.dom === domaine) && mots.every(function (m) {{ return it.txt.indexOf(m) >= 0; }});
      it.el.hidden = !ok;
      if (ok) {{ n++; var l = initiale(it.el.dataset.terme); if (!vus[l]) vus[l] = it.el.id; }}
    }});
    cpt.textContent = n + (n > 1 ? " termes" : " terme") + (domaine || mots.length ? " sur " + items.length : "");
    vide.hidden = n > 0;
    alpha.innerHTML = "";
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").forEach(function (l) {{
      var a = document.createElement("a"); a.textContent = l;
      if (vus[l]) {{ a.href = "#" + vus[l]; }} else {{ a.setAttribute("aria-disabled", "true"); }}
      alpha.appendChild(a);
    }});
  }}
  boutons.forEach(function (b) {{
    b.addEventListener("click", function () {{
      domaine = b.dataset.domaine;
      boutons.forEach(function (x) {{ x.setAttribute("aria-pressed", String(x === b)); }});
      appliquer();
    }});
  }});
  q.addEventListener("input", appliquer);
  function viser() {{
    var h = decodeURIComponent(location.hash.slice(1));
    items.forEach(function (el) {{ el.classList.remove("gl-vise"); }});
    var el = h && document.getElementById(h);
    if (el && el.classList.contains("terme")) {{
      if (el.hidden) {{ q.value = ""; domaine = ""; boutons.forEach(function (x) {{ x.setAttribute("aria-pressed", String(x.dataset.domaine === "")); }}); appliquer(); }}
      el.classList.add("gl-vise"); el.scrollIntoView({{ block: "start" }});
    }}
  }}
  window.addEventListener("hashchange", viser);
  appliquer(); viser();
}})();
</script>
</body>
</html>
'''
OUT.write_text(html, encoding="utf-8")
print(len(T), counts)
