"""Compare the production planner with a text RAG baseline on frozen cases."""

import argparse
import json
import re
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from math import hypot, isfinite, sumprod
from pathlib import Path
from shutil import copyfile
from statistics import median
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter, sleep
from typing import Any, Literal

import relate
import yaml
from dotenv import dotenv_values
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from langsmith import tracing_context
from openai import APIError, RateLimitError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bridgepath.case import (  # noqa: E402
    answer_condition, correct_document, hold_document, new_case, set_goal,
)
from bridgepath.config import CLOUD_MODELS, SECRETS, Config  # noqa: E402
from bridgepath.llm import _rate_limiter, local_ollama  # noqa: E402
from bridgepath.plan import FULFILLED, Plan, plan  # noqa: E402
from bridgepath.search import get_embeddings  # noqa: E402
from bridgepath.store import open_case_store, update_catalog  # noqa: E402
from bridgepath.usage import PRICES, UsageLog  # noqa: E402

HERE = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog/katalog.rl"
MAX_OUTPUT = 1536
REPEATS = 3
SETS = {
    "A": ("cases.yaml", "RESULTS-A-REPEATS.md", 36,
          "d045000920a28cb04dd1abb951efe135fd70971446b40adf56ca88d8c966e3b4"),
    "B": ("cases_b.yaml", "RESULTS-B.md", 24,
          "383e4ca807ab5ad2e106fd7c9d716b1ac6ba6d30a78243a89b8aac13ce4088c0"),
}

# Export one public text card per service independently of all case data.
CARDS = """
MATCH (s:Service)
RETURN s.id AS id, s.topic AS topic, s.name AS name, s.summary AS summary,
       s.description AS description, s.initiatedBy AS initiatedBy,
       [(s)-[:ISSUES]->(d:DocumentType) | d.id] AS issues,
       [(s)-[:ACHIEVES]->(g:Goal) | g{.id, .name}] AS goals,
       [(s)-[:HANDLED_BY]->(a:Authority) | a{.id, .name}] AS authorities,
       [(s)-[b:DESCRIBED_BY]->(src:Source) |
         src{.title, .url, .section, quote: b.quote}] AS sources,
       [(s)-[h:EXCLUDES|HAS_PRIORITY_OVER]->(t:Service) |
         {service: t.id, note: h.note, sourceId: h.sourceId}] AS hints,
       [(s)-[:HAS_REQUIREMENT]->(r:Requirement) | r{.description, .assessmentOnly,
         questions: [(r)-[:ASKS]->(q:Condition) | q.question],
         alternatives: [(r)-[a:ACCEPTS]->(e:EvidenceTypeList) |
           e{.description, whenYes: head([(r)-[:ASKS]->(q:Condition)
                                        WHERE q.id = a.whenYes | q.question]),
             allOf: [(e)-[i:INCLUDES]->(d:DocumentType) |
             d{.id, .name, .description, canSubmitLater: coalesce(i.canSubmitLater, false)}]}],
         sources: [(r)-[b:SUPPORTED_BY]->(src:Source) |
           src{.title, .url, .section, quote: b.quote}]}] AS requirements
ORDER BY s.id
"""

SYSTEM = """Sie beraten anhand der beigefügten Berliner Katalogtexte. Wählen Sie für
das vorgegebene Ziel einen Hauptweg, der zu den geschilderten Fakten passt.
Wenn kein Weg passt, geben Sie service=null und leere Listen an. Verwenden Sie
die Katalog-IDs für Leistung, zuständige Stellen und Nachweise. Geben Sie die
Stellen des Hauptwegs an, nicht die Aussteller von Nachweisen.

Erfassen Sie nur offene Nachweise für diesen Hauptweg, auch nachreichbare.
Beachten Sie Bedingungen, bereits vorliegende Dokumente und erfüllte
Voraussetzungen. Beschränken Sie sich auf die im Katalog modellierten Nachweise.
Geben Sie unter missing die unverzichtbaren fehlenden
Dokumente an. Stehen mehrere gültige Nachweisgruppen für dieselbe offene
Voraussetzung zur Wahl, nennen Sie diese unter alternatives: eine Liste pro
Voraussetzung, darin eine Liste fehlender Dokument-IDs pro Wahl. Innerhalb
einer Wahl müssen alle Dokumente vorliegen. Beispiel für A oder (B und C):
alternatives=[[["A"], ["B", "C"]]]. Wenn eine zulässige Wahl bereits
vollständig vorliegt, ist die Voraussetzung erfüllt.
"""

SYSTEM_B = SYSTEM + """
Geben Sie eine Antwort je nummeriertem Prüfpunkt in der angegebenen Reihenfolge.
Bei einer Korrektur bewerten Sie beide Zeitstände getrennt. Für den späteren
Stand zählt die korrigierte Angabe. Eine Nachweisgruppe mit whenYes gilt nur,
wenn der Fall die zugehörige Frage mit Ja beantwortet. Eine Nachweisgruppe mit
fehlendem whenYes hat keine solche Zusatzbedingung.
Geben Sie als next_step die Katalog-ID einer bereits ausführbaren Leistung an,
die einen noch fehlenden Nachweis auf dem Weg zum Hauptweg beschafft. Folgen Sie
bei Bedarf mehreren Ausstellern und ihren Voraussetzungen. Wählen Sie eine
Handlung der antragstellenden Person. Wenn es keinen solchen Schritt gibt,
geben Sie next_step=null an.
"""


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str | None
    authorities: list[str]
    missing: list[str]
    alternatives: list[list[list[str]]]


class StepAnswer(Answer):
    next_step: str | None


class CaseAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[StepAnswer]


class Gold(StepAnswer):
    next_step: str | None = None


class GoalCheck(BaseModel):
    goal: str
    gold: Gold


class Correction(BaseModel):
    old_document: str
    new_document: str
    gold: Gold


class CaseSpec(GoalCheck):
    id: str
    text: str
    held: list[str] = Field(default_factory=list)
    conditions: dict[str, Literal["yes", "no", "unknown"]] = Field(default_factory=dict)
    basis: str
    other_goals: list[GoalCheck] = Field(default_factory=list)
    correction: Correction | None = None

    @property
    def goals(self) -> list[GoalCheck]:
        return [self, *self.other_goals]

    @property
    def gold_answers(self) -> list[Gold]:
        return [target.gold for target in self.goals] + (
            [self.correction.gold] if self.correction else [])


@dataclass(frozen=True)
class Sample:
    answers: list[StepAnswer] | None
    seconds: float
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    attempts: int = 0
    error: str | None = None
    history_ok: bool | None = None


def graph_sample(spec: CaseSpec, catalog: Path, *, extended: bool) -> Sample:
    with open_case_store() as conn:
        update_catalog(catalog, conn)
        case_id = new_case(conn, spec.id)
        for target in spec.goals:
            set_goal(conn, case_id, target.goal)
        for doc in spec.held:
            hold_document(conn, case_id, doc)
        for condition, value in spec.conditions.items():
            answer_condition(conn, case_id, condition, value)
        start = perf_counter()
        before = plan(conn, case_id)
        seconds = perf_counter() - start
        answers = [project_plan(before, target.goal, extended=extended) for target in spec.goals]
        history_ok = None
        if edit := spec.correction:
            correct_document(conn, case_id, edit.old_document, edit.new_document)
            start = perf_counter()
            after = plan(conn, case_id)
            seconds += perf_counter() - start
            answers.append(project_plan(after, spec.goal, extended=extended))
            held = {doc["id"] for doc in after["held"]}
            count = conn.execute("""
                MATCH (c:Case {caseId: $case})-[:HAS_FACT]->(n:Fact {kind: 'holds',
                        documentTypeId: $new, value: true})-[:SUPERSEDES]->
                      (o:Fact {kind: 'holds', documentTypeId: $old, value: true})<-[:HAS_FACT]-(c)
                WHERE n.closedAt IS NULL AND o.closedAt = n.recordedAt
                RETURN count(*) AS count
            """, {"case": case_id, "old": edit.old_document, "new": edit.new_document}).fetchone()
            history_ok = (count["count"] == 1 and edit.new_document in held
                          and edit.old_document not in held)
    return Sample(answers, seconds, history_ok=history_ok)


def project_plan(result: Plan, goal: str, *, extended: bool) -> StepAnswer:
    route = next((row for row in result["variants"]
                  if row["goal"] == goal and row["recommended"]), None)
    if route is None:
        return StepAnswer(service=None, authorities=[], missing=[], alternatives=[], next_step=None)
    step = next(row for row in route["steps"] if row["id"] == route["service"])
    missing: set[str] = set()
    alternatives = []
    for req in step["requirements"]:
        if req["status"] == FULFILLED or req["assessmentOnly"]:
            continue
        groups = {tuple(sorted(doc["id"] for doc in group["allOf"] if not doc["held"]))
                  for group in req["anyOf"]}
        if groups:
            missing.update(set.intersection(*(set(group) for group in groups)))
        if len(groups) > 1:
            alternatives.append([list(group) for group in sorted(groups)])
    next_step = next((row["id"] for row in route["steps"] if row["id"] != route["service"]
                      and row["status"] == "startable" and row.get("initiatedBy") == "applicant"),
                     None) if extended else None
    return StepAnswer(service=step["id"], authorities=sorted(a["id"] for a in step["authorities"]),
                      missing=sorted(missing), alternatives=sorted(alternatives), next_step=next_step)


def rag_prompts(
    cases: list[CaseSpec], config: Config, catalog: Path, *, extended: bool,
) -> list[tuple[str, list[str]]]:
    with relate.connect(str(catalog), read_only=True) as conn:
        cards = [dict(row) for row in conn.execute(CARDS).fetchall()]
    for card in cards:
        for req in card["requirements"]:
            for group in req["alternatives"]:
                if group["whenYes"] is None:
                    del group["whenYes"]
    goals = [{g["id"]: g["name"] for g in card["goals"]} for card in cards]
    names = {goal: name for tags in goals for goal, name in tags.items()}
    wanted = {target.goal for case in cases for target in case.goals}
    topics = {card["topic"] for card, tags in zip(cards, goals, strict=True) if wanted & tags.keys()}
    indices = [i for i, card in enumerate(cards) if card["topic"] in topics]
    doc_prefix = config.env.get("BRIDGEPATH_EMBEDDINGS_DOCUMENT_PREFIX") or ""
    query_prefix = config.env.get("BRIDGEPATH_EMBEDDINGS_QUERY_PREFIX") or ""
    documents = [doc_prefix + " | ".join(filter(None, (
        cards[i]["name"], cards[i]["summary"], cards[i]["description"], *goals[i].values(),
    ))) for i in indices]
    questions = [case_question(case, names, extended=extended) for case in cases]
    embedder = get_embeddings(config)
    vectors = dict(zip(indices, embedder.embed_documents(documents), strict=True))
    prompts = []
    for case, question, query in zip(cases, questions, embedder.embed_documents(
        [query_prefix + question for question in questions]
    ), strict=True):
        selected_ids: dict[int, None] = {}
        for target in case.goals:
            direct = [i for i in indices if target.goal in goals[i]]
            topic = {cards[i]["topic"] for i in direct}
            nearby = [i for i in indices if cards[i]["topic"] in topic and i not in direct]
            # The query norm is constant for this ranking.
            nearby.sort(key=lambda i: sumprod(query, vectors[i]) / (hypot(*vectors[i]) or 1),
                        reverse=True)
            selected_ids.update(dict.fromkeys(direct + nearby[:3]))
            if extended:
                selected_ids.update(dict.fromkeys(issuer_cards(cards, direct)))
        selected = [cards[i] for i in selected_ids]
        if not extended:
            selected = [{key: value for key, value in card.items()
                         if key not in {"issues", "initiatedBy"}} for card in selected]
        context = "\n".join(json.dumps(card, ensure_ascii=False) for card in selected)
        prompts.append((f"{question}\n\nKatalogtexte:\n{context}", [c["id"] for c in selected]))
    return prompts


def case_question(case: CaseSpec, names: dict[str, str], *, extended: bool) -> str:
    if not extended:
        return f"Ziel: {names[case.goal]}.\nFall: {case.text}"
    checks = [f"{names[target.goal]}" + (" vor der Korrektur" if case.correction else "")
              for target in case.goals]
    if case.correction:
        checks.append(f"{names[case.goal]} nach der Korrektur")
    numbered = "\n".join(f"{i}. {label}" for i, label in enumerate(checks, 1))
    return f"Prüfpunkte:\n{numbered}\nFall: {case.text}"


def issuer_cards(cards: list[dict[str, Any]], seeds: list[int]) -> list[int]:
    """Look up issuers by document ID in the public text cards, including across topics."""
    reached = dict.fromkeys(seeds)
    frontier = seeds
    for _ in range(3):
        documents = {doc["id"] for i in frontier for req in cards[i]["requirements"]
                     if not req["assessmentOnly"] for group in req["alternatives"]
                     for doc in group["allOf"]}
        frontier = [i for i, card in enumerate(cards)
                    if i not in reached and documents.intersection(card["issues"])]
        reached.update(dict.fromkeys(frontier))
        if not frontier:
            break
    return [i for i in reached if i not in seeds]


def option_sets(answer: Answer) -> set[frozenset[frozenset[str]]]:
    return {frozenset(frozenset(choice) for choice in group) for group in answer.alternatives}


def same_answer(gold: StepAnswer, actual: StepAnswer) -> bool:
    return (actual.service == gold.service and set(actual.authorities) == set(gold.authorities)
            and set(actual.missing) == set(gold.missing) and option_sets(actual) == option_sets(gold)
            and (gold.next_step is None or actual.next_step == gold.next_step))


def passed(case: CaseSpec, sample: Sample) -> bool:
    return sample.answers is not None and all(same_answer(gold, actual) for gold, actual in zip(
        case.gold_answers, sample.answers, strict=True))


def identical(samples: list[Sample]) -> bool:
    first = samples[0].answers
    return first is not None and all(sample.answers == first for sample in samples[1:])


def scores(cases: list[CaseSpec], samples: list[list[Sample]]) -> list[str]:
    offices = correct_options = option_cases = correct_positive = wrong = errors = 0
    true_docs = predicted_docs = gold_docs = 0
    correct_next = next_cases = 0
    # Accuracy uses round one, with repeated accuracy reported separately as pass³.
    pairs = [(gold, actual) for case, rounds in zip(cases, samples, strict=True)
             for gold, actual in zip(case.gold_answers,
                                     rounds[0].answers or [None] * len(case.gold_answers),
                                     strict=True)]
    for gold, actual in pairs:
        gold_docs += len(set(gold.missing))
        option_cases += bool(gold.alternatives)
        next_cases += gold.next_step is not None
        if actual is None:
            errors += 1
            continue
        offices_match = set(actual.authorities) == set(gold.authorities)
        offices += offices_match
        match = option_sets(actual) == option_sets(gold)
        correct_options += match
        correct_positive += match and bool(gold.alternatives)
        wrong += (actual.service is not None or bool(actual.authorities)) and (
            actual.service != gold.service or not offices_match
        )
        predicted_docs += len(set(actual.missing))
        true_docs += len(set(actual.missing) & set(gold.missing))
        correct_next += gold.next_step is not None and actual.next_step == gold.next_step
    precision = f"{true_docs}/{predicted_docs}" if predicted_docs else "n/a"
    return [
        f"{offices}/{len(pairs)}", f"{true_docs}/{gold_docs}", precision,
        f"{correct_options}/{len(pairs)}", f"{correct_positive}/{option_cases}",
        f"{wrong}/{len(pairs)}", f"{errors}/{len(pairs)}",
        f"{correct_next}/{next_cases}" if next_cases else "n/a",
    ]


def report(set_name: str, cases: list[CaseSpec], graph: list[list[Sample]],
           baseline: list[list[Sample]], prompts: list[tuple[str, list[str]]],
           config: Config, usage: UsageLog, estimate: float, catalog: Path) -> str:
    attempts = sum(sample.attempts for rounds in baseline for sample in rounds)
    cases_hash = SETS[set_name][3]
    lines = [
        f"# Set {set_name} · " + ("Multiple steps and case state" if set_name == "B" else "Repeated runs"), "",
        f"- Run (UTC) {datetime.now(timezone.utc):%Y-%m-%d %H:%M}",
        f"- Catalog SHA-256 `{sha256(catalog.read_bytes()).hexdigest()}`",
        f"- Case set SHA-256 `{cases_hash}`",
        f"- Baseline `{config.model}`, Embeddings `{config.embeddings}`",
        f"- {attempts} cloud calls including retries. "
        f"Upfront estimate ${estimate:.4f}. Logged {usage.calls} model responses, "
        f"{usage.tokens_in:,} input and {usage.tokens_out:,} output tokens, ≈ ${usage.usd:.4f}.",
        "", "[Method and limitations](../../README.md) · [Initial measurement and overview](../../RESULTS.md)", "",
        "## First-run accuracy", "",
        "| Metric | Graph | Text-RAG |", "| --- | ---: | ---: |",
    ]
    labels = ("Correct authorities", "Recall of missing required documents",
              "Precision of missing required documents", "Correct OR groups, all cases",
              "Correct OR groups, cases with expected alternatives",
              "Checks with incorrect recommendations", "No scorable answer",
              "Next actionable step in a chain")
    for label, graph_score, text_score in zip(
        labels, scores(cases, graph), scores(cases, baseline), strict=True
    ):
        if label != labels[-1] or set_name == "B":
            lines.append(f"| {label} | {graph_score} | {text_score} |")
    history = [s.history_ok for rounds in graph for s in rounds if s.history_ok is not None]
    if history:
        lines.extend(("", f"`SUPERSEDES` and active benefit notice in the graph store · "
                          f"{sum(history)}/{len(history)} checks."))
    lines.extend((
        "", "## Repeatability", "", "| Metric | Graph | Text-RAG |", "| --- | ---: | ---: |",
        f"| Identical answer across all {REPEATS} runs | "
        f"{sum(map(identical, graph))}/{len(cases)} | {sum(map(identical, baseline))}/{len(cases)} |",
        f"| pass³ | {pass_cubed(cases, graph)}/{len(cases)} | "
        f"{pass_cubed(cases, baseline)}/{len(cases)} |",
        "", "## Latency and cost", "",
        f"Median across all runs · Graph {median(s.seconds for row in graph for s in row) * 1000:.2f} ms, "
        f"Text-RAG {median(s.seconds for row in baseline for s in row):.2f} s.", "",
        "| Case | Graph `plan()` (ms per run) | Graph tokens / USD | Text-RAG wall time (s per run) "
        "| Text-RAG input / output tokens (total) | Text-RAG USD (total) | Cloud calls |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ))
    for case, planned, generated in zip(cases, graph, baseline, strict=True):
        graph_times = " / ".join(f"{s.seconds * 1000:.2f}" for s in planned)
        rag_times = " / ".join(f"{s.seconds:.2f}" for s in generated)
        tin, tout = sum(s.tokens_in for s in generated), sum(s.tokens_out for s in generated)
        dollars = sum(s.usd for s in generated)
        lines.append(f"| {case.id} | {graph_times} | 0 / $0 | {rag_times} | "
                     f"{tin:,} / {tout:,} | ${dollars:.6f} | {sum(s.attempts for s in generated)} |")
    lines.extend(("", "## Individual answers", "",
                  "Blockquotes reproduce the original case rationales from the frozen test set."))
    for spec, planned, generated, (_, retrieved) in zip(
        cases, graph, baseline, prompts, strict=True
    ):
        lines.extend(("", f"### {spec.id}", "", f"> {spec.basis}", "",
                      "Catalog cards for text RAG · " + ", ".join(retrieved), "",
                      f"- Gold · `{answer_json(spec.gold_answers, set_name)}`"))
        for label, rounds in (("Graph", planned), ("Text-RAG", generated)):
            for i, sample in enumerate(rounds, 1):
                value = answer_json(sample.answers, set_name) if sample.answers else sample.error
                lines.append(f"- {label} {i} · `{value}`")
    return "\n".join(lines) + "\n"


def pass_cubed(cases: list[CaseSpec], samples: list[list[Sample]]) -> int:
    return sum(all(passed(case, sample) for sample in rounds)
               for case, rounds in zip(cases, samples, strict=True))


def answer_json(answers: list[StepAnswer] | None, set_name: str) -> str:
    if answers is None:
        return "No scorable structured answer"
    if set_name == "A":
        return answers[0].model_dump_json(exclude={"next_step"})
    return TypeAdapter(list[StepAnswer]).dump_json(answers).decode()


def retry_delay(error: RateLimitError) -> float:
    header = error.response.headers.get("Retry-After", "60")
    try:
        delay = float(header)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError):
            return 60.0
    return max(1.0, delay) if isfinite(delay) else 60.0


def text_sample(model: Runnable, usage: UsageLog, system: str, prompt: str,
                expected: int, retries: int) -> Sample:
    start = perf_counter()
    tokens_in, tokens_out, usd = usage.tokens_in, usage.tokens_out, usage.usd
    answers, error = None, None
    for attempt in range(1, retries + 2):
        try:
            with tracing_context(enabled=False):
                parsed = model.invoke([("system", system), ("human", prompt)])["parsed"]
        except RateLimitError as exc:
            error = "HTTP 429"
            if attempt <= retries:
                delay = retry_delay(exc)
                print(f"HTTP 429. Retrying in {delay:g} s.", flush=True)
                sleep(delay)
                continue
        except APIError as exc:
            error = type(exc).__name__
        else:
            if isinstance(parsed, CaseAnswers) and len(parsed.answers) == expected:
                answers = parsed.answers
            elif isinstance(parsed, Answer) and expected == 1:
                answers = [StepAnswer(**parsed.model_dump(), next_step=None)]
            error = None if answers else "No scorable structured answer"
        break
    return Sample(answers, perf_counter() - start, usage.tokens_in - tokens_in,
                  usage.tokens_out - tokens_out, usage.usd - usd, attempt, error)


def text_runs(cases: list[CaseSpec], prompts: list[tuple[str, list[str]]], model: Runnable,
              usage: UsageLog, system: str, call_limit: int) -> list[list[Sample]]:
    retries_left = call_limit - REPEATS * len(cases)
    if retries_left < 0:
        raise ValueError("The cloud call limit is below the number of planned measurements.")
    baseline = []
    for spec, (prompt, _) in zip(cases, prompts, strict=True):
        rounds = []
        for repeat in range(1, REPEATS + 1):
            sample = text_sample(model, usage, system, prompt, len(spec.gold_answers),
                                 min(2, retries_left))
            retries_left -= sample.attempts - 1
            status = sample.error or "Valid schema response"
            print(f"{spec.id} ({repeat}/{REPEATS}) · {status}", flush=True)
            if not baseline and not rounds and sample.answers is None:
                raise SystemExit("The first sample returned no scorable answer.")
            rounds.append(sample)
        baseline.append(rounds)
    return baseline


def measure(set_name: str, cases: list[CaseSpec], graph: list[list[Sample]],
            catalog: Path, output: Path) -> None:
    _, _, call_limit, _ = SETS[set_name]
    extended = set_name == "B"
    system = SYSTEM_B if extended else SYSTEM
    config = Config.load(load_secrets=False)
    if config.model != CLOUD_MODELS:
        raise SystemExit(f"Set BRIDGEPATH_LLM={CLOUD_MODELS} in .env to run text RAG.")
    if re.search(
        r"(?:^|[-:])cloud(?:$|[-:])", config.embeddings.lower()
    ) or not local_ollama(replace(config, model=config.embeddings)):
        raise SystemExit("Text RAG requires a local Ollama embedding model without a cloud tag.")

    rpm = float(config.env.get("BRIDGEPATH_LLM_RPM") or 5)
    config = replace(config, env={**config.env,
                                  "BRIDGEPATH_LLM_RPM": str(min(rpm, 5) if rpm > 0 else 5)})
    prompts = rag_prompts(cases, config, catalog, extended=extended)
    price_in, price_out = PRICES[config.model]
    requests = REPEATS * len(cases)
    budget_in = REPEATS * sum(len((system + prompt).encode()) + 2000 for prompt, _ in prompts)
    estimate = (budget_in * price_in + requests * MAX_OUTPUT * price_out) / 1e6
    print(f"Set {set_name} · Upfront estimate ${estimate:.4f} for {requests} measurements, "
          f"at most {call_limit} cloud calls including HTTP 429 retries.", flush=True)
    secrets = dotenv_values(SECRETS, interpolate=False) if SECRETS.is_file() else {}
    key = secrets.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit(f"OPENAI_API_KEY is missing from the project's credentials file at {SECRETS}.")
    usage = UsageLog(config.model)
    model = ChatOpenAI(
        model=config.model.partition(":")[2], api_key=SecretStr(key),
        base_url="https://api.openai.com/v1", max_retries=0, timeout=config.model_timeout,
        max_tokens=MAX_OUTPUT, callbacks=[usage], rate_limiter=_rate_limiter(config), cache=False,
    ).with_structured_output(CaseAnswers if extended else Answer, method="json_schema",
                             strict=True, include_raw=True)

    try:
        baseline = text_runs(cases, prompts, model, usage, system, call_limit)
        result = report(set_name, cases, graph, baseline, prompts, config, usage, estimate, catalog)
        with output.open("x", encoding="utf-8") as file:
            file.write(result)
    finally:
        print(f"UsageLog: {usage.calls} responses, {usage.tokens_in:,} input and "
              f"{usage.tokens_out:,} output tokens, estimated ${usage.usd:.4f}.")


def load_cases(set_name: str) -> list[CaseSpec]:
    filename, _, call_limit, frozen_hash = SETS[set_name]
    data = (HERE / filename).read_bytes()
    if sha256(data).hexdigest() != frozen_hash:
        raise SystemExit(f"{filename} differs from the frozen case set.")
    cases = TypeAdapter(list[CaseSpec]).validate_python(yaml.safe_load(data))
    if not 1 <= REPEATS * len(cases) <= call_limit or len({case.id for case in cases}) != len(cases):
        raise SystemExit(f"{filename}: Check the case count and IDs.")
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=[*SETS, "all"], default="A", help="Case set to measure.")
    parser.add_argument("--graph-only", action="store_true", help="Check only the graph plan locally.")
    args = parser.parse_args()
    sets = {name: load_cases(name) for name in (SETS if args.set == "all" else [args.set])}
    if not args.graph_only:
        out = HERE / "out"
        out.mkdir(exist_ok=True)
        run_dir = Path(mkdtemp(prefix="run-", dir=out))
        print(f"Results directory: {run_dir}", flush=True)
    with TemporaryDirectory(prefix="bridgepath-graph-vs-text-") as folder:
        catalog = Path(folder) / CATALOG.name
        copyfile(CATALOG, catalog)
        for name, cases in sets.items():
            graph = [[graph_sample(case, catalog, extended=name == "B") for _ in range(REPEATS)]
                     for case in cases]
            if args.graph_only:
                for case, rounds in zip(cases, graph, strict=True):
                    times = "/".join(f"{s.seconds * 1000:.2f}" for s in rounds)
                    print(f"{case.id} · plan() {times} ms · {answer_json(rounds[0].answers, name)}")
                print(f"Set {name} · Identical {sum(map(identical, graph))}/{len(cases)}, "
                      f"pass³ {pass_cubed(cases, graph)}/{len(cases)}.")
                history = [s.history_ok for row in graph for s in row if s.history_ok is not None]
                if history:
                    print(f"SUPERSEDES and active benefit notice · {sum(history)}/{len(history)}.")
            else:
                measure(name, cases, graph, catalog, run_dir / SETS[name][1])


if __name__ == "__main__":
    main()
