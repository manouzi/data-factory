"""Génère les pages du portail `web/portal/laboratoire/` à partir de RÉSULTATS RÉELS.

  uv run python -m datafactory.lab portal          # lance les expériences aux paramètres par défaut si besoin

Chaque page cite la commande et les graines qui ont produit ses chiffres ; les figures SVG sont
calculées à partir du résultat enregistré dans runs/lab/. Rien n'est écrit à la main dans les résultats.
"""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path

from ..sim.params import ENGINE_VERSION
from . import experiments as X
from .report import _kpi_table, figures
from .runner import list_results, load_result, model_fingerprint

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "web" / "portal" / "laboratoire"
E = html.escape
APP = "../../index.html#/laboratoire"


def latest_default(exp: X.Experiment, profile: str | None = None) -> dict | None:
    d = exp.defaults()
    for r in list_results():
        if r["experiment"] == exp.id and r.get("params") == d and r["replications"] == exp.replications \
                and r["profile"] == (profile or exp.profile):
            res = load_result(r["result_id"])
            if res.get("model_fingerprint") == model_fingerprint() and res.get("seed") == 42 and "verdict" in res:
                return res
    return None


def _head(title, chapo, meta, collection="Collection 15 — Le laboratoire d'expériences"):
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)} — Data Factory</title>
<link rel="stylesheet" href="../../assets/df.css">
<script defer src="../../assets/portal.js"></script>
</head>
<body class="df-doc">
<header class="doc-header">
  <p class="doc-collection">{E(collection)}</p>
  <h1>{E(title)}</h1>
  <p class="doc-chapo">{E(chapo)}</p>
  <ul class="doc-meta">{''.join(f'<li>{E(m)}</li>' for m in meta)}</ul>
</header>
"""


FOOT = """<footer class="doc-footer"><a href="index.html">Laboratoire</a> · <a href="hypotheses-du-modele.html">Hypothèses du modèle</a> · <a href="../index.html">Portail</a></footer>
</body>
</html>
"""


def _verdict_html(res) -> str:
    v = res.get("verdict") or {}
    if not v.get("available"):
        return ""
    rows = "".join(f"<li><strong>{E(c['verdict'])}</strong> — {E(c['label'])}</li>" for c in v["choices"])
    if v["measure"] == "rel":
        val = f"{v['value'] * 100:+.1f} % ± {v['ci95'] * 100:.1f}".replace(".", ",")
    elif v["unit"] == "%":
        val = f"{v['value'] * 100:+.1f} pt ± {v['ci95'] * 100:.1f}".replace(".", ",")
    else:
        val = f"{v['value']:+.2f} ± {v['ci95']:.2f} {v['unit']}".replace(".", ",")
    return (f"<h2>La réponse</h2><p>Mesure qui répond à la question : <strong>{E(v['kpi_label'])}</strong>, écart "
            f"« {E(v['compare'][1])} » moins « {E(v['compare'][0])} »{' (fenêtre ' + E(v['window']) + ')' if v.get('window') else ''} : "
            f"<strong>{E(val)}</strong> (IC95).</p><ul>{rows}</ul>"
            + ("" if v.get("answer") else "<p><small>Aucune réponse n'est entièrement compatible : l'intervalle "
               "chevauche une borne. Plus de réplications trancheraient.</small></p>"))


def refresh_observations(exp, res) -> dict:
    """Observations recalculées à partir des données du résultat (le texte suit le code d'observation courant)."""
    generic = [o for o in res["observations"] if "indicateur(s) clé" in o]
    try:
        res["observations"] = exp.observe(res, res["params"]) + generic
    except Exception:  # noqa: BLE001 — on garde le texte enregistré
        pass
    return res


def _standard_check(exp) -> str:
    st = latest_default(exp, "standard")
    if not st:
        return ""
    st = refresh_observations(exp, st)
    obs = "".join(f"<li>{E(o)}</li>" for o in st["observations"][1:4])
    v = st.get("verdict") or {}
    ans = next((c["label"] for c in v.get("choices", []) if c["id"] == v.get("answer")), "aucune réponse tranchée")
    return (f"<aside class=\"encadre encadre-limite\"><h3>Contrôle en profil standard</h3><p>Même expérience, même "
            f"graines, entreprise à taille réelle (résultat <code>{E(st['result_id'])}</code>, {st['timings']['wall_seconds']} s). "
            f"Réponse compatible : <strong>{E(ans)}</strong>.</p><ul>{obs}</ul>"
            f"<p><small>Reproduire : <code>{E(st['command'])} --profile standard</code></small></p></aside>")


def experiment_page(exp: X.Experiment, res: dict) -> str:
    today = date.today().isoformat()
    choices = "".join(f"<li>{E(c['label'])}</li>" for c in exp.prediction["choices"])
    obs = "".join(f"<li>{E(o)}</li>" for o in res["observations"])
    figs = "".join(f'<figure class="schema">{svg}<figcaption>{E(cap)}</figcaption></figure>' for cap, svg in figures(res))
    params = "".join(f"<li>{E(p.label)} : <strong>{E(f'{p.default:g}')} {E(p.unit)}</strong> "
                     f"<small>(de {p.min:g} à {p.max:g})</small></li>" for p in exp.params)
    lim = "".join(f"<li>{E(x)}</li>" for x in exp.limits)
    refl = "".join(f"<li>{E(x)}</li>" for x in exp.reflection)
    tr = "".join(f"<p><strong>{E(t['secteur'])}.</strong> {E(t['texte'])}</p>" for t in exp.transfer)
    scen = "".join(f"<li>{E(s['label'])}</li>" for s in res["scenarios"])
    t = res["timings"]
    return _head(f"{exp.number} · {exp.title}", exp.theme,
                 ["Lecture : 15 min", f"Moteur {res['engine_version']}", f"Résultat {res['result_id']}",
                  f"Mise à jour : {today}"]) + f"""<nav class="doc-niveaux" aria-label="Niveau de lecture">
  <button data-niveau="directeur">Directeur</button><button data-niveau="apprenant">Apprenant</button><button data-niveau="architecte">Architecte</button>
</nav>
<main class="doc-body">
  <section class="niveau" data-niveau="directeur">
    <h2>La question</h2>
    <p>{E(exp.situation)}</p>
    <aside class="encadre encadre-experience"><h3>Prédisez avant de lire la suite</h3>
      <p>{E(res.get('question') or exp.question())}</p><ul>{choices}</ul>
      <p><a class="vers-app" href="{APP}/{E(exp.id)}">Faire l'expérience vous-même, avec vos paramètres</a> (application, serveur requis).</p>
    </aside>
    {_verdict_html(res)}
    <h2>Ce qui s'est produit dans la simulation</h2>
    <ul>{obs}</ul>
    {_standard_check(exp)}
    <p><small>Observations calculées automatiquement à partir des réplications : un écart n'est qualifié que si son
    intervalle de confiance à 95 % exclut zéro. Quand le phénomène attendu n'apparaît pas, le texte le dit.</small></p>
  </section>
  <section class="niveau" data-niveau="apprenant">
    <h2>Les futurs comparés</h2>
    <ul>{scen}</ul>
    {figs}
    <h2>Indicateurs</h2>
    <p><small>Moyenne des {res['replications']} réplications ; sous chaque valeur, l'écart apparié (même graine, nombres
    aléatoires communs) au premier scénario et son IC95. En gras : écart distinguable du bruit.</small></p>
    {_kpi_table(res)}
    <h2>Mécanismes</h2>
    <p>{E(exp.mechanisms)}</p>
    <aside class="encadre encadre-intuition"><h3>Questions de réflexion</h3><ul>{refl}</ul></aside>
  </section>
  <section class="niveau" data-niveau="architecte">
    <h2>Modèle et dispositif</h2>
    <p>{E(exp.model)}</p>
    <h3>Paramètres par défaut</h3><ul>{params}</ul>
    <p>Profil <strong>{E(res['profile'])}</strong>, {res['days']} jours simulés, observation à partir du jour {res['warmup']},
    graines {res['seeds'][0]} à {res['seeds'][-1]}, {t['simulations']} simulations en {t['wall_seconds']} s
    ({t['workers']} processus ; {t['sim_seconds']} s de calcul cumulé).</p>
    <p>Reproduire exactement ces chiffres : <code>{E(res['command'])}</code></p>
    <aside class="encadre encadre-limite"><h3>Limites du modèle</h3><ul>{lim}</ul>
      <p>Toutes les hypothèses du moteur : <a href="hypotheses-du-modele.html">hypothèses du modèle</a>.</p></aside>
  </section>
  <section class="transfert"><h2>Ailleurs</h2>{tr}</section>
  <aside class="encadre encadre-limite"><h3>Simulation fictive</h3><p>{E(res['disclaimer'])}</p></aside>
</main>
""" + FOOT


def index_page(rows: list[tuple[X.Experiment, dict]]) -> str:
    items = []
    for exp, res in rows:
        first = next((o for o in res["observations"][1:] if "phénomène observé" in o.lower() or "pas de" in o.lower()
                      or "ne " in o), res["observations"][1] if len(res["observations"]) > 1 else "")
        seen = any("phénomène observé" in o.lower() or "l'emporte" in o or "goulot s'est déplacé" in o.lower()
                   or "l'amplification augmente" in o.lower() for o in res["observations"])
        items.append(f"""<li class="collection"><span class="num">{exp.number:02d}</span><div>
<h3><a href="{E(exp.id)}.html">{E(exp.title)}</a></h3><p class="question">{E(exp.question())}</p>
<p><small>{'Phénomène observé dans la simulation de référence.' if seen else 'Phénomène attendu non observé ou partiel : lire la page.'}
 · <a class="vers-app" href="{APP}/{E(exp.id)}">dans l'application</a></small></p></div></li>""")
    return _head("Le laboratoire d'expériences",
                 "Onze expériences sur Ostral : une question, votre prédiction, des simulations répliquées, et ce qui s'est réellement produit.",
                 [f"Moteur {ENGINE_VERSION}", f"Mise à jour : {date.today().isoformat()}"]) + f"""<main class="doc-body">
  <section>
    <h2>Comment lire une expérience</h2>
    <p>Chaque expérience compare plusieurs futurs de la même entreprise. Chaque futur est simulé plusieurs fois
    (graines 42 à 46) avec les <strong>mêmes nombres aléatoires</strong> : la différence entre deux futurs vient de la
    décision comparée, pas du hasard. Un écart n'est déclaré que si son intervalle de confiance à 95 % exclut zéro.</p>
    <p>Les textes « ce qui s'est produit » sont <strong>calculés</strong> à partir des résultats : si le phénomène
    n'apparaît pas, la page le dit, et propose une explication à vérifier.</p>
  </section>
  <ol class="collections" start="0">{''.join(items)}</ol>
  <section><h2>Avant de croire un résultat</h2>
    <p>Lisez les <a href="hypotheses-du-modele.html">hypothèses du modèle</a> : ce que le moteur simule, ce qu'il
    simplifie, et ce qu'il ignore.</p></section>
</main>
""" + FOOT


def build(run_missing: bool = True, progress=print) -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for exp in sorted(X.EXPERIMENTS.values(), key=lambda e: e.number):
        res = latest_default(exp)
        if res is None:
            if not run_missing:
                raise RuntimeError(f"aucun résultat par défaut pour {exp.id}")
            progress(f"simulation de {exp.id}…")
            res = exp.run(seed=42)
        rows.append((exp, refresh_observations(exp, res)))
    paths = []
    for exp, res in rows:
        p = OUT / f"{exp.id}.html"
        p.write_text(experiment_page(exp, res), encoding="utf-8")
        paths.append(p)
    p = OUT / "index.html"
    p.write_text(index_page(rows), encoding="utf-8")
    paths.append(p)
    return paths
