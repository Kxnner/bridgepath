# Catalog retrieval: full text vs. vectors vs. hybrid

As of 24 November 2026. How well does a free-text request find the right catalog node (goal, document or service)?

## Setup

- **182 requests** for all 91 searchable nodes of the 24 Nov catalog (16 goals, 33 documents, 42 services), two per
  node: colloquial German and one of English, Arabic, Turkish, Ukrainian, Russian. Written by a separate LLM run
  from the node descriptions, with the instruction to avoid the catalog's own words ([queries.yaml](queries.yaml)).
- Strict scoring: exactly one ID counts as correct, also where goal and service are near-duplicates.
- This historical paraphrase test gives the retriever the target node type with each request.
- All variants run **inside Relate** on the real catalog: the BM25 full-text index the agent uses today, a Relate
  vector index over local multilingual embeddings (fastembed, CPU), and reciprocal-rank fusion (RRF, k = 60).
- `+llm`: the local agent model (gemma4 26B-A4B) first rewrites the request into German/English keywords, as the agent
  does when it calls `find_catalog`.

## Results

| Method | Hit@1 | Hit@5 | German Hit@5 | Other languages Hit@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 (raw request) | 21% | 37% | 62% | 13% |
| BM25 + LLM rewrite (≈ today's agent) | 52% | 84% | 86% | 81% |
| Vector MiniLM-L12 (0.2 GB) | 65% | 94% | 92% | 96% |
| Vector potion-multilingual (static, 0.5 GB) | 57% | 88% | 95% | 81% |
| Vector Qwen3-Embedding-0.6B-Q (1.1 GB) | 75% | 97% | 99% | 95% |
| **Vector EmbeddingGemma-300m (1.2 GB)** | **87%** | 98% | 100% | 97% |
| Hybrid RRF, Gemma + BM25 | 65% | 97% | 98% | 97% |
| Hybrid RRF, Gemma + BM25 with LLM rewrite | 72% | **99%** | 100% | 98% |
| Hybrid RRF, MiniLM + BM25 with LLM rewrite | 71% | 97% | 97% | 98% |
| **App search (Ollama `embeddinggemma`, model prefixes, vector first + 2 exact BM25 hits)** | **91%** | **100%** | **100%** | **100%** |

Embedding time per text on the home server CPU: potion 0.3 ms, MiniLM 13 ms, EmbeddingGemma 41–46 ms, Qwen3 382 ms.

The last row is what `find_catalog` uses since 24.11.2026. The embedding model is set in `.env`. The commands below reuse the 182 requests against the larger shipped catalog. [Search implementation](../../bridgepath/search.py)

## Reading

- **Today's word matching is the weak spot.** Without the LLM rewrite, BM25 finds the node in the top 5 for only 13% of
  non-German requests. Even with the rewrite it misses 16% overall.
- **Semantic search is clearly better**, also across languages, without an extra LLM call: EmbeddingGemma puts the
  right node first in 87% of requests and in the top 5 in 98%.
- **Equal-weight hybrid fusion lowers Hit@1** here, because BM25 adds noisy candidates. It only helps Hit@5 slightly when
  BM25 gets LLM keywords. Fusion should favour the vector list and use BM25 for exact terms (form numbers, office names).
- Limits: 91 targets, written by one model; no district variants or near-identical nodes at scale; one strict ID per
  request. A larger catalog may lower scores by adding similar candidates. The shipped snapshot's BM25-only run used 213 searchable nodes and scored 15% Hit@1 and 34% Hit@5.

```sh
uv run --group probes python evaluation/retrieval/run.py            # BM25, vectors, hybrid
uv run --group probes python evaluation/retrieval/run.py --models ""  # BM25 only, no models
uv run --group probes python evaluation/retrieval/run.py --rewrite  # adds the LLM keyword rewrite (local model)
uv run --group probes python evaluation/retrieval/run.py --app --models ""  # the app's search with the .env model
```
