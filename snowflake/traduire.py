"""Traduit le projet dbt de DuckDB vers Snowflake.

Le SQL de sql/ reste la seule source. Ce script le relit avec sqlglot et écrit un projet dbt complet dans
snowflake/projet/. La traduction automatique ne suffit pas : les corrections ci-dessous portent chacune sur une
différence de comportement qui donnerait un résultat faux ou une erreur. Trois modèles sont réécrits à la main
(snowflake/surcharges/).

    uv run --group snowflake python snowflake/traduire.py [--check]
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from filecmp import dircmp
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

ICI = Path(__file__).resolve().parent
SQL = ICI.parent / "sql"
FUSEAU = "Etc/GMT-1"                            # UTC+1 fixe, sans heure d’été : voir platform/common.py
JINJA = re.compile(r"'?\{\{.*?\}\}'?|\{%.*?%\}", re.S)
RESERVES = {"rows": "lignes"}                       # noms de CTE refusés par Snowflake


def corriger(n: exp.Expression) -> exp.Expression:
    # 1. agrégats filtrés. MAX_BY(IFF(cond, x, NULL), t) rendrait NULL si la dernière ligne ne remplit pas la condition :
    #    la condition doit porter sur la clé de tri, pas sur la valeur.
    if isinstance(n, exp.Filter):
        cond, agg = n.expression.this, n.this
        if isinstance(agg, (exp.ArgMax, exp.ArgMin)):
            agg.set("expression", exp.If(this=cond, true=agg.expression, false=exp.null()))
            return agg
        if isinstance(agg, exp.Count) and isinstance(agg.this, exp.Star):
            return exp.CountIf(this=cond)
        agg.set("this", exp.If(this=cond, true=agg.this, false=exp.null()))
        return agg
    # 2. horodatage avec fuseau. ::TIMESTAMP_NTZ garde l'heure d'origine (UTC) au lieu de passer à l'heure locale.
    if isinstance(n, exp.Cast) and n.to.is_type("timestamp", "timestampntz") and isinstance(n.this, exp.Cast) and n.this.to.is_type("timestamptz"):
        utc = exp.cast(exp.Anonymous(this="CONVERT_TIMEZONE", expressions=[exp.Literal.string("UTC"), exp.Anonymous(
            this="TO_TIMESTAMP_TZ", expressions=[n.this.this])]), "timestampntz")
        return exp.Anonymous(this="CONVERT_TIMEZONE", expressions=[exp.Literal.string("UTC"), exp.Literal.string(FUSEAU), utc])
    # 3. division. Entre deux NUMBER, Snowflake limite le nombre de décimales : on passe en DOUBLE.
    if isinstance(n, exp.Div) and not (isinstance(n.this, exp.Cast) and n.this.to.is_type("double")):
        n.set("this", exp.cast(n.this.copy(), "double"))
        return n
    # 4. CONCAT_WS rend NULL dès qu'un élément est NULL ; DuckDB l'ignore.
    if isinstance(n, exp.ConcatWs) and not n.args.get("_vu"):
        sep, *reste = n.expressions
        return exp.ConcatWs(expressions=[sep, *[exp.func("COALESCE", exp.cast(e.copy(), "varchar"), exp.Literal.string("")) for e in reste]], _vu=True)
    # 5. semaine ISO : WEEKOFYEAR dépend d'un réglage du compte.
    if isinstance(n, exp.WeekOfYear):
        return exp.Anonymous(this="WEEKISO", expressions=[n.this])
    # 8. date écrite en toutes lettres plutôt que DATE_FROM_PARTS, que l'émulateur refuse sur des NUMBER
    if isinstance(n, exp.DateFromParts):
        mois = exp.func("LPAD", exp.cast(n.args["month"].copy(), "varchar"), exp.Literal.number(2), exp.Literal.string("0"))
        return exp.Anonymous(this="TO_DATE", expressions=[exp.func("CONCAT", exp.cast(n.args["year"].copy(), "varchar"), exp.Literal.string("-"), mois, exp.Literal.string("-01")), exp.Literal.string("YYYY-MM-DD")])
    return n


def traduire(sql: str) -> str:
    blocs: list[str] = []

    def masquer(m: re.Match) -> str:
        blocs.append(m.group(0))
        return f"jinja_{len(blocs) - 1}_x"

    commentaires = []
    for ligne in sql.splitlines():
        if not ligne.startswith("--") and ligne.strip():
            break
        commentaires.append(ligne)
    corps = JINJA.sub(masquer, "\n".join(sql.splitlines()[len(commentaires):]))
    arbre = sqlglot.parse_one(corps, read="duckdb")
    for t in arbre.find_all(exp.CTE, exp.Table):
        nom = t.alias if isinstance(t, exp.CTE) else t.name
        if nom in RESERVES:
            (t.args["alias"] if isinstance(t, exp.CTE) else t).set("this", exp.to_identifier(RESERVES[nom]))
    for s in arbre.find_all(exp.SetOperation):      # 6. mêmes colonnes dans le même ordre : BY NAME est inutile
        s.set("by_name", None)
    arbre = arbre.transform(corriger)
    out = arbre.sql(dialect="snowflake", pretty=True)
    out = out.replace("DDThh24", 'DD"T"hh24')       # 7. une lettre fixe dans un format de date se met entre guillemets
    out = re.sub(r"jinja_(\d+)_x", lambda m: blocs[int(m.group(1))], out, flags=re.I)
    return "\n".join([*commentaires, out]) + "\n"


PROJET = """# Produit par snowflake/traduire.py. Ne pas modifier : changer sql/ ou snowflake/surcharges/.
name: ostral
version: "1.0.0"
profile: ostral_snowflake
require-dbt-version: [">=1.10.0", "<2.0.0"]
model-paths: [staging, core, marts]
seed-paths: [seeds]
test-paths: [tests]
macro-paths: [macros]
flags:
  send_anonymous_usage_stats: false
models:
  ostral:
    +materialized: table
seeds:
  ostral:
    +schema: seeds
"""


def ecrire(dest: Path) -> None:
    def copier(src: Path, rel: str) -> None:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest / rel)

    for couche in ("staging", "core", "marts", "tests"):
        for p in sorted((SQL / couche).rglob("*")):
            rel = str(p.relative_to(SQL))
            if p.suffix == ".yml":
                copier(p, rel)
            elif p.suffix == ".sql":
                main = ICI / "surcharges" / rel
                if main.exists():
                    copier(main, rel)
                    continue
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                (dest / rel).write_text(traduire(p.read_text(encoding="utf-8")), encoding="utf-8")
    src = dest / "staging/_sources.yml"
    y = yaml.safe_load(src.read_text(encoding="utf-8"))
    for s in y["sources"]:
        s["database"] = "{{ target.database }}"
    src.write_text("# Produit par snowflake/traduire.py.\n" + yaml.safe_dump(y, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8")
    for p in [*(SQL / "seeds").glob("*.csv"), *(SQL / "dbt/seeds").iterdir()]:
        copier(p, f"seeds/{p.name}")
    for p in (SQL / "dbt/macros").glob("*.sql"):
        copier(p, f"macros/{p.name}")
    (dest / "dbt_project.yml").write_text(PROJET, encoding="utf-8")


def differences(d: dircmp) -> list[str]:
    return [*d.left_only, *d.right_only, *d.diff_files, *[x for s in d.subdirs.values() for x in differences(s)]]


if __name__ == "__main__":
    cible = ICI / "projet"
    with tempfile.TemporaryDirectory() as tmp:
        ecrire(Path(tmp))
        if "--check" in sys.argv:
            ecarts = differences(dircmp(tmp, cible))
            sys.exit(f"à régénérer : {ecarts}" if ecarts else 0)
        shutil.rmtree(cible, ignore_errors=True)
        shutil.copytree(tmp, cible)
    print(f"{len(list(cible.rglob('*.sql')))} fichiers SQL écrits dans {cible.relative_to(ICI.parent)}")
