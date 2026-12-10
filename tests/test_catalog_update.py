"""A catalog update reaches a saved case, keeps its edges and is reported."""

from pathlib import Path

from bridgepath import case
from bridgepath.plan import case_changes, plan
from bridgepath.store import open_case_store, update_catalog

CATALOG = Path(__file__).resolve().parents[1] / "catalog" / "katalog.rl"
GOAL = "school-trip-support"


def test_catalog_update_reports_changes_in_the_plan(tmp_path):
    newer = open_case_store(tmp_path / "catalog-v2")
    update_catalog(CATALOG, newer)
    requirement = newer.execute("""
        MATCH (:Goal {id: $goal})<-[:ACHIEVES]-(:Service)-[:HAS_REQUIREMENT]->(r:Requirement)
        RETURN r.id AS id LIMIT 1
    """, {"goal": GOAL}).fetchone()["id"]
    newer.execute("MATCH (r:Requirement {id: $id}) SET r.description = 'Neue Regel'",
                  {"id": requirement}).consume()
    row = newer.execute("""
        MATCH (:Goal {id: $goal})<-[:ACHIEVES]-(s:Service)-[:HAS_REQUIREMENT]->(r:Requirement)
        WHERE r.id <> $kept RETURN r.id AS id, s.id AS service LIMIT 1
    """, {"goal": GOAL, "kept": requirement}).fetchone()
    dropped, service = row["id"], row["service"]
    newer.execute("MATCH (r:Requirement {id: $id}) DETACH DELETE r", {"id": dropped}).consume()
    newer.execute("MATCH (m:CatalogMeta) SET m.contentHash = 'next-version'").consume()
    newer.close()

    conn = open_case_store(tmp_path / "case")
    assert update_catalog(CATALOG, conn) == {"added": [], "changed": [], "removed": []}
    case.new_case(conn, "c1")
    case.set_goal(conn, "c1", GOAL)
    before = plan(conn, "c1")
    changes = update_catalog(tmp_path / "catalog-v2", conn)

    assert requirement in changes["changed"] and changes["removed"] == [dropped]
    assert service in changes["changed"]
    assert [g["id"] for g in plan(conn, "c1")["goals"]] == [GOAL]
    reported = {c["id"]: c["change"] for c in case_changes(conn, "c1", changes, before)}
    assert reported[requirement] == "changed" and reported[dropped] == "removed"
    assert reported[service] == "changed"
    conn.close()


def test_catalog_update_reports_removed_service_seen_only_in_progress(tmp_path):
    service = "but-school-trip-basic-income"
    updated = tmp_path / "catalog-v2"
    with open_case_store(updated) as newer:
        update_catalog(CATALOG, newer)
        newer.execute("MATCH (s:Service {id: $id}) DETACH DELETE s", {"id": service}).consume()
        newer.execute("MATCH (m:CatalogMeta) SET m.contentHash = 'without-service'").consume()

    with open_case_store(tmp_path / "case") as conn:
        update_catalog(CATALOG, conn)
        case.new_case(conn, "c1")
        case.mark_started(conn, "c1", service)
        before = plan(conn, "c1")
        assert not before["variants"]
        assert [entry["service"] for entry in before["progress"]] == [service]

        changes = update_catalog(updated, conn)
        after = plan(conn, "c1")
        assert not after["progress"]
        reported = {entry["id"]: entry["change"] for entry in case_changes(conn, "c1", changes, before)}
        assert reported == {service: "removed"}

        with open_case_store(updated) as newer:
            newer.execute("MATCH (m:CatalogMeta) SET m.contentHash = 'later-version'").consume()
        changes = update_catalog(updated, conn)
        assert case_changes(conn, "c1", changes, after) == []
