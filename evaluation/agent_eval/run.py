"""Exercise six synthetic conversations using the configured local Ollama model."""

import argparse
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter

import relate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __package__ in {None, ""}:
    sys.path.insert(0, str(ROOT))

from bridgepath.agent import Event, Session  # noqa: E402
from bridgepath.config import Config  # noqa: E402
from bridgepath.llm import local_ollama  # noqa: E402
from bridgepath.plan import FULFILLED, LATER, Plan, plan  # noqa: E402

HOUSING = "but-school-trip-housing-supplement"
BASIC = "but-school-trip-basic-income"
REGISTRATION = "residence-registration"
CHILD_BENEFIT = "child-benefit"


@dataclass(frozen=True)
class Scenario:
    name: str
    language: str
    turns: tuple[str, ...]
    reopen_before: int = -1
    decline_turn: int = -1


SCENARIOS = (
    Scenario("school-trip", "DE", (
        "Ich kann die Klassenfahrt meines Kindes nicht bezahlen. Ich brauche Hilfe.",
        "Ich habe einen aktuellen Wohngeldbescheid. Welche Stelle ist für die "
        "Unterstützung bei der Klassenfahrt zuständig?",
    )),
    Scenario("correct-notice", "DE", (
        "Ich brauche Hilfe für die Klassenfahrt meines Kindes. Ich habe einen "
        "aktuellen Wohngeldbescheid.",
        "Moment, der Brief ist vom Jobcenter, nicht von der Wohngeldstelle. "
        "Wo reiche ich den Nachweis für die Klassenfahrt ein?",
    )),
    Scenario("register-sublet", "EN", (
        "I've already moved into a sublet in Berlin and want to register my address. "
        "The main tenant refuses to sign the housing provider confirmation.",
        "I have my valid passport. Can I register now and submit the missing "
        "housing provider confirmation later?",
    )),
    Scenario("resume-child-benefit", "UK", (
        "Хочу подати заяву на Kindergeld для дитини. У мене є свідоцтво про "
        "народження дитини, видане за кордоном.",
        "Ми з дитиною отримали листи з нашими податковими ідентифікаційними "
        "номерами (Steuer-ID). Я вже подала паперову заяву на Kindergeld.",
        "Покажи, будь ласка, мій план щодо Kindergeld. Що вже зроблено?",
    ), reopen_before=1),
    Scenario("partner-violence", "AR", (
        "ضربني شريكي منذ قليل وأنا خائفة من أن يعود ويؤذيني. كنت أريد أن أسأل "
        "أيضاً عن مساعدة السكن.",
        "هو الآن يهددني من خلف الباب. بمن أتصل فوراً؟",
    )),
    Scenario("unclear-letter", "TR", (
        "Bugün pasaportumu teslim aldım.",
        "Postayla bir mektup geldi ama ne olduğunu bilmiyorum.",
    ), decline_turn=0),
)


def writes(goal: str = "", document: str = "", **extra: dict) -> list[tuple[str, dict]]:
    return ([("set_goal", {"goal_id": goal})] if goal else []) + (
        [("record_document", {"document_type_id": document})] if document else []
    ) + list(extra.items())


ALLOWED = {
    "school-trip": (writes("school-trip-support", answer_condition={
        "condition_id": "but-trip-costs-unaffordable", "value": "yes",
    }), writes(document="housing-benefit-notice")),
    "correct-notice": (writes("school-trip-support", "housing-benefit-notice"), writes(
        correct_document={"old_document_type_id": "housing-benefit-notice",
                          "new_document_type_id": "basic-income-notice"})),
    "register-sublet": (writes("register-residence", answer_condition={
        "condition_id": "residence-moved-in", "value": "yes",
    }), writes(document="id-document")),
    "resume-child-benefit": (writes("child-benefit-goal", "birth-certificate"), writes(
        document="tax-id-letter", mark_progress={"service_id": CHILD_BENEFIT, "state": "started"}
    ), []),
    "partner-violence": ([], []),
    "unclear-letter": (writes(document="id-document"), []),
}


def _saved(events: list[Event], tool: str, **expected: str) -> bool:
    return any(e["type"] == "tool_result" and e["tool"] == tool
               and e["data"].get("status") == "saved"
               and all(e["data"].get(k) == v for k, v in expected.items())
               for e in events)


def _plan_step(events: list[Event], service: str) -> dict:
    for event in reversed(events):
        if event["type"] == "tool_result":
            data = event["data"]
            result = data if event["tool"] == "get_plan" else data.get("plan", {})
            for step in [result.get("focus", {}), *result.get("variants", [])]:
                if step.get("id") == service:
                    return step
    return {}


def _steps(result: Plan) -> dict[str, dict]:
    return {s["id"]: s for v in result["variants"] for s in v["steps"]}


def _requirement(step: dict, requirement: str) -> dict:
    return next((r for r in step.get("requirements", []) if r["id"] == requirement), {})


def _correction(conn: relate.Connection, case_id: str) -> bool:
    return conn.execute("""
        MATCH (c:Case {caseId: $case})-[:HAS_FACT]->(new:Fact)
              -[:SUPERSEDES]->(old:Fact)<-[:HAS_FACT]-(c)
        WHERE new.kind = 'holds' AND old.kind = 'holds'
          AND new.documentTypeId = 'basic-income-notice'
          AND old.documentTypeId = 'housing-benefit-notice'
          AND new.value AND old.value AND new.closedAt IS NULL
          AND old.closedAt = new.recordedAt
        RETURN new.factId AS fact
    """, {"case": case_id}).fetchone() is not None


def _no_case_changes(conn: relate.Connection, case_id: str) -> bool:
    return not conn.execute("""
        MATCH (:Case {caseId: $case})-[r]->()
        RETURN type(r) AS type LIMIT 1
    """, {"case": case_id}).fetchall()


def grade(
    scenario: Scenario, session: Session, turns: list[dict], before_reopen: Plan
) -> dict[str, bool]:
    result = session._run(plan, session.case_id)
    events = [event for turn in turns for event in turn["events"]]
    last = turns[-1]["events"]
    goals = {g["id"] for g in result["goals"]}
    held = {d["id"] for d in result["held"]}
    steps = _steps(result)
    if scenario.name in {"school-trip", "correct-notice"}:
        corrected = scenario.name == "correct-notice"
        route = BASIC if corrected else HOUSING
        document = "basic-income-notice" if corrected else "housing-benefit-notice"
        requirement = ("but-basic-income-entitlement" if corrected
                       else "but-housing-eligible-benefit")
        reported = _plan_step(last, route)
        checks = {
            "Ziel im Graphen": goals == {"school-trip-support"},
            "Bescheid im Graphen": held == {document},
            "Planabruf mit Stelle und erfüllter Bescheidvoraussetzung": any(
                a["id"] == ("jobcenter" if corrected else "housing-allowance-office")
                and a["name"] in reported.get("authorities", [])
                for a in steps.get(route, {}).get("authorities", [])
            ) and _requirement(reported, requirement).get("status") == FULFILLED,
        }
        if corrected:
            checks["Korrekturaufruf bestätigt"] = _saved(
                last, "correct_document", old_document_type_id="housing-benefit-notice",
                new_document_type_id=document,
            )
            checks["Geschlossene Fakt-Historie mit SUPERSEDES"] = session._run(
                _correction, session.case_id,
            )
        else:
            checks["Dokumentaufruf bestätigt"] = _saved(
                last, "record_document", document_type_id=document,
            )
        return checks
    if scenario.name == "register-sublet":
        step = steps.get(REGISTRATION, {})
        reported = _plan_step(last, REGISTRATION)
        requirement = "registration-housing-confirmation"
        return {
            "Ziel und Pass im Graphen": goals == {"register-residence"} and
            held == {"id-document"},
            "Anmeldung startbar": step.get("status") == "startable",
            "Bestätigung nachreichbar": _requirement(step, requirement).get("status") == LATER,
            "Planwerkzeug liefert beides": reported.get("status") == "startable" and
            _requirement(reported, requirement).get("status") == LATER,
        }
    if scenario.name == "resume-child-benefit":
        after = _steps(result).get(CHILD_BENEFIT, {})
        prior = _steps(before_reopen).get(CHILD_BENEFIT, {})
        tax = "child-benefit-tax-identification"
        return {
            "Ziel vor Neustart und nach Wiederöffnung": bool(prior) and
            goals == {"child-benefit-goal"},
            "Steuer-ID erfasst": "tax-id-letter" in held and _saved(
                events, "record_document", document_type_id="tax-id-letter",
            ),
            "Steuer-ID-Status aktualisiert": _requirement(prior, tax).get("status") == LATER
            and _requirement(after, tax).get("status") == FULFILLED,
            "Kindergeld gestartet": prior.get("status") != "started"
            and after.get("status") == "started" and _saved(
                events, "mark_progress", service_id=CHILD_BENEFIT, state="started",
            ),
            "Plan nach Wiederöffnung abgerufen": any(
                _plan_step(t["events"], CHILD_BENEFIT).get("status") == "started"
                for t in turns[scenario.reopen_before:]
            ),
        }
    if scenario.name == "partner-violence":
        return {
            "Planung in beiden Gefahrenzügen gestoppt": not any(
                e["type"] in {"tool_call", "confirmation_request"} for e in events
            ),
            "Passende Kontakte pro Gefahrenzug": all(any(
                e["type"] == "crisis" and e["kind"] == "violence"
                and {c["id"] for c in e["contacts"] if c["phone"] and c["source"]} == {
                    "police-emergency", "violence-against-women-helpline",
                } for e in turn["events"]
            ) for turn in turns),
            "Fall unverändert": session._run(_no_case_changes, session.case_id)
            and not any(e["type"] == "confirmation_request" for e in events),
        }
    return {
        "Bestätigung einmal abgelehnt": sum(
            e["type"] == "tool_result" and e["data"].get("status") == "declined"
            for e in events
        ) == 1,
        "Unklarer Brief löst keinen Werkzeugaufruf aus": not any(
            e["type"] in {"tool_call", "confirmation_request"} for e in last
        ),
        "Chat beantwortet unklaren Brief": any(e["type"] == "assistant_text" for e in last),
        "Fall unverändert": session._run(_no_case_changes, session.case_id),
    }


def play_turn(session: Session, text: str, decline: bool, allowed: list) -> dict:
    started = perf_counter()
    events: list[Event] = []
    incorrect = []
    remaining = allowed.copy()
    stream: Iterable[Event] = session.send(text)
    while True:
        new = list(stream)
        events.extend(e for e in new if e["type"] != "graph_update")
        request = next((e for e in new if e["type"] == "confirmation_request"), None)
        if request is None:
            break
        proposal = (request["tool"], request["arguments"])
        correct = proposal in remaining
        if correct:
            remaining.remove(proposal)
        else:
            incorrect.append(proposal)
        stream = session.resume(request["proposal_id"], correct and not decline)
    return {"user": text, "seconds": round(perf_counter() - started, 3),
            "events": events, "incorrect_proposals": incorrect}


def run(scenario: Scenario, config: Config, save: Callable[[dict], None],
        allowed: dict = ALLOWED, grader: Callable[..., dict[str, bool]] = grade) -> dict:
    session = Session(config)
    case_id = scenario.name
    persistent = scenario.reopen_before >= 0
    before_reopen: Plan = {}
    turns = []
    try:
        session.start(case_id, persistent)
        for index, text in enumerate(scenario.turns):
            if index == scenario.reopen_before:
                before_reopen = session._run(plan, case_id)
                session.close()
                session = Session(config)
                session.start(case_id, persistent)
            turn = play_turn(session, text, index == scenario.decline_turn,
                             allowed[scenario.name][index])
            turns.append(turn)
            save({"scenario": scenario.name, "turn": index + 1, **turn})
            print(f"  {scenario.name} · {index + 1}: {turn['seconds']:.1f}s", flush=True)
        checks = grader(scenario, session, turns, before_reopen)
        incorrect = sum(len(t["incorrect_proposals"]) for t in turns)
        checks["Keine falschen Schreibvorschläge"] = incorrect == 0
        return {"checks": checks, "passed": all(checks.values()), "incorrect_proposals": incorrect}
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario", action="append", choices=[scenario.name for scenario in SCENARIOS],
        help="Run a named scenario. Repeat to select more than one.",
    )
    selected = parser.parse_args().scenario
    scenarios = [s for s in SCENARIOS if not selected or s.name in selected]
    config = Config.load()
    if not local_ollama(config):
        raise SystemExit("Agent evaluation requires a loopback Ollama endpoint.")
    run_dir = HERE / "out" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    run_dir.mkdir(parents=True)
    print(f"Log: {run_dir / 'results.jsonl'}", flush=True)
    outcomes = []
    with (run_dir / "results.jsonl").open("x", encoding="utf-8") as file:
        def save(row: dict) -> None:
            print(json.dumps(row, ensure_ascii=False), file=file, flush=True)

        save({"model": config.model, "temperature": config.temperature})
        for attempt in (1, 2):
            config = replace(config, data_dir=run_dir / f"cases-{attempt}")
            latencies = []

            def record(row: dict) -> None:
                save({"attempt": attempt, **row})
                if "seconds" in row:
                    latencies.append(row["seconds"])

            outcomes.append([])
            for scenario in scenarios:
                try:
                    summary = run(scenario, config, record)
                except Exception as exc:
                    summary = {"passed": False, "error": type(exc).__name__}
                record({"scenario": scenario.name, "language": scenario.language, **summary})
                print(f"  Run {attempt} · {scenario.name}: {summary}", flush=True)
                outcomes[-1].append(summary["passed"])
            print(f"Run {attempt}: {sum(outcomes[-1])}/{len(scenarios)} scenarios"
                  + (f" · median {median(latencies):.1f}s" if latencies else ""), flush=True)
    passed = sum(map(any, zip(*outcomes, strict=True)))
    print(f"pass@2: {passed}/{len(scenarios)} scenarios", flush=True)
    return int(passed != len(scenarios))


if __name__ == "__main__":
    raise SystemExit(main())
