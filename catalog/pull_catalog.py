"""Pull and verify the catalog bundle before publishing it in the repository."""

import os
import subprocess
from datetime import date
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import relate

if __package__:
    from .load import HERE, LABELS, load_catalog
else:
    from load import HERE, LABELS, load_catalog

OUT = HERE / "out"


def verify(path: Path) -> None:
    catalog = load_catalog()
    expected_nodes = {
        (label, node["id"]): node
        for key, label in LABELS.items() for node in catalog[key]
    }
    expected_edges = {
        (r["from"], r["type"], r["to"]): r["properties"]
        for r in catalog["relationships"]
    }
    with relate.connect(str(path), read_only=True) as conn:
        nodes = conn.execute("""
            MATCH (n) RETURN labels(n) AS labels, properties(n) AS props
        """).fetchall()
        edges = conn.execute("""
            MATCH (a:CatalogItem)-[r]->(b:CatalogItem)
            RETURN a.id AS src, type(r) AS kind, b.id AS dst, properties(r) AS props
        """).fetchall()
    actual_nodes = {}
    for row in nodes:
        labels = set(row["labels"])
        if "CatalogItem" not in labels or len(labels) != 2:
            raise ValueError(f"Unexpected labels: {row['labels']}")
        label = (labels - {"CatalogItem"}).pop()
        props = row["props"]
        actual_nodes[label, props["id"]] = props
    meta = actual_nodes.pop(("CatalogMeta", "catalog-meta"), {})
    actual_edges = {(r["src"], r["kind"], r["dst"]): r["props"] for r in edges}
    if (len(nodes) != len(expected_nodes) + 1 or len(edges) != len(expected_edges)
            or actual_nodes != expected_nodes or actual_edges != expected_edges
            or type(meta.get("builtAt")) is not date
            or any(meta.get(k) != catalog["meta"][k]
                   for k in ("version", "region", "contentHash"))):
        raise ValueError("The Relate bundle differs from the topic files.")
    print(f"Relate pull: verified {len(nodes)} nodes and {len(edges)} edges.")


def main() -> None:
    cli = which("relate")
    if cli is None:
        raise SystemExit("relate was not found on PATH.")
    env = dict(os.environ, NEO4J_URI="http://localhost:7474", NEO4J_USERNAME="neo4j",
               NEO4J_DATABASE=os.getenv("NEO4J_DATABASE") or "neo4j", DO_NOT_TRACK="1")
    if not env.get("NEO4J_PASSWORD"):
        raise SystemExit("Set NEO4J_PASSWORD in the process environment.")
    OUT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=OUT) as directory:
        path = Path(directory) / "katalog.rl"
        query = ("MATCH (n:CatalogItem) RETURN n; "
                 "MATCH (a:CatalogItem)-[r]->(b:CatalogItem) RETURN a, r, b")
        try:
            subprocess.run([cli, "pull", "--query", query, "-d", str(path)],
                           env=env, capture_output=True, check=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise SystemExit("relate pull timed out.") from None
        except subprocess.CalledProcessError as exc:
            raise SystemExit(f"relate pull failed (exit code {exc.returncode}).") from None
        verify(path)
        path.replace(HERE / "katalog.rl")


if __name__ == "__main__":
    main()
