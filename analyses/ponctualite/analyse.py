"""La ponctualité baisse : vrai problème ou hasard ? Refait tous les chiffres et le graphique de la page.

    uv run python analyses/ponctualite/analyse.py

Lit les fichiers de powerbi/donnees/ : aucune simulation à relancer.
"""
from datetime import date
from pathlib import Path

import duckdb
import numpy as np

ICI = Path(__file__).resolve().parent
DONNEES = ICI.parents[1] / "powerbi" / "donnees"
DEBUT, FIN = date(2026, 3, 9), date(2026, 4, 30)       # période d'apprentissage ; la 1re semaine, démarrage à vide, est exclue
JOURS = {1: "lundi", 2: "mardi", 3: "mercredi", 4: "jeudi", 5: "vendredi", 6: "samedi"}

lignes = duckdb.execute(f"""select "Date", isodow("Date"), "Numérateur", "Dénominateur" from '{DONNEES}/controle.parquet'
                            where "Indicateur" = 'otd_rate' and "Dénominateur" > 0 and "Date" >= ? order by 1""", [DEBUT]).fetchall()
jour = np.array([r[0] for r in lignes])
semaine = np.array([r[1] for r in lignes])
ok, n = (np.array([r[i] for r in lignes], float) for i in (2, 3))
p = ok / n

# 1. règle naïve : chaque livraison serait un tirage indépendant, avec la même chance d'être à l'heure tous les jours
moyenne = ok.sum() / n.sum()
ecart_type_binomial = np.sqrt(moyenne * (1 - moyenne) / n)
alertes_naives = np.abs(p - moyenne) > 3 * ecart_type_binomial

# 2. règle retenue : écart au niveau habituel du même jour de la semaine, comparé à la variation observée entre les jours
appris = jour <= FIN
habitude = {j: np.median(p[appris & (semaine == j)]) for j in JOURS}
ecart = p - np.array([habitude[j] for j in semaine])
e = ecart[appris]
sigma = 1.4826 * np.median(np.abs(e - np.median(e)))   # écart-type estimé par la médiane : un mauvais épisode ne le gonfle pas
seuil = 3 * sigma
surveille = ~appris
alertes = surveille & (np.abs(ecart) > seuil)

print(f"moyenne {moyenne:.1%} ; écart-type binomial d'un jour {100 * ecart_type_binomial.mean():.2f} pt")
print(f"règle naïve : {alertes_naives[surveille].sum()} alertes sur {surveille.sum()} jours surveillés")
print("habitude :", ", ".join(f"{JOURS[j]} {v:.1%}" for j, v in habitude.items()))
print(f"règle retenue : écart-type {100 * sigma:.2f} pt, seuil {100 * seuil:.1f} pts, {alertes.sum()} alertes sur {surveille.sum()} jours")
for d, j, x, y, a in zip(jour, semaine, p, ecart, alertes):
    if a or d in (date(2026, 6, 10), date(2026, 6, 11)):
        print(f"  {JOURS[j]:9} {d:%d/%m}  {x:.1%}  écart {100 * y:+.1f} pts  {'ALERTE' if a else 'normal'}")
print(duckdb.execute(f"""select "Entrepôt", avg("À l'heure") filter (where "Date livraison" between ? and ?) as appris,
                         avg("À l'heure") filter (where "Date livraison" between '2026-05-11' and '2026-05-19') as episode
                         from '{DONNEES}/commandes.parquet' join '{DONNEES}/entrepots.parquet' using ("Entrepôt clé") group by 1 order by 3""", [DEBUT, FIN]).fetchall())

# graphique : écart à l'habitude, jour par jour
L, H, G, D, HAUT, BAS = 920, 340, 56, 16, 54, 40
haut, bas = 4, -12
X = lambda i: G + (L - G - D) * i / (len(p) - 1)
Y = lambda v: HAUT + (H - HAUT - BAS) * (haut - v) / (haut - bas)
TEXTE = 'font-family="system-ui, sans-serif" font-size="12" fill="#434b63"'
debut = int(np.argmax(surveille))
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {L} {H}" role="img" aria-label="Écart de la ponctualité à son niveau habituel, jour par jour">',
     f'<rect width="{L}" height="{H}" rx="10" fill="#ffffff"/>',
     f'<text x="{G}" y="26" font-family="system-ui, sans-serif" font-size="15" font-weight="600" fill="#17234a">Écart à la ponctualité habituelle du même jour, en points</text>',
     f'<rect x="{X(0):.1f}" y="{Y(100 * seuil):.1f}" width="{X(len(p) - 1) - X(0):.1f}" height="{Y(-100 * seuil) - Y(100 * seuil):.1f}" fill="#e6eefb"/>',
     f'<text x="{X(0) + 6:.1f}" y="{Y(100 * seuil) + 14:.1f}" {TEXTE}>variation normale</text>']
for v in range(haut, bas - 1, -4):
    s += [f'<line x1="{G}" x2="{L - D}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#d5d9e3"/>', f'<text x="{G - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" {TEXTE}>{v:+d}</text>'.replace("+0", "0")]
s += [f'<line x1="{X(debut - .5):.1f}" x2="{X(debut - .5):.1f}" y1="{HAUT - 8}" y2="{H - BAS}" stroke="#7a8cb3" stroke-dasharray="4 4"/>',
      f'<text x="{X(debut - .5) - 6:.1f}" y="{H - BAS - 6}" text-anchor="end" {TEXTE}>apprentissage</text>', f'<text x="{X(debut - .5) + 6:.1f}" y="{H - BAS - 6}" {TEXTE}>surveillance</text>']
for i, v in enumerate(100 * ecart):
    s.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="{5 if alertes[i] else 3.5}" fill="{"#c8452f" if alertes[i] else "#1f5fbf"}"/>')
for i, d in enumerate(jour):
    if d in (date(2026, 3, 9), date(2026, 4, 1), date(2026, 5, 1), date(2026, 6, 1), date(2026, 6, 29)):
        s.append(f'<text x="{X(i):.1f}" y="{H - 14}" text-anchor="{"end" if i == len(p) - 1 else "middle"}" {TEXTE}>{d:%d/%m}</text>')
(ICI / "ecart.svg").write_text("\n".join([*s, "</svg>"]) + "\n", encoding="utf-8")
