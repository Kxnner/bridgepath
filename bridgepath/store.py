"""Copy and refresh the public graph in a thread-bound local case store."""

import os
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from shutil import rmtree

import relate

DDL = Path(__file__).resolve().parents[1] / "schema" / "constraints.cypher"
NODES = "MATCH (n:CatalogItem) RETURN labels(n) AS labels, properties(n) AS props"
EDGES = """
MATCH (a:CatalogItem)-[r]->(b:CatalogItem)
RETURN a.id AS src, b.id AS dst, type(r) AS kind, properties(r) AS props
"""


def _constraints(conn: relate.Connection) -> None:
    for statement in DDL.read_text().split(";"):
        if statement.strip():
            conn.execute(statement).consume()


def open_case_store(path: str | Path | None = None) -> relate.Connection:
    """Open on the thread that will use and close the connection."""
    os.environ.setdefault("RELATE_MAX_TRAVERSAL_DEPTH", "16")
    conn = relate.connect(":memory:" if path is None else str(path))
    try:
        _constraints(conn)
    except Exception:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: relate.Connection) -> Iterator[None]:
    if not conn.autocommit:
        raise ValueError("BridgePath benötigt eine Verbindung im Autocommit-Modus.")
    conn.autocommit = False
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True


def _identifier(name: str) -> str:
    if not name.isascii() or not name.isidentifier():
        raise ValueError(f"Ungültiger Cypher-Bezeichner: {name!r}")
    return name


def _content_hash(conn: relate.Connection) -> str | None:
    row = conn.execute("MATCH (m:CatalogMeta) RETURN m.contentHash AS hash").fetchone()
    return row["hash"] if row else None


def update_catalog(katalog_rl_path: str | Path, conn: relate.Connection) -> dict[str, list[str]]:
    """Synchronize the catalog by id, keep case edges to retained nodes and report changes.

    Skipped when the store already holds this catalog version (same content hash).
    The report is empty for a store that held no catalog before.
    """
    with relate.connect(str(katalog_rl_path), read_only=True) as source:
        version = _content_hash(source)
        if version is not None and version == _content_hash(conn):
            return {"added": [], "changed": [], "removed": []}
        nodes = {row["props"]["id"]: row for row in source.execute(NODES).fetchall()}
        edges = {
            (row["src"], row["kind"], row["dst"]): row["props"]
            for row in source.execute(EDGES).fetchall()
        }
    if not nodes:
        raise ValueError("Der Quellkatalog ist leer.")
    groups, removed_labels = defaultdict(list), defaultdict(list)
    for row in nodes.values():
        labels = ":".join(_identifier(label) for label in sorted(row["labels"]))
        groups[labels].append(row["props"])
    with transaction(conn):
        old_nodes = conn.execute(NODES).fetchall()
        old_ids = {row["props"]["id"] for row in old_nodes}
        changed = {
            row["props"]["id"] for row in old_nodes if row["props"]["id"] in nodes and (
                row["props"] != nodes[row["props"]["id"]]["props"]
                or set(row["labels"]) != set(nodes[row["props"]["id"]]["labels"]))
        }
        old_edges = {
            (row["src"], row["kind"], row["dst"]): row["props"]
            for row in conn.execute(EDGES).fetchall()
        }
        conn.execute("""
            UNWIND $ids AS id MATCH (n:CatalogItem {id: id})
            WITH n, EXISTS { MATCH (n)--(ref) WHERE NOT ref:CatalogItem }
                OR EXISTS { MATCH (f:Fact {documentTypeId: n.id}) } AS referenced
            FOREACH (_ IN CASE WHEN referenced THEN [1] ELSE [] END |
                SET n.inactive = true)
            FOREACH (_ IN CASE WHEN referenced THEN [] ELSE [1] END |
                DETACH DELETE n)
        """, {"ids": sorted(old_ids - nodes.keys())}).consume()
        for row in old_nodes:
            node_id = row["props"]["id"]
            if node_id in nodes:
                for label in set(row["labels"]) - set(nodes[node_id]["labels"]):
                    removed_labels[_identifier(label)].append(node_id)
        for label, ids in removed_labels.items():
            conn.execute(f"""
                UNWIND $ids AS id MATCH (n:CatalogItem {{id: id}}) REMOVE n:{label}
            """, {"ids": ids}).consume()
        for labels, batch in groups.items():
            conn.execute(f"""
                UNWIND $batch AS row MERGE (n:CatalogItem {{id: row.id}})
                SET n:{labels}, n = row
            """, {"batch": batch}).consume()
        batches, stale = defaultdict(list), defaultdict(list)
        for (src, kind, dst), props in edges.items():
            batches[_identifier(kind)].append(dict(src=src, dst=dst, props=props))
        for src, kind, dst in old_edges.keys() - edges.keys():
            stale[_identifier(kind)].append(dict(src=src, dst=dst))
        for key in old_edges.keys() ^ edges.keys():
            changed.update((key[0], key[2]))
        changed.update(key[0] for key, props in edges.items()
                       if key in old_edges and old_edges[key] != props)
        match = """
            UNWIND $batch AS row
            MATCH (a:CatalogItem {id: row.src}), (b:CatalogItem {id: row.dst})
        """
        for kind, batch in stale.items():
            conn.execute(match + f"MATCH (a)-[r:{kind}]->(b) DELETE r",
                         {"batch": batch}).consume()
        for kind, batch in batches.items():
            conn.execute(match + f"MERGE (a)-[r:{kind}]->(b) SET r = row.props",
                         {"batch": batch}).consume()
    if not old_ids:
        return {"added": [], "changed": [], "removed": []}
    return {"added": sorted(nodes.keys() - old_ids),
            "changed": sorted((changed & old_ids & nodes.keys())),
            "removed": sorted(old_ids - nodes.keys())}


def delete_case_store(path: str | Path) -> None:
    """Remove a closed case store directory."""
    target = Path(path)
    if target.is_symlink():
        target.unlink()
    elif (target / ".relate").exists() and (target / "manifest.json").is_file():
        rmtree(target)
    elif target.exists():
        raise ValueError(f"Kein Relate-Store: {target}")
