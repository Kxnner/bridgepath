"""State changes for a local case."""

from typing import Literal
from uuid import uuid4

import relate


def new_case(conn: relate.Connection, case_id: str | None = None) -> str:
    case_id = case_id or str(uuid4())
    conn.execute("""
        MERGE (c:Case {caseId: $case})
        ON CREATE SET c.createdAt = datetime()
    """, {"case": case_id}).consume()
    return case_id


def _link(conn: relate.Connection, case_id: str, target: str, label: str,
          kind: str, timestamps: str) -> None:
    row = conn.execute(f"""
        MATCH (c:Case {{caseId: $case}}), (n:{label} {{id: $id}})
        MERGE (c)-[r:{kind}]->(n) ON CREATE SET {timestamps}
        RETURN n.id AS id
    """, {"case": case_id, "id": target}).fetchone()
    if row is None:
        raise KeyError((case_id, target))


def set_goal(conn: relate.Connection, case_id: str, goal_id: str) -> None:
    _link(conn, case_id, goal_id, "Goal", "HAS_GOAL", "r.since = datetime()")


def _change_document(
    conn: relate.Connection, case_id: str, old_id: str, new_id: str, value: bool
) -> None:
    params = dict(case=case_id, old=old_id, new=new_id, value=value,
                  fact=str(uuid4()))
    result = conn.execute("""
        MATCH (c:Case {caseId: $case}), (d:DocumentType {id: $old}),
              (target:DocumentType {id: $new})
        OPTIONAL MATCH (c)-[held:HOLDS]->(d)
        WITH c, target, held WHERE $old = $new OR held IS NOT NULL
        OPTIONAL MATCH (c)-[:HAS_FACT]->(f:Fact {kind: 'holds'})
        WHERE f.closedAt IS NULL AND f.documentTypeId IN [$old, $new]
        WITH c, target, held, collect(f) AS previous, datetime() AS now
        CREATE (c)-[:HAS_FACT]->(fact:Fact {
            factId: $fact, kind: 'holds', documentTypeId: $new,
            value: $value, recordedAt: now
        })
        FOREACH (f IN previous |
            SET f.closedAt = now CREATE (fact)-[:SUPERSEDES]->(f))
        FOREACH (r IN CASE WHEN held IS NOT NULL AND (NOT $value OR $old <> $new)
                           THEN [held] ELSE [] END | DELETE r)
        FOREACH (_ IN CASE WHEN $value THEN [1] ELSE [] END |
            MERGE (c)-[r:HOLDS]->(target)
            ON CREATE SET r.since = now, r.recordedAt = now)
        RETURN fact.factId AS id
    """, params).fetchone()
    if result is None:
        raise KeyError((case_id, old_id, new_id))


def hold_document(conn: relate.Connection, case_id: str, document_id: str) -> None:
    _change_document(conn, case_id, document_id, document_id, True)


def correct_document(
    conn: relate.Connection, case_id: str, old_id: str, new_id: str
) -> None:
    if old_id == new_id:
        raise ValueError("Choose a different document type for the correction.")
    _change_document(conn, case_id, old_id, new_id, True)


def drop_document(conn: relate.Connection, case_id: str, document_id: str) -> None:
    _change_document(conn, case_id, document_id, document_id, False)


def mark_started(conn: relate.Connection, case_id: str, service_id: str) -> None:
    _link(conn, case_id, service_id, "Service", "STARTED", "r.at = datetime()")


def mark_completed(conn: relate.Connection, case_id: str, service_id: str) -> None:
    _link(conn, case_id, service_id, "Service", "COMPLETED", "r.at = datetime()")


def answer_condition(conn: relate.Connection, case_id: str, condition_id: str,
                     value: Literal["yes", "no", "unknown"]) -> None:
    answer_id = str(uuid4())
    row = conn.execute("""
        MATCH (c:Case {caseId: $case}), (q:Condition {id: $id})
        OPTIONAL MATCH (c)-[:GAVE]->(old:Answer)-[:ANSWERS]->(q)
        WHERE old.closedAt IS NULL
        WITH c, q, collect(old) AS previous, datetime() AS now
        CREATE (c)-[:GAVE]->(a:Answer {
            answerId: $answer, value: $value, recordedAt: now
        })-[:ANSWERS]->(q)
        FOREACH (old IN previous |
            SET old.closedAt = now CREATE (a)-[:SUPERSEDES]->(old))
        RETURN a.answerId AS id
    """, {"case": case_id, "id": condition_id, "answer": answer_id,
          "value": value}).fetchone()
    if row is None:
        raise KeyError((case_id, condition_id))
