"""Contrôle les fichiers Power BI sans Power BI Desktop : noms cités qui existent, types, JSON conformes aux schémas de Microsoft.

    uv run --with jsonschema python powerbi/verifier.py [dossier des schémas]

Les schémas viennent de https://github.com/microsoft/json-schemas. Ce contrôle ne remplace pas l'ouverture dans Power BI Desktop :
il ne sait pas exécuter le DAX.
"""
import json
import re
import sys
from pathlib import Path

import duckdb

ICI = Path(__file__).resolve().parent
MODELE, RAPPORT = ICI / "Ostral.SemanticModel" / "definition", ICI / "Ostral.Report"
TYPES = {"dateTime": {"DATE", "TIMESTAMP"}, "int64": {"BIGINT", "INTEGER"}, "string": {"VARCHAR"}, "double": {"DOUBLE"}, "boolean": {"BOOLEAN"}}
NOM = r"(?:'((?:[^']|'')+)'|(\w+))"
erreurs: list[str] = []


def nom(m) -> str:
    return (m[0] or m[1]).replace("''", "'")


colonnes, mesures, textes = {}, set(), {}
for f in (MODELE / "tables").glob("*.tmdl"):
    t = f.read_text(encoding="utf-8")
    table = nom(re.search(rf"^table {NOM}", t, re.M).groups())
    colonnes[table] = {nom(m[:2]): m[2] for m in re.findall(rf"^\tcolumn {NOM}\n\t\tdataType: (\w+)", t, re.M)}
    mesures |= {nom(m) for m in re.findall(rf"^\tmeasure {NOM} =", t, re.M)}
    textes[table] = t
    parquet = re.search(r'RelativePath = "(\w+\.parquet)"', t)
    if parquet:
        reel = dict(duckdb.execute(f"select column_name, column_type from (describe from '{ICI / 'donnees' / parquet[1]}')").fetchall())
        if set(reel) != set(colonnes[table]):
            erreurs.append(f"{table} : colonnes {set(reel) ^ set(colonnes[table])}")
        erreurs += [f"{table}[{c}] : {ty} dans le modèle, {reel[c]} dans le fichier" for c, ty in colonnes[table].items() if reel.get(c) not in TYPES[ty]]

for bloc in re.findall(r"^\tmeasure .*?(?=^\t\t(?:formatString|displayFolder))", textes["Mesures"], re.M | re.S):
    dax = re.sub(r'"[^"]*"', '""', bloc.split("=", 1)[1])
    if dax.count("(") != dax.count(")"):
        erreurs.append(f"parenthèses : {bloc.splitlines()[0].strip()}")
    for table, libre, col in re.findall(r"(?:'([^']+)'|(\w+))?\[([^\]]+)\]", dax):
        t = table or libre
        if (t and col not in colonnes.get(t, {})) or (not t and col not in mesures):
            erreurs.append(f"référence inconnue {t}[{col}]")

for a, b, c, d, e, g, h, i in re.findall(rf"fromColumn: {NOM}\.{NOM}\n\ttoColumn: {NOM}\.{NOM}", (MODELE / "relationships.tmdl").read_text(encoding="utf-8")):
    de, vers = (nom((a, b)), nom((c, d))), (nom((e, g)), nom((h, i)))
    for t, col in (de, vers):
        if col not in colonnes.get(t, {}):
            erreurs.append(f"relation vers {t}[{col}] inconnue")
    fichiers = [re.search(r'RelativePath = "(\w+\.parquet)"', textes[t])[1] for t, _ in (de, vers)]
    x, y = (ICI / "donnees" / f for f in fichiers)
    doublons = duckdb.execute(f"""select count(*) - count(distinct "{vers[1]}") from '{y}'""").fetchall()[0][0]
    perdus = duckdb.execute(f"""select count(*) from '{x}' where "{de[1]}" is not null and "{de[1]}" not in (select "{vers[1]}" from '{y}')""").fetchall()[0][0]
    if doublons or perdus:
        erreurs.append(f"relation {de} -> {vers} : {doublons} clés en double, {perdus} lignes sans correspondance")

# les faits exportés redonnent-ils les chiffres de dbt ? (même calcul que les mesures CA, Nb commandes et Nb livraisons à l'heure)
D = ICI / "donnees"
for indicateur, champ, calcul in (
    ("revenue", "Valeur dbt", f"""select "Date expédition" as j, sum("Montant") as v from '{D}/ventes.parquet' group by 1"""),
    ("orders", "Valeur dbt", f"""select "Date commande" as j, count(*) as v from '{D}/commandes.parquet' group by 1"""),
    ("otd_rate", "Numérateur", f"""select "Date livraison" as j, sum("À l'heure") as v from '{D}/commandes.parquet' where "Date livraison" is not null group by 1""")):
    ecart = duckdb.execute(f"""select coalesce(sum(abs(coalesce(v, 0) - coalesce("{champ}", 0))), 0) from (select * from '{D}/controle.parquet'
                               where "Indicateur" = '{indicateur}') c full join ({calcul}) m on m.j = c."Date" """).fetchall()[0][0]
    if ecart > 0.01:
        erreurs.append(f"{indicateur} : {ecart} d'écart avec dbt")

for v in RAPPORT.rglob("visual.json"):
    for p in (p for r in json.loads(v.read_text(encoding="utf-8"))["visual"]["query"]["queryState"].values() for p in r["projections"]):
        (sorte, champ), = p["field"].items()
        t, prop = champ["Expression"]["SourceRef"]["Entity"], champ["Property"]
        if prop not in (mesures if sorte == "Measure" else colonnes.get(t, {})):
            erreurs.append(f"{v.parent.name} : {t}[{prop}] inconnu")

n = 0
if len(sys.argv) > 1:
    from jsonschema.validators import validator_for
    from referencing import Registry, Resource

    racine = "https://developer.microsoft.com/json-schemas/"
    def lire(uri: str):
        return Resource.from_contents(json.loads((Path(sys.argv[1]) / uri.removeprefix(racine)).read_text(encoding="utf-8-sig")))
    for f in [ICI / "Ostral.pbip", *(p for d in ICI.glob("Ostral.*") if d.is_dir() for p in d.rglob("*") if p.suffix in (".json", ".pbir", ".pbism") or p.name == ".platform")]:
        doc = json.loads(f.read_text(encoding="utf-8"))
        if "$schema" in doc:
            schema = lire(doc["$schema"]).contents
            schema.setdefault("$id", doc["$schema"])
            v = validator_for(schema)(schema, registry=Registry(retrieve=lire))
            erreurs += [f"{f.relative_to(ICI)} : {e.json_path} {e.message[:200]}" for e in v.iter_errors(doc)]
            n += 1
print("\n".join(erreurs) or f"modèle cohérent : {len(colonnes)} tables, {len(mesures)} mesures ; {n} fichiers JSON conformes")
sys.exit(bool(erreurs))
