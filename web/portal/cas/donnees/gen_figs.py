"""Figures des études de cas, calculées à partir des fichiers JSON de mesures (aucune valeur saisie à la main).

Usage : uv run python web/portal/cas/donnees/gen_figs.py
Remplace, dans les pages de web/portal/cas/, les blocs <!--FIG:nom--> … <!--/FIG:nom--> par le SVG calculé.
Le script est idempotent : le relancer après une nouvelle mesure met les figures à jour.
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
CAS = HERE.parent
B, O = "#257de0", "#f47230"          # série 1 (référence), série 2 (incident) — palette validée du skill dataviz
GRID = "#8a8f9855"


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def fr(x, d=1):
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(w, h, body, label):
    return (f'<svg class="fig-cas" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def line_chart(series, xs, xlabels, w=760, h=260, ymin=None, ymax=None, yfmt=lambda v: fr(v, 0), unit="",
               marks=(), hlines=(), label=""):
    """series: [(nom, couleur, valeurs, style)] ; une seule échelle verticale."""
    L, R, T, Bm = 64, 175, 16, 40
    vals = [v for _, _, s, _ in series for v in s if v is not None]
    lo = min(vals) if ymin is None else ymin
    hi = max(vals) if ymax is None else ymax
    hi = hi if hi > lo else lo + 1
    X = lambda i: L + (w - L - R) * (i - xs[0]) / max(1, xs[-1] - xs[0])
    Y = lambda v: T + (h - T - Bm) * (1 - (v - lo) / (hi - lo))
    b = []
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        b.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>'
                 f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" class="fig-ax">{yfmt(v)}{unit}</text>')
    for i, lab in zip(xs, xlabels):
        if lab:
            b.append(f'<text x="{X(i):.1f}" y="{h - Bm + 18}" text-anchor="middle" class="fig-ax">{esc(lab)}</text>')
    for x, txt in marks:
        b.append(f'<line x1="{X(x):.1f}" x2="{X(x):.1f}" y1="{T}" y2="{h - Bm}" stroke="currentColor" stroke-dasharray="3 3" opacity=".6"/>'
                 f'<text x="{X(x) + 4:.1f}" y="{T + 12}" class="fig-ax">{esc(txt)}</text>')
    for v, txt in hlines:
        b.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="currentColor" stroke-dasharray="2 4"/>'
                 f'<text x="{L + 4}" y="{Y(v) - 5:.1f}" class="fig-ax">{esc(txt)}</text>')
    ends = []
    for name, col, s, style in series:
        pts, seg = [], []
        for i, v in zip(xs, s):
            if v is None:
                if seg:
                    pts.append(seg)
                seg = []
            else:
                seg.append((X(i), Y(v), i, v))
        if seg:
            pts.append(seg)
        dash = ' stroke-dasharray="6 4"' if style == "dash" else ""
        for sg in pts:
            b.append(f'<polyline fill="none" stroke="{col}" stroke-width="2"{dash} points="'
                     + " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in sg) + '"/>')
            for x, y, i, v in sg:
                b.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{col}"><title>{esc(name)} — '
                         f'{esc(xlabels[xs.index(i)] or i)} : {yfmt(v)}{unit}</title></circle>')
        ends.append([[p for sg in pts for p in sg][-1][1] + 4, name, col, dash])
    ends.sort(reverse=True)
    for k in range(1, len(ends)):          # étiquettes de fin : écart minimal de 15 px, en remontant
        ends[k][0] = min(ends[k][0], ends[k - 1][0] - 15)
    for y, name, col, dash in ends:           # repère de légende (couleur + trait) puis nom, en encre de texte
        b.append(f'<line x1="{w - R + 6}" x2="{w - R + 24}" y1="{y - 4:.1f}" y2="{y - 4:.1f}" stroke="{col}" stroke-width="2"{dash}/>'
                 f'<text x="{w - R + 28}" y="{y:.1f}" class="fig-lab">{esc(name)}</text>')
    return svg(w, h, "".join(b), label)


def bar_chart(items, w=760, h=230, unit=" h", label=""):
    L, R, T, Bm = 64, 20, 16, 40
    hi = max(v for _, v, _ in items) * 1.1
    bw = (w - L - R) / len(items)
    Y = lambda v: T + (h - T - Bm) * (1 - v / hi)
    b = [f'<line x1="{L}" x2="{w - R}" y1="{Y(0)}" y2="{Y(0)}" stroke="currentColor" opacity=".5"/>']
    for k, (name, v, hl) in enumerate(items):
        x = L + k * bw + 6
        col = O if hl else B
        b.append(f'<rect x="{x:.1f}" y="{Y(v):.1f}" width="{bw - 12:.1f}" height="{Y(0) - Y(v):.1f}" rx="4" fill="{col}">'
                 f'<title>{esc(name)} : {fr(v)}{unit}</title></rect>'
                 f'<text x="{x + (bw - 12) / 2:.1f}" y="{Y(v) - 6:.1f}" text-anchor="middle" class="fig-val">{fr(v)}{unit}</text>'
                 f'<text x="{x + (bw - 12) / 2:.1f}" y="{h - Bm + 18}" text-anchor="middle" class="fig-ax">{esc(name)}</text>')
    return svg(w, h, "".join(b), label)


JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def figs_cas1():
    f = load("cas1-focus.json")
    wk = f["first_line_wait_h_by_arrival_weekday"]
    items = [(JOURS[int(k)], v["moyenne"], int(k) == 6) for k, v in sorted(wk.items())]
    out = {"quai-semaine": bar_chart(items, label="Attente moyenne à quai de la première ligne d'un bon, selon le jour d'arrivée")}
    hrs = [x for x in f["hourly"] if 41 * 24 + 6 <= x["h"] <= 42 * 24 + 14]
    xs = [x["h"] for x in hrs]
    labs = [(("dim. " if x["weekday"] == 6 else "lun. ") + f'{x["h"] % 24:02d} h') if x["h"] % 4 == 2 else "" for x in hrs]
    out["quai-heures"] = line_chart(
        [("Réchaud Sauge", O, [x["backorder_qty"]["PLA-005"] for x in hrs], "plein"),
         ("Bâtons Halde", B, [x["backorder_qty"]["PLA-017"] for x in hrs], "dash")],
        xs, labs, ymin=0, marks=[(f["po"]["arrived_ts"] // 60, "BC-000280 à quai"), (42 * 24 + 6, "ouverture lundi")],
        label="Unités commandées en attente de stock à Brévine, heure par heure, du dimanche 12 au lundi 13 avril")
    return out


def figs_cas2():
    d = load("cas2-tms.json")["runs"]["10h-9h"]
    K = {k["id"]: k for k in d["kpis"]}
    xs = list(range(13, 25))
    labs = [x[8:10] + "/" + x[5:7] for x in d["dates"]]
    out = {}
    out["tms-colis"] = line_chart(
        [("Sans panne", B, K["carrier_left"]["base_13_24"], "dash"), ("Avec panne", O, K["carrier_left"]["incident_13_24"], "plein")],
        xs, labs, ymin=0, marks=[(14, "panne TMS")], label="Colis laissés à quai faute d'enlèvement, par jour")
    pct = lambda s: [None if v is None else v * 100 for v in s]
    out["tms-otd"] = line_chart(
        [("Sans panne", B, pct(K["otd_rate"]["base_13_24"]), "dash"), ("Avec panne", O, pct(K["otd_rate"]["incident_13_24"]), "plein")],
        xs, labs, ymin=40, ymax=100, unit=" %", marks=[(14, "panne TMS")], label="Ponctualité des livraisons, par jour")
    out["tms-tickets"] = line_chart(
        [("Sans panne", B, K["tickets"]["base_13_24"], "dash"), ("Avec panne", O, K["tickets"]["incident_13_24"], "plein")],
        xs, labs, ymin=0, marks=[(14, "panne TMS")], label="Réclamations ouvertes, par jour")
    return out


def figs_cas3():
    d = load("cas3-donnee.json")["futures"]
    dist = d["fausse"]["distorted"]
    xs = [x["day"] for x in dist]
    labs = [f"j{x}" for x in xs]
    out = {"donnee-hebdo": line_chart(
        [("Publiée (définition fausse)", O, [x["observed"] * 100 for x in dist], "plein"),
         ("Réelle (même futur)", B, [x["true"] * 100 for x in dist], "dash")],
        xs, labs, ymin=80, ymax=100, unit=" %", marks=[], hlines=[(90, "seuil de décision de la direction : 90 %")],
        label="Ponctualité hebdomadaire lue par la direction et ponctualité réelle, futur à la donnée fausse, graine 42")}
    sb = [r["lever_pick"] for r in d["base"]["daily"] if 14 <= r["day"] <= 74]
    sf = [r["lever_pick"] for r in d["fausse"]["daily"] if 14 <= r["day"] <= 74]
    xs2 = list(range(14, 75))
    labs2 = [f"j{i}" if i % 7 == 0 else "" for i in xs2]
    out["donnee-levier"] = line_chart(
        [("Chiffres justes", B, sb, "dash"), ("Donnée fausse", O, sf, "plein")], xs2, labs2, ymin=0.95, ymax=1.25,
        yfmt=lambda v: "×" + fr(v, 2), marks=[(21, "définition fausse")],
        label="Renfort de préparation maximal décidé par la direction, par jour, dans les deux futurs")
    return out


def main():
    figs = {**figs_cas1(), **figs_cas2(), **figs_cas3()}
    for page in CAS.glob("*.html"):
        s = page.read_text(encoding="utf-8")
        n = 0
        for k, v in figs.items():
            pat = re.compile(rf"<!--FIG:{k}-->.*?<!--/FIG:{k}-->", re.S)
            if pat.search(s):
                s = pat.sub(lambda m: f"<!--FIG:{k}-->{v}<!--/FIG:{k}-->", s)
                n += 1
        if n:
            page.write_text(s, encoding="utf-8")
            print(page.name, n, "figure(s)")


if __name__ == "__main__":
    main()
