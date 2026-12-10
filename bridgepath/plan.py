"""Compute goal variants, dependency steps and evidence in Relate."""

from pathlib import Path
from typing import Any

import relate

FULFILLED, LATER, MISSING, QUESTION = (
    "fulfilled", "can_submit_later", "missing", "open_question",
)

PLAN = (Path(__file__).with_name("queries") / "plan.cypher").read_text()

HINTS = """
UNWIND $ids AS id
MATCH (a:Service {id: id})-[r:EXCLUDES|HAS_PRIORITY_OVER]->(b:Service)
WHERE b.id IN $ids
MATCH (s:Source {id: r.sourceId})
RETURN a.id AS src, b.id AS dst, type(r) AS kind, r.note AS note,
       properties(s) AS source
ORDER BY src, dst, kind
"""

CASE_CONTEXT = """
MATCH (c:Case {caseId: $case})
RETURN [(c)-[:HAS_GOAL]->(g:Goal) WHERE NOT coalesce(g.inactive, false) | properties(g)] AS goals,
       [(c)-[:HOLDS]->(d:DocumentType) WHERE NOT coalesce(d.inactive, false) | properties(d)] AS held,
       [(c)-[:COMPLETED]->(s:Service) WHERE NOT coalesce(s.inactive, false) |
         {service: s.id, name: s.name, state: 'completed'}] +
       [(c)-[:STARTED]->(s:Service) WHERE NOT coalesce(s.inactive, false) AND NOT EXISTS { (c)-[:COMPLETED]->(s) } |
         {service: s.id, name: s.name, state: 'started'}] AS progress
"""

OPPORTUNITIES = """
MATCH (c:Case {caseId: $case})
WITH [(c)-[:GAVE]->(a:Answer)-[:ANSWERS]->(q:Condition)
      WHERE a.closedAt IS NULL AND a.value = 'yes' | q.id] AS yes
MATCH (held:DocumentType) WHERE held.id IN $held
MATCH (held)<-[:INCLUDES]-(e:EvidenceTypeList)<-[accept:ACCEPTS]-(r:Requirement)
      <-[:HAS_REQUIREMENT]-(s:Service)
WHERE NOT s.id IN $planned AND (accept.whenYes IS NULL OR accept.whenYes IN yes)
WITH DISTINCT s, r, e
WITH s, r, [(e)-[:INCLUDES]->(d:DocumentType) | d.id] AS documents
WHERE all(id IN documents WHERE id IN $held)
MATCH (r)-[:SUPPORTED_BY]->(src:Source)
RETURN s.id AS service, s.name AS name, s.nameEn AS nameEn, r.id AS requirement, documents,
       collect(properties(src)) AS sources
ORDER BY service, requirement
"""

Plan = dict[str, Any]


def catalog_details(conn: relate.Connection, node_id: str) -> dict[str, Any]:
    """Read a public service or requirement and its immediate sources."""
    row = conn.execute("""
        MATCH (n:CatalogItem {id: $id})
        WHERE (n:Service OR n:Requirement) AND NOT coalesce(n.inactive, false)
        RETURN n{.id, .name, .nameEn, .description, .descriptionEn, .summary, .summaryEn,
                 authorities: [(n)-[:HANDLED_BY]->(a:Authority) | a.name],
                 authoritiesEn: [(n)-[:HANDLED_BY]->(a:Authority) | coalesce(a.nameEn, a.name)],
                 requirements: [(n)-[:HAS_REQUIREMENT]->(r:Requirement) | r.id]} AS node,
               [(n)-[e:DESCRIBED_BY]->(s:Source) | s{.id, .url, quote: e.quote}] +
               [(n)-[e:SUPPORTED_BY]->(s:Source) | s{.id, .url, quote: e.quote}] AS sources
    """, {"id": node_id}).fetchone()
    if row is None:
        return {"error": "Unknown service or requirement ID. Use find_catalog or get_plan."}
    result = {key: value for key, value in row["node"].items() if value}
    sources = row["sources"]
    quotes = [{"source": source["id"], "quote": source["quote"]}
              for source in sources if source.get("quote")]
    if quotes:
        result["quotes"] = quotes
    result["sources"] = {source["id"]: source["url"] for source in sources}
    return result


def plan(conn: relate.Connection, case_id: str) -> Plan:
    """Return all variants, ordered steps per variant, and sourced hints."""
    params = {"case": case_id}
    context = conn.execute(CASE_CONTEXT, params).fetchone()
    if context is None:
        raise KeyError(case_id)
    variants = [{"goal": row["goal"], "service": row["root"], "steps": row["steps"],
                 "recommended": row["rank"] == 0, "basis": row["basis"]}
                for row in conn.execute(PLAN, params).fetchall()]
    ids = {step["id"] for variant in variants for step in variant["steps"]}
    return {**context, "variants": variants, "hints": [
        dict(row) for row in conn.execute(HINTS, {"ids": sorted(ids)}).fetchall()
    ], "opportunities": [
        dict(row) for row in conn.execute(OPPORTUNITIES, {
            "case": case_id, "planned": sorted(ids), "held": [doc["id"] for doc in context["held"]],
        }).fetchall()
    ]}


def graph_view(conn: relate.Connection, case_id: str,
               result: Plan | None = None) -> dict[str, list[dict]]:
    """Project the case and all its plan branches for visualization.

    Each goal's ACHIEVES edges carry the route rank from the plan query; the recommended
    route also carries the requirements that documents in the case already meet.
    """
    result = result or plan(conn, case_id)
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}

    def node(item: dict, kind: str, status: str = "") -> None:
        item_id = item["id"]
        label = item.get("name") or item["description"]
        source = item.get("url") or next(
            (s["url"] for s in item.get("sources", []) if s.get("url")), None,
        )
        nodes[item_id] = dict(id=item_id, label=label, type=kind, status=status,
                              labelEn=item.get("nameEn") or item.get("descriptionEn"),
                              sourceUrl=source)

    def edge(source: str, target: str, kind: str) -> None:
        edges[source, target, kind] = dict(source=source, target=target, type=kind)

    case_node = f"case:{case_id}"
    node({"id": case_node, "name": "Fall", "nameEn": "Case"}, "Case")
    for goal in result["goals"]:
        node(goal, "Goal")
        edge(case_node, goal["id"], "HAS_GOAL")
    for doc in result["held"]:
        node(doc, "DocumentType", FULFILLED)
        edge(case_node, doc["id"], "HOLDS")
    roots = {variant["service"] for variant in result["variants"]}
    for progress in result["progress"]:
        sid = progress["service"]
        node({"id": sid, "name": progress["name"]}, "Service", progress["state"])
        edge(case_node, sid, progress["state"].upper())
    recommended = {v["service"] for v in result["variants"] if v["recommended"]}
    for variant in result["variants"]:
        edge(variant["service"], variant["goal"], "ACHIEVES")
        edges[variant["service"], variant["goal"], "ACHIEVES"].update(
            recommended=variant["recommended"], basis=variant["basis"])
        for step in variant["steps"]:
            sid = step["id"]
            node(step, "Variant" if sid in roots else "Service", step["status"])
            for office in step["authorities"]:
                node(office, "Authority")
                edge(sid, office["id"], "HANDLED_BY")
            for document_id in step["supplies"]:
                edge(sid, document_id, "ISSUES")
            for req in step["requirements"]:
                node(req, "Requirement", req["status"])
                edge(sid, req["id"], "HAS_REQUIREMENT")
                for group in req["anyOf"]:
                    node({**group, "name": "UND", "nameEn": "AND"},
                         "EvidenceTypeList", group["status"])
                    edge(req["id"], group["id"], "ACCEPTS")
                    for doc in group["allOf"]:
                        status = FULFILLED if doc["held"] else (
                            LATER if doc["canSubmitLater"] else MISSING
                        )
                        if doc["id"] not in nodes or status == MISSING:
                            node(doc, "DocumentType", status)
                        edge(group["id"], doc["id"], "INCLUDES")
    for sid in recommended:
        nodes[sid]["recommended"] = True
    return {"nodes": list(nodes.values()), "edges": [
        e for e in edges.values() if e["source"] in nodes and e["target"] in nodes
    ]}


def _ids(value: Any) -> set[str]:
    """All catalog ids nested anywhere in a plan result."""
    if isinstance(value, list):
        return set().union(*map(_ids, value))
    if not isinstance(value, dict):
        return set()
    own = {value["id"]} if isinstance(value.get("id"), str) else set()
    return own.union(*map(_ids, value.values()))


def _names(value: Any) -> dict[str, dict]:
    """German/English names of all named items nested in a plan result."""
    if isinstance(value, list):
        return {k: v for item in value for k, v in _names(item).items()}
    if not isinstance(value, dict):
        return {}
    found = {k: v for item in value.values() for k, v in _names(item).items()}
    if isinstance(value.get("id"), str) and (value.get("name") or value.get("description")):
        name = value.get("name") or value.get("description")
        found[value["id"]] = {"name": name, "nameEn": value.get("nameEn")
                              or value.get("descriptionEn") or name}
    return found


def case_changes(conn: relate.Connection, case_id: str, changes: dict[str, list[str]],
                 before: Plan | None = None) -> list[dict]:
    """Catalog changes that touch the case's plan before or after the update.

    Removed steps only appear in the plan from before the update, so it is needed
    to report them.
    """
    after = plan(conn, case_id)
    touched = _ids(after) | _ids(before or {})
    touched.update(entry["service"] for result in (before or {}, after)
                   for entry in result.get("progress", []))
    kinds = {item: kind for kind, items in changes.items() for item in items if item in touched}
    names = {**_names(before or {}), **_names(after)}
    return [{"id": item, "change": kind, **names.get(item, {"name": item, "nameEn": item})}
            for item, kind in sorted(kinds.items())]


def plan_diff(before: Plan, after: Plan) -> list[dict]:
    """Route and opportunity differences between two plans, as plain graph facts."""
    def routes(result: Plan) -> dict[str, dict]:
        out = {}
        for variant in result["variants"]:
            root = next(s for s in variant["steps"] if s["id"] == variant["service"])
            out[root["id"]] = {
                "id": root["id"], "name": root["name"], "nameEn": root["nameEn"],
                "office": ", ".join(a["name"] for a in root["authorities"]),
                "officeEn": ", ".join(a.get("nameEn") or a["name"] for a in root["authorities"]),
                "open": sum(s["status"] != "completed" for s in variant["steps"]),
            }
        return out

    def offers(result: Plan) -> dict[str, dict]:
        return {o["service"]: {"id": o["service"], "name": o["name"], "nameEn": o["nameEn"]}
                for o in result["opportunities"]}

    old, new = routes(before), routes(after)
    items = [{"kind": "route", **{k: v for k, v in (new.get(key) or old[key]).items() if k != "open"},
              "before": old.get(key, {}).get("open"), "after": new.get(key, {}).get("open")}
             for key in sorted(old.keys() | new.keys())
             if old.get(key, {}).get("open") != new.get(key, {}).get("open")]
    old_offers, new_offers = offers(before), offers(after)
    items += [{"kind": "opportunity_added", **new_offers[key]}
              for key in sorted(new_offers.keys() - old_offers.keys())]
    items += [{"kind": "opportunity_removed", **old_offers[key]}
              for key in sorted(old_offers.keys() - new_offers.keys())]
    return items
