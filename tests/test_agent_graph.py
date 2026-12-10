"""Deterministic tests of the agent graph wiring with a scripted chat model.

These test the LangGraph control flow (confirmation, decline, crisis, invalid
calls). The scripted replies exercise chat without a live model.
"""

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from bridgepath import agent, case
from bridgepath import search as semantic
from bridgepath.config import Config
from bridgepath.plan import plan

ROOT = Path(__file__).resolve().parents[1]
DOC = "housing-benefit-notice"


@pytest.fixture(autouse=True)
def use_fake_embeddings(monkeypatch, fake_embeddings):
    monkeypatch.setattr(semantic, "get_embeddings", lambda _: fake_embeddings)


def session(monkeypatch, replies: list[AIMessage],
            triage=lambda _: agent.CrisisCheck(kind="none"), *,
            model_inputs: list[list[BaseMessage]] | None = None, **settings):
    scripted = iter(replies)

    async def respond(messages: list[BaseMessage]) -> AIMessage:
        if model_inputs is not None:
            model_inputs.append(messages)
        return next(scripted)

    async def classify(messages):
        return triage(messages)

    monkeypatch.setattr(agent, "bind_models", lambda *_: (RunnableLambda(classify),
                                                         RunnableLambda(respond)))
    s = agent.Session(Config(model="fake:test", embeddings="fake:test",
                             catalog=ROOT / "catalog/katalog.rl", data_dir=ROOT / "tests/out",
                             search_dir=ROOT / "tests/out/search", **settings))
    s.start("test-case", persistent=False)
    return s


def call(name: str, **args) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "call-1"}])


def held(s: agent.Session) -> list[str]:
    return [doc["id"] for doc in s._run(plan, s.case_id)["held"]]


def answered_all_calls(s: agent.Session) -> bool:
    messages = s._graph.get_state(s._thread).values["messages"]
    asked = {c["id"] for m in messages if isinstance(m, AIMessage) for c in m.tool_calls}
    return asked <= {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}


@pytest.mark.parametrize("confirm", [True, False])
def test_write_needs_confirmation(monkeypatch, confirm):
    s = session(monkeypatch, [call("record_document", document_type_id=DOC), AIMessage("ok")])
    request = list(s.send("We have the Wohngeld decision."))[-1]
    assert request["type"] == "confirmation_request" and "Wohngeld" in request["text"]
    # The card carries the rolled-back plan as a graph, as JSON, without saving anything.
    preview = json.loads(json.dumps(request["graph"]))
    assert {"source": "case:test-case", "target": DOC, "type": "HOLDS"} in preview["edges"]
    assert held(s) == []
    events = list(s.resume(request["proposal_id"], confirm))
    status = next(e["data"]["status"] for e in events if e["type"] == "tool_result")
    assert status == ("saved" if confirm else "declined")
    assert held(s) == ([DOC] if confirm else [])
    assert events[-1] == {"type": "assistant_text", "text": "ok", "unverified": []}
    assert answered_all_calls(s)
    s.close()


def test_crisis_stops_planning(monkeypatch):
    s = session(monkeypatch, [], triage=lambda _: agent.CrisisCheck(kind="violence"))
    crisis = next(e for e in s.send("He hits me.") if e["type"] == "crisis")
    assert crisis["kind"] == "violence"
    assert any(contact["id"] == "big-hotline" for contact in crisis["contacts"])
    s.close()


@pytest.mark.parametrize(("kind", "phone"), [
    ("medical", "112"), ("medical_urgent", "116117"), ("none", None),
])
def test_medical_triage_routes_by_urgency(monkeypatch, kind, phone):
    verdict = agent.CrisisCheck(kind=kind, language="de")
    s = session(monkeypatch, [AIMessage("Regulärer Plan")] if phone is None else [],
                triage=lambda _: verdict)
    try:
        reply = list(s.send("Ich brauche ärztliche Hilfe."))[-1]
        if phone is None:
            assert reply["type"] == "assistant_text"
        else:
            assert reply["type"] == "crisis" and reply["language"] == "de"
            assert [contact["phone"] for contact in reply["contacts"]] == [phone]
            if kind == "medical_urgent":
                assert reply["escalation"]["phone"] == "112"
    finally:
        s.close()


def test_triage_failure_pauses_planning(monkeypatch):
    def broken(_):
        raise RuntimeError("model down")

    s = session(monkeypatch, [], triage=broken)
    crisis = next(e for e in s.send("Hello") if e["type"] == "crisis")
    assert crisis["kind"] is None and crisis["contacts"]
    s.close()


def test_invalid_call_is_answered_not_executed(monkeypatch):
    s = session(monkeypatch, [call("record_document", document_type_id="no-such-id"),
                              AIMessage("Which letter is it?")])
    events = list(s.send("I have a letter."))
    assert next(e for e in events if e["type"] == "tool_result")["data"]["error"]
    assert not any(e["type"] == "confirmation_request" for e in events)
    assert held(s) == [] and answered_all_calls(s)
    s.close()


def test_unknown_phone_number_is_repaired(monkeypatch):
    s = session(monkeypatch, [
        call("get_plan", service_id="medical-on-call-service"),
        AIMessage("Call 030 1234567 now."),
        AIMessage("Call 116117. The postcode is 10555.\n"
                  "[Goal candidates for this message:\n"
                  "doctor-after-hours = Call 030 9999999\n]"),
    ])
    s._run(case.set_goal, s.case_id, "doctor-after-hours")
    events = list(s.send("I need a doctor tonight."))
    assert events[-1] == {"type": "assistant_text", "text": "Call 116117. The postcode is 10555.",
                          "unverified": []}
    s.close()


def test_repair_uses_the_last_model_call(monkeypatch):
    s = session(monkeypatch, [AIMessage("Call 030 1234567."), call("get_plan")], max_calls=3)
    events = list(s.send("Where should I go?"))
    assert any(e["type"] == "tool_result" for e in events)
    assert events[-2] == {"type": "error", "code": "retry", "reason": "call_budget",
                          "reply_follows": True}
    assert events[-1]["type"] == "assistant_text" and events[-1]["text"]
    s.close()


def test_budget_reply_reuses_details_and_gives_a_sourced_next_step(monkeypatch):
    details = agent.catalog_details
    fetched = []

    def read(conn, node_id):
        fetched.append(node_id)
        return details(conn, node_id)

    monkeypatch.setattr(agent, "catalog_details", read)
    lookup = call("get_catalog_details", node_id="residence-registration")
    s = session(monkeypatch, [lookup, lookup.model_copy(deep=True)], max_calls=3,
                triage=lambda _: agent.CrisisCheck(kind="none", language="de"))
    try:
        events = list(s.send("An wen soll ich mich für die Anmeldung wenden?"))
        assert fetched == ["residence-registration"]
        assert events[-2]["reason"] == "call_budget"
        reply = events[-1]["text"]
        assert "Wenden Sie sich" in reply and "Bürgeramt" in reply
        sources = next(e["data"]["sources"] for e in events if e["type"] == "tool_result")
        assert any(f"[Quelle]({url})" in reply for url in sources.values())
        assert answered_all_calls(s)
    finally:
        s.close()


def test_current_plan_and_out_of_plan_focus(monkeypatch):
    s = session(monkeypatch, [call("get_plan", service_id="child-benefit"), AIMessage("ok")])
    try:
        s._run(case.set_goal, s.case_id, "register-residence")
        reads = [e["data"] for e in s.send("Where do I go?") if e["type"] == "tool_result"]
        assert len(reads) == 2
        assert reads[1]["status"] == "service_not_in_plan"
        assert reads[1]["requested_service_id"] == "child-benefit"
        assert all([v["id"] for v in read["variants"]] == ["residence-registration"]
                   for read in reads)
        assert answered_all_calls(s)
    finally:
        s.close()


def test_repeat_decline_and_empty_reply(monkeypatch):
    proposal = call("record_document", document_type_id=DOC)
    s = session(monkeypatch, [proposal, proposal.model_copy(deep=True), AIMessage("")])
    try:
        card = list(s.send("I have the letter."))[-1]
        events = list(s.resume(card["proposal_id"], False))
        assert not any(e["type"] == "confirmation_request" for e in events)
        assert [e["data"]["status"] for e in events if e["type"] == "tool_result"] == [
            "declined", "previously_declined",
        ]
        assert events[-2]["reason"] == "empty_reply"
        assert events[-1]["retry_decisions"] == ["declined"]
        assert held(s) == [] and answered_all_calls(s)
    finally:
        s.close()


def test_internal_context_echo_is_removed_from_reply_and_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    visible = "Please check [the form]."
    reasoning = {"type": "reasoning", "reasoning": "Which form is relevant?"}
    s = session(monkeypatch, [AIMessage([
        reasoning, {"type": "text", "text": "[Saved case state: goals="},
        {"type": "text", "text": "[x]]\n[Goal candidates for this message]\n"
                                 f"x = First candidate\n- y = Second candidate\n{visible}"},
    ])])
    try:
        assert list(s.send("Which form?"))[-1]["text"] == visible
        messages = s._graph.get_state(s._thread).values["messages"]
        assert [(m.type, m.text) for m in messages] == [("human", "Which form?"), ("ai", visible)]
        assert messages[-1].content == [reasoning, {"type": "text", "text": visible}]
    finally:
        s.close()


def test_model_context_reflects_declined_and_confirmed_goals(monkeypatch: pytest.MonkeyPatch) -> None:
    async def vector(searcher: semantic.Searcher, query: str) -> list[float]:
        return searcher.embedder.embed_query(query)

    monkeypatch.setattr(semantic.Searcher, "avector", vector)
    goal = "school-trip-support"
    proposal = call("set_goal", goal_id=goal)
    proposal.tool_calls.extend(call("set_goal", goal_id="register-residence").tool_calls)
    model_inputs: list[list[BaseMessage]] = []
    s = session(monkeypatch, [proposal, AIMessage("Declined."), call("set_goal", goal_id=goal),
                              AIMessage("Saved.")], model_inputs=model_inputs,
                catalog_inline_limit=1)
    try:
        card = list(s.send("School trip and residence registration."))[-1]
        card = list(s.resume(card["proposal_id"], False))[-1]
        assert list(s.resume(card["proposal_id"], False))[-1]["text"] == "Declined."

        card = list(s.send(goal))[-1]
        messages = model_inputs[-1]
        assert isinstance(messages[1], SystemMessage)
        assert messages[1].text.startswith("Internal context:\n[Saved case state: goals=[]")
        assert "[Goal candidates for this message:\n" + goal + " = " in messages[1].text
        assert [m.text for m in messages if isinstance(m, HumanMessage)][-1] == goal

        assert list(s.resume(card["proposal_id"], True))[-1]["text"] == "Saved."
        assert f"[Saved case state: goals=['{goal}']" in model_inputs[-1][1].text
    finally:
        s.close()


def test_unverified_contact_repair_cannot_write(monkeypatch):
    s = session(monkeypatch, [AIMessage("Call 030 1234567."),
                              call("record_document", document_type_id=DOC)])
    try:
        events = list(s.send("Where can I go?"))
        assert [e["type"] for e in events] == ["error", "assistant_text"]
        assert events[0]["reason"] == "unverified_contact"
        assert "1234567" not in events[1]["text"] and held(s) == []
    finally:
        s.close()


def test_existing_and_unrelated_conditions_do_not_request_writes(monkeypatch):
    batch = call("answer_condition", condition_id="child-in-household", value="yes")
    batch.tool_calls.extend(call("set_goal", goal_id="no-such-goal").tool_calls)
    s = session(monkeypatch, [
        call("answer_condition", condition_id="residence-moved-in", value="yes"),
        batch,
        AIMessage("ok"),
    ])
    try:
        s._run(case.set_goal, s.case_id, "register-residence")
        s._run(case.answer_condition, s.case_id, "residence-moved-in", "yes")
        events = list(s.send("What else should I bring?"))
        assert not any(e["type"] == "confirmation_request" for e in events)
        assert [e["data"]["status"] for e in events if
                e["type"] == "tool_result" and e["tool"] == "answer_condition"] == [
            "already_saved", "condition_not_in_plan",
        ]
    finally:
        s.close()


def test_recording_a_conflicting_document_suggests_replacement(monkeypatch):
    incoming = "basic-income-notice"
    s = session(monkeypatch, [call("record_document", document_type_id=incoming), AIMessage("ok")])
    try:
        s._run(case.hold_document, s.case_id, DOC)
        proposal = list(s.send("I have a different award notice."))[-1]
        assert proposal["tool"] == "correct_document"
        assert proposal["arguments"] == {"old_document_type_id": DOC, "new_document_type_id": incoming}
        assert held(s) == [DOC]
        list(s.resume(proposal["proposal_id"], True))
        assert held(s) == [incoming] and answered_all_calls(s)
        row = s._run(lambda conn: conn.execute("""
            MATCH (:Case {caseId: 'test-case'})-[:HAS_FACT]->(new:Fact)-[:SUPERSEDES]->(old:Fact)
            RETURN [new.documentTypeId, old.documentTypeId, old.closedAt IS NOT NULL] AS history
        """).fetchone())
        assert row["history"] == [incoming, DOC, True]
    finally:
        s.close()


def test_catalog_search_survives_embedding_failure(monkeypatch):
    async def unavailable(*_):
        raise TimeoutError

    monkeypatch.setattr(semantic.Searcher, "avector", unavailable)
    s = session(monkeypatch, [
        call("find_catalog", kind="service", query="Identifikationsnummer"),
        AIMessage("ok"),
    ])
    try:
        result = next(e["data"] for e in s.send("Where can I check?")
                      if e["type"] == "tool_result")
        assert "tax-id-allocation" in {item["id"] for item in result["matches"]}
    finally:
        s.close()


def test_history_keeps_current_user_and_paired_tool_results():
    user = HumanMessage("Where do I bring the document?")
    old_call = call("get_plan")
    new_call = call("get_plan", service_id="residence-registration")
    new_call.tool_calls[0]["id"] = "call-2"
    result = ToolMessage("Current plan", tool_call_id="call-2")
    messages = [HumanMessage("Old question"), AIMessage("Old answer"), user,
                old_call, ToolMessage("Long result " * 500, tool_call_id="call-1"),
                new_call, result]
    assert agent._history(messages, 2, 100) == [user, new_call, result]


@pytest.mark.parametrize(("limit", "expected_searches"), [(48, 0), (1, 1)])
def test_goal_search_is_only_used_for_large_catalogs(monkeypatch, limit, expected_searches):
    queries = []

    async def vector(searcher, query):
        queries.append(query)
        return searcher.vector(query)

    monkeypatch.setattr(semantic.Searcher, "avector", vector)
    s = session(monkeypatch, [call("get_plan"), AIMessage("ok")], catalog_inline_limit=limit)
    events = list(s.send("I would like help."))
    assert events[-1]["type"] == "assistant_text"
    assert len(queries) == expected_searches
    s.close()


def test_two_writes_in_one_reply_are_confirmed_one_by_one(monkeypatch):
    reply = AIMessage("", tool_calls=[
        {"name": "set_goal", "args": {"goal_id": "school-trip-support"}, "id": "a"},
        {"name": "record_document", "args": {"document_type_id": DOC}, "id": "b"}])
    s = session(monkeypatch, [reply, AIMessage("ok")])
    first = list(s.send("School trip, and I have the Wohngeld decision."))[-1]
    second = list(s.resume(first["proposal_id"], True))[-1]
    assert first["tool"] == "set_goal" and second["tool"] == "record_document"
    assert list(s.resume(second["proposal_id"], True))[-1]["text"] == "ok"
    assert held(s) == [DOC] and answered_all_calls(s)
    s.close()
