"""Run the unchanged BridgePath case writes and plan queries on Relate and on Neo4j.

The case exists in Neo4j only inside a transaction that is rolled back, so the
shared catalog stays free of case data. Credentials come from the environment
(NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_DATABASE).
"""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bridgepath import case  # noqa: E402
from bridgepath.plan import plan  # noqa: E402
from bridgepath.store import open_case_store, update_catalog  # noqa: E402

SCENARIOS = {
    "school trip with housing benefit notice": [
        ("set_goal", "school-trip-support"), ("hold_document", "housing-benefit-notice")],
    "notice corrected to basic income": [
        ("set_goal", "school-trip-support"), ("hold_document", "housing-benefit-notice"),
        ("correct_document", "housing-benefit-notice", "basic-income-notice")],
    "sublet registration with passport": [
        ("set_goal", "register-residence"), ("hold_document", "id-document")],
    "child benefit after tax ID letter": [
        ("set_goal", "child-benefit-goal"), ("hold_document", "birth-certificate"),
        ("hold_document", "tax-id-letter"), ("mark_started", "child-benefit")],
}


class Neo4jConnection:
    """The small part of the Relate connection API that BridgePath uses."""

    def __init__(self, tx) -> None:
        self.tx = tx

    def execute(self, query: str, params: dict | None = None) -> "Neo4jConnection":
        self.result = self.tx.run(query, params or {})
        return self

    def fetchall(self) -> list:
        return list(self.result)

    def fetchone(self):
        return self.result.single()

    def consume(self) -> None:
        self.result.consume()


def run(conn, steps: list[tuple]) -> tuple[dict, float]:
    case.new_case(conn, "parity")
    for name, *args in steps:
        getattr(case, name)(conn, "parity", *args)
    started = perf_counter()
    result = plan(conn, "parity")
    return result, (perf_counter() - started) * 1000


def unordered(value):
    """Lists from collect() without ORDER BY are sets: compare them sorted."""
    if isinstance(value, dict):
        return {key: unordered(item) for key, item in value.items()}
    if isinstance(value, list):
        items = [unordered(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    return value


def normalize(result: dict) -> str:
    """Compare facts, not timestamps, engine value types or unordered list order."""
    data = json.loads(json.dumps(result, default=str, sort_keys=True))
    for item in data["held"]:
        item.pop("recordedAt", None)
    return json.dumps(unordered(data), sort_keys=True)


def main() -> None:
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(
        os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"]))
    database = os.getenv("NEO4J_DATABASE") or "neo4j"
    rows, same = [], 0
    with driver, driver.session(database=database) as session:
        for title, steps in SCENARIOS.items():
            relate_conn = open_case_store(None)
            update_catalog(ROOT / "catalog" / "katalog.rl", relate_conn)
            relate_plan, relate_ms = run(relate_conn, steps)
            relate_conn.close()
            tx = session.begin_transaction()
            try:
                neo4j_plan, neo4j_ms = run(Neo4jConnection(tx), steps)
            finally:
                tx.rollback()
            equal = normalize(relate_plan) == normalize(neo4j_plan)
            same += equal
            steps_total = sum(len(v["steps"]) for v in relate_plan["variants"])
            rows.append(f"| {title} | {steps_total} | {'identical' if equal else 'DIFFERENT'} "
                        f"| {relate_ms:.1f} ms | {neo4j_ms:.1f} ms |")
    print("| Scenario | Plan steps | Result | Relate (embedded) | Neo4j (server) |")
    print("| --- | ---: | --- | ---: | ---: |")
    print("\n".join(rows))
    print(f"\n{same}/{len(SCENARIOS)} identical plans from the same Python and Cypher code (unordered lists compared as sets).")
    sys.exit(0 if same == len(SCENARIOS) else 1)


if __name__ == "__main__":
    main()
