"""Build the curated catalog in the dedicated local Neo4j database."""

import os
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from neo4j import GraphDatabase, ManagedTransaction

if __package__:
    from .load import HERE, LABELS, load_catalog
else:
    from load import HERE, LABELS, load_catalog

CONSTRAINTS = HERE.parent / "schema" / "constraints.cypher"


def check_catalog_only(tx: ManagedTransaction) -> None:
    if tx.run("MATCH (n) WHERE NOT n:CatalogItem RETURN 1 LIMIT 1").peek():
        raise ValueError("The Neo4j database contains nodes outside the catalog.")


def write_catalog(tx: ManagedTransaction, catalog: dict[str, Any]) -> None:
    check_catalog_only(tx)
    tx.run("MATCH (n:CatalogItem) DETACH DELETE n").consume()
    meta = catalog["meta"]
    nodes = {label: catalog[key] for key, label in LABELS.items()}
    nodes["CatalogMeta"] = [{
        "id": "catalog-meta", "version": meta["version"],
        "region": meta["region"], "contentHash": meta["contentHash"],
        "builtAt": datetime.now(UTC).date(),
    }]
    for label, rows in nodes.items():
        tx.run(f"""
            UNWIND $rows AS row
            MERGE (n:CatalogItem {{id: row.id}})
            SET n:{label}, n = row
        """, rows=rows).consume()

    edges = defaultdict(list)
    for row in catalog["relationships"]:
        kind = row["type"]
        if not kind.isascii() or not kind.isidentifier():
            raise ValueError(f"Invalid relationship type: {kind!r}")
        edges[kind].append(row)
    for kind, rows in edges.items():
        result = tx.run(f"""
            UNWIND $rows AS row
            MATCH (a:CatalogItem {{id: row.from}}),
                  (b:CatalogItem {{id: row.to}})
            MERGE (a)-[r:{kind}]->(b)
            SET r = row.properties
            RETURN count(r) AS written
        """, rows=rows).single(strict=True)
        if result["written"] != len(rows):
            raise ValueError(f"Missing endpoints for {kind}")


def main() -> None:
    catalog = load_catalog()
    with GraphDatabase.driver(
        "bolt://localhost:7687", auth=("neo4j", os.environ["NEO4J_PASSWORD"])
    ) as driver, driver.session(database=os.getenv("NEO4J_DATABASE") or "neo4j") as session:
        session.execute_read(check_catalog_only)
        for ddl in CONSTRAINTS.read_text().split(";"):
            if ddl.strip() and "n.id IS UNIQUE" in ddl:
                session.run(ddl).consume()
        session.execute_write(write_catalog, catalog)


if __name__ == "__main__":
    main()
