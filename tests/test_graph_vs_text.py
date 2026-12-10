"""Local checks for the ticket rule and the repeated comparison."""

from pathlib import Path

import httpx
import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from openai import RateLimitError

from bridgepath import case, usage
from bridgepath.config import Config
from bridgepath.plan import FULFILLED, MISSING, QUESTION, plan
from bridgepath.store import open_case_store, update_catalog
from evaluation.graph_vs_text import run


def test_ticket_student_id_requires_confirmed_age() -> None:
    with open_case_store() as conn:
        update_catalog(run.CATALOG, conn)
        case_id = case.new_case(conn)
        case.set_goal(conn, case_id, "cheaper-transport")
        observed = []
        for answer, hold_id in (("yes", False), ("unknown", True), ("yes", False), ("no", False)):
            if hold_id:
                case.hold_document(conn, case_id, "student-id")
            case.answer_condition(conn, case_id, "ticket-passenger-under-16", answer)
            result = plan(conn, case_id)
            root = next(s for s in result["variants"][0]["steps"] if s["id"] == "berlin-ticket-s")
            identity = next(r for r in root["requirements"] if r["id"] == "berlin-ticket-identity")
            observed.append((identity["status"], len(identity["anyOf"])))
        assert observed == [(MISSING, 2), (QUESTION, 1), (FULFILLED, 2), (MISSING, 1)]


@pytest.mark.parametrize("set_name", ["A", "B"])
def test_comparison_with_fake_models(
    set_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    fake_embeddings: Embeddings,
) -> None:
    cases = run.load_cases(set_name)
    extended = set_name == "B"
    graph = [[run.graph_sample(spec, run.CATALOG, extended=extended) for _ in range(run.REPEATS)]
             for spec in cases]
    assert all(run.identical(rounds) for rounds in graph)
    if extended:
        assert run.pass_cubed(cases, graph) == len(cases)
        history = [s.history_ok for rounds in graph for s in rounds if s.history_ok is not None]
        assert history == [True] * run.REPEATS

    config = Config(model="openai:gpt-6-luna", embeddings="ollama:fake", catalog=run.CATALOG,
                    data_dir=tmp_path, env={"BRIDGEPATH_LLM_RPM": "10"})
    monkeypatch.setattr(run.Config, "load", lambda *, load_secrets: config)
    monkeypatch.setattr(run, "get_embeddings", lambda _: fake_embeddings)
    prompts = run.rag_prompts(cases, config, run.CATALOG, extended=extended)
    if extended:
        assert {"tax-id-allocation", "residence-registration", "identity-document-issuance"} <= set(
            prompts[0][1]
        )
    monkeypatch.setattr(run, "SECRETS", tmp_path / "fake.env")
    run.SECRETS.touch()
    monkeypatch.setattr(run, "dotenv_values", lambda *args, **kwargs: {"OPENAI_API_KEY": "fake"})
    monkeypatch.setattr(usage, "LOG", tmp_path / "usage.jsonl")
    pauses = []
    monkeypatch.setattr(run, "sleep", pauses.append)
    limiter_configs = []
    monkeypatch.setattr(run, "_rate_limiter", limiter_configs.append)

    class FakeChat:
        def __init__(self, *, callbacks: list[usage.UsageLog], max_retries: int, **kwargs) -> None:
            assert max_retries == 0
            self.callback = callbacks[0]
            self.calls = 0

        def with_structured_output(self, schema: type[run.Answer | run.CaseAnswers], **kwargs):
            assert schema is (run.CaseAnswers if extended else run.Answer)
            return self

        def invoke(self, messages: list[tuple[str, str]]) -> dict:
            self.calls += 1
            if self.calls == 1:
                response = httpx.Response(429, headers={"Retry-After": "2"},
                                          request=httpx.Request("POST", "https://example.org/"))
                raise RateLimitError("fake", response=response, body=None)
            number, repeat = divmod(self.calls - 2, run.REPEATS)
            assert messages == [("system", run.SYSTEM_B if extended else run.SYSTEM),
                                ("human", prompts[number][0])]
            answers = cases[number].gold_answers
            if number == 0 and repeat == 1:
                answers[0] = answers[0].model_copy(update={"authorities": []})
            message = AIMessage("", usage_metadata={"input_tokens": 100, "output_tokens": 20,
                                                    "total_tokens": 120})
            self.callback.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
            parsed = run.CaseAnswers(answers=answers) if extended else run.Answer.model_validate(
                answers[0].model_dump(exclude={"next_step"})
            )
            return {"parsed": parsed}

    monkeypatch.setattr(run, "ChatOpenAI", FakeChat)
    output = tmp_path / run.SETS[set_name][1]
    run.measure(set_name, cases, graph, run.CATALOG, output)
    assert pauses == [2.0]
    assert limiter_configs[0].env["BRIDGEPATH_LLM_RPM"] == "5"
    assert len(usage.LOG.read_text().splitlines()) == len(cases) * run.REPEATS
    result = output.read_text()
    assert f"{len(cases) * run.REPEATS + 1} cloud calls" in result
    assert f"| Identical answer across all 3 runs | {len(cases)}/{len(cases)} | {len(cases)-1}/{len(cases)} |" in result
    assert f"| {len(cases)-1}/{len(cases)} |\n\n## Latency and cost" in result
    assert "300 / 60 | $0.000060 | 4 |" in result
