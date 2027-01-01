# La ponctualité baisse : vrai problème ou hasard ?

Entre le mercredi 10 et le jeudi 11 juin, la ponctualité des livraisons d'Ostral perd 7 points (94,2 % puis 87,3 %). Entre le
lundi 11 et le mardi 12 mai, elle en gagne 0,3 (89,3 % puis 89,6 %).

La première journée est normale. La seconde fait partie du pire épisode de la période.

![Écart de la ponctualité à son niveau habituel, jour par jour](ecart.svg)

## Pourquoi comparer deux jours trompe

La ponctualité suit la semaine. Le mercredi, 96,2 % des livraisons arrivent à l'heure ; le jeudi, 88,8 %. Un jeudi à 87 %
est un jeudi ordinaire. Un mardi à 89,6 % est un mauvais mardi, car l'habitude est à 96,0 %.

## Pourquoi le test classique alerte tout le temps

Avec 1 650 livraisons par jour, on est tenté de traiter chaque livraison comme un tirage indépendant. L'écart-type d'une
journée vaut alors environ 0,7 point, et tout écart de plus de 2 points à la moyenne devient « significatif ».

Cette règle déclenche **39 alertes sur 51 jours**. Une alarme qui sonne trois jours sur quatre n'est plus écoutée. Son hypothèse est
fausse : la chance d'être à l'heure n'est pas la même tous les jours.

## La règle retenue

1. Pour chaque jour de la semaine, prendre la ponctualité médiane sur la période d'apprentissage (9 mars au 30 avril).
2. Mesurer l'écart de chaque jour à cette habitude.
3. Alerter si l'écart dépasse trois écarts-types, soit 2,2 points ici.

Médiane et écart-type robuste ont une raison : l'apprentissage contient un mauvais épisode, en mars. Une moyenne l'aurait
absorbé et aurait élargi le seuil.

La règle est ensuite appliquée à des jours qu'elle n'a jamais vus (1er mai au 29 juin). Elle donne **14 alertes, dont 12 forment un
seul épisode**, du 9 au 23 mai.

## Ce qu'on en fait

L'épisode de mai vient surtout d'un entrepôt. Du 11 au 19 mai, Port-Sauge tombe à 71,0 % de livraisons à l'heure, contre
93,7 % pendant l'apprentissage. Brévine ne bouge pas (91,4 % contre 90,5 %). Calmeterre recule de 97,1 % à 92,5 %. La
question utile n'est donc plus « pourquoi baisse-t-on ? », mais « que s'est-il passé à Port-Sauge à partir du 9 mai ? ».

Et une baisse de 2 points ? Le mercredi 10 juin est à −2,0 points de son habitude : sous le seuil, donc pas d'alerte à lui
seul. Trois jours de suite à ce niveau mériteraient un regard.

## Limites

- Les données sont simulées. Elles illustrent la méthode, pas un vrai réseau de transport.
- Huit semaines d'apprentissage donnent sept ou huit valeurs par jour de la semaine : l'habitude est estimée grossièrement.
- Les jours se ressemblent d'un jour à l'autre pendant un épisode. Douze alertes de suite sont un événement, pas douze preuves.
- La règle voit un décrochage, pas une lente dérive. Une carte de contrôle cumulée (CUSUM) ferait mieux pour cela.
- Ni jours fériés ni saison : il faudrait au moins un an de données.

Tous les chiffres sont refaits par `uv run python analyses/ponctualite/analyse.py`.
