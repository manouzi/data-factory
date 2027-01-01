"""Lignage (table et colonne) et traçabilité d'un KPI jusqu'aux événements du simulateur.

*Lignage de tables* : lu dans le SQL (``ref`` / ``source``), complété par l'ingestion
(système source → table brute) et la consommation (KPI → département).

*Lignage de colonnes* : calculé à partir de l'arbre syntaxique que DuckDB produit
(``json_serialize_sql``). Pour chaque colonne produite par un modèle, on remonte les
références de colonnes de son expression à travers les CTE, sous-requêtes et jointures,
jusqu'aux colonnes des tables amont. Limites assumées : les colonnes utilisées seulement
dans un filtre (WHERE, JOIN … ON) n'apparaissent pas (lignage « de valeur », pas
« de filtre ») ; ``select *`` est résolu par les colonnes réelles des tables amont.

*Traçabilité* (``trace_kpi``) : définition → requête du mart → lignes de faits
contributives → lignes de staging → enregistrements bruts (fichier, ligne, lot, LSN) →
identifiants d'événements du simulateur.
"""
from __future__ import annotations

import json
from pathlib import Path

from .transform import SqlProject, fetch

SYSTEM_NAMES = {"oms": "OMS", "wms": "WMS", "erp": "ERP", "crm": "CRM", "tms": "TMS", "hdk": "HDK", "fin": "Excel FIN",
                "app": "Événements"}


# ============================================================ lignage de tables
def build_lineage(project: SqlProject, kpis: list[dict], orch=None, con=None, variables: dict | None = None) -> dict:
    nodes, edges = {}, []

    def node(i, kind, layer, label=None, **kw):
        nodes.setdefault(i, {"id": i, "kind": kind, "layer": layer, "label": label or i, **kw})

    for t in project.source_tables():
        sysid = f"system:{t['source']}"
        node(sysid, "system", "sources", SYSTEM_NAMES.get(t["source"], t["source"]), owner=t["owner"])
        node(t["relation"], "table", "raw", owner=t["owner"])
        edges.append({"from": sysid, "to": t["relation"], "kind": "ingestion"})
    for s in [*project.seeds, "kpi_catalog"]:
        node(f"seeds.{s}", "seed", "seeds")
    for n, m in project.models.items():
        node(m.relation, "model", m.layer, file=m.file)
        for a, b in m.sources:
            edges.append({"from": f"raw.{a}__{b}", "to": m.relation, "kind": "transformation"})
        for r in m.refs:
            edges.append({"from": project.resolve(r), "to": m.relation, "kind": "transformation"})
    for k in kpis:
        kid = f"kpi:{k['id']}"
        node(kid, "kpi", "consommation", k["name"], owner=k["owner"])
        edges.append({"from": f"marts.{k['model']}", "to": kid, "kind": "calcul"})
        node(f"dept:{k['owner']}", "department", "consommation", k["owner"])
        edges.append({"from": kid, "to": f"dept:{k['owner']}", "kind": "consommation"})
    out = {"format": "datafactory.lineage/1", "nodes": list(nodes.values()), "edges": edges}
    if con is not None:
        out["columns"] = column_lineage(con, project, variables)
    return out


# ============================================================ lignage de colonnes
class _ColLineage:
    def __init__(self, con, project: SqlProject, variables: dict):
        self.con = con
        self.project = project
        self.vars = variables
        self._cols: dict[str, list[str]] = {}
        for r in fetch(con, "select table_schema || '.' || table_name as rel, list(column_name order by ordinal_position) as cols "
                            "from information_schema.columns group by 1"):
            self._cols[r["rel"]] = r["cols"]

    def columns_of(self, rel: str) -> list[str]:
        return self._cols.get(rel, [])

    # -- utilitaires d'arbre
    @staticmethod
    def _refs(expr) -> list[list[str]]:
        out = []
        if isinstance(expr, dict):
            if expr.get("class") == "COLUMN_REF":
                out.append(expr["column_names"])
            for k, v in expr.items():
                if k in ("filter",):
                    continue
                out.extend(_ColLineage._refs(v))
        elif isinstance(expr, list):
            for v in expr:
                out.extend(_ColLineage._refs(v))
        return out

    def _scope(self, frm, ctes) -> list[tuple[str, object]]:
        if frm is None:
            return []
        t = frm.get("type")
        if t == "BASE_TABLE":
            name = frm["table_name"]
            sch = frm.get("schema_name") or ""
            alias = frm.get("alias") or name
            if not sch and name in ctes:
                return [(alias, ("node", ctes[name], ctes))]
            return [(alias, ("rel", f"{sch}.{name}" if sch else name))]
        if t == "JOIN":
            return self._scope(frm["left"], ctes) + self._scope(frm["right"], ctes)
        if t == "SUBQUERY":
            return [(frm.get("alias") or "", ("node", frm["subquery"]["node"], ctes))]
        if t == "TABLE_FUNCTION":
            return [(frm.get("alias") or "", ("func", None))]
        return []

    def _outputs(self, node, ctes) -> list[str]:
        if node["type"] == "SET_OPERATION_NODE":
            return self._outputs(_setop_children(node)[0], ctes)
        ctes = {**ctes, **{c["key"]: c["value"]["query_node"] for c in node.get("cte_map", {}).get("map", [])}}
        out = []
        for e in node.get("select_list", []):
            if e.get("class") == "STAR":
                for _, src in self._scope(node.get("from_table"), ctes):
                    out += self._src_cols(src)
            else:
                out.append(e.get("alias") or (e["column_names"][-1] if e.get("class") == "COLUMN_REF" else ""))
        return out

    def _src_cols(self, src) -> list[str]:
        kind, obj = src[0], src[1]
        if kind == "rel":
            return self.columns_of(obj)
        if kind == "node":
            return self._outputs(obj, src[2])
        return []

    def lineage(self, node, col: str, ctes: dict, depth=0) -> set[tuple[str, str]]:
        """Colonnes de tables de base dont dépend la colonne `col` produite par `node`."""
        if depth > 40:
            return set()
        if node["type"] == "SET_OPERATION_NODE":
            res = set()
            for ch in _setop_children(node):
                res |= self.lineage(ch, col, ctes, depth + 1)
            return res
        ctes = {**ctes, **{c["key"]: c["value"]["query_node"] for c in node.get("cte_map", {}).get("map", [])}}
        scope = self._scope(node.get("from_table"), ctes)
        item = None
        for e in node.get("select_list", []):
            name = e.get("alias") or (e["column_names"][-1] if e.get("class") == "COLUMN_REF" else None)
            if name == col:
                item = e
                break
        if item is None:        # colonne issue d'un select *
            for _, src in scope:
                if col in self._src_cols(src):
                    return self._follow(src, col, depth)
            return set()
        res = set()
        for ref in self._refs(item):
            if len(ref) >= 2:
                alias, c = ref[-2], ref[-1]
                srcs = [s for a, s in scope if a == alias] or [s for _, s in scope]
            else:
                c = ref[0]
                srcs = [s for _, s in scope if c in self._src_cols(s)]
            for s in srcs[:1] if len(ref) >= 2 else srcs:
                res |= self._follow(s, c, depth)
        return res

    def _follow(self, src, col, depth):
        kind, obj = src[0], src[1]
        if kind == "rel":
            return {(obj, col)} if col in self.columns_of(obj) else set()
        if kind == "node":
            return self.lineage(obj, col, src[2], depth + 1)
        return set()


def _setop_children(node) -> list:
    return node.get("children") or [c for c in (node.get("left"), node.get("right")) if c]


def column_lineage(con, project: SqlProject, variables: dict | None = None) -> list[dict]:
    variables = variables or {"start_date": "2000-01-01", "end_date": "2000-01-02", "holding_rate": 0.2}
    cl = _ColLineage(con, project, variables)
    edges = []
    for n, m in project.models.items():
        sql = project.render(n, variables)
        try:
            ast = json.loads(con.execute("select json_serialize_sql(?)", [sql]).fetchone()[0])
            root = ast["statements"][0]["node"]
        except Exception:  # noqa: BLE001
            continue
        for col in cl.columns_of(m.relation):
            for rel, c in sorted(cl.lineage(root, col, {})):
                edges.append({"from": f"{rel}.{c}", "to": f"{m.relation}.{col}"})
    return edges


def upstream_columns(col_edges: list[dict], target: str, max_depth: int = 12) -> list[dict]:
    """Remonte le graphe de colonnes depuis `target` (schéma.table.colonne) : liste de niveaux."""
    parents: dict[str, set] = {}
    for e in col_edges:
        parents.setdefault(e["to"], set()).add(e["from"])
    levels, frontier, seen = [], {target}, {target}
    for _ in range(max_depth):
        nxt = set()
        for t in frontier:
            nxt |= parents.get(t, set())
        nxt -= seen
        if not nxt:
            break
        levels.append(sorted(nxt))
        seen |= nxt
        frontier = nxt
    return levels


# ============================================================ traçabilité d'un KPI
def _q(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _jsonable(rows):
    out = []
    for r in rows:
        out.append({k: (v if isinstance(v, (int, float, str, bool)) or v is None else str(v)) for k, v in r.items()})
    return out


def trace_kpi(con, project: SqlProject, kpi: dict, day: str, sample: int = 5, col_edges: list | None = None) -> dict:
    """Explique comment la valeur d'un KPI pour un jour donné a été calculée."""
    tr = kpi.get("trace") or {}
    steps = []
    mart_sql = f"select * from marts.mart_kpi_daily where kpi_id = {_q(kpi['id'])} and date_day = DATE {_q(day)}"
    mart = _jsonable(fetch(con, mart_sql))
    value = mart[0]["value"] if mart else None
    steps.append({"layer": "marts", "table": "marts.mart_kpi_daily", "sql": mart_sql, "row_count": len(mart), "sample": mart,
                  "explanation": "La valeur publiée, telle que la lit un tableau de bord."})
    m = project.models[kpi["model"]]
    steps.append({"layer": "marts", "table": m.relation, "sql": m.sql, "row_count": None, "sample": [],
                  "file": m.file,
                  "explanation": "La définition exécutable du KPI (un fichier SQL versionné)."})
    keys: list = []
    f = tr.get("fact")
    if f:
        where = f["where"].replace("{day}", day)
        val = f", {f['value']} as contribution" if f.get("value") else ""
        fact_sql = f"select *{val} from {f['table']} where {where}"
        n = con.execute(f"select count(*), count(distinct {f['key']}) from ({fact_sql})").fetchone()
        rows = _jsonable(fetch(con, fact_sql + f" order by {f['key']}", limit=sample))
        keys_all = [r[0] for r in con.execute(f"select distinct {f['key']} from ({fact_sql}) order by 1").fetchall()]
        keys = keys_all[:sample]
        total = None
        if f.get("value"):
            total = con.execute(f"select sum(contribution) from ({fact_sql})").fetchone()[0]
        steps.append({"layer": f["table"].split(".")[0], "table": f["table"], "sql": fact_sql, "row_count": n[0],
                      "distinct_keys": n[1], "contribution_total": total, "sample": rows, "key": f["key"],
                      "explanation": f"Les lignes de faits qui entrent dans le calcul ({n[0]} lignes, {n[1]} {f['key']} distincts)."})
    klist = ", ".join(_q(k) for k in keys)
    source_records = []
    if keys:
        for s in tr.get("staging", []):
            sql = f"select * from {s['table']} where {s['key']} in ({klist})"
            rows = _jsonable(fetch(con, sql + f" order by {s['key']}", limit=sample * 3))
            steps.append({"layer": "staging", "table": s["table"], "sql": sql, "row_count": len(rows), "sample": rows[:sample],
                          "explanation": "Les mêmes objets après standardisation (types, unités, codes, dédoublonnage)."})
        for s in tr.get("raw", []):
            cols = "*"
            sql = f"select {cols} from {s['table']} where {s['key']} in ({klist})"
            rows = _jsonable(fetch(con, sql + " order by _batch_id", limit=sample * 4))
            steps.append({"layer": "raw", "table": s["table"], "sql": sql, "row_count": len(rows), "sample": rows[:sample * 2],
                          "explanation": "Les enregistrements tels que reçus des sources : fichier, ligne, lot d'ingestion."})
            for r in rows:
                source_records.append({"table": s["table"], "source_file": r.get("_source_file"), "source_row": r.get("_source_row"),
                                       "batch": r.get("_batch_id"), "ingested_at": r.get("_ingested_at"),
                                       "lsn": r.get("lsn"), "key": r.get(s["key"].strip('"'))})
    event_ids = []
    ev = tr.get("events")
    if ev and keys:
        types = ", ".join(_q(t) for t in ev.get("types", []))
        sql = (f"select event_id, occurred_at, event_type, entity_id, app, dept, cause_id from staging.stg_app__events "
               f"where entity_id in ({klist})" + (f" and event_type in ({types})" if types else "") + " order by event_id")
        rows = _jsonable(fetch(con, sql, limit=sample * 6))
        event_ids = [r["event_id"] for r in rows]
        steps.append({"layer": "evenements", "table": "staging.stg_app__events", "sql": sql, "row_count": len(rows), "sample": rows,
                      "explanation": "Les événements du simulateur qui ont produit ces données (identifiants = ceux du moteur)."})
    columns = []
    if col_edges:
        columns = upstream_columns(col_edges, f"{m.relation}.value")
    return {"kpi": kpi["id"], "name": kpi["name"], "day": day, "value": value, "definition": kpi["definition"],
            "formula": kpi.get("formula"), "owner": kpi["owner"], "unit": kpi.get("unit"), "steps": steps,
            "source_records": source_records, "event_ids": event_ids, "sample_keys": keys, "column_lineage": columns,
            "reconciliation_note": kpi.get("reconciliation_note")}
