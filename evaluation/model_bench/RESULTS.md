# Historical local LLM tool benchmark for BridgePath

Measured on 22 November 2026 with Ollama on a Ryzen 5 PRO 5650G CPU and 30.2 GiB of physical RAM according to `/proc/meminfo`.

## Model comparison

The session stopped before the larger planned models ran. It measured 16 cases on CPU: 11 expected tool calls and five follow-up questions about unidentified letters, across German, English, Arabic, Turkish, and Ukrainian.

| Model | Prompt | Strict | Correct arguments (of 11) | Median latency | Generation |
|---|---|---:|---:|---:|---:|
| `qwen3.5:4b-q4_K_M` (thinking off) | Baseline | 9/16 | 4/11 | 17.3 s | 12 tokens/s |
| `gemma4:e4b-it-q4_K_M` | Baseline | 9/16 | 5/11 | **3.6 s** | 16 tokens/s |
| `qwen3.5:4b-q4_K_M` (thinking off) | **Tool-first** | **12/16** | **8/11** | 15.5 s | 12 tokens/s |
| `gemma4:e4b-it-q4_K_M` | Tool-first | 8/16 | 4/11 | 3.5 s | 15 tokens/s |
| `qwen3.5:9b-q4_K_M` | Baseline | stopped after 2 cases (1/2) | – | 37 s | 7 tokens/s |
| `gemma4:26b-a4b-it-q4_K_M` (MoE, about 4B active) | Tool-first | **14/16** | **9/11** | **2.9 s** (max. 5.8 s) | 12 tokens/s |
| `qwen3.5:9b-q4_K_M` (thinking off) | Tool-first | 14/16 | 9/11 | 31.8 s | 7 tokens/s |

- The most frequent error was a text reply when the case expected a tool call. The run found no invented IDs or visible tool syntax.
- The tool-first prompt added one rule and two examples from outside the set. It raised `qwen3.5:4b` from 9/16 to 12/16. It did not improve `gemma4:e4b`. Silent handling of some Gemma tool calls by Ollama was a possible explanation in the working notes. The benchmark did not test it.
- Prompt caching contributed to Gemma's shorter measured times. The smaller `gemma4:e4b` passed fewer cases than `qwen3.5:4b` with the tool-first prompt.
- Remaining `qwen3.5:4b` failures included text replies for a Turkish child benefit (Kindergeld) request, a missing housing provider confirmation (Wohnungsgeberbestätigung), and an account without a registered address. It also made one unsuitable call for an unidentified letter in Arabic.

The historical home-server development choice was `ollama:gemma4:26b-a4b-it-q4_K_M` with the tool-first prompt. It tied for best score (14/16) and had the lowest median latency (2.9 s). The MoE model activates about 4B parameters per token, and Ollama reused the fixed prompt prefix. It took about 17 GB of RAM and roughly 60 s to load and process the first prompt. Two cases still got text in place of a call: missing housing provider confirmation and an account without a registered address. The recorded fallback for limited RAM was `qwen3.5:4b` (12/16, about 15 s). Larger models were used for quality checks on a desktop with a 9070 XT.

The historical runner `evaluation/model_bench/benchmark.py` is available only in the working repository.

## Setup and scoring

Eleven cases expected a structured call. Five described an unidentified letter, one in each test language, and expected a focused follow-up question without a call. The Jobcenter correction included a prior structured call and its result. The missing signature case expected `set_goal(register-residence)`. The catalog has a condition for actual move-in and no separate condition ID for the signature.

All models received the same English system prompt and six tools bound with `.bind_tools(tools)`. The tools exposed catalog IDs as enums. Runs used `init_chat_model("ollama:<tag>", temperature=0, num_ctx=8192)`, `num_gpu=0`, at most 192 generated tokens, and Ollama requests with `stream=False`. One unscored warm-up per model used the same prompt and schema. A 300-second timeout advanced to the next model.

- **Tool decision.** The first structured call must use the expected name. A follow-up case must avoid a call.
- **Arguments.** In the 11 tool-call cases, both the name and full argument object must match exactly. Missing calls fail. A parameterless `get_plan` must return `{}`.
- **Strict.** Tool-call cases require exactly one call with correct arguments. Visible tool syntax, invalid calls, and invented IDs fail this criterion. Follow-up cases are checked for a question mark and broad language markers. A case can have two kinds of error.
- **Measurements.** Latency comes from `ainvoke` and metadata from Ollama's `response_metadata`. Prompt and generation speeds are medians of per-case tokens divided by the corresponding durations. Load time comes from `load_duration`. The reported RAM figure is the model size in GiB from `/api/ps` after warm-up.

## Limitations

The 16 fixed cases assess the first tool decision through LangChain using stub tools. Graph writes, planning, later turns, and response quality after tool results fall outside the measurement. The domestic violence case checks a single explicit danger signal. Language groups contain two to six cases with different intents. The follow-up check measures form and broad language markers. Accuracy and language quality need separate assessment.

All cases ran once in fixed order with a reusable prompt prefix. Ollama's prompt counts and durations reflect the cache state during the run. The RAM figure describes Ollama's loaded model. Process RSS, peak memory, and total agent memory are separate measures.

## Reproducibility

Ollama 0.40.17 · Python 3.14.4 · uv 0.13.9. Installed packages were `langchain 1.5.2`, `langchain-core 1.8.4`, `langchain-ollama 1.1.0`, `langgraph 1.2.24`, `langsmith 0.16.0`, `ollama 0.6.3`, `httpx 0.28.1`, `pydantic 2.14.4`, and `PyYAML 6.0.4`.

| Local tag in run order | SHA-256 digest from `/api/tags` |
|---|---|
| `qwen3.5:4b-q4_K_M` | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` |
| `gemma4:e4b-it-q4_K_M` | `dc35e8d9c6061baa6f0fa870975ab6932e2542b579b13ea0f199fa4bb7300c9c` |
| `qwen3.5:9b-q4_K_M` | `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90` |
| `gemma4:26b-a4b-it-q4_K_M` | `5571076f3d70050487b26b341705799e0ab29b808164f90d20d4cf84f699d251` |

Catalog SHA-256 `23198dcad41f36aaf631a682f7a085a353f5d0c45b859dc234f5fd9453d97ec2`. The raw log `out/20261122T122455.833274Z/results.jsonl` is available only in the working repository. It contains model responses, scores, and timings for each request, along with warm-up results, catalog schemas, and `/api/ps` samples.
