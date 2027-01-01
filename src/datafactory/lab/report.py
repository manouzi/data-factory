"""Rapport HTML autonome d'un résultat de laboratoire.

Un seul fichier : CSS et SVG en ligne, graphiques calculés en Python, aucun script distant.
Les mêmes fonctions SVG servent aux pages du portail (`web/portal/laboratoire/`).
"""
from __future__ import annotations

import html
import math
from pathlib import Path

from .runner import KPIS, fmt, fmt_delta, significant

ROOT = Path(__file__).resolve().parents[3]
REPORTS = ROOT / "web" / "reports"

# palette sobre, distinguable en daltonisme (Okabe-Ito réduite)
COLORS = ["#4a5568", "#d55e00", "#0072b2", "#009e73", "#cc79a7", "#e69f00"]

# séries tracées par expérience : (clé de SERIES, titre, unité)
CHARTS = {
    "demande-capacite": [("otd_rate", "Ponctualité quotidienne", "%"), ("backlog_lines", "Lignes en attente de préparation", "lignes"),
                         ("carrier_left", "Colis laissés faute de transporteur", "colis"), ("op_profit", "Résultat opérationnel quotidien", "ƒ")],
    "optimisation-locale": [("otd_rate", "Ponctualité quotidienne", "%"), ("backlog_lines", "Lignes en attente de préparation", "lignes"),
                            ("stock_days", "Jours de stock", "j"), ("op_profit", "Résultat opérationnel quotidien", "ƒ")],
    "goulot": [("backlog_lines", "Lignes en attente de préparation", "lignes"), ("carrier_left", "Colis laissés faute de transporteur", "colis"),
               ("otd_rate", "Ponctualité quotidienne", "%")],
    "coup-de-fouet": [("demand_units", "Unités demandées par jour", "u"), ("po_units", "Unités commandées aux fournisseurs par jour", "u"),
                      ("stock_days", "Jours de stock", "j")],
    "delais": [("lever_pick_W-BRV", "Effectif de préparation à Brévine (multiplicateur)", "×"),
               ("backlog_lines", "Lignes en attente de préparation", "lignes"), ("otd_rate", "Ponctualité quotidienne", "%")],
    "indicateurs-cibles": [("otd_rate", "Ponctualité quotidienne", "%"), ("response_hours", "Délai de première réponse", "h"),
                           ("resolution_hours", "Délai de résolution réelle", "h"), ("tickets_unresolved", "Tickets clos sans résolution (cumul)", "tickets")],
    "resilience": [("otd_rate", "Ponctualité quotidienne", "%"), ("fill_rate", "Taux de service", "%"), ("op_profit", "Résultat opérationnel quotidien", "ƒ")],
    "centralisation": [("otd_rate", "Ponctualité quotidienne", "%"), ("backlog_lines", "Lignes en attente de préparation", "lignes"),
                       ("op_profit", "Résultat opérationnel quotidien", "ƒ")],
    "boucle": [("otd_rate", "Ponctualité quotidienne", "%"), ("satisfaction", "Satisfaction moyenne", ""),
               ("orders", "Commandes par jour", "cmd"), ("pick_util_W-BRV", "Utilisation de la préparation à Brévine", "%")],
    "second-ordre": [("orders", "Commandes par jour", "cmd"), ("revenue", "Chiffre d'affaires expédié par jour", "ƒ"),
                     ("otd_rate", "Ponctualité quotidienne", "%"), ("tickets", "Réclamations ouvertes par jour", "tickets")],
}
DEFAULT_CHARTS = [("otd_rate", "Ponctualité quotidienne", "%"), ("op_profit", "Résultat opérationnel quotidien", "ƒ")]

E = html.escape


def _nice(lo, hi, n=4):
    if hi == lo:
        hi = lo + 1
    span = hi - lo
    step = 10 ** math.floor(math.log10(span / n))
    for m in (1, 2, 2.5, 5, 10):
        if span / (step * m) <= n:
            step *= m
            break
    a = math.floor(lo / step) * step
    ticks = []
    v = a
    while v <= hi + step * 1e-9:
        ticks.append(round(v, 10))
        v += step
    return ticks


def _tick_label(v, unit):
    if unit == "%":
        return f"{v * 100:.0f} %"
    if abs(v) >= 1e6:
        return f"{v / 1e6:.1f} M".replace(".", ",")
    if abs(v) >= 1e4:
        return f"{v / 1e3:.0f} k"
    if float(v).is_integer():
        return f"{int(v):,}".replace(",", " ")
    return f"{v:.2f}".replace(".", ",")


def _smooth(vals, k):
    if k <= 1:
        return vals
    out = []
    for i in range(len(vals)):
        w = [x for x in vals[max(0, i - k + 1):i + 1] if x is not None]
        out.append(sum(w) / len(w) if w else None)
    return out


def svg_lines(series: list[tuple[str, list]], title: str, unit: str = "", width: int = 760, height: int = 250,
              shade: tuple[int, int] | None = None, marks: list[tuple[int, str]] | None = None, smooth: int = 1) -> str:
    """Courbes quotidiennes comparées. `series` = [(libellé, valeurs par jour)]."""
    L, R, T, B = 64, 16, 30, 44
    pw, ph = width - L - R, height - T - B
    ss = [(lab, _smooth(v, smooth)) for lab, v in series]
    allv = [x for _, v in ss for x in v if x is not None]
    n = max((len(v) for _, v in ss), default=1)
    if not allv:
        return f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{E(title)}"><text x="10" y="20">{E(title)} : aucune donnée</text></svg>'
    lo, hi = min(allv), max(allv)
    if lo > 0 and unit not in ("%",) and lo < 0.35 * hi:
        lo = 0
    ticks = _nice(lo, hi)
    lo, hi = ticks[0], ticks[-1] if ticks[-1] > ticks[0] else ticks[0] + 1
    X = lambda d: L + pw * d / max(1, n - 1)
    Y = lambda v: T + ph * (1 - (v - lo) / (hi - lo))
    o = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{E(title)}" class="lab-chart" '
         f'style="font-family:system-ui,sans-serif;font-size:11px;max-width:100%">',
         f'<text x="{L}" y="16" font-size="13" font-weight="600" fill="#1a202c">{E(title)}</text>']
    if shade:
        a, b = shade
        o.append(f'<rect x="{X(a):.1f}" y="{T}" width="{max(0, X(min(b, n - 1)) - X(a)):.1f}" height="{ph}" fill="#f6e05e" opacity="0.18"/>')
    for t in ticks:
        y = Y(t)
        o.append(f'<line x1="{L}" x2="{L + pw}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e2e8f0"/>'
                 f'<text x="{L - 6}" y="{y + 4:.1f}" text-anchor="end" fill="#4a5568">{E(_tick_label(t, unit))}</text>')
    step = 7 if n <= 70 else 14 if n <= 140 else 30
    for d in range(0, n, step):
        o.append(f'<text x="{X(d):.1f}" y="{T + ph + 14}" text-anchor="middle" fill="#4a5568">j{d}</text>')
    for d, lab in marks or []:
        o.append(f'<line x1="{X(d):.1f}" x2="{X(d):.1f}" y1="{T}" y2="{T + ph}" stroke="#718096" stroke-dasharray="3 3"/>'
                 f'<text x="{X(d) + 3:.1f}" y="{T + 10}" fill="#4a5568">{E(lab)}</text>')
    for i, (lab, v) in enumerate(ss):
        c = COLORS[i % len(COLORS)]
        pts, segs = [], []
        for d, x in enumerate(v):
            if x is None:
                if pts:
                    segs.append(pts)
                pts = []
            else:
                pts.append(f"{X(d):.1f},{Y(x):.1f}")
        if pts:
            segs.append(pts)
        for sg in segs:
            o.append(f'<polyline fill="none" stroke="{c}" stroke-width="{2 if i else 1.6}" points="{" ".join(sg)}"'
                     + (' stroke-dasharray="5 3"' if i == 0 and len(ss) > 1 else "") + "/>")
    # légende
    x = L
    for i, (lab, _) in enumerate(ss):
        c = COLORS[i % len(COLORS)]
        o.append(f'<line x1="{x}" x2="{x + 18}" y1="{height - 10}" y2="{height - 10}" stroke="{c}" stroke-width="2.5"'
                 + (' stroke-dasharray="5 3"' if i == 0 and len(ss) > 1 else "") + "/>"
                 f'<text x="{x + 22}" y="{height - 6}" fill="#1a202c">{E(lab)}</text>')
        x += 30 + 6.2 * len(lab)
    o.append("</svg>")
    return "".join(o)


def svg_deltas(rows: list[tuple[str, dict]], title: str, unit: str, width: int = 760) -> str:
    """Écarts appariés à la référence avec leur IC95 (barres horizontales)."""
    rows = [(lab, d) for lab, d in rows if d and d.get("mean") is not None]
    if not rows:
        return ""
    h = 40 + 28 * len(rows)
    L, R = 300, 110
    pw = width - L - R
    ext = max(abs(d["mean"]) + (d.get("ci95") or 0) for _, d in rows) or 1
    X = lambda v: L + pw / 2 + pw / 2 * v / ext
    o = [f'<svg viewBox="0 0 {width} {h}" role="img" aria-label="{E(title)}" class="lab-chart" '
         f'style="font-family:system-ui,sans-serif;font-size:11px;max-width:100%">',
         f'<text x="10" y="16" font-size="13" font-weight="600" fill="#1a202c">{E(title)}</text>',
         f'<line x1="{X(0):.1f}" x2="{X(0):.1f}" y1="24" y2="{h - 6}" stroke="#a0aec0"/>']
    for i, (lab, d) in enumerate(rows):
        y = 34 + 28 * i
        m, ci = d["mean"], d.get("ci95") or 0
        sig = significant(d)
        c = COLORS[2] if sig else "#a0aec0"
        x0, x1 = sorted((X(0), X(m)))
        o.append(f'<text x="{L - 8}" y="{y + 12}" text-anchor="end" fill="#1a202c">{E(lab)}</text>'
                 f'<rect x="{x0:.1f}" y="{y + 2}" width="{max(1, x1 - x0):.1f}" height="14" fill="{c}" opacity="0.85"/>'
                 f'<line x1="{X(m - ci):.1f}" x2="{X(m + ci):.1f}" y1="{y + 9}" y2="{y + 9}" stroke="#1a202c" stroke-width="1.2"/>'
                 f'<line x1="{X(m - ci):.1f}" x2="{X(m - ci):.1f}" y1="{y + 4}" y2="{y + 14}" stroke="#1a202c"/>'
                 f'<line x1="{X(m + ci):.1f}" x2="{X(m + ci):.1f}" y1="{y + 4}" y2="{y + 14}" stroke="#1a202c"/>'
                 f'<text x="{width - R + 6}" y="{y + 12}" fill="#1a202c">{E(fmt_delta(d, unit))}</text>')
    o.append("</svg>")
    return "".join(o)


def _kpis(res) -> list[str]:
    ks = res.get("experiment_kpis") or ["op_profit", "otd_rate", "revenue", "fill_rate", "tickets", "churned"]
    return [k for k in ks if k in KPIS and k in res["scenarios"][0]["summary"]]


def figures(res: dict) -> list[tuple[str, str]]:
    """Figures SVG d'un résultat : (légende, svg)."""
    out = []
    warm = res.get("warmup", 0)
    wins = res.get("windows") or {}
    shade = tuple(wins["pendant"]) if "pendant" in wins else None
    n = res["days"]
    sm = 7 if n >= 60 else 3
    for key, title, unit in CHARTS.get(res.get("experiment"), DEFAULT_CHARTS):
        series = [(s["label"], [r.get(key) for r in s["daily"]]) for s in res["scenarios"]]
        if not any(x is not None for _, v in series for x in v):
            continue
        svg = svg_lines(series, f"{title} (moyenne glissante {sm} j)" if sm > 1 else title, unit, shade=shade,
                        marks=[(warm, "début de l'observation")] if warm else None, smooth=sm)
        out.append((f"{title}, moyenne des {res['replications']} réplications, lissée sur {sm} jours.", svg))
    base = res["scenarios"][0]
    keys = _kpis(res)
    for s in res["scenarios"][1:]:
        rows = []
        for k in keys:
            d = s["summary"][k].get("delta") or {}
            ref = base["summary"][k]["mean"]
            if d.get("mean") is None or not ref:
                continue
            rows.append((KPIS[k][0], {"mean": d["mean"] / abs(ref), "ci95": (d.get("ci95") or 0) / abs(ref), "n": d.get("n")}))
        svg = svg_deltas(rows, f"« {s['label']} » par rapport à « {base['label']} » : écart relatif et IC95", "rel")
        if svg:
            out.append(("Écart apparié graine par graine, rapporté au niveau de la référence ; gris = non distinguable du bruit.", svg))
    return out


CSS = """
body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;max-width:920px;margin:2rem auto;padding:0 1rem;color:#1a202c;line-height:1.55}
h1{font-size:1.6rem;margin-bottom:.2rem}h2{font-size:1.15rem;margin-top:2rem;border-bottom:1px solid #e2e8f0;padding-bottom:.2rem}
.avert{background:#fffaf0;border-left:4px solid #dd6b20;padding:.6rem .9rem;margin:1rem 0}
.q{background:#ebf8ff;border-left:4px solid #3182ce;padding:.6rem .9rem}
table{border-collapse:collapse;width:100%;font-size:.88rem;margin:.6rem 0}th,td{border-bottom:1px solid #e2e8f0;padding:.3rem .4rem;text-align:right}
th:first-child,td:first-child{text-align:left}td.sig{font-weight:600}td.ns{color:#718096}
code{background:#f7fafc;padding:.1rem .3rem;border-radius:3px;font-size:.85rem}figure{margin:1.2rem 0}figcaption{font-size:.82rem;color:#4a5568}
ul.obs li{margin:.35rem 0}.meta{color:#4a5568;font-size:.88rem}
"""


def _kpi_table(res) -> str:
    sc = res["scenarios"]
    head = "<tr><th>Indicateur</th>" + "".join(f"<th>{E(s['label'])}</th>" for s in sc) + "</tr>"
    rows = []
    for k in _kpis(res):
        unit = KPIS[k][1]
        cells = [f"<td>{E(KPIS[k][0])}</td>"]
        for i, s in enumerate(sc):
            m = s["summary"][k]
            if i == 0:
                cells.append(f"<td>{E(fmt(m['mean'], unit))}</td>")
            else:
                d = m.get("delta") or {}
                cls = "sig" if significant(d) else "ns"
                cells.append(f"<td class='{cls}'>{E(fmt(m['mean'], unit))}<br><small>{E(fmt_delta(d, unit))}</small></td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table>{head}{''.join(rows)}</table>"


def _dept_table(res) -> str:
    """Par département : les écarts distinguables du bruit (tous indicateurs suivis)."""
    t = res.get("departments") or {}
    sc = res["scenarios"][1:]
    head = "<tr><th>Département</th>" + "".join(f"<th>{E(s['label'])}</th>" for s in sc) + "</tr>"
    body = []
    for dept, kp in t.items():
        cols = []
        for s in sc:
            items = []
            for k, e in kp.items():
                if e["significant"].get(s["name"]):
                    d = {"mean": e["delta"][s["name"]], "ci95": e["ci95"][s["name"]]}
                    items.append(f"{e['label']} {fmt_delta(d, e['unit'])}")
            cols.append("<br>".join(E(x) for x in items[:6]) or "<span style='color:#718096'>aucun écart net</span>")
        body.append(f"<tr><td>{E(dept)}</td>" + "".join(f"<td style='text-align:left'>{c}</td>" for c in cols) + "</tr>")
    return f"<table>{head}{''.join(body)}</table>"


def render(res: dict, exp=None) -> str:
    if exp is None:
        try:
            from .experiments import get
            exp = get(res["experiment"])
        except Exception:
            exp = None
    title = res.get("experiment_title") or res.get("experiment") or "Comparaison de scénarios"
    pred = ""
    if res.get("question"):
        chosen = res.get("prediction")
        lab = next((c["label"] for c in res.get("prediction_choices", []) if c["id"] == chosen), None)
        pred = (f"<div class='q'><strong>Question posée avant la simulation :</strong> {E(res['question'])}<br>"
                + (f"<strong>Votre prédiction :</strong> {E(lab)}" if lab else "<em>Aucune prédiction enregistrée.</em>") + "</div>")
    params = "".join(f"<li><code>{E(k)}</code> = {E(str(v))}</li>" for k, v in (res.get("params") or {}).items())
    figs = "".join(f"<figure>{svg}<figcaption>{E(cap)}</figcaption></figure>" for cap, svg in figures(res))
    obs = "".join(f"<li>{E(o)}</li>" for o in res.get("observations", []))
    mech = f"<h2>Mécanismes</h2><p>{E(exp.mechanisms)}</p>" if exp else ""
    lim = ""
    if exp:
        lim = "<h2>Limites du modèle</h2><ul>" + "".join(f"<li>{E(x)}</li>" for x in exp.limits) + "</ul>"
        lim += "<h2>Questions de réflexion</h2><ul>" + "".join(f"<li>{E(x)}</li>" for x in exp.reflection) + "</ul>"
    t = res.get("timings", {})
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)} — rapport de laboratoire</title><style>{CSS}</style></head><body>
<p class="meta">Data Factory · Laboratoire · résultat <code>{E(res['result_id'])}</code> · moteur {E(str(res.get('engine_version')))}</p>
<h1>{E(title)}</h1>
<div class="avert"><strong>Simulation fictive.</strong> {E(res.get('disclaimer', ''))}</div>
{pred}
<h2>Dispositif</h2>
<p>Profil <strong>{E(res['profile'])}</strong>, {res['days']} jours simulés, observation à partir du jour {res['warmup']},
{res['replications']} réplications (graines {res['seeds'][0]} à {res['seeds'][-1]}), nombres aléatoires communs entre scénarios.
Calcul : {t.get('simulations', '?')} simulations, {t.get('wall_seconds', '?')} s.</p>
<p>Reproduire : <code>{E(res.get('command', ''))}</code></p>
<ul>{params}</ul>
<h2>Ce qui s'est produit</h2><ul class="obs">{obs}</ul>
<h2>Indicateurs comparés</h2>
<p class="meta">Moyenne sur les réplications ; sous chaque valeur, l'écart apparié à « {E(res['scenarios'][0]['label'])} » et son intervalle de confiance à 95 %. En gras : écart distinguable du bruit.</p>
{_kpi_table(res)}
<h2>Courbes</h2>{figs}
<h2>Effets par département</h2>{_dept_table(res)}
{mech}{lim}
</body></html>"""


def write_report(res: dict, directory: Path | None = None) -> Path:
    d = directory or REPORTS
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{res['result_id']}.html"
    p.write_text(render(res), encoding="utf-8")
    return p
