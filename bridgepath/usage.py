"""Log token usage and estimated cost of paid model calls to data/usage.jsonl.

    uv run python -m bridgepath.usage      # totals per model and day
"""

import json
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from bridgepath.config import ROOT

LOG = ROOT / "data" / "usage.jsonl"
# USD per 1M tokens (input, output), standard tier. Source: developers.openai.com/api/docs/pricing
PRICES = {"openai:gpt-6-luna": (0.10, 0.50)}
_lock = threading.Lock()


class UsageLog(BaseCallbackHandler):
    def __init__(self, model: str) -> None:
        self.model = model
        self.calls = self.tokens_in = self.tokens_out = 0
        self.usd = 0.0

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        tokens_in = tokens_out = 0
        for generations in response.generations:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                tokens_in += usage.get("input_tokens", 0)
                tokens_out += usage.get("output_tokens", 0)
        price_in, price_out = PRICES.get(self.model, (0.0, 0.0))
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": self.model,
               "in": tokens_in, "out": tokens_out,
               "usd": round((tokens_in * price_in + tokens_out * price_out) / 1e6, 6)}
        with _lock:
            self.calls += 1
            self.tokens_in += tokens_in
            self.tokens_out += tokens_out
            self.usd += row["usd"]
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with LOG.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row) + "\n")


def main() -> None:
    if not LOG.exists():
        print("No paid model calls logged.")
        return
    totals: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0, 0, 0, 0.0])
    for line in LOG.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        total = totals[(row["at"][:10], row["model"])]
        total[0] += 1
        total[1] += row["in"]
        total[2] += row["out"]
        total[3] += row["usd"]
    print("| Day | Model | Calls | Input | Output | USD (estimate) |\n|---|---|---:|---:|---:|---:|")
    for (day, model), (calls, tokens_in, tokens_out, usd) in sorted(totals.items()):
        print(f"| {day} | {model} | {calls} | {tokens_in:,} | {tokens_out:,} | {usd:.4f} |")
    print(f"\nTotal: ${sum(t[3] for t in totals.values()):.4f}")


if __name__ == "__main__":
    main()
