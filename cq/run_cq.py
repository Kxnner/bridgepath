"""Run the catalog, demo case and schema competency questions."""

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from graphlib import CycleError, TopologicalSorter
from hashlib import file_digest
from pathlib import Path
from shutil import copyfile
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

import relate

ROOT = Path(__file__).resolve().parents[1]
if __package__ in {None, ""}:
    sys.path.insert(0, str(ROOT))

from bridgepath.case import (  # noqa: E402
    answer_condition, correct_document, drop_document, hold_document, mark_completed,
    mark_started, new_case, set_goal,
)
from bridgepath.plan import FULFILLED, LATER, PLAN, QUESTION, graph_view, plan  # noqa: E402
from bridgepath.store import (  # noqa: E402
    delete_case_store, open_case_store, update_catalog,
)

CATALOG = ROOT / "catalog" / "katalog.rl"
HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
A_HOUSING = "but-school-trip-housing-supplement"
A_BASIC = "but-school-trip-basic-income"
A_DIRECT = "but-school-trip-direct-jobcenter"
REGISTRATION = "residence-registration"
CHILD_BENEFIT = "child-benefit"
SCHOOL = "school-placement-newcomers"
ACCOUNT = "basic-account"
TAX = "tax-id-allocation"
COUNSELING = ["adult-migration-counseling", "berlin-welcome-center"]
RULES = sorted([
    ["EXCLUDES", "basic-income-support", "housing-benefit", "wogg-exclusion"],
    ["HAS_PRIORITY_OVER", "child-supplement", "basic-income-support", "sgb-priority"],
    ["HAS_PRIORITY_OVER", "housing-benefit", "basic-income-support", "sgb-priority"],
    ["HAS_PRIORITY_OVER", "energy-installment-request", "energy-debt-help-social-office",
     "vzb-energy-cutoff"],
    ["HAS_PRIORITY_OVER", "energy-installment-request", "energy-debt-loan-jobcenter",
     "jobcenter-energy-debts"],
])
BASIC_INCOME_DOORS = ["berlin-ticket-s", "broadcast-fee-exemption-service",
                      "co-payment-exemption-service", "energy-debt-loan-jobcenter",
                      "p-account-certificate-jobcenter", "statutory-health-insurance-membership"]
DOC_DEPENDENCY = (
    "(a:Service)-[:HAS_REQUIREMENT]->(:Requirement)-[:ACCEPTS]->"
    "(:EvidenceTypeList)-[:INCLUDES]->(:DocumentType)<-[:ISSUES]-(b:Service)"
)


def rows(conn: relate.Connection, query: str, **params: Any) -> list[dict]:
    return [dict(r) for r in conn.execute(query, params).fetchall()]


def column(conn: relate.Connection, query: str, **params: Any) -> list:
    return [next(iter(row.values())) for row in rows(conn, query, **params)]


class Report:
    def __init__(self) -> None:
        self.results: dict[str, tuple[Any, Any, bool]] = {}

    def check(self, name: str, expected: Any, actual: Callable[[], Any]) -> None:
        try:
            result = actual()
        except Exception as exc:
            self.results[name] = (expected, f"{type(exc).__name__}: {exc}", False)
        else:
            self.results[name] = (expected, result, result == expected)

    def table(self) -> str:
        lines = ["| Question | Expected | Actual | PASS/FAIL |",
                 "| --- | --- | --- | --- |"]
        for name, (expected, actual, passed) in self.results.items():
            cells = [
                json.dumps(v, ensure_ascii=False, default=str, sort_keys=True)
                .replace("|", "&#124;").replace("`", "&#96;")
                for v in (expected, actual)
            ]
            lines.append(f"| {name} | `{cells[0]}` | `{cells[1]}` | "
                         f"{'PASS' if passed else 'FAIL'} |")
        return "\n".join(lines)


def catalog_checks(conn: relate.Connection, report: Report) -> None:
    report.check("K1", [
        [A_BASIC, "jobcenter"], [A_DIRECT, "jobcenter"],
        [A_HOUSING, "housing-allowance-office"],
    ], lambda: column(conn, """
        MATCH (:Goal {id:'school-trip-support'})<-[:ACHIEVES]-(s:Service)
              -[:HANDLED_BY]->(a:Authority)
        RETURN [s.id,a.id] AS variant ORDER BY s.id
    """))
    report.check("K2", [
        ["registration-certificate", REGISTRATION, "applicant"],
        ["tax-id-letter", TAX, "authority"],
    ], lambda: column(conn, """
        MATCH (s:Service)-[:ISSUES]->(d:DocumentType)
        WHERE d.id IN ['registration-certificate', 'tax-id-letter']
        RETURN [d.id,s.id,s.initiatedBy] AS issuer ORDER BY d.id, s.id
    """))
    report.check("K3", [[CHILD_BENEFIT, TAX, REGISTRATION]], lambda: column(conn, """
        MATCH (start:Service {id:'child-supplement'})
        MATCH ACYCLIC (start) ((x:Service)-[:HAS_REQUIREMENT]->(:Requirement)
            -[:ACCEPTS]->(:EvidenceTypeList)-[:INCLUDES]->(:DocumentType)
            <-[:ISSUES]-(next:Service)){3} (:Service)
        RETURN DISTINCT [s IN next | s.id] AS chain
    """))
    # The catalog grows: every expected door must stay reachable, new doors may appear.
    expected_doors = {"basic-income-notice": {*BASIC_INCOME_DOORS, A_BASIC},
                      "housing-benefit-notice": {"berlin-ticket-s", A_HOUSING}}
    forbidden_doors = {"housing-benefit-notice": {"broadcast-fee-exemption-service"}}
    report.check("K4", [["basic-income-notice", [], []], ["housing-benefit-notice", [], []]],
                 lambda: [[r["doc"], sorted(expected_doors[r["doc"]] - set(r["services"])),
                           sorted(forbidden_doors.get(r["doc"], set()).intersection(r["services"]))]
                          for r in rows(conn, """
        MATCH (d:DocumentType)<-[:INCLUDES]-(:EvidenceTypeList)<-[:ACCEPTS]-
              (:Requirement)<-[:HAS_REQUIREMENT]-(s:Service)
        WHERE d.id IN ['basic-income-notice', 'housing-benefit-notice']
        RETURN d.id AS doc, collect(DISTINCT s.id) AS services ORDER BY doc
    """)])  # lists missing expected doors and any forbidden doors
    report.check("K5", {"rules": RULES, "missing guidance": []}, lambda: {
        "rules": sorted(column(conn, """
            MATCH (s:Service)-[r:EXCLUDES|HAS_PRIORITY_OVER]->(t:Service)
            RETURN [type(r),s.id,t.id,r.sourceId] AS rule
        """)),
        "missing guidance": column(conn, """
            MATCH (s:Service)-[r:EXCLUDES|HAS_PRIORITY_OVER]->(:Service)
            WHERE r.note IS NULL
               OR (r.sourceId = 'wogg-exclusion' AND NOT r.note CONTAINS 'Unterkunftskosten')
               OR (r.sourceId = 'sgb-priority' AND NOT (
                   r.note CONTAINS 'vorrangig prüfen' AND r.note CONTAINS 'Einzelfall'))
            RETURN s.id
        """),
    })
    report.check("K6", {"requirements": [], "edges": []}, lambda: {
        "requirements": column(conn, """
            MATCH (r:Requirement)
            WHERE NOT EXISTS {
                MATCH (r)-[:SUPPORTED_BY]->(s:Source)
                WHERE s.url STARTS WITH 'https://' AND s.retrievedAt IS NOT NULL
            } RETURN r.id ORDER BY r.id
        """),
        "edges": column(conn, """
            MATCH (a:CatalogItem)-[r:EXCLUDES|HAS_PRIORITY_OVER|ISSUES|INCLUDES]->
                  (b:CatalogItem)
            WHERE (type(r) <> 'INCLUDES' OR coalesce(r.canSubmitLater, false)
                   OR r.sourceId IS NOT NULL)
              AND NOT EXISTS {
                  MATCH (s:Source {id:r.sourceId})
                  WHERE s.url STARTS WITH 'https://' AND s.retrievedAt IS NOT NULL
              }
            RETURN [a.id,type(r),b.id] AS edge ORDER BY a.id, b.id, type(r)
        """),
    })
    report.check("K8", {
        "emergency and crisis": ["big-hotline", "fire-and-rescue-emergency", "medical-on-call-line", "police-emergency",
                    "telephone-counseling", "violence-against-women-helpline"],
        "counseling": COUNSELING,
    }, lambda: {
        "emergency and crisis": column(conn, """
            MATCH (c:Contact)
            WHERE c.phone <> '' AND c.hours <> '' AND c.url STARTS WITH 'https://'
              AND (c.kind = 'emergency' OR (c.kind = 'counseling'
                   AND c.id IN ['telephone-counseling',
                                'violence-against-women-helpline',
                                'big-hotline', 'medical-on-call-line']))
              AND (c.id <> 'fire-and-rescue-emergency' OR c.phone = '112')
              AND (c.id <> 'police-emergency' OR c.phone = '110')
            RETURN c.id ORDER BY c.id
        """),
        "counseling": column(conn, """
            MATCH (:Condition {id:'residence-status-clear'})<-[:ASKS]-
                  (:Requirement)-[:ADVICE_FROM]->(c:Contact {kind:'counseling'})
            RETURN c.id ORDER BY c.id
        """),
    })


def cycles(conn: relate.Connection) -> list:
    # ACYCLIC omits self-edges, which must also be checked explicitly.
    deps = TopologicalSorter()
    cypher = f"MATCH ACYCLIC {DOC_DEPENDENCY} RETURN a.id AS src, b.id AS dst"
    for row in rows(conn, cypher):
        deps.add(row["src"], row["dst"])
    direct = column(conn, f"MATCH {DOC_DEPENDENCY} WHERE a = b RETURN DISTINCT a.id")
    try:
        tuple(deps.static_order())
    except CycleError as exc:
        return sorted(set(direct) | set(exc.args[1]))
    return direct


def schema_checks(conn: relate.Connection, report: Report) -> None:
    report.check("K7/S1", [], lambda: column(conn, """
        MATCH (s:Service) WHERE NOT EXISTS { (s)-[:HANDLED_BY]->(:Authority) }
        RETURN s.id ORDER BY s.id
    """))
    report.check("S2", [], lambda: column(conn, """
        MATCH (r:Requirement)
        WHERE (NOT EXISTS { (r)-[:ACCEPTS]->(:EvidenceTypeList) } AND
               NOT EXISTS { (r)-[:ASKS]->(:Condition) })
           OR NOT EXISTS { (r)-[:SUPPORTED_BY]->(:Source) }
        RETURN r.id ORDER BY r.id
    """))
    report.check("S3", [], lambda: column(conn, """
        MATCH (e:EvidenceTypeList)
        WHERE NOT EXISTS { (e)-[:INCLUDES]->(:DocumentType) }
        RETURN e.id ORDER BY e.id
    """))
    report.check("S4", [], lambda: column(conn, """
        MATCH (g:Goal) WHERE NOT EXISTS { (:Service)-[:ACHIEVES]->(g) }
        RETURN g.id ORDER BY g.id
    """))
    report.check("S5", [], lambda: cycles(conn))
    expected = {"label/ID errors": 0, "duplicates": [], "constraint": 1}
    report.check("S6", expected, lambda: {
        "label/ID errors": column(conn, """
            MATCH (n) WHERE NOT n:CatalogItem OR size(labels(n)) <> 2 OR n.id IS NULL
            RETURN count(n)
        """)[0],
        "duplicates": column(conn, """
            MATCH (n:CatalogItem) WITH n.id AS id,count(*) AS n
            WHERE n > 1 RETURN id ORDER BY id
        """),
        "constraint": len([
            r for r in rows(conn, "SHOW CONSTRAINTS")
            if r["type"] in {"UNIQUENESS", "NODE_PROPERTY_UNIQUENESS"}
            and r["labelsOrTypes"] == ["CatalogItem"] and r["properties"] == ["id"]
        ]),
    })


def demo(conn: relate.Connection, goals: list[str], docs: list[str]) -> str:
    case_id = new_case(conn)
    for goal in goals:
        set_goal(conn, case_id, goal)
    for doc in docs:
        hold_document(conn, case_id, doc)
    return case_id


def steps(result: dict) -> dict[str, dict]:
    return {s["id"]: s for v in result["variants"] for s in v["steps"]}


def startable(result: dict) -> list[str]:
    return sorted({s["id"] for v in result["variants"] for s in v["steps"]
                   if s["status"] == "startable" and not s["followUpOnly"]})


def notice_routes(result: dict) -> list[str]:
    by_id = steps(result)
    return [
        service for service, requirement in (
            (A_BASIC, "but-basic-income-entitlement"),
            (A_HOUSING, "but-housing-eligible-benefit"),
        )
        if requirements(by_id[service])[requirement]["status"] == FULFILLED
    ]


def recommended(result: dict) -> list[str]:
    """Routes the plan query ranks first, one per goal."""
    return [v["service"] for v in result["variants"] if v["recommended"]]


def requirements(step: dict) -> dict[str, dict]:
    return {req["id"]: req for req in step["requirements"]}


def authorities(step: dict) -> list[str]:
    return sorted(a["id"] for a in step["authorities"])


def f1(result: dict) -> dict:
    step = steps(result)[A_HOUSING]
    reqs = requirements(step)
    variant = next(v for v in result["variants"] if v["service"] == A_HOUSING)
    chain = [s["depth"] for s in variant["steps"]]
    return {
        "notice routes": notice_routes(result),
        "recommended": recommended(result),
        "variants": sorted(v["service"] for v in result["variants"]),
        "authority": authorities(step),
        "notice": reqs["but-housing-eligible-benefit"]["status"],
        "outstanding": sorted(req["id"] for req in reqs.values()
                        if req["status"] != FULFILLED),
        "step order": chain == sorted(chain, reverse=True) and chain[-1] == 0,
        "school attendance alternatives": sorted(
            [d["id"] for d in group["allOf"]]
            for group in reqs["but-housing-school-attendance"]["anyOf"]
        ),
    }


def f3(result: dict) -> dict:
    benefits = {"child-supplement", "housing-benefit", "basic-income-support"}
    direct = steps(result)[A_DIRECT]
    return {
        "routes": {v["service"]: sorted(benefits & {s["id"] for s in v["steps"]})
                for v in result["variants"]},
        "direct route": {
            "authority": authorities(direct),
            "requirements": sorted([r["id"], r["status"]]
                                      for r in direct["requirements"]),
            "financial assessment": requirements(direct)[
                "but-direct-financial-need"]["assessmentOnly"],
            "sourced evidence": all(any(src["quote"] and src["url"]
                              for src in r["sources"]) for r in direct["requirements"]),
        },
        "guidance": sorted([n["kind"], n["src"], n["dst"], n["source"]["id"]]
                           for n in result["hints"] if n["note"]),
    }


def income_usage(result: dict) -> dict:
    variant = next(v for v in result["variants"] if v["service"] == A_HOUSING)
    uses = [(step["id"], d["held"]) for step in variant["steps"]
            for req in step["requirements"] for group in req["anyOf"]
            for d in group["allOf"] if d["id"] == "income-proof"]
    return {
        "held": any(held for _, held in uses),
        "missing": any(not held for _, held in uses),
        "used by": sorted({sid for sid, _ in uses}),
    }


def a_checks(report: Report) -> None:
    with open_case_store() as conn:
        update_catalog(CATALOG, conn)
        a = demo(conn, ["school-trip-support"], [
            "id-document", "tenancy-agreement", "birth-certificate", "income-proof",
        ])
        a0 = plan(conn, a)
        report.check("F3", {
            "routes": {A_HOUSING: ["child-supplement", "housing-benefit"],
                     A_BASIC: ["basic-income-support"], A_DIRECT: []},
            "direct route": {
                "authority": ["jobcenter"],
                "requirements": [
                    ["but-direct-financial-need", "open_question"],
                    ["but-direct-no-current-benefits", "open_question"],
                    ["but-direct-student-status", "open_question"],
                    ["but-direct-trip-confirmation", "missing"],
                ],
                "financial assessment": True, "sourced evidence": True,
            },
            "guidance": [rule for rule in RULES if rule[3] in ("sgb-priority", "wogg-exclusion")],
        }, lambda: f3(a0))
        drop_document(conn, a, "income-proof")
        missing_income = plan(conn, a)
        hold_document(conn, a, "income-proof")
        uses = ["child-supplement", "housing-benefit"]
        report.check("F4", [
            {"held": True, "missing": False, "used by": uses},
            {"held": False, "missing": True, "used by": uses},
        ], lambda: [income_usage(a0), income_usage(missing_income)])

        hold_document(conn, a, "housing-benefit-notice")
        a1 = plan(conn, a)
        report.check("F1", {
            "notice routes": [A_HOUSING], "authority": ["housing-allowance-office"],
            "recommended": [A_HOUSING],
            "variants": [A_BASIC, A_DIRECT, A_HOUSING],
            "school attendance alternatives": [["school-attendance-certificate"], ["student-id"]],
            "notice": FULFILLED, "step order": True, "outstanding": [
                "but-housing-child-benefit", "but-housing-school-attendance",
                "but-housing-trip-confirmation",
            ],
        }, lambda: f1(a1))
        report.check("F9", [], lambda: [
            s["id"] for s in steps(a1).values()
            if not any(source["url"] and isinstance(source["retrievedAt"], date)
                       for source in s["sources"])
            or any(not r["sources"] for r in s["requirements"])
        ])

        correct_document(conn, a, "housing-benefit-notice", "basic-income-notice")
        a2 = plan(conn, a)
        report.check("F2", {
            "notice routes": [A_BASIC], "authority": ["jobcenter"], "recommended": [A_BASIC],
            "history": [["basic-income-notice", "housing-benefit-notice", True, True]],
            "active notices": ["basic-income-notice"],
            "graph view": True,
            "missing opportunities": [[], []],
        }, lambda: {
            "notice routes": notice_routes(a2), "recommended": recommended(a2),
            "authority": authorities(steps(a2)[A_BASIC]),
            "history": column(conn, """
                MATCH (c:Case {caseId:$case})-[:HAS_FACT]->(n:Fact {kind:'holds'})
                      -[:SUPERSEDES]->(o:Fact {documentTypeId:'housing-benefit-notice'})
                      <-[:HAS_FACT]-(c)
                RETURN [n.documentTypeId,o.documentTypeId,n.closedAt IS NULL,
                        o.closedAt = n.recordedAt] AS correction
            """, case=a),
            "active notices": column(conn, """
                MATCH (:Case {caseId:$case})-[:HOLDS]->(d:DocumentType)
                WHERE d.id IN ['basic-income-notice','housing-benefit-notice']
                RETURN d.id ORDER BY d.id
            """, case=a),
            # Expected opportunities must stay; a growing catalog may add more.
            "missing opportunities": [
                sorted(set(expected) - {o["service"] for o in result["opportunities"]
                        if doc in o["documents"] and any(s["url"] for s in o["sources"])})
                for result, doc, expected in [(a1, "housing-benefit-notice", ["berlin-ticket-s"]),
                                              (a2, "basic-income-notice", BASIC_INCOME_DOORS)]
            ],
            "graph view": {"source": f"case:{a}", "target": "basic-income-notice",
                            "type": "HOLDS"} in graph_view(conn, a)["edges"],
        })
        questions = {
            q["id"]: {**q, "contacts": req["contacts"]}
            for step in steps(a0).values() for req in step["requirements"]
            if req["status"] == QUESTION for q in req["conditions"]
        }
        household = questions.get("child-in-household", {})
        advice = questions.get("residence-status-clear", {}).get("contacts", [])
        report.check("F8", {
            "household": ["Lebt das Kind in Ihrem Haushalt?",
                         "Does the child live in your household?"],
            "residence status": COUNSELING,
        }, lambda: {
            "household": [household.get(key) for key in ("question", "questionEn")],
            "residence status": sorted(c["id"] for c in advice),
        })


def goal_checks(report: Report) -> None:
    """Generic invariants over every goal, so new topics are covered automatically."""
    with open_case_store() as conn:
        update_catalog(CATALOG, conn)
        goals = column(conn, "MATCH (g:Goal) RETURN g.id ORDER BY g.id")
        plans = {}
        for goal in goals:
            plans[goal] = plan(conn, demo(conn, [goal], []))["variants"]
        report.check("G1", [], lambda: [
            goal for goal, variants in plans.items()
            if not variants or any(v["goal"] != goal for v in variants)
        ])
        report.check("G2", [], lambda: sorted({
            f"{goal}:{v['service']}:{step['id']}"
            for goal, variants in plans.items() for v in variants for step in v["steps"]
            if not step["authorities"] or not step["sources"]
        }))
        # Chains longer than the bound in plan.cypher would lose their order.
        depth = int(re.search(r"\)\{0,(\d+)\} \(step:Service\)", PLAN).group(1))
        report.check("G3", [], lambda: column(conn, """
            MATCH (:Goal)<-[:ACHIEVES]-(root:Service)
            MATCH ACYCLIC (root) ((x:Service)-[:HAS_REQUIREMENT]->(:Requirement)
                -[:ACCEPTS]->(:EvidenceTypeList)-[:INCLUDES]->(:DocumentType)
                <-[:ISSUES]-(next:Service))+ (:Service)
            WITH root.id AS root, max(size(next)) AS hops WHERE hops > $limit
            RETURN DISTINCT [root, hops] AS chain ORDER BY chain
        """, limit=depth))
        report.check("G4", [], lambda: column(conn, """
            MATCH (c:Condition)
            WHERE coalesce(c.question, '') = '' OR coalesce(c.questionEn, '') = ''
            RETURN c.id ORDER BY c.id
        """))


def f6(result: dict) -> dict:
    req = requirements(steps(result)[REGISTRATION])["registration-housing-confirmation"]
    text = req["description"]
    return {
        "startable": REGISTRATION in startable(result),
        "status": req["status"],
        "guidance": "unverzüglich mitteilen" in text and "nachreichen" in text,
        "sources": sorted(q["id"] for q in req["sources"]),
    }


def profile(conn: relate.Connection, case_id: str) -> str:
    params = {"case": case_id}
    cursor = conn.execute("PROFILE " + PLAN, params)
    count = len(cursor.fetchall())
    summary = cursor.consume()
    timings = []
    for _ in range(15):
        start = perf_counter()
        conn.execute(PLAN, params).fetchall()
        timings.append((perf_counter() - start) * 1000)
    start = perf_counter()
    plan(conn, case_id)
    full = (perf_counter() - start) * 1000
    return (f"Relate 1.2.0, case B in the directory-backed store. `PROFILE` returned "
            f"{count} rows and an execution plan. The main query read all rows in each "
            f"of 15 warm runs. Median **{median(timings):.2f} ms**, min/max "
            f"{min(timings):.2f}/{max(timings):.2f} ms. The full plan with "
            f"guidance and progress took **{full:.2f} ms**."
            if summary.plan else "`PROFILE` returned no execution plan.")


def case_links(conn: relate.Connection, case_id: str) -> list:
    return column(conn, """
        MATCH (:Case {caseId:$case})-[r:HAS_GOAL|HOLDS|STARTED|COMPLETED]->
              (n:CatalogItem)
        RETURN [type(r),n.id,coalesce(r.recordedAt,r.since,r.at)] AS reference
        ORDER BY type(r), n.id
    """, case=case_id)


def updated_bundle(root: Path) -> Path:
    target = root / "aktualisiert.rl"
    copyfile(CATALOG, target)
    with relate.connect(str(target)) as conn:
        statements = [
            """
            MATCH (s:Service {id:'child-benefit'})-[r:HANDLED_BY]->(:Authority)
            SET s.description = s.description + ' Teständerung.',
                r.region = 'Berlin-Test'
            """,
            "MATCH (s:Service {id:'school-placement-newcomers'}) DETACH DELETE s",
            """
            MATCH (g:Goal {id:'school-place'}),
                  (a:Authority {id:'district-school-coordination'}),
                  (src:Source {id:'berlin-school-route'})
            CREATE (s:Service:CatalogItem {id:'school-placement-updated',
                         name:'Schulplatzvermittlung (Test)', initiatedBy:'applicant'})
                  -[:ACHIEVES]->(g), (s)-[:HANDLED_BY {region:'Berlin'}]->(a),
                  (s)-[:DESCRIBED_BY]->(src)
            """,
            """
            MATCH (:Service {id:'basic-account'})-[r:DESCRIBED_BY]->
                  (:Source {id:'zkg-existing-account'})
            DELETE r
            """,
            "MATCH (m:CatalogMeta) SET m.contentHash = 'aktualisiert'",
        ]
        for statement in statements:
            conn.execute(statement).consume()
    return target


def catalog_change(
    conn: relate.Connection, case_id: str, root: Path, before: dict
) -> dict:
    links = case_links(conn, case_id)
    bundle = updated_bundle(root)
    update_catalog(bundle, conn)
    updated = plan(conn, case_id)
    after, old = steps(updated), steps(before)
    hidden = not any(p["service"] == SCHOOL for p in updated["progress"])
    inactive = column(conn, """
        MATCH (:Case {caseId: $case})-[:STARTED]->(s:Service {id: $id})
        RETURN s.inactive
    """, case=case_id, id=SCHOOL) == [True]
    unchanged = links == case_links(conn, case_id)
    update_catalog(CATALOG, conn)
    restored = plan(conn, case_id)
    common = old.keys() & after.keys()
    return {
        "added": sorted(after.keys() - old.keys()),
        "removed": sorted(old.keys() - after.keys()),
        "changed": sorted(s for s in common if old[s] != after[s]),
        "case links preserved": unchanged and links == case_links(conn, case_id),
        "inactive and hidden": inactive and hidden,
        "reactivated": steps(restored)[SCHOOL]["status"] == "started"
        and any(p["service"] == SCHOOL for p in restored["progress"]),
        "edge property": after[CHILD_BENEFIT]["authorities"][0]["region"],
        "old edge removed": "zkg-existing-account"
        not in {s["id"] for s in after[ACCOUNT]["sources"]},
    }


def b_checks(report: Report) -> str:
    with TemporaryDirectory(dir=OUT) as directory:
        root = Path(directory)
        store = root / "b-fall"
        with open_case_store(store) as conn:
            update_catalog(CATALOG, conn)
            b = demo(conn, ["child-benefit-goal", "school-place", "open-bank-account"],
                     ["id-document", "birth-certificate"])
            answer_condition(conn, b, "residence-moved-in", "yes")
            first = plan(conn, b)
            initial_steps = steps(first)
            report.check("F5", {
                "startable": sorted([REGISTRATION, ACCOUNT, SCHOOL, CHILD_BENEFIT]),
                "school authority": ["district-school-coordination"],
                "child benefit evidence can follow": True, "paper form": True,
            }, lambda: {
                "startable": startable(first),
                "school authority": authorities(initial_steps[SCHOOL]),
                "child benefit evidence can follow": initial_steps[CHILD_BENEFIT]["pendingEvidence"],
                "paper form": "Papierformular" in initial_steps[CHILD_BENEFIT]["description"],
            })
            report.check("F6", {
                "startable": True, "status": LATER, "guidance": True,
                "sources": ["bmg-confirmation", "bmg-guidance"],
            }, lambda: f6(first))
            measurement = profile(conn, b)
            mark_started(conn, b, REGISTRATION)
            mark_started(conn, b, CHILD_BENEFIT)

        with open_case_store(store) as conn:
            mark_completed(conn, b, REGISTRATION)
            hold_document(conn, b, "tax-id-letter")
            second = plan(conn, b)
            current = steps(second).get(CHILD_BENEFIT, {})
            report.check("F7", {
                "registration completed": True, "tax ID held": True,
                "child benefit started": True, "tax ID status": FULFILLED,
                "later evidence pending": False,
            }, lambda: {
                "registration completed": any(
                    p["service"] == REGISTRATION and p["state"] == "completed"
                    for p in second["progress"]
                ),
                "tax ID held": any(d["id"] == "tax-id-letter"
                                           for d in second["held"]),
                "child benefit started": current["status"] == "started",
                "tax ID status": requirements(current)[
                    "child-benefit-tax-identification"]["status"],
                "later evidence pending": current["pendingEvidence"],
            })
            mark_started(conn, b, SCHOOL)
            report.check("F10", {
                "inactive and hidden": True, "reactivated": True,
                "added": ["school-placement-updated"], "removed": [SCHOOL],
                "changed": [ACCOUNT, CHILD_BENEFIT], "case links preserved": True,
                "edge property": "Berlin-Test", "old edge removed": True,
            }, lambda: catalog_change(conn, b, root, second))

        def reset() -> dict:
            delete_case_store(store)
            removed = not store.exists()
            with open_case_store(store) as conn:
                return {"directory removed": removed, "nodes after restart":
                        column(conn, "MATCH (n) RETURN count(n)")[0]}

        report.check("F11", {"directory removed": True, "nodes after restart": 0}, reset)
        return measurement


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-report", action="store_true", help="Update CQ_RESULTS.md")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    report = Report()
    with relate.connect(str(CATALOG), read_only=True) as conn:
        catalog_checks(conn, report)
        schema_checks(conn, report)
    a_checks(report)
    measurement = b_checks(report)
    goal_checks(report)
    order = [f"{prefix}{i}" for prefix, total in (("K", 8), ("F", 11), ("S", 6), ("G", 4))
             for i in range(1, total + 1)]
    order[order.index("K7")] = "K7/S1"
    order.remove("S1")
    report.results = {name: report.results[name] for name in order}
    passed = sum(success for _, _, success in report.results.values())
    table = report.table()
    summary = f"**{passed}/{len(order)} PASS**."
    if args.write_report:
        results = HERE / "CQ_RESULTS.md"
        findings = results.read_text(encoding="utf-8").partition("## Findings")[2]
        with CATALOG.open("rb") as snapshot:
            digest = file_digest(snapshot, "sha256").hexdigest()
        results.write_text(
            f"# Competency question results\n\n{summary}\n\n"
            f"- Run date (UTC): {datetime.now(UTC):%Y-%m-%d}\n"
            f"- Snapshot SHA-256 (`catalog/katalog.rl`): `{digest}`\n\n{table}\n\n"
            f"## Runtime\n\n{measurement}\n\n## Findings{findings}", encoding="utf-8",
        )
    print(f"{table}\n\n{summary}\n{measurement}")
    return int(passed != len(order))


if __name__ == "__main__":
    raise SystemExit(main())
