"""Measure how case stores behave when the catalog grows 10x and 100x.

The synthetic catalogs are disjoint copies of the real one (ids get a suffix), so
paths and fan-out per goal stay realistic while the store grows. Measured per size:
first open (full catalog copy), reopen (content-hash fast path), the plan query for
the demo case, case store size on disk and process memory.

    uv run python evaluation/scale/run.py [--sizes 1,10,100]
"""

import argparse
import resource
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import relate

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bridgepath import case  # noqa: E402
from bridgepath.plan import plan  # noqa: E402
from bridgepath.store import EDGES, NODES, open_case_store, update_catalog  # noqa: E402

BATCH = 2000


def synthetic(copies: int, target: Path) -> tuple[int, int]:
    with relate.connect(str(ROOT / "catalog" / "katalog.rl"), read_only=True) as source:
        nodes = [dict(row) for row in source.execute(NODES).fetchall()]
        edges = [dict(row) for row in source.execute(EDGES).fetchall()]
    rows, links = [], []
    for copy in range(copies):
        suffix = "" if copy == 0 else f"-x{copy}"
        for node in nodes:
            if copy and "CatalogMeta" in node["labels"]:
                continue
            props = {**node["props"], "id": node["props"]["id"] + suffix}
            if "CatalogMeta" in node["labels"]:
                props["contentHash"] = f"synthetic-{copies}"
            rows.append((":".join(sorted(node["labels"])), props))
        links += [(edge["kind"], edge["src"] + suffix, edge["dst"] + suffix, edge["props"])
                  for edge in edges]
    with relate.connect(str(target)) as store:
        store.execute("CREATE CONSTRAINT catalog_id IF NOT EXISTS "
                      "FOR (n:CatalogItem) REQUIRE n.id IS UNIQUE").consume()
        for labels in sorted({labels for labels, _ in rows}):
            batch = [props for item_labels, props in rows if item_labels == labels]
            for start in range(0, len(batch), BATCH):
                store.execute(f"UNWIND $rows AS row CREATE (n:{labels}) SET n = row",
                              {"rows": batch[start:start + BATCH]}).consume()
        for kind in sorted({kind for kind, *_ in links}):
            batch = [dict(src=s, dst=d, props=p) for k, s, d, p in links if k == kind]
            for start in range(0, len(batch), BATCH):
                store.execute(f"""
                    UNWIND $rows AS row
                    MATCH (a:CatalogItem {{id: row.src}}), (b:CatalogItem {{id: row.dst}})
                    CREATE (a)-[r:{kind}]->(b) SET r = row.props
                """, {"rows": batch[start:start + BATCH]}).consume()
    return len(rows), len(links)


def size(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 2**20


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="1,10,100")
    args = parser.parse_args()
    print("| Catalog | Nodes | Edges | First open | Reopen | Plan (demo case) | Case store | Peak RSS |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for copies in map(int, args.sizes.split(",")):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / "catalog"
            nodes, edges = synthetic(copies, catalog)
            store = Path(tmp) / "case"
            conn = open_case_store(store)
            started = perf_counter()
            try:
                update_catalog(catalog, conn)
            except Exception as exc:
                print(f"| {copies}x | {nodes} | {edges} | failed: {type(exc).__name__}: "
                      f"{str(exc)[:80]} | | | | |")
                conn.close()
                continue
            first = perf_counter() - started
            case.new_case(conn, "c")
            case.set_goal(conn, "c", "school-trip-support")
            case.hold_document(conn, "c", "housing-benefit-notice")
            started = perf_counter()
            plan(conn, "c")
            planned = perf_counter() - started
            conn.close()
            conn = open_case_store(store)
            started = perf_counter()
            update_catalog(catalog, conn)
            reopen = perf_counter() - started
            conn.close()
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            print(f"| {copies}x | {nodes} | {edges} | {first * 1000:.0f} ms | {reopen * 1000:.0f} ms "
                  f"| {planned * 1000:.1f} ms | {size(store):.1f} MiB | {rss:.0f} MiB |")


if __name__ == "__main__":
    main()
