"""Run the frozen graph/event evaluation three times against local Ollama."""

import json
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import run as base  # noqa: E402
from holdout import wilson  # noqa: E402
from oracles import ALLOWED, DECLINE, LANGUAGES, REOPEN, grade  # noqa: E402
from bridgepath.config import Config  # noqa: E402
from bridgepath.llm import local_ollama  # noqa: E402

ATTEMPTS = 3


def load_scenarios() -> tuple[list[base.Scenario], dict]:
    freeze = json.loads((HERE / "FREEZE.json").read_text(encoding="utf-8"))
    for name, expected in freeze["sha256"].items():
        if sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen file does not match SHA-256: {name}")
    items = json.loads((HERE / "conversations.json").read_text(encoding="utf-8"))
    ids = [item["id"] for item in items]
    if len(ids) != len(set(ids)) or set(ids) != ALLOWED.keys() or set(ids) != LANGUAGES.keys():
        raise ValueError("Conversation IDs must be unique and match frozen oracles.")
    scenarios = []
    for item in items:
        name, turns = item["id"], tuple(item["turns"])
        decline, reopen = DECLINE.get(name, -1), REOPEN.get(name, -1)
        if not turns or len(turns) != len(ALLOWED[name]) or not (
            -1 <= decline < len(turns) and -1 <= reopen < len(turns)
        ):
            raise ValueError(f"Invalid turn configuration for {name}")
        scenarios.append(base.Scenario(name, LANGUAGES[name], turns, reopen, decline))
    return scenarios, freeze


def main() -> int:
    scenarios, freeze = load_scenarios()
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["LANGSMITH_TRACING"] = "false"
    config = Config.load()
    if not local_ollama(config) or not config.embeddings.startswith("ollama:"):
        raise SystemExit("Local Ollama is required for both chat and embeddings.")
    catalog_hash = sha256(config.catalog.read_bytes()).hexdigest()
    if catalog_hash != freeze["catalog_sha256"]:
        raise SystemExit("Configured catalog differs from the frozen catalog snapshot.")
    run_dir = HERE.parent / "out" / ("blind-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ"))
    run_dir.mkdir(parents=True)
    # The first session builds the index. Reuse it within the run, isolated from the app.
    config = replace(config, search_dir=run_dir / "search")
    outcomes: dict[str, list[bool]] = {scenario.name: [] for scenario in scenarios}
    log = run_dir / "results.jsonl"
    print(f"Log: {log}", flush=True)
    with log.open("x", encoding="utf-8") as stream:
        def save(row: dict) -> None:
            print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)

        save({
            "freeze": freeze, "model": config.model, "embeddings": config.embeddings,
            "temperature": config.temperature, "max_calls": config.max_calls,
            "model_timeout": config.model_timeout, "turn_timeout": config.turn_timeout,
            "catalog_inline_limit": config.catalog_inline_limit, "attempts": ATTEMPTS,
        })
        for attempt in range(1, ATTEMPTS + 1):
            attempt_config = replace(config, data_dir=run_dir / f"cases-{attempt}")

            def record(row: dict) -> None:
                save({"attempt": attempt, **row})

            for scenario in scenarios:
                try:
                    result = base.run(scenario, attempt_config, record, ALLOWED, grade)
                except Exception as exc:
                    result = {"passed": False, "error": type(exc).__name__}
                outcomes[scenario.name].append(result["passed"])
                record({"scenario": scenario.name, "language": scenario.language, **result})
                print(f"  Run {attempt} · {scenario.name}: {result}", flush=True)

        passed = sum(all(results) for results in outcomes.values())
        total = len(scenarios)
        low, high = wilson(passed, total)
        save({"pass^3": passed, "scenarios": total,
              "wilson95_pass^3": [low, high], "outcomes": outcomes})
    print(f"pass^3: {passed}/{total} · Wilson 95%: {low:.1%}–{high:.1%}", flush=True)
    return int(passed != total)


if __name__ == "__main__":
    raise SystemExit(main())
