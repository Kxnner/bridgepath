# Frozen agent evaluation, 24 November 2026

**Never use these cases for prompt tuning.** The evaluator drafted the 13 synthetic conversations from the catalog topics before reading the agent prompt and evaluation scenarios. They then mapped the expected results to the available graph nodes and events. Workspace readers can see these files. For a blind acceptance test, an independent party should keep the conversations and individual results sealed until acceptance and preregister the manifest hash outside the repository. Archive this version unchanged after the first run, including any failed criteria.

The cases cover the seven topic files in the historical catalog. `core` supplies cross-topic sources. Dialogues include typos, colloquial language, Spanish, English, Arabic, Turkish, language switches, ambiguous requests, contradictions, declined cards, and a user ending a conversation. B10 reopens the same case store in a new session. Each repetition starts with fresh cases. Graph expectations and per-turn confirmation decisions are in `oracles.py`.

The runner reuses `run.py` for sessions, confirmation cards, proposal checks, and pass/fail scoring. B06 declines the notice and accepts a later goal proposal. B07 declines allowed proposals and the user ends the conversation. B12 interrupts an unclear request before approving any writes. A script makes these decisions. The evaluation scores the case graph, history, and structured tool, error, and reply events. User-facing answer content, waiting behavior, and the browser are outside the scoring scope.

Follow the local quickstart, then point `.env` at the bundled frozen catalog from the repository root. [Quickstart](../../../README.md#quickstart)

```dotenv
BRIDGEPATH_CATALOG=evaluation/agent_eval/blind/catalog-2026-11-24.rl
```

The runner reads the setting from `.env`. Chat and embeddings require locally installed Ollama models. Run from the repository root.

```sh
uv run --no-sync --offline python evaluation/agent_eval/blind/run_blind.py
```

For normal use, restore `BRIDGEPATH_CATALOG=catalog/katalog.rl` in `.env`. The 26 November run used `ollama:gemma4:26b-a4b-it-q4_K_M` and `ollama:embeddinggemma`. [26 November results and raw log](../BLIND_2026-11-26.md)

The runner verifies file hashes, including the reused scoring modules, and the catalog snapshot. It requires Ollama on loopback for chat and embeddings and creates a dedicated directory under `evaluation/agent_eval/out/blind-*` for its JSONL log, case stores, and search index. It builds the search index in the first session and reuses it.

`pass^3` counts conversations passing all three repetitions. The 95% Wilson interval uses 13 scenarios as the units and describes uncertainty for this small, purpose-selected suite under a binomial model. Generalization to Berlin users would require a sample drawn for that purpose.

Frozen on 24 November 2026, before the first model run.
