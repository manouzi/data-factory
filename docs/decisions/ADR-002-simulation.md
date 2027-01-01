# ADR-002 — Modèle de simulation

Date : 2027-01-01 · Statut : acceptée

- **Pas horaire** pour les processus à capacité (préparation, réception, service client, demande) +
  **échéancier** (heapq) pour les événements datés (livraisons, arrivées fournisseurs, retours, décisions différées).
  Raison : les capacités horaires et les files sont le cœur pédagogique ; un pur DES à la minute serait plus
  coûteux sans gain d'enseignement.
- **Demande par processus de Poisson** sur des groupes (segment × zone) de clients actifs, modulée par
  saisonnalité, jour, heure, campagnes, incidents, et satisfaction (boucle de rétroaction).
- **Approvisionnement** : politique de stock de base (order-up-to) avec prévision lissée exponentielle,
  stock de sécurité z·σ·√(L+R), délai d'ajustement et retard d'information paramétrables (coup de fouet, délais).
- **Comportements de pilotage** : responsables à objectifs (coût, service, stock, chiffre d'affaires, global)
  décidant périodiquement avec retard paramétrable (Goodhart, centralisation, délais).
- **Causalité** : chaque événement porte l'identifiant de sa cause ; `emit` interdit un effet antérieur à sa cause.
- **Démarrage en régime établi** : commandes fournisseurs en transit initialisées (sinon rupture artificielle).
- **Reproductibilité** testée : même graine → même empreinte ; reprise d'un instantané ≡ exécution continue.
