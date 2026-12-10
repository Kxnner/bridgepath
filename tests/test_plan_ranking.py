from pathlib import Path

from bridgepath import case
from bridgepath.plan import PLAN, plan
from bridgepath.store import open_case_store, update_catalog

CATALOG = Path(__file__).resolve().parents[1] / "catalog/katalog.rl"


def test_denied_condition_keeps_preparation_without_recommending_the_route():
    goal = "protect-account-from-seizure"
    root = "p-account-conversion"
    with open_case_store() as conn:
        update_catalog(CATALOG, conn)
        case.new_case(conn, "test")
        case.set_goal(conn, "test", goal)
        case.answer_condition(conn, "test", "holds-account-at-bank", "no")
        case.answer_condition(conn, "test", "no-other-p-account", "yes")
        case.hold_document(conn, "test", "id-document")

        route, = plan(conn, "test")["variants"]
        assert route["service"] == root
        assert route["basis"]["blocked"] and not route["recommended"]
        assert [(s["id"], s["status"]) for s in route["steps"]] == [
            ("basic-account", "startable"), (root, "blocked"),
        ]
        assert conn.execute(PLAN, {"case": "test"}).fetchone()["rank"] == 1

        conn.execute("""
            MATCH (g:Goal {id: $goal})
            CREATE (:Service {id: 'alternative'})-[:ACHIEVES]->(g)
        """, {"goal": goal}).consume()
        case.mark_started(conn, "test", root)
        assert [v["service"] for v in plan(conn, "test")["variants"] if v["recommended"]] == [
            "alternative",
        ]
        case.answer_condition(conn, "test", "holds-account-at-bank", "yes")
        assert [v["service"] for v in plan(conn, "test")["variants"] if v["recommended"]] == [root]


def test_documented_exclusion_ranks_below_a_route_without_a_conflict():
    with open_case_store() as conn:
        update_catalog(CATALOG, conn)
        case.new_case(conn, "test")
        case.set_goal(conn, "test", "school-trip-support")
        case.hold_document(conn, "test", "basic-income-notice")
        conn.execute("""
            MATCH (a:Service {id: 'basic-income-support'}),
                  (b:Service {id: 'but-school-trip-housing-supplement'})
            CREATE (a)-[:EXCLUDES]->(b)
        """).consume()
        case.mark_started(conn, "test", "but-school-trip-housing-supplement")
        variants = plan(conn, "test")["variants"]
        assert variants[0]["service"] == "but-school-trip-basic-income"
        assert variants[0]["recommended"]
        excluded = next(v for v in variants if v["service"] == "but-school-trip-housing-supplement")
        assert excluded["basis"]["blocked"] and not excluded["recommended"]
