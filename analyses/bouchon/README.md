# Port-Sauge, mai : l'enquête

En mai, un entrepôt d'Ostral passe de 94 % à 71 % de livraisons à l'heure. [L'analyse statistique](../ponctualite/) dit quand et où.
Cette page cherche pourquoi, en suivant le parcours réel des commandes dans le journal d'événements. C'est le principe du
*process mining* : ne pas supposer le processus, le reconstruire à partir des traces.

## Premier réflexe, première impasse

On s'attend à trouver des commandes au parcours anormal. Il n'y en a presque pas : 94,2 % suivent exactement le même chemin, de la
création à la livraison. Le chemin est bon. C'est l'attente entre deux étapes qui change.

| Semaine de commande | Attente à la préparation | Attente au quai | À l'heure |
|---|--:|--:|--:|
| 20 avril | 10,5 h | 13,1 h | 94,9 % |
| **4 mai** | **24,6 h** | 13,7 h | **71,4 %** |
| **11 mai** | 11,8 h | **22,3 h** | **80,3 %** |
| 18 mai | 10,2 h | 19,8 h | 89,3 % |

## Le bouchon s'est déplacé

![Commandes en attente à Port-Sauge, à la préparation et au quai](files.svg)

La première semaine, les commandes attendent d'être préparées. Le 11 mai, l'effectif de préparation passe de 0,90 à 1,25 fois la normale. La
file fond en deux jours… et se reforme au quai. Le transporteur n'enlève que 560 colis par jour à Port-Sauge, et il atteint ce
plafond quatre jours de suite. Préparer plus vite a seulement fait attendre les colis plus loin.

## D'où venait l'afflux

1. Une commande de 5 190 unités au fournisseur Kestrel Outdoor, attendue le 4 mai à l'entrepôt de Brévine, arrive le 11.
2. Brévine se vide. Le 10 mai, 17 articles n'y ont plus de stock disponible, dont 14 de ce fournisseur.
3. Les commandes concernées sont servies par Port-Sauge. Il traitait 69 commandes d'autres zones par semaine ; il en reçoit 1 040. Parmi
   elles, 98 % contiennent un article manquant à Brévine, contre 6 % des commandes restées à Brévine.
4. Port-Sauge tournait avec un effectif réduit, prévu pour une semaine ordinaire.

Le problème se voit à Port-Sauge, mais il commence chez un fournisseur de Brévine.

## Qu'aurait-il fallu faire ?

Ostral est simulée : on peut rejouer la même période en changeant un seul levier, à partir du 4 mai.

| Levier à Port-Sauge | Commandes en retard | À l'heure | Gain |
|---|--:|--:|--:|
| Rien (ce qui s'est passé) | 1 411 | 75,1 % | |
| Préparation +25 % | 1 431 | 75,7 % | +0,6 pt |
| Transporteur +25 % | 1 250 | 78,1 % | +3,0 pts |
| **Les deux** | **913** | **84,7 %** | **+9,6 pts** |

Ensemble, les deux leviers rapportent bien plus que la somme des deux. Renforcer une seule étape déplace la file vers la suivante.

Sur un tableau de bord qui suit chaque service séparément, le renfort du 11 mai est un succès : la file de préparation a disparu.

## Limites

- Une seule simulation par levier. L'ordre de grandeur compte, pas la décimale.
- Aucun coût n'est pris en compte : +25 % de capacité n'est pas gratuit.
- Je n'ai pas rejoué la période sans le retard du fournisseur. Le lien repose sur les dates et les articles manquants, qui concordent.
- Dans une vraie entreprise, la quatrième partie serait impossible. Il faudrait un essai sur le terrain.

Refaire les chiffres : voir l'en-tête de [`analyse.py`](analyse.py).
