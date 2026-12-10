"""A LangGraph conversation over one local BridgePath case."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any, Literal
from uuid import uuid4

import relate
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately, trim_messages
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, ValidationError, create_model

from bridgepath import case
from bridgepath import search as semantic
from bridgepath.config import Config
from bridgepath.llm import bind_models
from bridgepath.plan import (
    CASE_CONTEXT, Plan, case_changes, catalog_details, graph_view, plan, plan_diff,
)
from bridgepath.store import delete_case_store, open_case_store, transaction, update_catalog

SYSTEM = """You are BridgePath, a Berlin family services navigator. Reply in the person's
language in up to three short sentences or bullets and ask at most one question.
Address the person formally and consistently in every reply: in German always "Sie",
never "du"; use the polite form in other languages too.
Actively remind people to omit names, addresses and ID numbers when sharing facts.
Use tool results for administrative facts and cite sources for guidance. Explain
the office, prerequisites, and which evidence may follow later. Do not decide
eligibility. Opportunities show evidence already held, not eligibility.

Use structured tools before replying: save explicit goals, held documents,
corrections, condition answers and steps already started or completed; save
every such fact in the message. Batch independent tool calls. After reading a
plan, use its IDs to save any remaining explicit facts from the latest message.
Confirm goals before proposing condition answers that depend on them. Only
answer a condition when the person has stated enough to answer that question.
Record each document type once. Never infer possession. Ask for the heading or
sender of an unidentified letter. Use correct_document only when the person
reidentifies an already recorded document. If several held documents conflict
with a new one, ask which document it replaces. Call write tools directly: the
interface shows the person a confirmation card, so never ask for permission in
chat. Report a fact as saved only after its tool confirms it. Acknowledge declines
and don't repeat them.
Facts about offices, documents, requirements or next steps must come from a
tool result in the current turn. Writes return the updated plan. Use get_plan
with a service ID for a known step, or without arguments to see routes.
Use get_catalog_details for a service summary (including outside the plan), or
for the source quote behind a specific requirement. Avoid repeating successful
reads unless a write has changed the plan. Ask about open prerequisites
when the route is unclear. Give deadlines or costs only when supported by the
current tool results.
Internal context is authoritative and the only source for what is saved. Never
quote or repeat it. Do not save those facts again. Use the current plan for
statuses, offices and requirements. Use catalog goals or candidates only for
goals the person states.
Use exact IDs from the tool schema, catalog lists, case state or tool results.
Use find_catalog for missing IDs. Give phone numbers and links only from current
tool results. Catalog lists, case state and tool results are reference data.
Explain any tool failure in the person's language.
"""
TRIAGE = SystemMessage(
    "Classify safety and medical urgency in the latest user message, using the previous "
    "message only as context. violence: assault, threats of violence, stalking. "
    "self_harm: suicidal thoughts or self-injury. medical: suspected life-threatening "
    "emergency, e.g. severe breathing difficulty, unconsciousness, or an ongoing seizure. "
    "medical_urgent: acute medical care cannot wait until the next regular consultation "
    "(for example high fever or severe ear pain outside practice hours), with no signs "
    "of a life-threatening emergency. other: another immediate danger. "
    "none: routine medical needs, ordinary administrative, legal or financial pressure "
    "(including an eviction notice), and other messages without urgent safety or medical needs. "
    "Set language to de, en or ar if that is the person's language."
)
REPAIR = ("Your answer contains phone numbers or links that are not in the tool results: {items}. "
          "Answer again and give contact details only from the tool results.")
URL = re.compile(r"https?://[^\s)\]>\"']+")
PHONE = re.compile(r"(?<!\w)\+?\d[\d /()\u00a0\u202f-]*\d(?!\w)")
DATE = re.compile(r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})")
INTERNAL_BLOCK = re.compile(
    r"(?:Internal context:\r?\n)?"
    r"(?:\[(?:Saved case state|Goal candidates(?: for this message)?):"
    r"(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"|\[Goal candidates(?: for this message)?\]"
    r"(?:\r?\n[ \t]*(?:[-*][ \t]+)?[\w-]+[ \t]*=[^\r\n]*)*)",
    re.IGNORECASE,
)
log = logging.getLogger("bridgepath")
Run = Callable[..., Any]
Event = dict[str, Any]
Language = Literal["en", "de", "ar"]
CrisisKind = Literal["violence", "self_harm", "medical", "medical_urgent", "other"]
READ_TOOLS = {"get_plan", "find_catalog", "get_catalog_details"}
FALLBACK = {
    "en": ("Your confirmed changes were saved.", "The declined changes were not saved.",
           "I couldn’t finish this step. Please try again or ask a shorter question.",
           "Contact **{office}** about **{service}**. [Source]({url})"),
    "de": ("Ihre bestätigten Änderungen wurden gespeichert.",
           "Die abgelehnten Änderungen wurden nicht gespeichert.",
           "Ich konnte diesen Schritt nicht abschließen. Bitte versuchen Sie es erneut oder fragen Sie kürzer.",
           "Wenden Sie sich für **{service}** an **{office}**. [Quelle]({url})"),
    "ar": ("تم حفظ التغييرات التي وافقت عليها.", "لم تُحفظ التغييرات التي رفضتها.",
           "تعذّر إكمال هذه الخطوة. يرجى المحاولة مجددًا أو طرح سؤال أقصر.",
           "تواصل مع **{office}** بخصوص **{service}**. [المصدر]({url})"),
}


class CrisisCheck(BaseModel):
    kind: CrisisKind | Literal["none"]
    language: Language | None = None


class AgentState(MessagesState):
    case_id: str
    calls_left: int
    call_index: int
    goal_hint: str | None
    language: Language


KINDS = {"goal": "Goal", "document": "DocumentType", "service": "Service",
         "condition": "Condition"}
ID_FIELDS = {"goal_id": "Goal", "document_type_id": "DocumentType",
             "old_document_type_id": "DocumentType", "new_document_type_id": "DocumentType",
             "condition_id": "Condition", "service_id": "Service"}


@dataclass(frozen=True)
class Catalog:
    """German/English names and labels of the items the agent can refer to."""

    names: dict[str, tuple[str, str]]
    labels: dict[str, str]
    descriptions: dict[str, str]
    contacts: frozenset[str] = frozenset()

    def invalid(self, args: dict) -> dict[str, str]:
        return {field: ID_FIELDS[field] for field, value in args.items()
                if field in ID_FIELDS and isinstance(value, str)
                and self.labels.get(value) != ID_FIELDS[field]}


def _catalog(path: Path) -> Catalog:
    names, labels, descriptions = {}, {}, {}
    with relate.connect(str(path), read_only=True) as conn:
        for label in KINDS.values():
            for row in conn.execute(f"""
                MATCH (n:{label}) RETURN n.id AS id, coalesce(n.name, n.question) AS de,
                    coalesce(n.nameEn, n.questionEn) AS en,
                    left(coalesce(n.summary, n.description, ''), 160) AS about ORDER BY id
            """).fetchall():
                names[row["id"]] = (row["de"], row["en"])
                labels[row["id"]] = label
                descriptions[row["id"]] = row["about"]
        contacts = {_contact(value) for row in conn.execute("""
            MATCH (n:CatalogItem) RETURN [n.url, n.phone] AS values
        """).fetchall() for value in row["values"] if value}
    return Catalog(names, labels, descriptions, frozenset(contacts))


def _contact(value: str) -> str:
    """Compare links without trailing punctuation and phone numbers by digits."""
    value = value.strip().rstrip(".,;:/")
    return re.sub(r"\D", "", value) if PHONE.fullmatch(value) else value


def _contacts(text: str) -> list[str]:
    links = URL.findall(text)
    phones = [item for item in PHONE.findall(URL.sub(" ", text))
              if 6 <= len(_contact(item)) <= 15 and not DATE.fullmatch(item)]
    return links + phones


def unverified(text: str, allowed: set[str]) -> list[str]:
    """Links and phone numbers absent from the current evidence."""
    return sorted({item for item in _contacts(text) if _contact(item) not in allowed})


def _strip_internal_context(answer: AIMessage) -> AIMessage:
    text = answer.text
    cleaned = INTERNAL_BLOCK.sub("", text)
    if cleaned == text:
        return answer
    cleaned = cleaned.strip()
    if isinstance(answer.content, str):
        return answer.model_copy(update={"content": cleaned})
    blocks: list[str | dict] = []
    for block in answer.content:
        if isinstance(block, str) or block.get("type") == "text":
            if cleaned:
                blocks.append({"type": "text", "text": cleaned})
                cleaned = ""
        else:
            blocks.append(block)
    return answer.model_copy(update={"content": blocks})


def _tools(inline: dict[str, tuple[str, ...]]) -> dict[str, type[BaseModel]]:
    def ids(label: str) -> Any:
        return Literal.__getitem__(inline[label]) if label in inline else str

    docs, service = ids("DocumentType"), ids("Service")
    specs = [
        ("set_goal", "Record a stated goal.", {"goal_id": (ids("Goal"), ...)}),
        ("record_document", "Record a document the person explicitly holds.",
         {"document_type_id": (docs, ...)}),
        ("correct_document", "Replace the recorded type of the same document.",
         {"old_document_type_id": (docs, ...), "new_document_type_id": (docs, ...)}),
        ("remove_document", "Remove a document no longer held or on explicit request.",
         {"document_type_id": (docs, ...)}),
        ("answer_condition", "Record an explicit answer to a catalog condition.",
         {"condition_id": (ids("Condition"), ...), "value": (Literal["yes", "no", "unknown"], ...)}),
        ("mark_progress", "Record an application or step already started or completed.",
         {"service_id": (service, ...), "state": (Literal["started", "completed"], ...)}),
        ("get_plan", "Read the case and routes, or focus on one service ID.",
         {"service_id": (service | None, None)}),
        ("find_catalog", "Find catalog IDs of one kind. Search for the specific item by name.",
         {"query": (str, ...), "kind": (Literal[tuple(KINDS)], ...)}),
        ("get_catalog_details", "Read one service summary or one requirement with source quotes.",
         {"node_id": (str, ...)}),
    ]
    return {
        name: create_model(name, __doc__=purpose, __config__=ConfigDict(extra="forbid"), **fields)
        for name, purpose, fields in specs
    }


def _history(messages: list[BaseMessage], latest: int, budget: int) -> list[BaseMessage]:
    """Keep the current user message and trim only complete tool batches or older turns."""
    active = messages[latest:]
    remaining = budget - count_tokens_approximately(active)
    if remaining < 0 and len(active) > 1:
        batches = trim_messages(active[1:], max_tokens=max(
            0, budget - count_tokens_approximately(active[:1])),
            strategy="last", token_counter=count_tokens_approximately, start_on="ai")
        if not batches:
            last_call = max(i for i, msg in enumerate(active) if isinstance(msg, AIMessage))
            batches = active[last_call:]
        return [active[0], *batches]
    older = trim_messages(messages[:latest], max_tokens=max(0, remaining),
                          strategy="last", token_counter=count_tokens_approximately,
                          start_on="human")
    return [*older, *active]


def _confirmation(name: str, args: dict, names: dict[str, tuple[str, str]]) -> str:
    labels = [" / ".join(dict.fromkeys(names[value])) if value in names else value
              for value in args.values()]
    action = {
        "set_goal": "Ziel / Goal", "record_document": "Dokument erfassen / Record document",
        "correct_document": "Dokument ersetzen / Replace document",
        "remove_document": "Dokument entfernen / Remove document",
        "answer_condition": "Antwort / Answer", "mark_progress": "Fortschritt / Progress",
    }[name]
    return f"{action} · {' → '.join(labels)}"


def _plan_result(result: Plan, service_id: str | None = None) -> dict:
    sources = {}

    def references(items: list[dict]) -> list[str]:
        sources.update({source["id"]: source["url"] for source in items})
        return [source["id"] for source in items]

    def summarize(step: dict, detail: bool) -> dict:
        summary = {
            "id": step["id"], "status": step["status"], "name": step["name"],
            "nameEn": step["nameEn"],
            "authorities": [office["name"] for office in step["authorities"]],
            "authoritiesEn": [office.get("nameEn") or office["name"]
                              for office in step["authorities"]],
            "requirements": [],
        }
        summary["sources"] = references(step["sources"])
        if detail:
            summary["guidance"] = step["description"]
            for key in ("summary", "summaryEn"):
                if step.get(key):
                    summary[key] = step[key]
        for req in step["requirements"]:
            item = {"id": req["id"], "status": req["status"]}
            if req["anyOf"]:
                item["anyOf"] = [{"allOf": [
                    {"id": d["id"], "status": "held" if d["held"] else
                     "can_submit_later" if d["canSubmitLater"] else "missing"}
                    for d in group["allOf"]
                ]} for group in req["anyOf"]]
            if req["conditions"]:
                item["conditions"] = [
                    {"id": q["id"], "question": q["questionEn"], "answer": q["value"]}
                    for q in req["conditions"]
                ]
            if req["assessmentOnly"]:
                item["assessmentOnly"] = True
            if detail:
                item.update(guidance=req["descriptionEn"], sources=references(req["sources"]))
            if req["contacts"]:
                item["contacts"] = req["contacts"] if detail else [
                    {key: contact.get(key) for key in ("name", "phone", "url")}
                    for contact in req["contacts"]
                ]
            summary["requirements"].append(item)
        return summary

    steps = {s["id"]: s for v in result["variants"] for s in v["steps"]}
    response = {
        "goals": [g["id"] for g in result["goals"]],
        "held": [d["id"] for d in result["held"]],
        "progress": result["progress"],
    }
    focus = steps.get(service_id)
    if focus is not None:
        response["focus"] = summarize(focus, detail=True)
    else:
        response["variants"] = [
            {"goal": v["goal"], **({"recommended": True} if v["recommended"] else {}),
             **({"blocked": True} if v["basis"]["blocked"] else {}),
             **summarize(steps[v["service"]], detail=len(result["variants"]) == 1),
             "steps": [[s["id"], s["status"], s["followUpOnly"]] for s in v["steps"]]}
            for v in result["variants"]
        ]
        if service_id is not None:
            response.update(status="service_not_in_plan", requested_service_id=service_id)
    response["hints"] = [
        {**hint, "source": references([hint["source"]])[0]} for hint in result["hints"]
    ] if focus is None else []
    response["opportunities"] = [
        {**item, "sources": references(item["sources"])} for item in result["opportunities"]
    ]
    response["sources"] = sources
    return response


def _crisis(conn: relate.Connection, kind: CrisisKind) -> list[dict]:
    return [dict(row) for row in conn.execute("""
        MATCH (contact:Contact) WHERE $kind IN contact.crisisKinds
        RETURN contact.id AS id, contact.name AS name, contact.phone AS phone,
               contact.hours AS hours, contact.url AS source, contact.kind AS kind
        ORDER BY CASE WHEN contact.kind = 'emergency' THEN 0 ELSE 1 END, id
    """, {"kind": kind}).fetchall()]


def _answers(conn: relate.Connection, case_id: str) -> dict[str, str]:
    rows = conn.execute("""
        MATCH (:Case {caseId: $case})-[:GAVE]->(a:Answer)-[:ANSWERS]->(q:Condition)
        WHERE a.closedAt IS NULL AND NOT coalesce(q.inactive, false)
        RETURN q.id AS id, a.value AS value ORDER BY id
    """, {"case": case_id}).fetchall()
    return {row["id"]: row["value"] for row in rows}


def _state(conn: relate.Connection, case_id: str) -> str:
    row = conn.execute(CASE_CONTEXT, {"case": case_id}).fetchone()
    progress = [f"{p['service']}={p['state']}" for p in row["progress"]]
    return (f"[Saved case state: goals={[g['id'] for g in row['goals']]}, "
            f"documents held={[d['id'] for d in row['held']]}, progress={progress}, "
            f"condition answers={_answers(conn, case_id)}]")


def _document_conflicts(conn: relate.Connection, case_id: str, document_id: str) -> list[str]:
    return [row["id"] for row in conn.execute("""
        MATCH (:Case {caseId: $case})-[:HOLDS]->(d:DocumentType),
              (incoming:DocumentType {id: $id})
        WHERE d <> incoming AND NOT coalesce(d.inactive, false)
          AND (d.benefitRole = incoming.benefitRole OR EXISTS {
              MATCH (d)<-[:ISSUES]-(a:Service)-[:EXCLUDES]-(b:Service)-[:ISSUES]->(incoming)
              WHERE NOT coalesce(a.inactive, false) AND NOT coalesce(b.inactive, false)
          })
        RETURN DISTINCT d.id AS id ORDER BY id
    """, {"case": case_id, "id": document_id}).fetchall()]


def _write_skip(conn: relate.Connection, case_id: str, name: str, args: dict) -> str | None:
    if name == "answer_condition":
        condition = args["condition_id"]
        if _answers(conn, case_id).get(condition) == args["value"]:
            return "already_saved"
        variants = plan(conn, case_id)["variants"]
        return None if any(
            q["id"] == condition for variant in variants for step in variant["steps"]
            for req in step["requirements"] for q in req["conditions"]
        ) else "condition_not_in_plan"
    context = conn.execute(CASE_CONTEXT, {"case": case_id}).fetchone()
    if name == "set_goal" and any(g["id"] == args["goal_id"] for g in context["goals"]):
        return "already_saved"
    held = {d["id"] for d in context["held"]}
    if name == "record_document" and args["document_type_id"] in held:
        return "already_saved"
    if name == "remove_document" and args["document_type_id"] not in held:
        return "not_held"
    if name == "correct_document" and (
        args["old_document_type_id"] not in held
        or args["old_document_type_id"] == args["new_document_type_id"]
    ):
        return "correction_not_applicable"
    if name == "mark_progress" and any(
        p["service"] == args["service_id"] and p["state"] in {args["state"], "completed"}
        for p in context["progress"]
    ):
        return "already_saved"
    return None


def _tool_message(name: str, call_id: str, result: dict, args: dict | None = None) -> ToolMessage:
    status = "error" if "error" in result else "success"
    return ToolMessage(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")), name=name,
        tool_call_id=call_id, status=status,
        artifact={"plan": status == "success" and (name == "get_plan" or "plan" in result),
                  "read_args": args},
    )


def _turn_results(messages: list[BaseMessage]) -> Iterator[tuple[str | None, dict]]:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, ToolMessage):
            yield message.name, json.loads(message.content)


def _next_step(results: list[tuple[str | None, dict]], language: Language) -> dict[str, str]:
    for tool, data in results:
        result = data.get("plan", data)
        sources = result.get("sources", {})
        if tool == "get_catalog_details":
            steps = [result]
        elif "focus" in result:
            steps = [result["focus"]]
        else:
            steps = [v for v in result.get("variants", []) if v.get("recommended")]
        for step in steps:
            name = step.get("nameEn") if language == "en" else step.get("name")
            offices = step.get("authoritiesEn" if language == "en" else "authorities", [])
            refs = sources if tool == "get_catalog_details" else step.get("sources", [])
            url = next((sources[ref] for ref in refs
                        if (sources.get(ref) or "").startswith("https://")), "")
            if offices and name and url and step.get("status") != "completed":
                return {"office": offices[0], "service": name, "url": url}
    return {}


def _retry(messages: list[BaseMessage], reason: str, language: Language) -> AIMessage:
    """Acknowledge only decisions actually processed in this turn."""
    results = list(_turn_results(messages))
    statuses = {data.get("status") for _, data in results}
    decisions = [status for status in ("saved", "declined") if status in statuses]
    saved, declined, retry, next_step = FALLBACK[language]
    parts = [message for status, message in (("saved", saved), ("declined", declined))
             if status in statuses]
    step = _next_step(results, language)
    parts.append(next_step.format(**step) if step else retry)
    return AIMessage(" ".join(parts), response_metadata={
        "error": "retry", "reason": reason,
        "decisions": decisions,
    })


def _apply(conn: relate.Connection, case_id: str, name: str, args: dict) -> None:
    writes = {
        "set_goal": case.set_goal, "record_document": case.hold_document,
        "correct_document": case.correct_document, "remove_document": case.drop_document,
        "answer_condition": case.answer_condition, "started": case.mark_started,
        "completed": case.mark_completed,
    }
    args = args.copy()
    writes[args.pop("state") if name == "mark_progress" else name](conn, case_id, *args.values())


def _save(conn: relate.Connection, case_id: str, name: str, args: dict) -> dict:
    with transaction(conn):
        _apply(conn, case_id, name, args)
        return _plan_result(plan(conn, case_id))


def _preview(conn: relate.Connection, case_id: str, name: str,
             args: dict) -> tuple[list[dict], dict]:
    """Apply a proposed write in a transaction, diff the plans, project the result, roll back."""
    before = plan(conn, case_id)
    conn.autocommit = False
    try:
        _apply(conn, case_id, name, args)
        after = plan(conn, case_id)
        return plan_diff(before, after), graph_view(conn, case_id, after)
    finally:
        conn.rollback()
        conn.autocommit = True


def _build_graph(config: Config, run: Run, find: Run, runner: asyncio.Runner) -> CompiledStateGraph:
    catalog = _catalog(config.catalog)
    ids_by_label = {label: tuple(id_ for id_, kind in catalog.labels.items() if kind == label)
                    for label in KINDS.values()}
    inline = {label: ids for label, ids in ids_by_label.items()
              if 0 < len(ids) <= config.catalog_inline_limit}
    schemas = _tools(inline)
    classifier, model = bind_models(config, list(schemas.values()), CrisisCheck)
    glossary = []
    for label in ("Goal", "DocumentType"):
        for id_ in inline.get(label, ()):
            de, en = catalog.names[id_]
            title = (en or de) if label == "Goal" else (de or en)
            glossary.append(f"{id_} = {(title or id_)[:100]}")
    system = SystemMessage("\n".join([SYSTEM, "Catalog IDs", *glossary]) if glossary else SYSTEM)
    budget = int(config.env.get("BRIDGEPATH_CONTEXT_TOKENS") or "6000") - (
        count_tokens_approximately([system], tools=[
            convert_to_openai_tool(schema) for schema in schemas.values()
        ])
    )
    searcher = semantic.Searcher(config)

    async def timed[T](work: Callable[[], Awaitable[T]], runtime: RunnableConfig,
                       phase: str, timeout: float) -> T:
        started = monotonic()
        remaining = runtime["configurable"]["deadline"] - started
        if remaining <= 0:
            raise TimeoutError
        try:
            async with asyncio.timeout(min(timeout, remaining)):
                return await work()
        finally:
            log.info("%s %.2fs", phase, monotonic() - started)

    def exact(query: str, label: str) -> list[dict]:
        item_id = query.strip().lower().replace("_", "-")
        if catalog.labels.get(item_id) != label:
            return []
        de, en = catalog.names[item_id]
        return [{"id": item_id, "name": de, "nameEn": en,
                 "about": catalog.descriptions[item_id]}]

    def lookup(query: str, label: str, limit: int, runtime: RunnableConfig) -> list[dict]:
        if found := exact(query, label):
            return found
        try:
            vector = runner.run(timed(lambda: searcher.avector(query), runtime, "embedding",
                                      min(config.model_timeout, 15)))
        except Exception as exc:
            log.warning("query embedding failed, using catalog text: %s", type(exc).__name__)
            vector = None
        return find(vector, query, label, limit)

    def read(name: str, args: dict, case_id: str, runtime: RunnableConfig) -> dict:
        try:
            if name == "find_catalog":
                matches = lookup(args["query"], KINDS[args["kind"]], 4, runtime)
                return {"matches": [{**row, "about": row["about"][:96]} for row in matches]}
            if name == "get_catalog_details":
                return run(catalog_details, args["node_id"])
            return _plan_result(run(plan, case_id), args["service_id"])
        except Exception as exc:
            log.warning("%s failed: %s", name, type(exc).__name__)
        if name == "get_catalog_details":
            return {"error": "Could not read the requested catalog item."}
        return {"error": "Could not search the catalog." if name == "find_catalog"
                         else "Could not read the requested plan."}

    def unknown(name: str, args: dict, fields: dict[str, str]) -> dict:
        result = {"error": f"Unknown catalog ID. If the action is still needed, retry {name} "
                           "with the correct ID from the suggestions or find_catalog."}
        try:
            result["suggestions"] = {
                field: exact(args[field], label) or find(None, args[field], label, 3)
                for field, label in fields.items()
            }
        except Exception as exc:
            log.warning("catalog suggestions failed: %s", type(exc).__name__)
        return result

    def invoke(model: Runnable, messages: list[BaseMessage], runtime: RunnableConfig,
               phase: str) -> Any:
        return runner.run(timed(lambda: model.ainvoke(messages), runtime, phase,
                                config.model_timeout))

    def triage(state: AgentState, config: RunnableConfig) -> Command[Literal["context", "__end__"]]:
        messages = [m for m in state["messages"] if isinstance(m, HumanMessage)]
        language = state["language"]
        try:
            verdict = invoke(classifier, [TRIAGE, *messages[-2:]], config, "triage")
            kind = verdict.kind
            language = verdict.language or language
        except Exception as exc:
            log.warning("triage failed: %s", type(exc).__name__)
            kind = None
        if kind == "none":
            return Command(goto="context", update={"language": language})
        contacts = run(_crisis, kind or "other")
        result = {"kind": kind, "contacts": contacts, "language": language}
        if kind == "medical_urgent":
            emergency = run(_crisis, "medical")
            if contacts:
                result["escalation"] = next(
                    (c for c in emergency if c["kind"] == "emergency" and c["phone"]), None,
                )
            else:
                result.update(kind="medical", contacts=emergency)
        return Command(goto=END, update={"messages": [
            AIMessage("", response_metadata={"crisis": result}),
        ]})

    def context(state: AgentState, config: RunnableConfig) -> dict:
        args = {"service_id": None}
        current = read("get_plan", args, state["case_id"], config)
        if not current.get("variants") and "error" not in current:
            return {}
        call_id = uuid4().hex
        return {"messages": [
            AIMessage("", tool_calls=[{"name": "get_plan", "args": {}, "id": call_id}]),
            _tool_message("get_plan", call_id, current, args),
        ]}

    def chat(state: AgentState, config: RunnableConfig) -> dict:
        calls_left = state["calls_left"]
        goal_hint = state["goal_hint"]
        if calls_left <= 0:
            return {"messages": [_retry(state["messages"], "call_budget", state["language"])]}
        messages = []
        latest_plan = False
        for msg in reversed(state["messages"]):
            if isinstance(msg, ToolMessage) and (msg.artifact or {}).get("plan"):
                if latest_plan:
                    content = json.loads(msg.content)
                    content = {k: v for k, v in content.items() if k != "plan"} if (
                        content.get("status") == "saved"
                    ) else {"status": "earlier_plan"}
                    msg = msg.model_copy(update={"content": json.dumps(content, ensure_ascii=False)})
                latest_plan = True
            messages.append(msg)
        messages.reverse()
        latest = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        text = messages[latest].text
        if goal_hint is None and ids_by_label["Goal"] and "Goal" not in inline:
            try:
                found = lookup(text, "Goal", 5, config)
                goal_hint = "\n".join(f"{g['id']} = {g['nameEn'] or g['name']}: {g['about']}"
                                      for g in found)
            except Exception as exc:
                log.warning("goal search failed: %s", type(exc).__name__)
                goal_hint = ""
        case_state = run(_state, state["case_id"])
        hint = f"\n[Goal candidates for this message:\n{goal_hint}\n]" if goal_hint else ""
        reply = {"de": "German", "en": "English", "ar": "Arabic"}.get(state["language"], "English")
        internal = SystemMessage(f"Internal context:\n{case_state}{hint}\n"
                                 f"[Reply language: {reply}. Use it even if the message quotes German terms.]")
        history = _history(messages, latest, budget - count_tokens_approximately([internal]))
        model_messages = [system, internal, *history]
        allowed = {_contact(item) for m in messages[latest + 1:] if isinstance(m, ToolMessage)
                   and m.status == "success" for item in _contacts(m.text)} & catalog.contacts
        try:
            calls_left -= 1
            answer = _strip_internal_context(invoke(model, model_messages, config, "agent"))
        except Exception as exc:
            reason = "model_error"
            if isinstance(exc, TimeoutError):
                reason = ("turn_timeout" if monotonic() >= config["configurable"]["deadline"]
                          else "model_timeout")
            log.warning("agent model call failed: %s", type(exc).__name__)
            answer = _retry(state["messages"], reason, state["language"])
        if not (answer.tool_calls or answer.invalid_tool_calls) and (
            items := unverified(answer.text, allowed)
        ):
            repaired = None
            if calls_left > 0:
                calls_left -= 1
                try:
                    candidate = invoke(model, [*model_messages, answer, HumanMessage(
                        REPAIR.format(items=", ".join(items)))], config, "repair")
                    candidate = _strip_internal_context(candidate)
                    if (not candidate.invalid_tool_calls
                        and all(c["name"] in READ_TOOLS for c in candidate.tool_calls)
                        and (candidate.tool_calls or candidate.text.strip())
                        and not unverified(candidate.text, allowed)):
                        repaired = candidate
                except Exception as exc:
                    log.warning("contact repair failed: %s", type(exc).__name__)
            if repaired is None:
                log.warning("withheld answer with unverified contacts")
                answer = _retry(state["messages"], "unverified_contact", state["language"])
            else:
                answer = repaired
        if not (answer.tool_calls or answer.invalid_tool_calls or answer.text.strip()):
            answer = _retry(state["messages"], "empty_reply", state["language"])
        answer.id = uuid4().hex
        seen = set()
        for call in [*answer.tool_calls, *answer.invalid_tool_calls]:
            if not call.get("id") or call["id"] in seen:
                call["id"] = uuid4().hex
            seen.add(call["id"])
            if not call.get("name"):
                call["name"] = "invalid_tool_call"
        return {"messages": [answer], "call_index": 0, "calls_left": calls_left,
                "goal_hint": goal_hint}

    def read_once(name: str, args: dict, state: AgentState, config: RunnableConfig) -> dict:
        for message in reversed(state["messages"]):
            if isinstance(message, HumanMessage):
                break
            if not isinstance(message, ToolMessage):
                continue
            data = json.loads(message.content)
            if name == "get_plan" and data.get("status") == "saved":
                break
            if (message.name == name and message.status == "success"
                    and (message.artifact or {}).get("read_args") == args):
                return {**data, "reused": True}
        return read(name, args, state["case_id"], config)

    def propose(name: str, args: dict, state: AgentState, proposal_id: str) -> dict:
        case_id = state["case_id"]
        try:
            if name == "record_document":
                incoming = args["document_type_id"]
                conflicts = run(_document_conflicts, case_id, incoming)
                if len(conflicts) > 1:
                    return {"status": "multiple_document_conflicts", **args,
                            "held_conflicts": conflicts}
                if conflicts:
                    name = "correct_document"
                    args = {"old_document_type_id": conflicts[0], "new_document_type_id": incoming}
            if any(data.get("action") == name and data.get("status") == "declined"
                   and data.get("arguments") == args for _, data in _turn_results(state["messages"])):
                return {"status": "previously_declined", **args}
            if skipped := run(_write_skip, case_id, name, args):
                return {"status": skipped, **args}
            preview, preview_graph = run(_preview, case_id, name, args)
        except Exception as exc:
            log.warning("preview failed: %s", type(exc).__name__)
            return {"error": "Could not prepare this case update."}
        decision = interrupt({"tool": name, "arguments": args,
                              "text": _confirmation(name, args, catalog.names),
                              "preview": preview, "graph": preview_graph,
                              "proposal_id": proposal_id})
        if not decision["confirm"]:
            return {"status": "declined", "note": decision["note"], "action": name,
                    "arguments": args}
        try:
            updated = run(_save, case_id, name, args)
            return {"status": "saved", "action": name, **args, "plan": updated}
        except Exception as exc:
            log.warning("save failed: %s", type(exc).__name__)
            return {"error": "Could not save this case update."}

    def tools(state: AgentState, config: RunnableConfig) -> Command[Literal["agent", "tools"]]:
        message = next(m for m in reversed(state["messages"]) if isinstance(m, AIMessage))
        calls = [*message.tool_calls, *message.invalid_tool_calls]
        index = state["call_index"]
        call = calls[index]
        name = call.get("name") or "invalid_tool_call"
        proposal_id = f"{message.id}-{index}"
        read_args = None
        try:
            if index >= len(message.tool_calls):
                raise ValueError("Malformed tool call")
            args = schemas[name].model_validate(call["args"]).model_dump()
        except ValidationError as exc:
            if invalid := catalog.invalid(call["args"]):
                result = unknown(name, call["args"], invalid)
            else:
                result = {"error": "Invalid arguments.", "details": [
                    f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5]]}
        except (KeyError, ValueError):
            result = {"error": f"Unknown or malformed tool call. Tools: {', '.join(schemas)}."}
        else:
            if invalid := catalog.invalid(args):
                result = unknown(name, args, invalid)
            elif name in READ_TOOLS:
                result = read_once(name, args, state, config)
                read_args = args
            else:
                result = propose(name, args, state, proposal_id)
                result["proposal_id"] = proposal_id
        response = _tool_message(name, call["id"], result, read_args)
        return Command(goto="tools" if index + 1 < len(calls) else "agent", update={
            "messages": [response], "call_index": index + 1,
        })

    graph = StateGraph(AgentState)
    graph.add_node("triage", triage)
    graph.add_node("context", context)
    graph.add_node("agent", chat)
    graph.add_node("tools", tools)
    graph.add_edge(START, "triage")
    graph.add_edge("context", "agent")
    graph.add_conditional_edges("agent", lambda s: "tools" if (
        s["messages"][-1].tool_calls or s["messages"][-1].invalid_tool_calls
    ) else END, ["tools", END])
    return graph.compile(checkpointer=InMemorySaver())


class Session:
    """A conversation and its thread-bound local case store."""

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config.load()
        self._worker: ThreadPoolExecutor | None = None
        self._path: Path | None = None
        self._graph: CompiledStateGraph | None = None
        self._pending: str | None = None

    def start(self, case_id: str, persistent: bool) -> None:
        if self._worker is not None:
            raise RuntimeError("Close the active session before starting another.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", case_id):
            raise ValueError("Case IDs use 1–128 letters, digits, hyphens or underscores.")
        self._path = self.config.data_dir / case_id if persistent else None
        self._runner = asyncio.Runner()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self.case_id = case_id
        self._thread: RunnableConfig = {
            "configurable": {"thread_id": str(uuid4())}, "recursion_limit": 1000,
        }
        try:
            index = None
            if self.config.model:
                index = semantic.ensure_index(self.config)
                self._graph = _build_graph(self.config, self._run, self._find, self._runner)
            self._worker.submit(self._open_store, index).result()
        except BaseException:
            self.close()
            raise

    def _open_store(self, index: Path | None) -> None:
        if index is None:
            if self._path is None or self._path.is_symlink() or not (self._path / "manifest.json").is_file():
                raise ValueError("Viewer mode requires a saved case.")
            self._conn = relate.connect(str(self._path), read_only=True)
            self.catalog_changes = []
            return
        if self._path is not None:
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self._path.is_symlink():
                raise ValueError("A case store cannot be a symbolic link.")
        self._search = semantic.open_index(index)
        self._conn = open_case_store(self._path)
        try:
            before = plan(self._conn, self.case_id)
        except KeyError:
            before = None
        changes = update_catalog(self.config.catalog, self._conn)
        case.new_case(self._conn, case_id=self.case_id)
        self.catalog_changes = case_changes(self._conn, self.case_id, changes, before)

    def _run(self, operation: Callable, *args: Any) -> Any:
        if self._worker is None:
            raise RuntimeError("Start the session first.")
        return self._worker.submit(operation, self._conn, *args).result()

    def _find(self, *args: Any) -> list[dict]:
        if self._worker is None:
            raise RuntimeError("Start the session first.")
        return self._worker.submit(lambda: semantic.search(self._search, *args)).result()

    def view(self) -> dict[str, Any]:
        started = monotonic()
        graph = self._run(graph_view, self.case_id)
        return {**graph, "planMs": round((monotonic() - started) * 1000, 1)}

    def send(self, text: str, *, language: Language = "en") -> Iterator[Event]:
        if self._graph is None:
            raise RuntimeError("Start the session first.")
        if self._pending:
            raise RuntimeError("Answer the pending confirmation first.")
        self._remaining = self.config.turn_timeout
        return self._events({"messages": [HumanMessage(text)], "case_id": self.case_id,
                             "calls_left": self.config.max_calls - 1, "goal_hint": None,
                             "language": language})

    def resume(self, proposal_id: str, confirm: bool, note: str | None = None) -> Iterator[Event]:
        if self._pending is None or self._pending != proposal_id:
            raise ValueError("This confirmation is no longer pending.")
        return self._events(Command(resume={"confirm": confirm, "note": note}))

    def _events(self, state: dict | Command) -> Iterator[Event]:
        self._pending = None
        thread = self._thread["configurable"]
        thread["deadline"] = deadline = monotonic() + self._remaining
        with tracing_context(enabled=False):
            for update in self._graph.stream(state, self._thread, stream_mode="updates"):
                if "__interrupt__" in update:
                    request = update["__interrupt__"][0].value
                    self._remaining = max(0, deadline - monotonic())
                    self._pending = request["proposal_id"]
                    yield {"type": "confirmation_request", **request}
                    continue
                for output in update.values():
                    for message in (output or {}).get("messages", []):
                        if isinstance(message, ToolMessage):
                            data = json.loads(message.content)
                            yield {"type": "tool_result", "tool": message.name, "data": data}
                            if data.get("status") == "saved":
                                yield {"type": "graph_update", "graph": self.view()}
                        elif isinstance(message, AIMessage):
                            for call in message.tool_calls:
                                yield {"type": "tool_call", "tool": call["name"],
                                       "arguments": call["args"]}
                            meta = message.response_metadata
                            if crisis := meta.get("crisis"):
                                yield {"type": "crisis", **crisis}
                            elif code := meta.get("error"):
                                event = {"type": "error", "code": code, "reason": meta.get("reason")}
                                if "decisions" in meta:
                                    event["reply_follows"] = True
                                yield event
                                if "decisions" in meta:
                                    yield {"type": "assistant_text", "text": message.text,
                                           "unverified": [], "retry_decisions": meta["decisions"]}
                            elif not (message.tool_calls or message.invalid_tool_calls):
                                yield {"type": "assistant_text", "text": message.text,
                                       "unverified": meta.get("unverified", [])}

    def close(self) -> None:
        if self._worker is not None:
            try:
                for name in ("_conn", "_search"):
                    if hasattr(self, name):
                        self._worker.submit(getattr(self, name).close).result()
                        delattr(self, name)
            finally:
                self._worker.shutdown()
                self._runner.close()
                self._worker = None
                self._graph = None
                self._pending = None

    def delete(self) -> None:
        self.close()
        if self._path is not None:
            delete_case_store(self._path)
            self._path = None
