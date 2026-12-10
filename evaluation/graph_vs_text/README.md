# Graph planning versus text RAG

Set A compares responsible authorities and outstanding evidence in ten synthetic Berlin cases. Set B has eight checkpoints in six synthetic cases covering multi-step evidence chains, a benefit notice (Leistungsbescheid) used for two goals, a notice correction, and an age threshold. The expected answers came from the curated catalog, and the case files were frozen by SHA-256 before the runs. In the repeated comparison, both methods scored 8/10 pass³ in Set A. [Set A](cases.yaml) · [Set B](cases_b.yaml) · [Initial measurement and overview](RESULTS.md) · [Set A repeated results](RESULTS-A-REPEATS.md)

## Run the comparison

Run from the repository root. The graph-only run and the demo use the shipped `catalog/katalog.rl` snapshot.

```sh
uv run python evaluation/graph_vs_text/run.py --set all --graph-only
```

The ranking rule improved after the measurement. The original results are unchanged. The 30 Nov 2026 graph-only rerun scored **9/10 pass³ for Set A** (10/10 identical) and **6/6 pass³ for Set B** (6/6 identical, notice history 3/3). The graph now withholds a conversion recommendation in the no-account case. The remaining Set A miss gives the text model the applicant's age of 15, while the frozen structured graph input omits the under-16 answer.

For the full comparison, set `BRIDGEPATH_LLM=openai:gpt-6-luna` in `.env` and configure a local Ollama embedding model, such as `BRIDGEPATH_EMBEDDINGS=ollama:embeddinggemma`. The approved OpenAI project key goes in `~/.config/bridgepath/openai.env`. Set `BRIDGEPATH_LLM_RPM=5` to limit requests to five per minute. Ollama embeds synthetic case text and public catalog data locally. OpenAI receives the same types of data to generate answers.

```sh
uv run python evaluation/graph_vs_text/run.py --set all
uv run python -m bridgepath.usage
```

After vector retrieval, the runner estimates cost from the prompts' UTF-8 size, a schema allowance, and the output limit. It uses the first answer in each set as a pilot and proceeds if that answer validates. Three calls per case give 30 for Set A and 18 for Set B. On HTTP 429, the runner waits according to `Retry-After`, defaulting to 60 seconds. It allows up to two retries per answer and six per set, for a maximum of 60 calls across both sets.

Use `--set A` or `--set B` to run one set. Each run creates a directory under `evaluation/graph_vs_text/out/`. The generated `RESULTS-A-REPEATS.md` and `RESULTS-B.md` include metrics, hashes of the cases and catalog, retrieved service IDs, and individual answers. The first measurement is in `RESULTS.md`.

## Shared catalog and inputs

Both methods use the same local snapshot copy for each run.

- **Graph planner.** Each repetition loads the snapshot into a fresh in-memory store and sets goals, documents, and answers through the case API. `plan()` selects the recommended route and outstanding evidence for each goal. For notice corrections, the runner plans before and after the mutation in the same store and checks the closed fact, `SUPERSEDES`, and the active notice.
- **Text RAG.** Before case retrieval, the runner builds one text card per service from the snapshot. Cards include descriptions, summaries, responsible authorities, requirements, evidence groups, source links, and catalog quotations. The baseline gets all cards for each goal and up to three more from the same topics. It ranks them by cosine similarity between the user request with its goal and service data with goal names. Set B also follows the cards to issuers of required document types up to three levels deep, including across topics. This provides cards for multi-step routes. Selection uses the public cards and the goal. The model receives the case timeline, goal names, and selected cards. Each case uses the same prompt in all three repetitions.

## Scoring

First-run accuracy is reported per check. A check is a goal at a given point in the case timeline. Evidence metrics cover the recommended route and include evidence that can be submitted later.

- **Authority.** The returned set must exactly match the expected set. The expected set is empty when no main route applies.
- **Missing required documents.** Micro-recall and micro-precision across case/document pairs. A required document occurs in every permitted option for the same open requirement. It can be due later.
- **OR evidence groups.** Groups must match exactly per case. The report also shows the subset with expected alternatives. Each group contains the available options. Within each option, all listed outstanding documents are required (AND). A fulfilled requirement contributes no open group.
- **Incorrect recommendation.** The route or authority conflicts with the expected answer, such as recommending account conversion when the person has no account. An empty answer when a route is expected fails the authority metric. Schema failures after the pilot are counted separately.
- **Next actionable step.** In the two chain cases the service ID must identify the action the applicant can take now to obtain missing evidence. The graph uses the first startable applicant step in the recommended route's ordered dependency list.
- **Identical answers and pass³.** Identical answers require three scorable structured answers with exactly the same list order. Pass³ requires all three answers to match the expected result at every check. Authority, document, and OR-group ordering is ignored. The next actionable step also counts in chain cases.
- **Latency and cost.** Graph plan time covers `plan()` on structured inputs per case and repetition. Corrections sum both plan calls. Text RAG model time covers the call on case text and retrieved cards through the structured answer and includes throttling and retry waits. Graph setup and vector retrieval fall outside the timing windows. Per-case tokens and USD are totals across three repetitions from `UsageLog`. Graph planning uses zero model tokens and incurs zero model fees.

BridgePath receives structured catalog IDs and answers. The text model infers those details from the question and can use other details in the wording, such as an age. The comparison starts with the goal known and measures planner behavior on selected catalog routes. Evaluating dialogue quality, automatic fact extraction, or the isolated effect of the graph database would require a different design. This small catalog-derived sample leaves visible gaps in graph and catalog coverage and provides no independent validation of sources.

The measurement identified an unconditional student ID (Schülerausweis) alternative for Berlin-Ticket S. The corrected model uses `ASKS` for the under-16 condition and applies it only to that evidence group. The initial results reflect the earlier catalog. [Finding and original wording](RESULTS.md#berlin-ticket-s-catalog-finding)
