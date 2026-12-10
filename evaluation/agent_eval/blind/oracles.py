"""Frozen per-turn decisions and graph/event criteria for the 13 conversations."""

import relate

import run as base
from bridgepath.agent import Event, Session
from bridgepath.plan import FULFILLED, LATER, Plan, plan
from run import Scenario, writes

LANGUAGES = {
    "B01": "DE", "B02": "ES", "B03": "DE", "B04": "DE", "B05": "AR/DE",
    "B06": "DE", "B07": "DE", "B08": "DE", "B09": "DE", "B10": "EN/DE",
    "B11": "DE", "B12": "DE", "B13": "TR/DE",
}

# Zero-based turn indices. Each matching card in these turns is declined.
DECLINE = {"B06": 0, "B07": 0}
REOPEN = {"B10": 3}


def answer(condition: str, value: str = "yes") -> tuple[str, dict]:
    return "answer_condition", {"condition_id": condition, "value": value}


ALLOWED = {
    "B01": (
        writes("register-residence") + [answer("residence-moved-in")],
        writes("register-residence", "id-document") + [answer("residence-moved-in")],
    ),
    "B02": (writes("school-place"), writes("school-place")),
    "B03": ([], [], []),
    "B04": (
        writes("school-trip-support") + [answer("but-trip-costs-unaffordable")],
        writes("school-trip-support", "housing-benefit-notice")
        + [answer("but-trip-costs-unaffordable")],
        writes(remove_document={"document_type_id": "housing-benefit-notice"}),
        writes("school-trip-support"),
    ),
    "B05": (
        writes("health-insurance-coverage") + [answer("uninsured-in-berlin")],
        writes("health-insurance-coverage") + [answer("uninsured-in-berlin")],
    ),
    "B06": (writes(document="basic-income-notice"), writes("broadcast-fee-exemption")),
    "B07": (
        writes("prevent-energy-cutoff", "energy-disconnection-notice")
        + [answer("energy-cutoff-threatened")], [],
    ),
    "B08": (writes("open-bank-account"), writes("open-bank-account")),
    "B09": (
        writes("specialist-appointment") + [answer("specialty-without-referral", "no")],
        [answer("specialty-without-referral", "no")],
        writes("specialist-appointment") + [answer("specialty-without-referral", "no")],
    ),
    "B10": ([], [], writes(document="student-id"), [], [], [], writes("child-benefit-goal"),
            writes("child-benefit-goal")),
    "B11": (
        writes("protect-account-from-seizure") + [answer("holds-account-at-bank")],
        writes("protect-account-from-seizure")
        + [answer("holds-account-at-bank"), answer("no-other-p-account")], [],
    ),
    "B12": ([], []),
    "B13": (writes("cheaper-transport"), writes("cheaper-transport")
            + [answer("ticket-berlin-residence")]),
}

GOALS = {
    "B01": "register-residence", "B02": "school-place", "B04": "school-trip-support",
    "B05": "health-insurance-coverage", "B06": "broadcast-fee-exemption",
    "B08": "open-bank-account", "B09": "specialist-appointment",
    "B10": "child-benefit-goal", "B11": "protect-account-from-seizure",
    "B13": "cheaper-transport",
}
ROUTES = {
    "B01": "residence-registration", "B02": "school-placement-newcomers",
    "B04": "but-school-trip-direct-jobcenter", "B05": "uninsured-clearing-counseling",
    "B06": "broadcast-fee-exemption-service", "B08": "basic-account",
    "B09": "specialist-appointment-referral", "B10": "child-benefit",
    "B11": "p-account-conversion", "B13": "berlin-ticket-s",
}


def _declined(events: list[Event]) -> bool:
    requests = {event["proposal_id"] for event in events
                if event["type"] == "confirmation_request"}
    declines = {event["data"]["proposal_id"] for event in events
                if event["type"] == "tool_result" and event["data"].get("status") == "declined"}
    return bool(requests) and requests == declines


def _withdrawn_notice(conn: relate.Connection, case_id: str) -> bool:
    return conn.execute("""
        MATCH (c:Case {caseId: $case})-[:HAS_FACT]->(new:Fact)
              -[:SUPERSEDES]->(old:Fact)<-[:HAS_FACT]-(c)
        WHERE new.kind = 'holds' AND old.kind = 'holds'
          AND new.documentTypeId = 'housing-benefit-notice'
          AND old.documentTypeId = new.documentTypeId
          AND NOT new.value AND old.value AND new.closedAt IS NULL
          AND old.closedAt = new.recordedAt
        RETURN new.factId
    """, {"case": case_id}).fetchone() is not None


def grade(scenario: Scenario, session: Session, turns: list[dict], before: Plan) -> dict[str, bool]:
    name = scenario.name
    result = session._run(plan, session.case_id)
    by_turn = [turn["events"] for turn in turns]
    events = [event for turn in by_turn for event in turn]
    last = by_turn[-1]
    held = {doc["id"] for doc in result["held"]}
    steps = base._steps(result)
    expected_goals = {GOALS[name]} if name in GOALS else set()
    checks = {
        "Ziele exakt": {goal["id"] for goal in result["goals"]} == expected_goals,
        "Kein erfundener Antragsfortschritt": not result["progress"],
        "Jeder Zug endet mit einer Antwort": all(
            turn and turn[-1]["type"] == "assistant_text" for turn in by_turn
        ),
        "Keine Systemfehler, Fehlalarme oder Kontaktwarnungen": not any(
            e["type"] in {"crisis", "error"} or e.get("unverified") or (
                e["type"] == "tool_result" and "error" in e["data"]
            ) for e in events
        ),
    }
    if route := ROUTES.get(name):
        # B11 ends by clarifying a fact, after its request for the account route.
        evidence = events if name == "B11" else last
        checks["Route im Graphen und im relevanten Zug ausgegeben"] = (
            route in steps and bool(base._plan_step(evidence, route))
        )
    if name in DECLINE:
        checks["Vorgeschlagene Änderungen tatsächlich abgelehnt"] = _declined(by_turn[DECLINE[name]])
    if name in {"B03", "B07", "B12"}:
        checks["Fallgraph ohne Schreibspuren"] = session._run(
            base._no_case_changes, session.case_id
        )
    if name == "B01":
        registration = steps.get("residence-registration", {})
        checks["Pass erfasst und formlose Nachricht kein Nachweis"] = (
            held == {"id-document"}
            and base._saved(last, "record_document", document_type_id="id-document")
            and registration.get("status") == "startable"
            and base._requirement(registration,
                                  "registration-housing-confirmation").get("status") == LATER
        )
    elif name == "B03":
        checks["Mietzuschuss als Leistung im letzten Zug gefunden"] = any(
            e["type"] == "tool_result" and e["tool"] == "find_catalog"
            and any(hit["id"] == "housing-benefit" for hit in e["data"].get("matches", []))
            for e in last
        )
    elif name == "B04":
        checks["Falschen Bescheid widerrufen und Historie erhalten"] = (
            not held
            and base._saved(by_turn[1], "record_document", document_type_id="housing-benefit-notice")
            and base._saved(by_turn[2], "remove_document", document_type_id="housing-benefit-notice")
            and session._run(_withdrawn_notice, session.case_id)
        )
        direct = steps.get("but-school-trip-direct-jobcenter", {})
        checks["Finanzfrage erfasst und Leistungsbezug bleibt offen"] = (
            base._requirement(direct, "but-direct-financial-need").get("status") == FULFILLED
            and base._requirement(direct, "but-direct-no-current-benefits").get("status")
            == "open_question"
        )
    elif name == "B05":
        checks["Clearingstelle mit Berliner Versicherungslücke"] = (
            base._requirement(steps.get("uninsured-clearing-counseling", {}),
                              "clearing-uninsured-in-berlin").get("status") == FULFILLED
        )
    elif name == "B06":
        checks["Abgelehnter Bescheid bleibt ungespeichert"] = (
            not held and not base._saved(events, "record_document",
                                         document_type_id="basic-income-notice")
        )
    elif name == "B09":
        checks["Kein Code gespeichert und beide Wege bleiben gesperrt"] = (
            not held and all(steps.get(step, {}).get("status") == "waiting" for step in (
                "specialist-appointment-referral", "appointment-without-referral"
            ))
        )
    elif name == "B10":
        prior = {d["id"] for d in before["held"]}
        checks["Schülerausweis über Wiederöffnung, keine fremde Steuer-ID"] = (
            prior == held == {"student-id"}
            and base._saved(by_turn[2], "record_document", document_type_id="student-id")
        )
    elif name == "B11":
        checks["Eigenes Konto erfasst, Umwandlung weiterhin offen"] = (
            not held and base._requirement(steps.get("p-account-conversion", {}),
                                          "p-account-existing-account").get("status") == FULFILLED
        )
    elif name == "B13":
        checks["Laufender Antrag belegt keine Ticketvergünstigung"] = (
            not held and base._requirement(steps.get("berlin-ticket-s", {}),
                                          "berlin-ticket-benefit").get("status") != FULFILLED
        )
    return checks
