# BridgePath · built for the Relate by Neo4j Hackathon

Families with little money in Berlin often get stuck between offices: which office handles a request, which documents count, and where to get a missing one. BridgePath turns a conversation into a source-linked plan. The public catalog of services, requirements and documents is a graph in Neo4j. `relate pull` ships it as one file, and each family's case extends that graph locally with Relate. Every proposed change is previewed in a Relate transaction and saved only after the person confirms it.

![A proposed change previewed in the plan before it is saved](bridgepath/static/screenshots/02-confirmation.png)

- **Plan from the graph:** one Cypher query walks goal → service → requirement → accepted evidence → issuing office, including "one of these is enough" alternatives and chains of documents that come from other services.
- **Preview before saving:** a correction (for example a housing benefit notice that is really a basic income notice) shows the new office and steps before anything is written.
- **Private and local:** the case graph stays on the device, and the chat model can run locally with Ollama.
- **Sources:** every requirement in the catalog cites an official source with a verbatim quote.

[Try the demo without a model](#try-it-in-2-minutes-without-a-model) · [Click through two cases with chat](#click-through-two-cases-with-chat) · [Screenshots](#screenshots)

## How it uses Relate

- **Mode:** directory. Each saved case is a Relate directory store. The shared catalog ships as a single file, `catalog/katalog.rl`, and unsaved sessions run in memory.
- **Why this mode:** each saved case is a Relate directory store on the user's own device, so private case data never leaves the machine and survives restarts. The store can be inspected with the Relate CLI while the app is running, and the shared catalog ships as a single file pulled from Neo4j.
- **What the graph models:** goal, service, requirement, accepted documents and issuing office from the public catalog, plus the person's own goal, documents and answers. Corrections keep their history through `SUPERSEDES`. A Relate transaction previews each proposed change and rolls it back until the person confirms.
- **Where the data lives:** the saved demo case is committed at `demo/store/klassenfahrt/` and the catalog at `catalog/katalog.rl`. New cases are stored under `data/cases/<id>/`.

Inspect the committed case with the Relate CLI 1.2.0. Expect `oldFactClosed=true`, `newFactActive=true` and `held=["basic-income-notice"]`.

```sh
DO_NOT_TRACK=1 relate -d demo/store/klassenfahrt --read-only --param 'case="klassenfahrt"' \
  --mode table query < demo/queries/correction.cypher
```

## Try it in 2 minutes without a model

uv selects Python 3.14. The first install needs internet access. The demo uses the shipped catalog and runs locally. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

```sh
git clone https://github.com/Kxnner/bridgepath.git
cd bridgepath
uv sync --locked
uv run python demo/make_case.py --before
uv run python demo/make_case.py
BRIDGEPATH_LLM= BRIDGEPATH_DATA_DIR=demo \
  BRIDGEPATH_CATALOG=catalog/katalog.rl \
  uv run python -m bridgepath.web
```

The scripts print both case IDs and the route IDs below. Open [BridgePath](http://127.0.0.1:8000) in a browser and enter a case ID under **Continue with a saved case ID**. The server listens on `127.0.0.1:8000`. For another port, put `BRIDGEPATH_WEB_PORT=8001` in front of the start command. Stop the server with Ctrl+C.

The app displays **Viewer mode. No language model is configured, so chat is off.** Open **Steps**, **Plan**, **Graph** and **Show query** to inspect the case. Click **Close case** before opening the other one. If a case is reported as already open after a closed tab, restart the server. The corrected case shows the Jobcenter route and still needs Schul 174.

![Viewer mode with a saved case and chat turned off](bridgepath/static/screenshots/09-viewer-mode.png)

| Case ID | Recommended route | Responsible office |
| --- | --- | --- |
| `klassenfahrt-vorher` | `but-school-trip-housing-supplement` | Housing allowance office |
| `klassenfahrt` | `but-school-trip-basic-income` | Jobcenter |

With the optional Relate CLI 1.2.0, run this in another Bash terminal from the repo root. Expect `oldFactClosed=true`, `newFactActive=true` and `held=["basic-income-notice"]`. [Official installation guide](https://relatedb.ai/docs/get-started/install/) · [v1.2.0 release](https://github.com/relatedb/relate/releases/tag/v1.2.0) · [More demo queries](demo/README.md)

```sh
DO_NOT_TRACK=1 relate -d demo/klassenfahrt --read-only=live --param 'case="klassenfahrt"' \
  --mode table query < demo/queries/correction.cypher
```

Saved cases are directory stores and use `--read-only=live`. For the catalog file `catalog/katalog.rl` use `--read-only`.

## Screenshots

The case graph shows the goal, the recommended route, its requirements, the documents the family already has and the offices that issue the missing ones.

![Graph view: goal, services, requirements, documents and offices of one case](bridgepath/static/screenshots/07-graph-view.png)

<details>
<summary>Arabic UI, mobile layout and dark mode</summary>

The Arabic UI runs right to left and shows catalog labels in German.

![Arabic interface with German catalog labels](bridgepath/static/screenshots/05-arabic-rtl.png)

<img src="bridgepath/static/screenshots/04-mobile.png" alt="Mobile layout" width="320">

![Dark mode](bridgepath/static/screenshots/06-dark.png)

</details>

## Quickstart

Chat requires Python 3.14 via uv, internet access for the first install and model downloads, and a running Ollama instance for the local setup. The Relate CLI 1.2.0 is optional for the demo queries. Run these commands from the repo root. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Install Ollama](https://ollama.com/download) · [Install Relate CLI](https://relatedb.ai/docs/get-started/install/)

```sh
uv sync --locked
test -e .env || cp .env.example .env
ollama pull gemma4:26b-a4b-it-q4_K_M
ollama pull embeddinggemma
```

The copied `.env` already selects `ollama:gemma4:26b-a4b-it-q4_K_M` for chat and `ollama:embeddinggemma` for search. The tested Gemma model used about 17 GB of RAM. The local agent scored **3/13 pass³** in the blind test, meaning only three conversations passed every run. `qwen3.5:4b` fits small laptops but is unreliable in our tests (misclassified a normal message as a medical emergency, claimed saves after a decline). [Model benchmark](evaluation/model_bench/RESULTS.md) · [Blind results](evaluation/agent_eval/BLIND_2026-11-26.md)

```sh
uv run python -m bridgepath.web
```

Open [BridgePath](http://127.0.0.1:8000). Try “My daughter has a school trip coming up. We have a Wohngeld award notice. Where do we apply?” The first start builds the local search index. Copy the case ID to reopen a saved case. The case CLI offers `list`, `delete <id>` and `purge --older-than <days>` through `uv run python -m bridgepath.cases`.

**Optional cloud chat.** `openai:gpt-6-luna` was the most reliable chat model in our runs and costs money. In `.env`, comment out the Ollama line and activate `BRIDGEPATH_LLM=openai:gpt-6-luna`. Put `OPENAI_API_KEY` in `~/.config/bridgepath/openai.env` or in `.env`. Search keeps using the local Ollama model. The cloud provider receives messages and tool context. Use synthetic cases for this setup. View logged tokens and estimated cost with `uv run python -m bridgepath.usage`. [Use case runs](evaluation/usecases/2026-11-26.md)

### Click through two cases with chat

With chat running, [TRY_IT.md](TRY_IT.md) walks you through two short cases with the exact text to type and what you should see.

| Case | You type | You should see |
| --- | --- | --- |
| Cheaper bus ticket | “I get Bürgergeld. Can I get a cheaper ticket for bus and train in Berlin?” | A card proposes the goal. The preview shows Berlin Ticket S. After **Add**, the plan lists what is still needed. |
| Wrong document, wrong office | A correction of the Wohngeld notice in the saved case `klassenfahrt-vorher` | The preview switches the office to the Jobcentre before anything is saved. After **Replace**, Schul 174 is still missing. |

Both cases were checked in the browser with the local Gemma model.

## Architecture

```text
Topic YAML → Neo4j public catalog → relate pull → katalog.rl → local Relate case graph
```

The browser talks to FastAPI on loopback. A LangGraph agent proposes catalog-validated writes and explains plans. One main Cypher query returns the routes and evidence. The full planner also reads case context, sourced guidance and opportunities. [Plan query](bridgepath/queries/plan.cypher)

| Store | Purpose |
| --- | --- |
| `catalog/katalog.rl` | Public catalog snapshot exported from Neo4j with `relate pull` |
| `data/cases/<id>` | Local store for a saved case, including the catalog and private case facts. Delete it through the app or the case CLI. |
| `data/search/` | Shared Relate index for catalog vector and full-text search. The app builds it when needed and opens it read-only. |
| `:memory:` | Relate keeps the case graph in memory until the session closes. |

**Why Relate.** The embedded case store extends the Neo4j catalog with private case facts and runs the same plan query locally. A Neo4j server alone would mean sending private case facts to a shared server. SQLite would need the multi-step evidence logic rewritten as recursive SQL and a second data model next to the Neo4j catalog. Relate keeps one graph model and one query on both sides (identical plans on Relate and Neo4j in [4/4 scenarios](evaluation/neo4j_parity/RESULTS.md)). A transaction computes the proposed plan and rolls it back before the user approves the write. With chat configured, reopening a case refreshes its catalog by stable ID and reports relevant changes. Viewer mode reads the catalog already saved in the case. **Show query** exposes the main query and a Bash command for live inspection of saved cases.

The Python `Session` in `bridgepath/agent.py` exposes `start`, streamed `send`, `resume(proposal_id, confirm, note=None)`, `view`, `close` and `delete`. [.env settings](.env.example)

## Catalog and evidence

The shipped 26 Nov 2026 snapshot matches the topic YAML and contains **844 content nodes, one metadata node, 1,494 edges and 246 quotes**. The catalog was drafted with AI from official sources and curated by me. The live-source check on 26 Nov 2026 found **243 of 246 quotes**. One JavaScript page was unreadable, and two quotes differed in list formatting. Social-law professionals have yet to review the catalog. [Catalog build](catalog/README.md) · [Source verification](catalog/VERIFICATION.md)

**Berlin-Ticket S.** The catalog models a transitional evidence rule valid until **1 May 2027**. [Berlin Senate FAQ](https://www.berlin.de/sen/soziales/soziale-sicherung/bn-berlin-ticket-s/bn-berlin-ticket-s-faq-1268079.php)

The UI is available in English, German and Arabic. Catalog labels are available in German and English, with German labels shown in the Arabic UI.

Dates below are in 2026. The linked reports give the run configurations.

| Check | Result |
| --- | --- |
| Competency questions | 28/28 on the shipped 26 Nov snapshot. [CQ report](cq/CQ_RESULTS.md) |
| Neo4j ↔ Relate | 4/4 matching plans in the 22 Nov run. [Parity](evaluation/neo4j_parity/RESULTS.md) |
| Retrieval | In a historical, type-specified paraphrase test on the 24 Nov snapshot, app search hit 91% at rank 1 and 100% in the top 5 across 182 queries. Run the model-free BM25 baseline with `--models ""`. [Retrieval](evaluation/retrieval/RESULTS.md) |
| Scale | The fixed demo route was measured at 845 and 8,441 nodes on the shipped snapshot. A 100× synthetic copy hit the 64 MiB per-commit WAL limit. [Scale](evaluation/scale/RESULTS.md) |
| Graph vs. text RAG | In the original measurement, graph and text RAG found the correct office in 9/10 and 10/10 for set A, with 8/10 pass³ each. Set B covered eight checkpoints in six cases, with 8/8 correct offices for both methods. In set A, 10/10 graph answers and 8/10 text-RAG answers were identical across three runs. [Set A](evaluation/graph_vs_text/RESULTS-A-REPEATS.md) · [Set B](evaluation/graph_vs_text/RESULTS-B.md) · [Graph-only rerun](evaluation/graph_vs_text/README.md) |
| Browser | 27/27 Playwright checks in the 26 Nov run with `openai:gpt-6-luna`. [UI results](evaluation/ui/RESULTS.md) |
| Use cases | Nine synthetic conversations with automatic confirmations on 26 Nov, using the earlier catalog with 844 nodes and 1,493 edges. [26 Nov transcripts](evaluation/usecases/2026-11-26.md) · [25 Nov transcripts](evaluation/usecases/2026-11-25.md) |
| Blind agent evaluation | On 26 Nov, 3/13 conversations passed every run (`pass^3`) with local Gemma 4 26B-A4B on CPU, using the frozen 24 Nov set and catalog. [Blind results](evaluation/agent_eval/BLIND_2026-11-26.md) |

The timings cover different inputs and stages. Median graph plan time was about 4 ms on structured case facts, with zero model calls. Median text RAG model time was about 12 s on case text and retrieved cards, including throttling. Graph setup and vector retrieval were outside the timed stages. [Method](evaluation/graph_vs_text/README.md)

```sh
uv run pytest -q tests
uv run python cq/run_cq.py
```

Both checks run without a model or Neo4j server. [CI workflow](.github/workflows/ci.yml)

## Limits

This is a hackathon prototype for selected Berlin pathways. Use it to prepare questions and verify eligibility and requirements with the responsible office. Models can misread a situation, suggest the wrong case change, or describe confirmed state incorrectly. Saved cases are unencrypted, and chat history ends with the session. The catalog models office roles and case-level documents. Rule validity periods and documents tied to individual family members are outside its scope.

An automatic extraction experiment missed most eligibility conditions, so a human curation step stays.

## Repository

| Path | Contents |
| --- | --- |
| `bridgepath/` | Session, case storage, Cypher planner, search and English, German and Arabic browser UI |
| `catalog/` and `schema/` | Topic YAML, Relate snapshot, Neo4j build and pull, ontology and constraints |
| `demo/` | Model-free school-trip demo and CLI queries |
| `tests/` and `cq/` | Scripted app tests and catalog competency checks |
| `evaluation/` | Reproducible checks, frozen blind suite and historical results |
| `AGENTS.md` | Setup guide for AI coding agents: viewer mode, local Ollama and cloud models |
| `TRY_IT.md` | Two chat cases to click through, with the text to type and the expected result |

## AI use and license

I developed BridgePath with the help of AI. The catalog was drafted with AI from official sources and curated by me. Every quote is checked against its source. At runtime the language model handles conversation, triage and tool selection, while Relate computes the plan from the graph.

BridgePath source code is MIT licensed. [MIT license](LICENSE)

The catalog YAML and Relate snapshot contain BridgePath's own graph structure and short verbatim excerpts linked to their sources to substantiate catalog entries. Rights in third-party excerpts remain with their respective holders. Official statutory texts are exempt from German copyright protection under § 5 UrhG. [Catalog sources](catalog/VERIFICATION.md) · [§ 5 UrhG](https://www.gesetze-im-internet.de/urhg/__5.html)

- Bundled Cytoscape.js uses the MIT license. [Cytoscape.js license information](bridgepath/static/vendor/README.md)
- Plus Jakarta Sans and Noto Sans Arabic use the SIL Open Font License 1.1. [Font licenses](bridgepath/static/fonts/README.md)
- The bundled Neo4j Ontology Graph Specification 1.1.0 JSON Schema uses the Apache License 2.0. [Neo4j schema](https://neo4j.com/docs/ontology-graph-spec/1.1.0/schema.json) · [Upstream license](https://github.com/neo4j/ontology-graph-spec/blob/main/LICENSE) · [License text](schema/LICENSE-ontology-spec.txt)
