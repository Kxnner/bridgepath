# AGENTS.md

Instructions for AI coding agents that set up or run BridgePath for a person.

## Ground rules

- Use uv for everything. Run `uv sync --locked` and start scripts with `uv run`. Do not use `pip install`.
- Never print, log or commit API keys. `.env` and `~/.config/bridgepath/openai.env` stay out of Git.
- Do not start paid cloud models without the person's explicit consent. Ollama and viewer mode cost nothing.
- Use synthetic data only. Do not type real names, addresses or ID numbers into the app.
- Do not run `catalog/build_neo4j.py` or `catalog/pull_catalog.py` unless the person asks. They need a Neo4j server. The build replaces the content of the selected database and the pull overwrites the shipped `catalog/katalog.rl`, which is all the app needs.
- Run commands from the repo root. The web server listens on `127.0.0.1:8000`. Set `BRIDGEPATH_WEB_PORT` for another port.

## 1. Base setup (every mode)

```sh
git clone https://github.com/Kxnner/bridgepath.git
cd bridgepath
uv sync --locked
uv run pytest -q tests          # expect 34 passed
uv run python cq/run_cq.py      # expect 28/28 PASS
```

uv installs Python 3.14 if needed. The first sync needs internet access.

## 2. Viewer mode (no model, no cost)

```sh
uv run python demo/make_case.py --before
uv run python demo/make_case.py
BRIDGEPATH_LLM= BRIDGEPATH_DATA_DIR=demo BRIDGEPATH_CATALOG=catalog/katalog.rl \
  uv run python -m bridgepath.web
```

Open `http://127.0.0.1:8000` and enter `klassenfahrt-vorher` or `klassenfahrt` under **Continue with a saved case ID**. Chat is off in this mode. `make_case.py` refuses to overwrite an existing case folder. Delete `demo/klassenfahrt*` to recreate them.

Check from the command line without a browser:

```sh
curl -fsS http://127.0.0.1:8000/api/model   # "provider" is empty in viewer mode
```

## 3. Chat with a local model (Ollama, no cost)

Install Ollama from https://ollama.com/download and make sure it runs (`ollama list`). Then:

```sh
ollama pull gemma4:26b-a4b-it-q4_K_M   # tested chat model, about 17 GB RAM
ollama pull embeddinggemma             # search model, 622 MB
test -e .env || cp .env.example .env
```

The copied `.env` already selects Gemma for chat and `ollama:embeddinggemma` for search. Nothing else to set.

Start with `uv run python -m bridgepath.web`. The first start builds the search index in `data/search/`. Smaller models such as `qwen3.5:4b` start faster but were unreliable in our tests. If Ollama runs on another host, set `OLLAMA_BASE_URL`.

## 4. Chat with a cloud model (paid)

Search still runs locally, so install Ollama and pull `embeddinggemma` as in section 3. Then switch the chat model in `.env`: comment out the Ollama line and activate the Luna line.

```sh
# BRIDGEPATH_LLM=ollama:gemma4:26b-a4b-it-q4_K_M
BRIDGEPATH_LLM=openai:gpt-6-luna
```

Put the key in `~/.config/bridgepath/openai.env` (preferred) or in `.env`:

```sh
OPENAI_API_KEY=...
```

`.env.example` already sets `BRIDGEPATH_LLM_REASONING_EFFORT=none` and the local search model. Switching back to local chat means swapping the two `BRIDGEPATH_LLM` lines again. Restart the server after each change.

`BRIDGEPATH_LLM_REASONING_EFFORT=none` lets the model call tools through Chat Completions. Without it the agent cannot use its tools. If the OpenAI project has a request limit, set `BRIDGEPATH_LLM_RPM` to it, for example `5`.

**Other cloud models.** The app accepts only `openai:gpt-6-luna` outside Ollama by default. This guard prevents unexpected costs. To use another model, add it to the allowlist and set its key:

```sh
BRIDGEPATH_CLOUD_MODELS=openai:gpt-6-luna,anthropic:<model-name>
BRIDGEPATH_LLM=anthropic:<model-name>
BRIDGEPATH_LLM_REASONING_EFFORT=
ANTHROPIC_API_KEY=...
```

Clear `BRIDGEPATH_LLM_REASONING_EFFORT` for providers other than OpenAI.

The model string goes to LangChain `init_chat_model`. `langchain-openai` and `langchain-anthropic` are installed. Other providers need their LangChain package added with `uv add`. Only Luna and the Ollama models were tested. The cloud provider receives the messages and tool context.

Show logged tokens and estimated cost with `uv run python -m bridgepath.usage`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `... is not allowed. Use ollama:<model> or one of ...` | Add the model to `BRIDGEPATH_CLOUD_MODELS` or use an Ollama model. |
| `Set BRIDGEPATH_EMBEDDINGS in .env to <provider>:<model>.` | A chat model needs a search model. Use `ollama:embeddinggemma`. |
| `This case is already open in another tab.` | Click **Close case** in the other tab or restart the server. |
| `live freshness (WAL follow) is only supported for native directory databases` | Use `--read-only` instead of `--read-only=live` for `catalog/katalog.rl`. Saved cases use `--read-only=live`. |
| Port 8000 is busy | Start with `BRIDGEPATH_WEB_PORT=8001`. |

## Where things are

- `bridgepath/` app, agent, planner and browser UI. Main plan query in `bridgepath/queries/plan.cypher`.
- `catalog/` topic YAML and the Relate snapshot `katalog.rl`.
- `demo/` model-free demo and CLI queries.
- `tests/` and `cq/` checks that run without a model or Neo4j.
- `.env.example` documents every setting.
